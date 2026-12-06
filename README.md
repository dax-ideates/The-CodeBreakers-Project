# ClearClause backend

ClearClause indexes PDFs and answers questions using excerpts from the selected
document. The local chat supports separate conversations, restart-safe history,
contextual follow-ups, clarification questions, and source locations per answer.

## Run locally

From the repository root in PowerShell:

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m src.main --pdf data/laws/sample.pdf
~~~

Before starting the chat, fill in the repository root's .env with
GEMINI_API_KEY, GEMINI_MODEL (a model available to your key), and HF_TOKEN
(for the repository's existing embedding setup). Environment variables take
precedence. See .env.example for timeout, generation, retry, and history limits.
The existing dependencies cover this implementation.

Type /exit to finish. To reopen a chat, run python -m src.main --resume UUID.
Add --language Hindi for Hindi answers. To index without starting a chat, run
python index_documents.py path/to/document.pdf. The command prints the document
ID. Start a chat with python -m src.main --document DOCUMENT_ID. Reindex any
PDF already stored by the legacy indexer before using it in a scoped chat.

## Python interfaces

| Module | Interface |
| --- | --- |
| src.LLM | call_gemini(prompt: str) -> str |
| src.LLM | create_conversation(document_id, *, user_id=None) -> str |
| src.LLM | load_history(conversation_id, *, document_id=None, user_id=None) -> dict |
| src.LLM | save_history(conversation_id, messages, *, document_id=None, user_id=None) -> dict |
| src.LLM | select_recent_history(messages, *, max_messages=10, max_chars=4000) -> list |
| src.LLM | chat_turn(question, conversation_id, **kwargs) -> dict |
| src.pipeline | document_id_for_pdf(pdf_path) -> str |
| src.pipeline | index_document(pdf_path) -> int |
| src.pipeline | answer_question(query, language="English", top_k=5, *, pdf_path=None, retrieval="reranked", generate=None, document_id=None, conversation_id=None, user_id=None, request_id=None, rewrite=None, regenerate_citations=True) -> dict |
| src.prompts | build_prompt(query, context, language="English", *, history=None, citation_retry=False) -> str |

The normal path is index_document, create_conversation, then chat_turn or
answer_question. The pipeline loads the conversation and resolves follow-ups
before searching. Both vector and keyword search apply the document filter
before ranking, including when called by hybrid search or reranking.
context_builder formats the excerpts and assigns per-turn labels. prompts.py
defines the trusted Gemini instructions and escapes the evidence, user input,
and history. LLM.py handles SDK calls. citations.py validates and resolves
references, and conversations.py persists accepted results as complete pairs.

The response preserves answer, citations, validation, and status. Conversation
responses add conversation_id, message_id, request_id, and history_saved.
Return uncited and invalid_citations to the caller as unverified outcomes.
Render source clicks using that answer's resolved map. A matching label verifies
the source reference only. Read the excerpt to confirm it supports the claim.
Explicit uncertainty, a clarification question, and a missing index each have a
distinct status. Built-in messages for these statuses support English and Hindi.

Supply a client-generated UUID as request_id and reuse it on retry. A committed
turn replays without a second Gemini call. HistoryWriteError exposes the
generated result and pending_messages for a trusted caller to retry saving.
A response lost before persistence may need to be generated again.

## Local frontend

The React frontend uses the `/upload` and `/chat` routes in `src/api.py`.
See the [frontend setup](Frontend/README.md) for the two local startup commands.

## Local history and API integration

The default data/conversations directory contains one UTF-8 JSON file per
conversation. CLEARCLAUSE_HISTORY_DIR can select an absolute directory or a
project-relative path. Updates are atomic and serialized with OS file locks.
Turn storage retains complete histories until deleted. To delete a conversation,
stop the backend and remove its UUID.json and UUID.lock files. Use a local,
access-controlled directory. The files store plaintext.

The Gemini request sends selected excerpts, the question, and bounded relevant
history. The backend logs model, latency, token counts where available, errors
and citation status. Users should decide which documents are appropriate to
send to their configured Gemini service. Keep uploads in the ignored data/uploads
directory. Some legacy local index files are already tracked in this repository.
Avoid staging generated database changes.

For FastAPI and the frontend, authenticate the caller, verify access to the
requested document, then pass a server-derived user_id to create_conversation,
load_history and answer_question. The owner check requires this trusted identity.
Keep unscoped retrieval as a local development path. Use a synchronous FastAPI
handler or a worker thread, map LLMError and HistoryWriteError to safe responses,
and render returned text and citation metadata as untrusted content. The local
CLI does not implement an authentication or upload API.

## Tests

From the repository root with dependencies installed:

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m src.retrieval_test "What is the notice period?"
~~~

The test suite mocks Gemini and includes a real PDF/Chroma indexing test that
uses lightweight deterministic encoders. For a live Gemini smoke test, use the
local chat above with a non-confidential sample PDF and your configured key.


## Webpage import (local)
Install `pip install -r requirements.txt`, copy `.env.example` to `.env` locally,
and add server-only `OLOSTEP_API_KEY` (the team sponsor key), `HF_TOKEN`,
`GEMINI_API_KEY` and an available `GEMINI_MODEL`. Never put keys in Vite variables.
Run `uvicorn src.api:app --host 127.0.0.1 --port 8000`, then in `Frontend`
run `npm ci` and `npm run dev`. Open http://127.0.0.1:5173.
Vite proxies `/upload`, `/upload-url`, `/chat` directly (no `/api` prefix).

Choose **Upload PDF** or **Paste a Link**. Switching clears the source/chat only
after confirmation when work exists. Each chat uses one source and returned IDs.
PDF page citations remain local PDF links; webpage citations show a clickable HTTPS
URL, title, heading and excerpt, without invented pages or rendered scraped HTML.

`POST /upload-url` accepts `{"url":"https://www.rbi.org.in/"}`. Default exact
hosts: `www.rbi.org.in`, `rbi.org.in`, `www.indiacode.nic.in`; configure the small
trusted list with `OLOSTEP_ALLOWED_HOSTS`. Subdomains are not implied. Only public
HTTPS port 443 is supported. Query strings (including signed links), fragments,
credentials, private paths, internal addresses and direct PDFs are rejected.
Only add hosts whose public webpages are appropriate to import. No login,
paywall bypass, crawling, target fetches or provider-hosted output fetches.

One Olostep POST per import requests inline Markdown as documented at
https://docs.olostep.com/features/scrapes. Follow-ups use the existing isolated
index, never Olostep. Imports have a 25-second transport budget, 2 MiB response
limit and 250,000-character content limit. Empty, blocked, failed or unexpected
reported destinations are rejected before indexing. If the provider does not
report a final destination, redirect detection is limited to its returned metadata.
Webpage text remains untrusted evidence under the existing prompt rules.
Stable source IDs hash normalized URL plus content. Conversations begin only
after indexing. `CLEARCLAUSE_INDEX_DIR` and `CLEARCLAUSE_HISTORY_DIR` allow isolated
local test data; keep generated data out of Git. Tests mock provider/model calls;
no live sponsor API test is required or performed.

Offline verification: `python -m pytest tests -q`; frontend `npm run build`.
Optional browser smoke: install Playwright and its Chromium runtime, then run
`python tests/browser_smoke.py` with ports 8000 and 5173 free. Set
`CHROMIUM_EXECUTABLE` to a working system Chromium binary if needed. The script
uses temporary Chroma/history, fake models and a fake provider; its source click
is intercepted locally so it does not fetch a target webpage.

## Optional scanned PDF OCR (English v1)

`extract_pdf` first uses PyMuPDF on each page. Only whitespace-only pages go
through OpenCV grayscale/Otsu preparation and **local Tesseract**, using English
printed text (`eng`, automatic page segmentation). No external OCR service is
used. Hindi, handwriting, skewed/poor scans and complex layouts are not supported
by this v1; Hindi answer generation does not imply Hindi OCR support. OCR can
misread text: verify important clauses against the original scan.

Install optional pixel dependencies in your virtual environment:

~~~powershell
python -m pip install -r requirements-ocr.txt
# Install Tesseract with English trained data, e.g. the Windows distribution:
winget install --id UB-Mannheim.TesseractOCR --exact --source winget
$env:CLEARCLAUSE_TESSERACT_CMD = 'C:\Program Files\Tesseract-OCR\tesseract.exe'
& $env:CLEARCLAUSE_TESSERACT_CMD --list-langs
python index_documents.py path/to/scanned.pdf
~~~

Windows setup: <https://github.com/UB-Mannheim/tesseract/wiki>. Alternatively
point `CLEARCLAUSE_TESSERACT_CMD` at an existing/portable executable. Tesseract
must find `eng.traineddata` in its adjacent `tessdata` directory or via the
process's `TESSDATA_PREFIX`. No `.env` is read by the extraction/OCR modules.
Text-bearing PDFs need neither OpenCV nor Tesseract; imports are lazy.

Rendering targets 200 DPI, capped at 4 million pixels and 3000 pixels per side;
recognition has a 15-second timeout per page. There is no document-wide timeout
or page-count limit: use a worker and an upload/page/overall deadline policy in
FastAPI. The temporary PNG is removed after recognition; OCR text keeps the
existing `{source, page, text}` and chunk interfaces with one-based PDF page
numbers, including mixed PDFs. Answer, retrieval and citation interfaces remain
unchanged. Existing stored PDFs must be reindexed to gain OCR text.

A partial extraction returns readable pages and emits `SkippedPDFPagesWarning`.
Its `skipped_pages` tuple and `reasons` dictionary identify omitted original page
numbers with `unreadable`, `ocr_unavailable`, or `ocr_failed`. CLI warnings go to
stderr. API callers should capture this warning (`warnings.catch_warnings`,
`simplefilter("always")`) around indexing in their worker and expose partial
coverage to the user. Skipped pages are not represented by invented chunks.

If no page succeeds, `UnreadablePDFError` means no recognizable text,
`OCRUnavailableError` means missing OpenCV/numpy, executable or English data,
and `OCRProcessingError` means execution/rendering failure or timeout. Missing
setup takes precedence when several failure types occur. `InvalidPDFError`
covers invalid/damaged/password-protected files; missing files raise
`FileNotFoundError`. These propagate through `index_document` before storage.
Suggested HTTP mapping: invalid/unreadable PDF 422, OCR setup unavailable 503,
OCR processing failure 422 (or 504 for an application-enforced deadline), missing
file 404. No API implementation is changed here.

Focused deterministic tests: `python -m unittest discover -s tests -p test_ingest_ocr.py -v`.
Real synthetic image-only and mixed-PDF smoke test: `python tests/ocr_smoke.py`.
The smoke exercises `index_documents.py` with real OCR and an in-memory storage
substitute; it never loads credentials, embeddings, or an LLM. It does not verify
live model downloads, persistent Chroma, retrieval or answer generation.

Local verification on this Windows checkout used Python 3.13 at
`C:\Users\Daksh\AppData\Local\Programs\Python\Python313\python.exe`,
existing PyMuPDF/OpenCV/numpy, and Tesseract 5.4.0.20240606 extracted without running
its installer. To reuse that isolated OCR setup from this worktree:

~~~powershell
$env:CLEARCLAUSE_TESSERACT_CMD = (Resolve-Path '.venv/ocr-tools/tesseract/tesseract.exe').Path
$env:TESSDATA_PREFIX = (Resolve-Path '.venv/ocr-tools/tesseract/tessdata').Path
python tests/ocr_smoke.py
~~~

The ignored `.venv/ocr-tools` directory contains tools only, not a Python virtual
environment. The installer SHA256 was verified against winget package metadata:
`c885fff6998e0608ba4bb8ab51436e1c6775c2bafc2559a19b423e18678b60c9`.
The full 28-test suite passed with dotenv reads disabled and providers mocked;
the real OCR smoke also passed. Live embeddings, retrieval/answers and FastAPI
remain for separate end-to-end testing.
