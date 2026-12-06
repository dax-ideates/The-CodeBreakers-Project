"""Offline provider boundary and real isolated index/API regression checks."""
import importlib
import json
import logging
import os
import socket
import ssl
import sys
from unittest.mock import patch

import anyio
import httpx
import pytest
from fastapi.testclient import TestClient
from src import api, web_import, LLM
from test_pdf_retrieval import model_modules

URL = 'https://www.rbi.org.in/terms'


def page(text='# Notice\nNotice must be given within 30 days if the account is closed.', **meta):
    return {'url_to_scrape': URL, 'result': {'markdown_content': text,
            'page_metadata': {'status_code': 200, 'title': 'Account terms', **meta}}}


class Body(httpx.AsyncByteStream):
    def __init__(self, *blocks):
        self.blocks = blocks

    async def __aiter__(self):
        for block in self.blocks:
            if isinstance(block, Exception):
                raise block
            yield block


def provider_response(status, *blocks, **headers):
    return httpx.Response(status, headers={'content-type': 'application/json', **headers}, stream=Body(*blocks))


@pytest.fixture
def provider(monkeypatch):
    requests = []
    client = httpx.AsyncClient
    monkeypatch.setenv('OLOSTEP_ALLOWED_HOSTS', web_import.DEFAULT_HOSTS)
    monkeypatch.setenv('OLOSTEP_API_KEY', 'dummy')
    monkeypatch.setattr('dotenv.load_dotenv', lambda *args, **kwargs: None)

    async def resolve(*args, **kwargs):
        return [(0, 0, 0, '', ('8.8.8.8', 443))]

    monkeypatch.setattr(anyio, 'getaddrinfo', resolve)

    def install(outcome):
        async def exchange(request):
            requests.append(request)
            if isinstance(outcome, Exception):
                raise outcome
            if callable(outcome):
                return await outcome(request)
            return outcome

        def offline_client(**kwargs):
            assert kwargs['follow_redirects'] is False
            assert kwargs['trust_env'] is False
            assert kwargs['verify'].check_hostname
            assert kwargs['verify'].verify_mode == ssl.CERT_REQUIRED
            return client(transport=httpx.MockTransport(exchange), **kwargs)

        monkeypatch.setattr(web_import.httpx, 'AsyncClient', offline_client)
        return requests

    return install


@pytest.mark.parametrize('url', [
    'http://www.rbi.org.in/', 'https://user:pass@www.rbi.org.in/',
    'https://www.rbi.org.in:444/', 'https://127.0.0.1/', 'https://localhost/',
    'https://evil.rbi.org.in/', 'https://www.rbi.org.in/file.PDF',
    'https://www.rbi.org.in/file%2epdf', 'https://www.rbi.org.in/?token=private',
    'https://www.rbi.org.in/#token', 'https://www.rbi.org.in/private/terms',
    'https://www.rbi.org.in/\\@evil.com', 'https://www.rbi.org.in./',
])
def test_rejected_urls_never_call_provider(url, provider):
    requests = provider(AssertionError('Unexpected provider call'))
    result = TestClient(api.app).post('/upload-url', json={'url': url})
    assert result.status_code == 400
    assert not requests


@pytest.mark.parametrize('answer,expected', [
    ([(0, 0, 0, '', ('8.8.8.8', 443)), (0, 0, 0, '', ('10.0.0.1', 443))], 'link_nonpublic_host'),
    (socket.gaierror(), 'link_dns_failed'),
])
def test_host_validation_never_calls_provider(monkeypatch, provider, answer, expected):
    requests = provider(AssertionError('Unexpected provider call'))

    async def resolve(*args, **kwargs):
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(anyio, 'getaddrinfo', resolve)
    result = TestClient(api.app).post('/upload-url', json={'url': URL})
    assert result.json()['detail']['code'] == expected
    assert not requests


def test_missing_key_never_calls_provider(monkeypatch, provider):
    requests = provider(AssertionError('Unexpected provider call'))
    monkeypatch.delenv('OLOSTEP_API_KEY')
    result = TestClient(api.app).post('/upload-url', json={'url': URL})
    assert result.status_code == 503
    assert not requests


def test_one_provider_request_and_no_hosted_output_fetch(provider):
    payload = page()
    payload['result']['markdown_hosted_url'] = 'https://do-not-fetch.invalid/content'
    outcome = provider_response(200, json.dumps(payload).encode())
    requests = provider(outcome)
    diagnostics = {'timings_ms': {}}
    text, title = anyio.run(web_import.scrape_page, URL, diagnostics)
    assert len(requests) == 1
    request = requests[0]
    assert request.method == 'POST'
    assert str(request.url) == web_import.OLOSTEP_URL
    assert json.loads(request.content) == {'url_to_scrape': URL, 'formats': ['markdown']}
    assert request.headers['Authorization'] == 'Bearer dummy'
    assert outcome.is_closed
    assert title == 'Account terms' and '30 days' in text
    assert diagnostics['provider_status'] == diagnostics['target_status'] == 200
    assert {'target_dns', 'provider_response_body', 'parse'} <= diagnostics['timings_ms'].keys()


@pytest.mark.parametrize('status,expected,code', [
    (429, 429, 'link_rate_limit'), (408, 504, 'link_provider_timeout'), (504, 504, 'link_provider_timeout'),
    (401, 502, 'link_provider_access'), (403, 502, 'link_fetch_failed'), (500, 502, 'link_fetch_failed'),
    (302, 502, 'link_provider_redirect'),
])
def test_provider_http_errors(provider, status, expected, code, caplog):
    outcome = provider_response(status, AssertionError('Unexpected body read'), location='https://outside.invalid/')
    requests = provider(outcome)
    result = TestClient(api.app).post('/upload-url', json={'url': URL})
    assert result.status_code == expected
    assert result.json()['detail']['code'] == code
    assert len(requests) == 1 and outcome.is_closed
    logged = json.loads(caplog.records[-1].getMessage().partition(' ')[2])
    assert logged['provider_status'] == status
    assert 'outside.invalid' not in caplog.records[-1].getMessage()


@pytest.mark.parametrize('status,upstream_code,api_code', [
    (400, 'dns_resolution_failed', 'link_target_dns'),
    (502, 'tls_error', 'link_target_tls'),
    (502, 'unrecognized', 'link_fetch_failed'),
])
def test_only_known_provider_failure_codes_are_logged(provider, status, upstream_code, api_code, caplog):
    payload = {'error': {'code': upstream_code, 'message': 'untrusted provider diagnostic'}}
    requests = provider(provider_response(status, json.dumps(payload).encode()))
    result = TestClient(api.app).post('/upload-url', json={'url': URL})
    assert result.status_code == 502
    assert result.json()['detail']['code'] == api_code
    assert len(requests) == 1
    logged = caplog.records[-1].getMessage()
    assert 'untrusted provider diagnostic' not in logged
    assert (upstream_code in logged) == (upstream_code != 'unrecognized')


@pytest.mark.parametrize('outcome,status,code', [
    (httpx.ConnectTimeout('dummy'), 504, 'link_local_timeout'),
    (httpx.ConnectError('dummy'), 502, 'link_provider_connection'),
    (httpx.ReadTimeout('dummy'), 504, 'link_local_timeout'),
    (provider_response(200, httpx.ReadTimeout('dummy')), 504, 'link_local_timeout'),
    (provider_response(200, b'x' * (web_import.MAX_BYTES + 1)), 413, 'link_response_limit'),
    (provider_response(200, b'invalid'), 502, 'link_invalid_response'),
    (provider_response(200, b'<p>Error</p>', **{'content-type': 'text/html'}), 502, 'link_invalid_response'),
])
def test_local_transport_and_body_failures(provider, outcome, status, code, caplog):
    requests = provider(outcome)
    result = TestClient(api.app).post('/upload-url', json={'url': URL})
    assert result.status_code == status
    assert result.json()['detail']['code'] == code
    assert len(requests) == 1
    logged = caplog.records[-1].getMessage()
    assert 'dummy' not in logged and URL not in logged
    if isinstance(outcome, httpx.Response):
        assert 'provider_response_body' in logged


def test_transport_tracing_preserves_failure_stage_without_logging_payload(provider, caplog):
    async def tls_error(request):
        trace = request.extensions['trace']
        await trace('connection.connect_tcp.started', {'host': 'not logged'})
        await trace('connection.connect_tcp.complete', {})
        await trace('connection.start_tls.started', {})
        await trace('connection.start_tls.failed', {'exception': 'not logged'})
        raise httpx.ConnectError('not logged')

    requests = provider(tls_error)
    result = TestClient(api.app).post('/upload-url', json={'url': URL})
    assert result.status_code == 502
    assert len(requests) == 1
    logged = caplog.records[-1].getMessage()
    assert 'not logged' not in logged
    diagnostics = json.loads(logged.partition(' ')[2])
    assert diagnostics['stage'] == 'provider_tls'
    assert 'provider_dns_tcp' in diagnostics['timings_ms']


@pytest.mark.parametrize('cause,code', [
    (socket.gaierror(), 'link_provider_dns'),
    (ssl.SSLCertVerificationError(), 'link_provider_tls'),
])
def test_provider_dns_and_certificate_errors(provider, cause, code):
    error = httpx.ConnectError('transport error')
    error.__cause__ = cause
    requests = provider(error)
    result = TestClient(api.app).post('/upload-url', json={'url': URL})
    assert result.status_code == 502
    assert result.json()['detail']['code'] == code
    assert len(requests) == 1


@pytest.mark.parametrize('stall', ['target_dns', 'provider_response_headers', 'provider_response_body'])
def test_shared_deadline_cancels_stalled_stage(monkeypatch, provider, stall, caplog):
    class StalledBody(Body):
        async def __aiter__(self):
            yield b'{'
            await anyio.sleep_forever()

    async def response(request):
        if stall == 'provider_response_headers':
            await anyio.sleep_forever()
        return httpx.Response(200, headers={'content-type': 'application/json'}, stream=StalledBody())

    requests = provider(response)
    monkeypatch.setattr(web_import, 'SCRAPE_TIMEOUT_SECONDS', 0.05)
    if stall == 'target_dns':
        async def slow_dns(*args, **kwargs):
            await anyio.sleep_forever()
        monkeypatch.setattr(anyio, 'getaddrinfo', slow_dns)
    result = TestClient(api.app).post('/upload-url', json={'url': URL})
    assert result.status_code == 504
    assert result.json()['detail']['code'] == 'link_local_timeout'
    assert len(requests) == int(stall != 'target_dns')
    diagnostics = json.loads(caplog.records[-1].getMessage().partition(' ')[2])
    assert diagnostics['stage'] == stall


@pytest.mark.parametrize('payload,code', [
    (page(''), 'link_empty'), (page('x' * 250001), 'link_size_limit'),
    (page(status_code=403), 'link_unavailable_page'), (page(status_code=200.0), 'link_unavailable_page'),
    (page(status_code=302), 'link_redirected'), (page(redirected=True), 'link_redirected'),
    (page(final_url='https://www.rbi.org.in/other'), 'link_redirected'),
    (page(final_url='https://rbi.org.in/terms'), 'link_redirected'),
    (page(final_url='https://unrelated.invalid/'), 'link_redirected'),
    (page(final_url='https://www.rbi.org.in/terms?x=1'), 'link_redirected'),
    (page(final_url=42), 'link_redirected'),
    (page(content_type='application/pdf'), 'link_pdf_link'), ({}, 'link_no_page'),
    ({'result': {'markdown_hosted_url': 'https://do-not-fetch.invalid/content'}}, 'link_unavailable_page'),
])
def test_invalid_pages(payload, code):
    with pytest.raises(web_import.ImportFailure) as failure:
        web_import.parse_page(payload, URL)
    assert failure.value.code == code


def test_api_real_index_chat_followup_isolation_and_pdf(tmp_path, caplog):
    import chromadb
    import pymupdf
    # Real persistent Chroma index in a temporary directory; model and provider are offline mocks.
    with patch.dict(os.environ, {'HF_TOKEN':'unused', 'CLEARCLAUSE_INDEX_DIR':str(tmp_path/'index'),
                                'CLEARCLAUSE_HISTORY_DIR':str(tmp_path/'history')}), \
         patch('dotenv.load_dotenv'), patch.dict(sys.modules, model_modules()), caplog.at_level(logging.INFO, logger='src.api'):
        sys.modules.pop('src.store', None)
        sys.modules.pop('src.retriever', None)
        store = importlib.import_module('src.store')
        client = TestClient(api.app)
        with patch.object(web_import, 'scrape_page', return_value=web_import.parse_page(page(),URL)) as scrape:
            response = client.post('/upload-url', json={'url':URL})
            assert response.status_code == 200, response.text
            source = response.json()
            assert source['chunk_count'] > 0
            diagnostics = json.loads(caplog.records[-1].getMessage().partition(' ')[2])
            assert {'validation', 'index', 'history'} <= diagnostics['timings_ms'].keys()
            assert URL not in caplog.records[-1].getMessage()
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
