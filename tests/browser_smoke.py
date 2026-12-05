"""Optional offline browser smoke: python tests/browser_smoke.py.
Requires Playwright + Chromium and installed frontend/backend dependencies.
Runs Vite's actual user entry and FastAPI with provider/model mocks only.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))

def serve():
    import uvicorn
    from test_pdf_retrieval import model_modules
    from src import web_import, LLM
    with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
        'HF_TOKEN':'unused', 'CLEARCLAUSE_INDEX_DIR':directory+'/index',
        'CLEARCLAUSE_HISTORY_DIR':directory+'/history',
    }), patch('dotenv.load_dotenv'), patch.dict(sys.modules,model_modules()):
        from src import api
        api.UPLOAD_DIR = Path(directory)
        def scrape(url):
            if url.endswith('/blocked'):
                raise web_import.ImportFailure('The webpage is unavailable or blocked.',502)
            return '# Notice\nNotice must be given within 30 days if closed.', 'Account terms'
        with patch.object(web_import,'scrape_page',side_effect=scrape), \
             patch.object(LLM,'call_gemini',return_value='Within 30 days if closed. [S1]'):
            uvicorn.run(api.app,host='127.0.0.1',port=8000,log_level='error')

def run():
    from playwright.sync_api import sync_playwright
    backend = subprocess.Popen([sys.executable,__file__,'--server'],cwd=ROOT)
    frontend = subprocess.Popen(['npm','run','dev'],cwd=ROOT/'Frontend',stdout=subprocess.DEVNULL)
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True, executable_path=os.getenv('CHROMIUM_EXECUTABLE') or None)
            page=browser.new_page()
            for attempt in range(40):
                try:
                    page.goto('http://127.0.0.1:5173')
                    break
                except Exception:
                    time.sleep(.25)
            from playwright.sync_api import expect
            expect(page.get_by_text('Choose a PDF or drop it here')).to_be_visible()
            page.get_by_role('button',name='Paste a Link',exact=True).click()
            expect(page.locator('input[type=file]')).to_have_count(0)
            page.get_by_label('Webpage URL').fill('https://evil.invalid/')
            page.get_by_role('button',name='Import webpage',exact=True).click()
            expect(page.get_by_role('alert')).to_contain_text('allowed public HTTPS')
            page.get_by_label('Webpage URL').fill('https://www.rbi.org.in/blocked')
            page.get_by_role('button',name='Import webpage',exact=True).click()
            expect(page.get_by_role('alert')).to_contain_text('unavailable or blocked')
            page.get_by_label('Webpage URL').fill('https://www.rbi.org.in/terms')
            page.get_by_role('button',name='Import webpage',exact=True).click()
            expect(page.get_by_role('status')).to_contain_text('Account terms is ready')
            page.get_by_label('Your question',exact=True).fill('What is the notice deadline?')
            page.get_by_role('button',name='Ask question',exact=True).click()
            expect(page.get_by_role('log')).to_contain_text('Within 30 days if closed.')
            source=page.get_by_role('link',name='Account terms · https://www.rbi.org.in/terms',exact=True)
            expect(source).to_have_attribute('href','https://www.rbi.org.in/terms')
            expect(page.get_by_role('list',name='Sources')).not_to_contain_text('page 1')
            # Exercise click without fetching the external target (no live webpage/API requests).
            page.context.route('https://www.rbi.org.in/terms',lambda route:route.fulfill(body='<title>Mock source</title>Mock source'))
            with page.expect_popup() as popup:
                source.click()
            popup.value.wait_for_load_state()
            assert popup.value.url=='https://www.rbi.org.in/terms'
            popup.value.close()
            page.once('dialog',lambda dialog:dialog.dismiss())
            page.get_by_role('button',name='Upload PDF',exact=True).click()
            expect(page.get_by_role('log')).to_be_visible()
            expect(page.get_by_label('Webpage URL')).to_be_visible()
            page.once('dialog',lambda dialog:dialog.accept())
            page.get_by_role('button',name='Upload PDF',exact=True).click()
            expect(page.locator('#source-url')).to_have_count(0)
            expect(page.get_by_role('log')).to_have_count(0)
            import pymupdf
            pdf=pymupdf.open();pdf.new_page().insert_text((40,50),'Notice must be given within 30 days if closed.');data=pdf.tobytes();pdf.close()
            page.locator('input[type=file]').set_input_files({'name':'contract.pdf','mimeType':'application/pdf','buffer':data})
            page.get_by_role('button',name='Upload PDF',exact=True).last.click()
            expect(page.get_by_role('status')).to_contain_text('contract.pdf')
            page.get_by_label('Your question',exact=True).fill('What is the notice deadline?')
            page.get_by_role('button',name='Ask question',exact=True).click()
            expect(page.get_by_role('link',name='contract.pdf · page 1',exact=True)).to_have_attribute('href',__import__('re').compile(r'blob:.*#page=1'))
            browser.close()
            print('PASS: Vite → FastAPI link import, errors, chat, HTTPS source click, switch cancel/confirm, PDF upload/chat/page link')
    finally:
        backend.terminate();frontend.terminate()
        backend.wait(timeout=10);frontend.wait(timeout=10)

if __name__=='__main__':
    serve() if '--server' in sys.argv else run()
