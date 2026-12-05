# ClearClause webpage import verification

Base: frontend-bind bd132c3eed734c656fc37af8afe20eec5692ce7a.
Local feature branch: sydney_checks-olostep. Clean public clone; no preexisting edits.
React/Vite + FastAPI confirmed. Existing /upload and /chat routes have no /api
prefix; added /upload-url to both Vite dev and preview proxies. No comparison
feature exists on this published base.

Passed:
- 45 offline pytest tests, including all existing conversation/PDF retrieval tests.
- New invalid URL, private DNS, missing key, one-request Bearer/Markdown payload,
  provider error/rate limit/timeout/size/malformed/empty/blocked/destination tests.
- Actual temporary persistent Chroma: stable source IDs, separate conversation IDs,
  import -> chat -> follow-up, web metadata through persisted citations, document
  mismatch rejection, PDF upload -> page citation, failed provider leaves index
  and conversations unchanged. Model and provider calls mocked, no live keys.
- npm ci and npm run build (TypeScript + Vite).
- Actual user entry http://127.0.0.1:5173 returned 200; requests through Vite's
  /upload-url and /chat proxies reached mocked FastAPI and returned indexed source,
  answer with exact 30-day condition and HTTPS citation URL.
- git diff --check.

Not verified:
- Browser UI interactions/source click/mode switch confirmation: runnable
  tests/browser_smoke.py included, but Chromium binary is absent/broken here;
  Playwright download returned 403. Hosted browser could not reach the isolated
  local Vite network. UI compiled; actual browser assertions did not execute.
- Live Olostep, live Gemini/embedding models, real pages, Windows runtime and
  external source navigation: intentionally not exercised. OLOSTEP_API_KEY blank.
- Provider redirect detection is limited to reported destination metadata. Olostep
  responses with no reported final URL cannot prove whether a redirect occurred.

No .env opened/printed, live sponsor call, push, merge, deployment or main changes.
Generated dependencies/build/index/history data are excluded from Git.
