# ClearClause frontend

- `/` introduces ClearClause and shows an illustrative cited answer.
- `/workspace` accepts one text-based PDF (up to 20 MB) or a supported public HTTPS webpage. Ask questions and follow-ups, then open cited PDF pages or webpages from the evidence panel.
- Navigation and browser history preserve the current session within the same tab. Reloading starts a fresh browser session.

## Run locally

From the repository root with Python 3.12:

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn src.api:app --host 127.0.0.1 --port 8000
```

On Windows PowerShell, use `.\.venv\Scripts\python.exe` in place of `.venv/bin/python`. For live provider use, configure `HF_TOKEN`, `GEMINI_API_KEY`, `GEMINI_MODEL`, and (for webpage imports) `OLOSTEP_API_KEY` on the server. The root `.env.example` lists the settings. Keep provider credentials on the server.

In another terminal, from the repository root with Node.js 22.12+:

```bash
cd Frontend
npm ci
npm run dev
```

Open [home](http://127.0.0.1:5173/) or [workspace](http://127.0.0.1:5173/workspace). Vite proxies `/upload`, `/upload-url`, `/chat`, and `/atlas/*` to FastAPI on port 8000. The frontend also supports a public `VITE_API_BASE_URL` for another API origin with compatible CORS configuration. See [Atlas setup](../README.md#clearclause-atlas) for its server configuration.

## Verify locally

From `Frontend`, run `npm run build` to type-check and write `dist/`. From the repository root, run `python -m pytest tests -q` in the Python environment. The optional `python tests/browser_smoke.py` uses Playwright and Chromium, starts Vite and FastAPI on ports 5173 and 8000, mocks providers, and isolates upload, index, and chat data. Set `CHROMIUM_EXECUTABLE` to use a system Chromium.

Deployment is deferred. A future static host will need to serve the React entry point for direct `/workspace` requests and route the API paths to FastAPI.
