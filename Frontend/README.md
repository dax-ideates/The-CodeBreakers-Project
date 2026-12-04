# ClearClause frontend

The browser uploads one PDF and asks follow-up questions against that document. It keeps the current document and conversation IDs in memory. Reload the page to start a fresh browser session.

## Run locally

From the repository root, create a Python environment, install the API dependencies, and copy the example settings:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Fill in `HF_TOKEN`, `GEMINI_API_KEY`, and `GEMINI_MODEL` in the root `.env`. Start your existing FastAPI app:

```powershell
.\.venv\Scripts\python.exe -m uvicorn src.api:app --host 127.0.0.1 --port 8000
```

In another terminal, from the repository root, install and start the frontend with Node.js 22.12+:

```powershell
cd Frontend
npm ci
npm run dev
```

Open [the local frontend](http://127.0.0.1:5173). Vite forwards `/upload` and `/chat` to FastAPI on port 8000. Upload a text-based PDF up to 20 MB, then ask a question. Citation links open the indicated page in the locally selected PDF when the source belongs to that document.

Run `npm run build` from `Frontend` to type-check and produce the static frontend in `dist/`. For direct calls to another FastAPI origin, set `VITE_API_BASE_URL` in `Frontend/.env.local` before starting Vite or building, and configure FastAPI to allow the frontend origin. Vite settings are public. Keep API credentials in the backend's root `.env`.
