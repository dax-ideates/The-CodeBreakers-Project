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

Open [the local frontend](http://127.0.0.1:5173). Vite forwards `/api/upload` and `/api/chat` to the FastAPI routes `/upload` and `/chat` on port 8000. Upload a text-based PDF up to 20 MB, then ask a question. Citation links open the indicated page in the locally selected PDF when the source belongs to that document.

Run `npm run build` from `Frontend` to type-check and produce the static frontend in `dist/`. To point standalone Vite at a different FastAPI origin, set `CLEARCLAUSE_LOCAL_API_URL` in `Frontend/.env.local` before starting Vite. Keep API credentials in the backend's root `.env`.

## Vercel Services

The public Vite service serves the site at `/`. Its API functions forward requests to the private FastAPI container using the injected `CLEARCLAUSE_API_URL` binding. Small PDFs use `/api/upload`. Above 4 MiB, the browser uses `/api/upload/prepare` to obtain a short-lived private-bucket upload URL and `/api/upload/complete` to index the file after the transfer. This preserves the 20 MB limit while keeping Vercel Function requests below the platform's 4.5 MB cap.

From the Vercel project dashboard, set `GEMINI_API_KEY` and `GEMINI_MODEL`, plus the `CHROMA_*` and `CLEARCLAUSE_S3_*` settings in the [root example](../.env.example). Use a Chroma Cloud database for the index. The backend uses both `clearclause/uploads/` and `clearclause/conversations/` in a private S3-compatible bucket. For Cloudflare R2, set the S3 API endpoint and use region `auto`. The container downloads the two public models at build time.

Set bucket CORS to allow `PUT` from the exact site origins you will use, with the `Content-Type` and `If-None-Match` request headers. Expire objects under `clearclause/uploads/` after one day to clean up interrupted uploads. Conversation records use the separate `clearclause/conversations/` prefix and survive across backend instances.

With Docker running and the development environment variables configured, run `vercel dev` in PowerShell from the repository root to launch both services. Test a small PDF and a PDF above 4 MiB, then ask a question and a follow-up for each. For a project connected to Git, deploy the branch as a preview and repeat the same checks on the preview URL.
