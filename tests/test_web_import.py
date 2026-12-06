"""Offline provider boundary and real isolated index/API regression checks."""
import importlib
import json
import os
import socket
import sys
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient
from src import api, web_import, LLM
from test_pdf_retrieval import model_modules

URL = 'https://www.rbi.org.in/terms'

def page(text='# Notice\nNotice must be given within 30 days if the account is closed.', **meta):
    return {'url_to_scrape': URL, 'result': {'markdown_content': text,
            'page_metadata': {'status_code': 200, 'title': 'Account terms', **meta}}}

@pytest.mark.parametrize('url', [
    'http://www.rbi.org.in/', 'https://user:pass@www.rbi.org.in/',
    'https://www.rbi.org.in:444/', 'https://127.0.0.1/', 'https://localhost/',
    'https://evil.rbi.org.in/', 'https://www.rbi.org.in/file.PDF',
    'https://www.rbi.org.in/file%2epdf', 'https://www.rbi.org.in/?token=private',
    'https://www.rbi.org.in/#token', 'https://www.rbi.org.in/private/terms',
    'https://www.rbi.org.in/\\@evil.com', 'https://www.rbi.org.in./',
])
def test_rejected_urls_never_call_provider(url):
    with patch.object(web_import, 'scrape_page') as scrape:
        with pytest.raises(web_import.ImportFailure):
            web_import.index_webpage(url)
        scrape.assert_not_called()


def test_private_dns_and_missing_key():
    with patch.dict(os.environ, {'OLOSTEP_API_KEY': ''}), patch('dotenv.load_dotenv'):
        with pytest.raises(web_import.ImportFailure, match='check its configuration'):
            web_import.scrape_page(URL)
    with patch.object(socket, 'getaddrinfo', return_value=[(0,0,0,0,('10.0.0.1',443))]):
        with pytest.raises(web_import.ImportFailure, match='public'):
            web_import.check_public_host(URL)


def test_one_provider_request_and_no_hosted_output_fetch():
    connection = Mock()
    response = connection.getresponse.return_value
    response.status = 200
    payload = page()
    payload['result']['markdown_hosted_url'] = 'https://do-not-fetch.invalid/content'
    response.read1.side_effect = [json.dumps(payload).encode(), b'']
    with patch.dict(os.environ, {'OLOSTEP_API_KEY': 'dummy'}), patch('dotenv.load_dotenv'), \
         patch.object(web_import, 'check_public_host'), \
         patch('http.client.HTTPSConnection', return_value=connection) as factory:
        text, title = web_import.scrape_page(URL)
    factory.assert_called_once_with('api.olostep.com', timeout=25)
    args = connection.request.call_args.args
    assert args[:2] == ('POST', '/v1/scrapes')
    assert json.loads(args[2]) == {'url_to_scrape': URL, 'formats': ['markdown']}
    assert args[3]['Authorization'] == 'Bearer dummy'
    connection.request.assert_called_once()
    connection.close.assert_called_once()
    assert title == 'Account terms' and '30 days' in text


@pytest.mark.parametrize('status,expected', [(429,429),(504,504),(403,502),(500,502),(302,502)])
def test_provider_errors(status, expected):
    connection = Mock()
    connection.getresponse.return_value.status = status
    with patch.dict(os.environ, {'OLOSTEP_API_KEY': 'dummy'}), patch('dotenv.load_dotenv'), \
         patch.object(web_import, 'check_public_host'), patch('http.client.HTTPSConnection', return_value=connection):
        with pytest.raises(web_import.ImportFailure) as failure:
            web_import.scrape_page(URL)
    assert failure.value.status == expected
    connection.request.assert_called_once()


def test_timeout_size_and_malformed_response():
    for blocks, expected in [([b'x' * (web_import.MAX_BYTES + 1)],413), ([b'invalid',b''],502)]:
        connection = Mock()
        response = connection.getresponse.return_value
        response.status = 200
        response.read1.side_effect = blocks
        with patch.dict(os.environ, {'OLOSTEP_API_KEY': 'dummy'}), patch('dotenv.load_dotenv'), \
             patch.object(web_import, 'check_public_host'), patch('http.client.HTTPSConnection', return_value=connection):
            with pytest.raises(web_import.ImportFailure) as failure:
                web_import.scrape_page(URL)
            assert failure.value.status == expected
    with patch.dict(os.environ, {'OLOSTEP_API_KEY': 'dummy'}), patch('dotenv.load_dotenv'), \
         patch.object(web_import, 'check_public_host'), patch('http.client.HTTPSConnection') as factory:
        factory.return_value.request.side_effect = TimeoutError()
        with pytest.raises(web_import.ImportFailure) as failure:
            web_import.scrape_page(URL)
        assert failure.value.status == 504


@pytest.mark.parametrize('payload', [page(''), page('x' * 250001), page(status_code=403),
    page(final_url='https://www.rbi.org.in/other'), page(content_type='application/pdf'), {},
    {'result': {'markdown_hosted_url':'https://do-not-fetch.invalid/content'}}])
def test_invalid_pages(payload):
    with pytest.raises(web_import.ImportFailure):
        web_import.parse_page(payload, URL)


def test_api_real_index_chat_followup_isolation_and_pdf(tmp_path):
    import chromadb
    import pymupdf
    # Real persistent Chroma index in a temporary directory; model and provider are offline mocks.
    with patch.dict(os.environ, {'HF_TOKEN':'unused', 'CLEARCLAUSE_INDEX_DIR':str(tmp_path/'index'),
                                'CLEARCLAUSE_HISTORY_DIR':str(tmp_path/'history')}), \
         patch('dotenv.load_dotenv'), patch.dict(sys.modules, model_modules()):
        sys.modules.pop('src.store', None)
        sys.modules.pop('src.retriever', None)
        store = importlib.import_module('src.store')
        client = TestClient(api.app)
        with patch.object(web_import, 'scrape_page', return_value=web_import.parse_page(page(),URL)) as scrape:
            response = client.post('/upload-url', json={'url':URL})
            assert response.status_code == 200, response.text
            source = response.json()
            assert source['chunk_count'] > 0
            duplicate = client.post('/upload-url', json={'url':URL}).json()
            assert duplicate['document_id'] == source['document_id']
            assert duplicate['conversation_id'] != source['conversation_id']
            with patch.object(LLM, 'call_gemini', return_value='Within 30 days if closed. [S1]'), \
                 patch.object(LLM, '_generate', return_value='notice deadline'):
                for question in ['What is the notice deadline?', 'What about it?']:
                    result = client.post('/chat', json={**source, 'question':question})
                    assert result.status_code == 200, result.text
                    citation = result.json()['citations']['S1']
                    assert citation['source_url'] == URL and citation['heading'] == 'Notice'
                    assert 'page' not in citation
                    assert result.json()['history_saved'] is True
            assert scrape.call_count == 2  # imports only, no follow-up provider calls
        # PDF upload still indexes and produces a real page citation.
        pdf = pymupdf.open(); pdf.new_page().insert_text((40,50),'Private PDF: notice is 90 days.'); contents=pdf.tobytes(); pdf.close()
        with patch.object(api, 'UPLOAD_DIR', tmp_path):
            uploaded = client.post('/upload', files={'file':('contract.pdf',contents,'application/pdf')})
        assert uploaded.status_code == 200
        pdf_source = uploaded.json()
        def answer(prompt):
            assert '90 days' in prompt and '30 days' not in prompt
            return '90 days [S1]'
        with patch.object(LLM, 'call_gemini', side_effect=answer):
            result=client.post('/chat',json={**pdf_source,'question':'notice deadline?'})
        assert result.status_code == 200, result.text
        assert result.json()['citations']['S1']['page'] == 1
        mismatch=client.post('/chat',json={**source,'document_id':pdf_source['document_id'],'question':'notice?'})
        assert mismatch.status_code == 403
        before=store.collection.count()
        histories=list((tmp_path/'history').glob('*.json'))
        with patch.object(web_import,'scrape_page',side_effect=web_import.ImportFailure('blocked',502)):
            assert client.post('/upload-url',json={'url':URL}).status_code == 502
        assert store.collection.count()==before
        assert list((tmp_path/'history').glob('*.json'))==histories
