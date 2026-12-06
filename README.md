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

## ClearClause Atlas

After uploading a PDF or importing a supported webpage, choose **Generate Atlas**
below chat. Open a node to inspect its source excerpts, expand its available
children, or focus on that branch. **Explore further** explicitly requests more
detail for the selected branch. The coverage count describes the excerpts
reviewed by Atlas. The legal timeline comes from the initial graph response.

Atlas uses Cloudflare Workers AI with the fixed model `@cf/meta/llama-3.3-70b-instruct-fp8-fast`.
Set `CLOUDFLARE_ACCOUNT_ID` (32 hex characters) and `CLOUDFLARE_API_TOKEN`
(a token scoped to Workers AI Read and Edit on that account) in the server environment
and restart the backend. Install backend requirements with `python -m pip install -r requirements.txt`.
The server sends bounded excerpts to the account's direct Workers AI REST endpoint
using a native JSON Schema for the requested overview or expansion. [Cloudflare REST setup](https://developers.cloudflare.com/workers-ai/get-started/rest-api/)

`CLEARCLAUSE_ATLAS_REQUEST_LIMIT` defaults to 5 sends per document across languages.
`CLEARCLAUSE_ATLAS_REQUEST_BYTES` defaults to 32768 bytes (range 1024–131072).
A size rejection, incompatible draft structure, or truncated, empty or malformed response can trigger one smaller
Cloudflare request within the remaining budget. The change of provider preserves
cached graphs and previously spent attempts. At the cap, use a different public PDF
with different contents for a new smoke test. Reuploading identical bytes reuses
the document ID. Generation errors include a structured `detail` with a safe action,
code, stage, provider, retryability and attempt history, plus the `X-Atlas-Error` header.

| Endpoint | Input | Output |
| --- | --- | --- |
| `POST /atlas/generate` | `document_id`, `conversation_id`, optional `language` | Graph, cache status, request count and limit |
| `POST /atlas/expand` | Same fields plus `node_id` | Updated graph and request counts |
| `POST /atlas/research` | Document and conversation IDs, `topic` and `jurisdiction` option IDs | Public ideas and source URLs |

Atlas scopes lookups to the selected document and checks that the conversation
belongs to it. It samples indexed sections for the overview and combines a
node's evidence and explicit section references with scoped hybrid retrieval
for expansion. The server checks the hierarchy and resolves quoted passages
against the index. Read the displayed excerpts to assess generated summaries.
Graphs persist in `data/visualizations/` by document, indexed content and language.
A document-wide counter imports the current index’s older per-language counts.
For an exhausted legacy excerpt map, Atlas returns `legacy_budget`. An operator
may explicitly raise the configured limit (maximum 20) to allow regeneration.
Each new call still counts toward the limit.

**Explore beyond this document** uses the optional server `OLOSTEP_API_KEY`.
The form previews the fixed public topic and jurisdiction, then searches only
when submitted. Document text and identifiers stay with ClearClause for this
request. Matching links to existing nodes are computed in the browser. Public
results are cached for 24 hours, with up to three uncached requests per document
per UTC day.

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
