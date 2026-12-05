"""Optional offline browser smoke: python tests/browser_smoke.py.

Requires Playwright + Chromium and installed frontend/backend dependencies.
Runs the Vite app against FastAPI with provider/model mocks only.
Set CLEARCLAUSE_REVIEW_DIR to capture screenshots with synthetic content.
"""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = 'http://127.0.0.1:5173'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))


def serve():
    import uvicorn
    from test_pdf_retrieval import model_modules
    from src import web_import, LLM

    def scrape(url):
        if url.endswith('/blocked'):
            raise web_import.ImportFailure('The webpage is unavailable or blocked.', 502)
        return '# Notice\nNotice must be given within 30 days if closed.', 'Account terms'

    def answer(prompt):
        if '<user_question>And how much notice is that?</user_question>' in prompt:
            assert 'What is the notice deadline?' in prompt
            return 'The notice period is 30 days. [S1]'
        return 'Within 30 days if closed. [S1]'

    def rewrite(prompt, _instructions):
        assert 'What is the notice deadline?' in prompt
        assert 'And how much notice is that?' in prompt
        return 'What is the notice deadline?'

    with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
        'HF_TOKEN': 'unused',
        'CLEARCLAUSE_INDEX_DIR': directory + '/index',
        'CLEARCLAUSE_HISTORY_DIR': directory + '/history',
        'ANONYMIZED_TELEMETRY': 'False',
    }), patch('dotenv.load_dotenv'), patch.dict(sys.modules, model_modules()):
        from src import api
        api.UPLOAD_DIR = Path(directory)
        with patch.object(web_import, 'scrape_page', side_effect=scrape), \
             patch.object(LLM, 'call_gemini', side_effect=answer), \
             patch.object(LLM, '_generate', side_effect=rewrite):
            uvicorn.run(api.app, host='127.0.0.1', port=8000, log_level='error')


def capture(page, name):
    directory = os.getenv('CLEARCLAUSE_REVIEW_DIR')
    if directory:
        page.screenshot(path=Path(directory) / name, full_page=True, animations='disabled')


def run():
    import pymupdf
    from playwright.sync_api import Error, expect, sync_playwright

    backend = subprocess.Popen([sys.executable, __file__, '--server'], cwd=ROOT)
    frontend = subprocess.Popen(['npm', 'run', 'dev'], cwd=ROOT / 'Frontend', start_new_session=True)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, executable_path=os.getenv('CHROMIUM_EXECUTABLE') or None)
            page = browser.new_page(viewport={'width': 1440, 'height': 960})
            external_source = 'https://www.rbi.org.in/terms'
            page.context.route(re.compile(r'https?://(?!127\.0\.0\.1(?:[:/]|$))'), lambda route: (
                route.fulfill(body='<title>Mock source</title>Mock source')
                if route.request.url == external_source else route.abort()
            ))
            for attempt in range(40):
                try:
                    page.goto(BASE_URL)
                    break
                except Error:
                    if attempt == 39:
                        raise
                    time.sleep(.25)
            expect(page.get_by_role('heading', name='Know what you’re agreeing to.')).to_be_visible()
            expect(page.get_by_text('Example answer and citation')).to_be_visible()
            capture(page, 'clearclause-home.png')
            page.get_by_role('link', name='Try an example').click()
            standard = page.get_by_role('button', name='Section 4.1 · Page 2')
            standard.press('Enter')
            expect(standard).to_have_attribute('aria-expanded', 'true')
            expect(page.get_by_role('heading', name='4. Ending your membership')).to_be_focused()
            expect(page.locator('[data-cited=true]')).to_contain_text('30 calendar days')
            page.get_by_role('button', name='Close source excerpt').press('Enter')
            expect(standard).to_be_focused()
            expect(standard).to_have_attribute('aria-expanded', 'false')
            exception = page.get_by_role('button', name='What if the monthly fee goes up?')
            exception.press('Enter')
            expect(exception).to_have_attribute('aria-pressed', 'true')
            expect(page.locator('.sample-answer')).to_contain_text('14 calendar days')
            page.get_by_role('button', name='Section 4.2 · Page 2').click()
            expect(page.locator('[data-cited=true]')).to_contain_text('Section 4.1 does not apply')
            page.get_by_role('button', name='Can I pause my membership?').click()
            expect(page.locator('.sample-answer')).to_contain_text('I couldn’t answer that from the retrieved excerpts.')
            expect(page.locator('.sample-citation')).to_have_count(0)
            expect(page.locator('#sample-source-content')).to_be_hidden()
            page.goto(BASE_URL)
            page.get_by_role('link', name='Open workspace').click()
            expect(page).to_have_url(f'{BASE_URL}/workspace')
            page.go_back()
            expect(page).to_have_url(f'{BASE_URL}/')
            page.go_forward()
            expect(page).to_have_url(f'{BASE_URL}/workspace')
            page.goto(BASE_URL + '/workspace')
            page.reload()
            expect(page.get_by_text('Choose a PDF or drop it here')).to_be_visible()
            expect(page.get_by_text('No citations yet')).to_be_visible()
            pdf_mode = page.get_by_role('button', name=re.compile('Got a PDF'))
            link_mode = page.get_by_role('button', name=re.compile('Have the document link'))
            link_mode.focus()
            expect(link_mode).to_be_focused()
            link_mode.press('Enter')
            expect(link_mode).to_have_attribute('aria-pressed', 'true')
            expect(page.locator('input[type=file]')).to_have_count(0)
            url = page.get_by_label('Webpage URL')
            import_button = page.get_by_role('button', name='Import webpage', exact=True)
            url.fill('https://evil.invalid/')
            import_button.click()
            expect(page.get_by_role('alert')).to_contain_text('allowed public HTTPS')
            url.fill('https://www.rbi.org.in/blocked')
            import_button.click()
            expect(page.get_by_role('alert')).to_contain_text('unavailable or blocked')
            url.fill(external_source)
            import_button.click()
            expect(page.get_by_role('status')).to_contain_text('Account terms is ready', timeout=15000)

            question = page.get_by_label('Your question', exact=True)
            ask = page.get_by_role('button', name='Ask question', exact=True)
            conversation = page.get_by_role('log')
            question.fill('What is the notice deadline?')
            ask.click()
            expect(conversation).to_contain_text('Within 30 days if closed.')
            question.fill('And how much notice is that?')
            ask.click()
            expect(conversation).to_contain_text('The notice period is 30 days.')
            conversation.get_by_role('link', name='S1', exact=True).last.press('Enter')
            expect(page.locator('.source-row:focus')).to_contain_text('Account terms')
            expect(page.get_by_role('list', name='Sources').first).not_to_contain_text('page 1')
            with page.expect_popup() as popup:
                page.locator('.source-row:focus').get_by_role('link').click()
            expect(popup.value).to_have_url(external_source)
            popup.value.close()
            evidence = page.get_by_role('region', name='Source & evidence')
            chat = page.get_by_role('region', name='Conversation')
            assert evidence.bounding_box()['x'] > chat.bounding_box()['x'] + chat.bounding_box()['width']
            capture(page, 'clearclause-workspace-desktop.png')

            page.get_by_role('link', name='Home', exact=True).click()
            page.go_back()
            expect(conversation).to_contain_text('The notice period is 30 days.')
            page.once('dialog', lambda dialog: dialog.dismiss())
            pdf_mode.click()
            expect(conversation).to_be_visible()
            expect(url).to_be_visible()
            page.once('dialog', lambda dialog: dialog.accept())
            pdf_mode.click()
            expect(url).to_have_count(0)
            expect(conversation).to_have_count(0)

            with pymupdf.open() as pdf:
                pdf.new_page()
                pdf.new_page().insert_text((40, 50), 'Notice must be given within 30 days if closed.')
                data = pdf.tobytes()
            page.locator('input[type=file]').set_input_files({'name': 'sample-notice.pdf', 'mimeType': 'application/pdf', 'buffer': data})
            page.get_by_role('button', name='Upload PDF', exact=True).click()
            expect(page.get_by_role('status')).to_contain_text('sample-notice.pdf')
            question.fill('What is the notice deadline?')
            ask.click()
            pdf_source = page.get_by_role('link', name='sample-notice.pdf · page 2', exact=True)
            expect(pdf_source).to_have_attribute('href', re.compile(r'blob:.*#page=2'))
            atlas_calls = []
            def reject_atlas(route):
                atlas_calls.append(route.request.method)
                message = ("Atlas evidence exceeds the provider request limit. Try a shorter document section."
                           if len(atlas_calls) == 1 else
                           "Cloudflare could not produce the requested Atlas format. Use the PDF or try Atlas later.")
                route.fulfill(status=413 if len(atlas_calls) == 1 else 502, json={"detail": {
                    "provider": "cloudflare", "code": "request_size" if len(atlas_calls) == 1 else "output_format",
                    "action": message, "stage": "provider", "retryable": True, "attempts": []}})
            page.route("**/atlas/generate", reject_atlas)
            for width, reason in [(1440, "request limit"), (390, "requested Atlas format")]:
                page.set_viewport_size({"width": width, "height": 900})
                page.get_by_role("button", name="Generate Atlas").click()
                unavailable = page.locator(".atlas-unavailable")
                expect(unavailable).to_contain_text(reason)
                expect(unavailable.get_by_role("link", name="Open uploaded PDF")).to_have_attribute("href", re.compile("blob:"))
                expect(pdf_source).to_be_visible()
            assert atlas_calls == ["POST", "POST"]
            page.set_viewport_size({"width": 1440, "height": 960})
            has_pdf_viewer = page.evaluate('navigator.pdfViewerEnabled')
            if not has_pdf_viewer:
                # Headless shells without a PDF viewer may open a blank download tab.
                actual_pdf = pdf_source.evaluate(
                    'async (link) => Array.from(new Uint8Array(await (await fetch(link.href)).arrayBuffer()))'
                )
                assert bytes(actual_pdf) == data
            with page.expect_popup() as popup:
                pdf_source.click()
            if has_pdf_viewer:
                expect(popup.value).to_have_url(re.compile(r'blob:.*#page=2'))
            popup.value.close()

            page.set_viewport_size({'width': 390, 'height': 844})
            page.emulate_media(reduced_motion='reduce')
            assert evidence.bounding_box()['y'] > chat.bounding_box()['y'] + chat.bounding_box()['height']
            assert page.evaluate('document.documentElement.scrollWidth === innerWidth')
            conversation.get_by_role('link', name='S1', exact=True).click()
            expect(page.locator('.source-row:focus')).to_contain_text('page 2')
            capture(page, 'clearclause-workspace-mobile.png')
            page.get_by_role('link', name='Home', exact=True).click()
            chapter = page.locator('.product-story [data-story-reveal]').first
            chapter.scroll_into_view_if_needed()
            expect(chapter).to_have_css('opacity', '1')
            expect(chapter).to_have_css('transition-property', 'none')
            expect(page.locator('[data-story-motion=pending]')).to_have_count(0)
            page.get_by_role('link', name='Upload a document').click()
            expect(page).to_have_url(f'{BASE_URL}/workspace')
            browser.close()
            print('PASS: Vite routes/refresh/history, mode switch guard, URL errors, PDF/link intake, chat/follow-up, '
                  'keyboard citation focus, web/PDF click, mobile layout, sample questions/citations, reduced motion and final CTA')
            if not has_pdf_viewer:
                print('PDF viewer unavailable: verified the page-2 destination, matching blob bytes, and popup click.')
    finally:
        import signal
        backend.terminate()
        os.killpg(frontend.pid, signal.SIGTERM)
        backend.wait(timeout=10)
        frontend.wait(timeout=10)


if __name__ == '__main__':
    serve() if '--server' in sys.argv else run()
