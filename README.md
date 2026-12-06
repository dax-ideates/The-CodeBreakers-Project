# ClearClause

### Know what you're agreeing to.

**Making legal information accessible, understandable and verifiable through AI.**

Built by **The CodeBreakers** for **Homingo Hack Days 2026 — LLM Applications Track**.

[Project repository](https://github.com/dax-ideates/The-CodeBreakers-Project) · [Quick start](#quick-start) · [Guided demo](#guided-demo-for-judges) · [Architecture](#how-clearclause-works) · [Testing](#evaluation-and-testing)

<!-- Add the public, viewable demo video link here before submission. -->

---

## Welcome to ClearClause

Have you ever signed a rental agreement, accepted an online policy, or read a government notice without fully understanding what it means for you?

Legal documents often contain complex language, lengthy sections and important details that are easy to miss. Simply locating the right clause can take time, and a general-purpose AI answer may not make it clear where the information came from.

**ClearClause bridges the gap between legal information and everyday understanding.** It is an AI-powered legal document intelligence platform that lets you explore PDFs, scanned documents and supported public webpages through simple questions and source-backed answers.

Our goal is to help people understand their rights, responsibilities and possible risks — without having to read every page themselves or blindly trust an AI response.

ClearClause is an informational tool, not a substitute for professional legal advice.

## What can you do with ClearClause?

| Feature | What it means for you |
| --- | --- |
| PDF document analysis | Upload a legal document of up to 20 MB and ask questions about its contents. |
| Local PDF preview | View your document before uploading it. |
| Citation-backed answers | Open the original PDF page or webpage evidence to check the information yourself. |
| Scanned PDF support | Extract printed English text from image-based pages using optional local OCR. |
| Document timeline | Explore extracted dates and their source references, where available. |
| Webpage import | Turn supported public HTTPS webpages into searchable sources using Olostep. |
| Source-specific retrieval | Retrieve evidence from the selected document or webpage rather than mixing unrelated sources. |
| Language selection | Ask for explanations in English or Hindi; this does not imply Hindi OCR support. |
| Insufficient-evidence handling | When the selected source does not support an answer, the system is designed to acknowledge the gap rather than guess. |

## Quick start

ClearClause runs locally with a React frontend and a FastAPI backend. A hosted deployment is not required to try the application.

### 1. Prerequisites

- Git
- Python 3.12 (the documented development version)
- Node.js 22.12 or newer and npm
- A Google Gemini API key and a model enabled for that key
- A Hugging Face token for the embedding setup
- An Olostep API key if you want to try webpage imports
- Tesseract OCR with English language data, **only if you want to try scanned PDFs**

The first run may download embedding and reranking models. Allow sufficient disk space and an internet connection for the model downloads and provider requests.

### 2. Clone the repository

Open a terminal:

```bash
git clone https://github.com/dax-ideates/The-CodeBreakers-Project.git
cd The-CodeBreakers-Project
```

### 3. Set up the backend

From the repository root, choose the instructions for your operating system.

**Windows (PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

**macOS / Linux**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
```

### 4. Configure your API keys

Open the `.env` file in the **repository root** and fill in these settings with your own credentials:

```dotenv
GEMINI_API_KEY=
GEMINI_MODEL=
HF_TOKEN=
OLOSTEP_API_KEY=
```

| Variable | Purpose |
| --- | --- |
| `GEMINI_API_KEY` | Authenticates requests to Gemini. |
| `GEMINI_MODEL` | A model available to your Gemini API project. |
| `HF_TOKEN` | Hugging Face access for the embedding setup. |
| `OLOSTEP_API_KEY` | Required for live webpage imports; not required for PDF-only use. |

The `.env.example` file also documents generation, retry and history settings. Keep credentials on the backend. **Never commit `.env`, paste keys into frontend code or share them in a demo.**

### 5. Enable optional features

<details>
<summary><strong>Scanned PDF support (OCR)</strong></summary>

Install the optional Python dependencies into the same virtual environment.

Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ocr.txt
winget install --id UB-Mannheim.TesseractOCR --exact --source winget
$env:CLEARCLAUSE_TESSERACT_CMD = 'C:\Program Files\Tesseract-OCR\tesseract.exe'
& $env:CLEARCLAUSE_TESSERACT_CMD --list-langs
```

If Tesseract is installed elsewhere, set the variable to its actual executable path. On macOS or Linux, install Tesseract and its English language data using your operating system's package manager, then run:

```bash
.venv/bin/python -m pip install -r requirements-ocr.txt
tesseract --list-langs
```

Confirm that `eng` is listed. Start the backend from the terminal where the executable path was configured. Pages containing selectable text do not need OCR.

See the [Tesseract documentation](https://github.com/tesseract-ocr/tesseract) and [Windows installation notes](https://github.com/UB-Mannheim/tesseract/wiki) if needed.

</details>

<details>
<summary><strong>Webpage import with Olostep</strong></summary>

Set `OLOSTEP_API_KEY` in the root `.env` file. The default allowed hosts are `www.rbi.org.in`, `rbi.org.in` and `www.indiacode.nic.in`.

To reproduce the IANA example from our demonstration, explicitly allow its hostname by adding this line to `.env`:

```dotenv
OLOSTEP_ALLOWED_HOSTS=www.rbi.org.in,rbi.org.in,www.indiacode.nic.in,iana.org,www.iana.org
```

Restart the backend after changing configuration. The allowlist accepts up to five exact hostnames. Import a public HTTPS page on one of those hosts, without credentials, query strings or fragments. Private URLs, direct PDF links and unsupported hosts are intentionally rejected. The provider must also be able to access the target page.

</details>

### 6. Start the application

**Terminal 1 — Backend**, from the repository root:

Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -m uvicorn src.api:app --host 127.0.0.1 --port 8000
```

macOS / Linux:

```bash
.venv/bin/python -m uvicorn src.api:app --host 127.0.0.1 --port 8000
```

Keep this terminal running.

**Terminal 2 — Frontend**, from the repository root:

```bash
cd Frontend
npm ci
npm run dev
```

Open **[ClearClause in your browser](http://127.0.0.1:5173/)** and enter the workspace.

Useful local links:

| Address | Purpose |
| --- | --- |
| [127.0.0.1:5173](http://127.0.0.1:5173/) | Homepage |
| [127.0.0.1:5173/workspace](http://127.0.0.1:5173/workspace) | Main application |
| [127.0.0.1:8000/health](http://127.0.0.1:8000/health) | Backend health check |
| [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) | FastAPI interactive API documentation |

## Guided demo for judges

**If you are reviewing our project, start here after launching the application.** The following walkthrough covers the core features shown in our demo video. Use public, non-confidential documents. The example questions depend on the exact version of the source, so verify the cited passages rather than treating the answers as general legal advice.

### 1. Explore a legal PDF

Enter the workspace, select **Upload PDF**, and choose a legal document. For a quick starting point, use `data/laws/sample.pdf` if present in your checkout, or upload your own public PDF.

Our video uses a copy of the Aadhaar Act, 2016 containing the relevant NRI notification. Preview it locally, upload it, and inspect the document timeline when available.

Try asking:

> As an NRI with a valid Indian passport, do I have to wait 182 days after arriving in India to apply for Aadhaar?

Open the cited page and compare the explanation against the original notification. The important part is not merely that an answer appears — it is that you can check the evidence supporting it.

### 2. Test an answer the source does not contain

With the same Aadhaar document selected, ask:

> How much does it cost to update my mobile number on Aadhaar?

If your copy does not specify the fee, ClearClause should acknowledge that the exact amount is unavailable. This demonstrates evidence-grounding rather than reliance on general model knowledge. If your copy includes a fee schedule, choose another absent detail instead.

### 3. Try a scanned legal document

With OCR enabled, upload an image-scanned copy of the Maternity Benefit (Amendment) Act, 2017. The demo uses a scan containing Section 11A.

Ask:

> My workplace has 50 employees. Is a childcare facility required under this document, and how many visits per day are allowed?

For the demonstrated source, the expected evidence is Section 11A, which discusses the crèche requirement and four daily visits. Open the original scanned page to confirm the response.

This shows that the retrieval pipeline can work with extracted text from scanned pages, not just ordinary selectable-text PDFs.

### 4. Import a webpage through Olostep

Select **Paste a Link**, paste `https://www.iana.org/domains/reserved` (with the appropriate hostname allowed), and import it. Ask:

> Which domain names are reserved for use in examples or documentation?

Inspect the answer, source excerpt and webpage link. The same retrieval approach now works with online information instead of a PDF.

### 5. Check source boundaries

While the IANA webpage is selected, ask:

> What is GTA 6?

The system should explain that the selected source does not provide an answer. The goal is to demonstrate that ClearClause is a source-grounded assistant, not an unrestricted general-purpose chatbot.

## How ClearClause works

ClearClause uses a custom **Retrieval-Augmented Generation (RAG)** pipeline. Rather than sending an entire legal document to Gemini for every question, it retrieves a smaller set of relevant passages and uses them as evidence for answer generation.

```mermaid
flowchart TD
    A[PDF upload] --> B[PyMuPDF text extraction]
    B --> C{Page contains selectable text?}
    C -->|Yes| E[Extracted text and page metadata]
    C -->|No, OCR enabled| D[OpenCV preprocessing + Tesseract OCR]
    D --> E
    W[Public webpage URL] --> O[Olostep content extraction]
    O --> E
    E --> F[Chunk text and create embeddings]
    F --> G[(ChromaDB source-specific index)]
    Q[User question] --> H[Hybrid retrieval]
    G --> H
    H --> I[Semantic search + BM25]
    I --> J[Reciprocal Rank Fusion]
    J --> K[Cross-encoder reranking]
    K --> L[Build evidence context and citation labels]
    L --> M[Gemini answer generation]
    M --> N[Citation validation and source resolution]
    N --> P[Answer with evidence or uncertainty]
```

### Why hybrid retrieval?

Legal text contains both exact references (section numbers, dates and defined terms) and concepts that users may describe in everyday language. A single search method can miss one of these.

| Component | Role |
| --- | --- |
| Semantic search | Finds passages with meaning similar to the question, even when wording differs. |
| BM25 keyword search | Finds exact terms, section numbers and important legal phrases. |
| Reciprocal Rank Fusion (RRF) | Combines the two ranked result lists. |
| Cross-encoder reranking | Reassesses the strongest candidate passages against the question. |
| ChromaDB | Stores embeddings and supports retrieval scoped to the selected source. |
| Gemini | Generates an understandable response using retrieved evidence. |
| Citation validation | Resolves citation labels to known source locations and exposes invalid or unverified references. |

A valid citation label confirms that the referenced source exists; it does not guarantee that every claim is correct. Users should read the original passage before relying on the answer.

### Technology stack

| Layer | Technologies |
| --- | --- |
| Frontend | React, TypeScript, Vite, Tailwind CSS |
| Backend | Python, FastAPI, Uvicorn |
| PDF processing | PyMuPDF |
| Scanned PDF processing | OpenCV, Tesseract OCR (optional) |
| Embeddings and reranking | Sentence Transformers / Hugging Face |
| Keyword retrieval | rank-bm25 |
| Vector storage | ChromaDB |
| LLM | Google Gemini |
| Web extraction | Olostep |

## What makes ClearClause different?

General-purpose AI tools can also summarize documents and provide useful explanations. ClearClause focuses specifically on the process of **finding, explaining and verifying information within a selected legal source**.

The dedicated workspace brings together document preview, source-specific retrieval, a date timeline, citations, optional OCR and webpage ingestion. The user does not have to construct a complex prompt or manually locate every supporting page.

We also designed the system to report insufficient evidence and preserve source references rather than presenting every response as a confident answer. These features reduce risk, but do not eliminate hallucinations or interpretation errors.

## Evaluation and testing

We focus on three questions, in line with the Homingo LLM Applications judging criteria:

1. **Grounding:** Does the response match the selected source and are the citations useful?
2. **Quality:** Can the system handle realistic questions, missing evidence and unusual inputs?
3. **Experience:** Can a new user complete the task, and are processing time and external API usage considered?

### Reproduce our checks

From the repository root, with the virtual environment activated:

```bash
python -m pytest tests -q
```

From `Frontend`:

```bash
npm run build
```

Optional OCR checks (with OCR dependencies installed):

```bash
python -m pytest tests/test_ingest_ocr.py -q
python tests/ocr_smoke.py
```

The repository also includes an optional `tests/browser_smoke.py` script using Playwright and Chromium. It mocks providers and isolates local test data. Install Playwright and Chromium first if you want to run it, and stop other processes occupying ports 8000 and 5173.

Automated tests that mock external providers check application behaviour independently of live API availability. They should not be interpreted as a measured real-world legal answer accuracy score.

### Suggested manual evaluation set

The following is a reproducible checklist of expected behaviours, **not a claim that every case has passed**. Record each result using the same documents, check the original source, and rerun the cases after changes.

| # | Scenario | Expected behaviour |
| --- | --- | --- |
| 1 | Direct PDF question | Correct fact supported by a citation. |
| 2 | Everyday paraphrase of a legal clause | Relevant passage and simple explanation. |
| 3 | Question about a section number | Correct section retrieved. |
| 4 | Citation verification | Original PDF page or webpage excerpt opens. |
| 5 | Missing fee or other absent detail | Acknowledges insufficient information. |
| 6 | Scanned English PDF with OCR | Extracts readable text and preserves page references. |
| 7 | Supported webpage import | Indexes the content and provides sourced answers. |
| 8 | Unrelated question | Does not invent a source-backed answer. |
| 9 | Switch to a different source | Does not retrieve evidence from the previous source. |
| 10 | Blank question or unsupported upload | Clear validation or error response. |
| 11 | Hindi answer request | Answer in requested language, retaining source references. |
| 12 | Poor-quality scan or unavailable provider | Clear limitation or error, without fabricated evidence. |

To score the set, divide the number of successful cases by the number attempted and multiply by 100. Record document indexing time, answer latency, citation correctness and provider usage for the live runs. The demo illustrates selected end-to-end scenarios; aggregate accuracy, benchmark latency and cost-per-query figures are not claimed here without recorded measurements.

### Latency and cost awareness

- Indexing once allows multiple questions against an existing source without repeating document ingestion.
- Bounded retrieval context and conversation history reduce unnecessary LLM input.
- Selectable-text pages bypass the more expensive OCR path; scanned pages have processing limits.
- Webpage follow-up questions reuse the existing index without repeating Olostep extraction.
- Backend logs provide model, latency and token counts where available, as well as error and citation status.

Actual processing time and cost depend on the source size, scan quality, hardware, model and external API availability.

## Explore the repository

| Path | Where to look |
| --- | --- |
| [`Frontend/`](Frontend/) | React application and user interface. |
| [`src/api.py`](src/api.py) | FastAPI upload, webpage import, chat and health endpoints. |
| [`src/pipeline.py`](src/pipeline.py) | Document indexing, retrieval and answer orchestration. |
| [`src/LLM.py`](src/LLM.py) | Gemini integration and conversation handling. |
| [`src/prompts.py`](src/prompts.py) | Evidence-grounded prompt construction. |
| [`src/citations.py`](src/citations.py) | Citation validation and resolution. |
| [`src/ocr.py`](src/ocr.py) | Optional scanned-page extraction. |
| [`src/web_import.py`](src/web_import.py) | Olostep integration and URL validation. |
| [`tests/`](tests/) | Automated checks and smoke tests. |
| [`requirements.txt`](requirements.txt) | Backend dependencies. |
| [`.env.example`](.env.example) | Environment configuration template. |
| [`Frontend/README.md`](Frontend/README.md) | Additional frontend and local testing instructions. |

## Troubleshooting

| Problem | What to check |
| --- | --- |
| Workspace cannot connect | Confirm the backend is running on port 8000 and Vite on 5173. |
| Gemini rejects a request | Check the API key, enabled model, quota and root `.env` configuration. |
| First upload is slow | Model downloads, initialization and indexing can take time. Large or scanned PDFs take longer. |
| Scanned PDF is unreadable | Install optional OCR dependencies and Tesseract with `eng` data; check scan quality. |
| Website is rejected | Check Olostep credentials, exact hostname allowlist and HTTPS URL requirements. |
| Source does not answer a question | Confirm the selected source actually contains the requested information. |

## Known limitations and responsible use

ClearClause is a hackathon MVP designed for local evaluation.

- Answers can be incomplete or incorrect if retrieval misses an important passage or the model misinterprets evidence.
- OCR currently targets printed English text. Handwriting, poor-quality scans, complex layouts and non-English image text are not reliably supported. Skipped pages can limit the available evidence.
- PDF uploads are limited to 20 MB; the workspace supports one selected source at a time. Other document formats are not currently supported.
- Website imports are limited to supported public HTTPS hosts and depend on Olostep availability.
- Live responses require external model services. Selected excerpts, questions and relevant history can be sent to Gemini; the webpage import service receives the requested URL. Local indexes and conversation history are not a production-grade confidential document vault.
- Local deployment is intended for a trusted user. Production use would require authentication, access control, appropriate data protection and rate limits.

Please use public or synthetic documents when evaluating this project. Verify important legal information against authoritative sources and consult a qualified professional when necessary.

## What's next?

Future directions include stronger evaluation against real legal scenarios, faster indexing, better support for difficult scans and additional document formats, multi-document workflows, and production-ready privacy and deployment controls.

These are future improvements rather than claims about the current MVP.

## Acknowledgements

Built for Homingo Hack Days by The CodeBreakers. ClearClause integrates Olostep for webpage extraction and builds on the work of the open-source communities behind FastAPI, React, ChromaDB, Sentence Transformers, PyMuPDF, OpenCV and Tesseract, together with Google's Gemini API.

Thank you for taking the time to explore our project.

**Because understanding what you agree to should not require a law degree.**

### ClearClause — Know what you're agreeing to.
