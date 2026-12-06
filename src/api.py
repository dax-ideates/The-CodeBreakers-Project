from fastapi import FastAPI
from fastapi import HTTPException
from typing import Optional
from src.LLM import chat_turn
from fastapi import UploadFile, File
from pathlib import Path
from uuid import UUID, uuid4
from src import upload_progress
from src.ingest import PDFReadError
from src.ocr import OCRProcessingError, OCRUnavailableError
from fastapi.middleware.cors import CORSMiddleware

from src.LLM import (
    LLMError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMConfigurationError,
    LLMConnectionError
)

from src.conversations import HistoryError, HistoryAccessError

import json
import logging
from time import monotonic

from starlette.concurrency import run_in_threadpool

logger = logging.getLogger(__name__)

from src.pipeline import document_id_for_pdf, index_document
from src.conversations import create_conversation

UPLOAD_DIR = Path(__file__).resolve().parent.parent / "data" / "uploads"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(
    title="ClearClause API",
    description="AI-powered legal document assistant",
    version="1.0.0"
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:3000"
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"]
)


from pydantic import BaseModel, Field, field_validator

class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    document_id: str = Field(min_length=1)
    language: str = Field(default="English", min_length=1)
    conversation_id: Optional[str] = None


    @field_validator("question")
    @classmethod
    def validate_question(cls, value):
        if not value.strip():
            raise ValueError("Question cannot be blank")
        return value.strip()

    @field_validator("document_id")
    @classmethod
    def validate_doc(cls, value):
        if not value.strip():
            raise ValueError("Doc_id cannot be blank")
        return value.strip()
    @field_validator("language", mode="before")
    @classmethod
    def validate_language(cls, value):
        if not value.strip():
            return "English"
        return value.strip()


@app.get("/")
def root():
    return {"message": "Welcome to ClearClause API"}

@app.get("/health")
def health_check():
    return {"status": "alive and kicking!"}

   
@app.post("/chat")
def chat(request: ChatRequest):

    try:
        result = chat_turn(
            question=request.question,
            conversation_id=request.conversation_id,
            document_id=request.document_id,
            language=request.language
        )

        return result

    except HistoryAccessError:
        raise HTTPException(403, {"code": "conversation_denied", "message": "Open the document in its original conversation or upload it again."})

    except FileNotFoundError:
        raise HTTPException(404, {"code": "resource_missing", "message": "This session is unavailable. Upload the document again."})

    except ValueError:
        raise HTTPException(400, {"code": "invalid_question", "message": "Check your question and document selection."})

    except LLMRateLimitError:
        raise HTTPException(503, {"code": "chat_rate_limit", "message": "Chat capacity has been reached. Try again later."})

    except LLMTimeoutError:
        raise HTTPException(504, {"code": "chat_timeout", "message": "The answer timed out. Try your question again."})

    except LLMConnectionError:
        raise HTTPException(503, {"code": "chat_connection", "message": "Could not connect to the answer service. Try again shortly."})

    except LLMConfigurationError:
        logger.exception("LLM configuration failure")
        raise HTTPException(500, {"code": "chat_configuration", "message": "Chat is unavailable. Ask the operator to check its configuration."})

    except LLMError:
        raise HTTPException(502, {"code": "chat_generation", "message": "Could not generate an answer. Retry your question."})

    except HistoryError:
        raise HTTPException(500, {"code": "history_failed", "message": "Could not save this conversation. Retry shortly."})

    except Exception:
        logger.exception("Unexpected chat failure")
        raise HTTPException(500, {"code": "chat_failed", "message": "Could not complete the question. Try again."})
    
class UrlRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


@app.post("/upload-url")
async def upload_url(request: UrlRequest):
    from src.web_import import ImportFailure, import_stage, index_webpage

    started = monotonic()
    diagnostics = {"timings_ms": {}}
    try:
        document_id, count, title, source_url = await index_webpage(request.url, diagnostics)
        with import_stage(diagnostics, "history"):
            conversation_id = await run_in_threadpool(create_conversation, document_id)
        diagnostics.update(status=200, code="indexed", chunk_count=count)
        return {"document_id": document_id, "conversation_id": conversation_id,
                "chunk_count": count, "title": title, "source_url": source_url, "status": "indexed"}
    except ImportFailure as exc:
        diagnostics.update(status=exc.status, code=exc.code)
        raise HTTPException(exc.status, {"code": exc.code, "message": str(exc)}) from None
    except Exception as exc:
        diagnostics.update(status=500, code="link_index_failed", error_type=type(exc).__name__)
        raise HTTPException(500, {"code": "link_index_failed", "message": "Could not index the webpage. Try again."}) from None
    finally:
        diagnostics["elapsed_ms"] = round((monotonic() - started) * 1000)
        level = logging.WARNING if diagnostics.get("status", 200) >= 400 else logging.INFO
        logger.log(level, "webpage_import %s", json.dumps(diagnostics, sort_keys=True))


@app.get("/upload/progress/{token}")
def upload_stage(token: UUID):
    return {"stage": upload_progress.stage(token)}


@app.post("/upload")
def upload_document(file: UploadFile = File(...), progress: Optional[UUID] = None):

    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail={"code": "pdf_required", "message": "Choose a PDF file."}
        )

    contents = file.file.read(20 * 1024 * 1024 + 1)

    if len(contents) > 20 * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail={"code": "pdf_too_large", "message": "Choose a PDF smaller than 20 MB."}
        )

    if not contents.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=400,
            detail={"code": "pdf_invalid", "message": "Choose a valid PDF file."}
        )

    path = UPLOAD_DIR / f"{uuid4()}.pdf"

    try:
        path.write_bytes(contents)
        document_id = document_id_for_pdf(path)
    except OSError:
        raise HTTPException(500, {"code": "upload_storage", "message": "Could not save the upload. Try again."}) from None

    timeline = {}
    metrics = {}
    if progress and not upload_progress.begin(progress):
        path.unlink(missing_ok=True)
        raise HTTPException(429, {"code": "upload_busy", "message": "Upload capacity is busy. Try again shortly."})
    try:
        chunk_count = index_document(path, timeline=timeline, metrics=metrics,
                                     on_build=lambda: upload_progress.stage(progress, "building"))
    except OCRUnavailableError as exc:
        raise HTTPException(503, {"code": "ocr_unavailable", "message": str(exc)}) from None
    except OCRProcessingError as exc:
        raise HTTPException(422, {"code": "pdf_unreadable", "message": str(exc)}) from None
    except PDFReadError as exc:
        raise HTTPException(422, {"code": exc.code, "message": str(exc)}) from None
    except ValueError as exc:
        if str(exc) == "The PDF contains no extractable text":
            raise HTTPException(422, {"code": "pdf_unreadable", "message": "No selectable text was found. Upload a text-based or OCR-processed PDF."}) from None
        raise HTTPException(500, {"code": "index_failed", "message": "Could not build the search index. Retry the upload."}) from None
    except Exception:
        raise HTTPException(500, {"code": "index_failed", "message": "Could not build the search index. Retry the upload."}) from None

    finally:
        upload_progress.finish(progress)

    try:
        conversation_id = create_conversation(document_id)
    except (HistoryError, OSError):
        raise HTTPException(500, {"code": "session_failed", "message": "Could not start a chat. Retry the upload."}) from None

    return {
        "filename": file.filename,
        "timeline": timeline,
        "timings": metrics,
        "document_id": document_id,
        "conversation_id": conversation_id,
        "chunk_count": chunk_count,
        "status": "indexed"
    }