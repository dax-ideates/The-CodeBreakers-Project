from fastapi import FastAPI
from fastapi import HTTPException
from typing import Optional
from src.LLM import chat_turn
from fastapi import UploadFile, File
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from fastapi.middleware.cors import CORSMiddleware

from src.LLM import (
    LLMError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMConfigurationError,
    LLMConnectionError
)

from src.config import hosted
from src.conversations import HistoryConflictError, HistoryError, HistoryAccessError
from src.object_storage import StorageError, object_storage

import logging

logger = logging.getLogger(__name__)

from src.pipeline import document_id_for_pdf, index_document
from src.conversations import create_conversation

UPLOAD_DIR = Path(__file__).resolve().parent.parent / "data" / "uploads"

MAX_PDF_BYTES = 20 * 1024 * 1024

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


from pydantic import BaseModel, Field, UUID4, field_validator


class PrepareUpload(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    size: int = Field(gt=0, le=MAX_PDF_BYTES, strict=True)


class CompleteUpload(BaseModel):
    upload_id: UUID4
    filename: str = Field(min_length=1, max_length=255)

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
    if hosted() and not request.conversation_id:
        raise HTTPException(400, "A conversation ID is required for hosted chat")

    try:
        result = chat_turn(
            question=request.question,
            conversation_id=request.conversation_id,
            document_id=request.document_id,
            language=request.language
        )

        return result

    except HistoryAccessError:
        raise HTTPException(403, "Conversation access denied")

    except FileNotFoundError:
        raise HTTPException(404, "Required resource not found")

    except ValueError:
        raise HTTPException(400, "Invalid request parameters")

    except LLMRateLimitError:
        raise HTTPException(503, "AI service quota exceeded")

    except LLMTimeoutError:
        raise HTTPException(504, "AI response timed out")

    except LLMConnectionError:
        raise HTTPException(503, "AI service unavailable")

    except LLMConfigurationError:
        logger.exception("LLM configuration failure")
        raise HTTPException(500, "AI service configuration error")

    except LLMError:
        raise HTTPException(502, "AI failed to generate a response")

    except HistoryConflictError:
        raise HTTPException(409, "Conversation changed while answering. Please retry.")

    except HistoryError:
        raise HTTPException(500, "Conversation storage error")

    except Exception:
        logger.exception("Unexpected chat failure")
        raise HTTPException(500, "Unexpected server error")
    
def _validate_filename(filename):
    if not filename or not filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are supported")


@contextmanager
def _pdf_path():
    if hosted():
        with TemporaryDirectory(prefix="clearclause-") as directory:
            yield Path(directory) / "document.pdf"
    else:
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        yield UPLOAD_DIR / f"{uuid4()}.pdf"


def _index_upload(filename, contents):
    if len(contents) > MAX_PDF_BYTES:
        raise HTTPException(413, "PDF exceeds 20 MB limit")
    if not contents.startswith(b"%PDF-"):
        raise HTTPException(400, "Invalid PDF file")

    with _pdf_path() as path:
        path.write_bytes(contents)
        document_id = document_id_for_pdf(path)
        chunk_count = index_document(path)
    try:
        conversation_id = create_conversation(document_id)
    except HistoryError:
        raise HTTPException(503, "Conversation storage is temporarily unavailable") from None
    return {
        "filename": filename,
        "document_id": document_id,
        "conversation_id": conversation_id,
        "chunk_count": chunk_count,
        "status": "indexed",
    }


@app.post("/upload")
def upload_document(file: UploadFile = File(...)):
    _validate_filename(file.filename)
    return _index_upload(file.filename, file.file.read(MAX_PDF_BYTES + 1))


def _upload_key(upload_id):
    return f"clearclause/uploads/{upload_id}.pdf"


@app.post("/upload/prepare")
def prepare_upload(request: PrepareUpload):
    _validate_filename(request.filename)
    if not hosted():
        return {"transport": "multipart"}

    upload_id = uuid4()
    try:
        url = object_storage().upload_url(_upload_key(upload_id), request.size)
    except StorageError:
        raise HTTPException(503, "PDF upload storage is temporarily unavailable") from None
    return {"transport": "direct", "upload_id": str(upload_id), "url": url}


@app.post("/upload/complete")
def complete_upload(request: CompleteUpload):
    if not hosted():
        raise HTTPException(404, "Direct uploads are unavailable on this server")
    _validate_filename(request.filename)
    key = _upload_key(request.upload_id)
    try:
        storage = object_storage()
        contents, _ = storage.read(key, MAX_PDF_BYTES)
    except FileNotFoundError:
        raise HTTPException(404, "Upload not found. Upload the PDF again.") from None
    except ValueError:
        raise HTTPException(413, "PDF exceeds 20 MB limit") from None
    except StorageError:
        raise HTTPException(503, "PDF upload storage is temporarily unavailable") from None

    result = _index_upload(request.filename, contents)
    try:
        storage.remove(key)
    except StorageError:
        logger.warning("Could not remove a staged PDF.")
    return result
