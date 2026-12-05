from fastapi import FastAPI
from fastapi import HTTPException
from typing import Optional
from src.LLM import chat_turn
from fastapi import UploadFile, File
from pathlib import Path
from uuid import uuid4
from fastapi.middleware.cors import CORSMiddleware

from src.LLM import (
    LLMError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMConfigurationError,
    LLMConnectionError
)

from src.conversations import HistoryError, HistoryAccessError

import logging

logger = logging.getLogger(__name__)

from src.pipeline import document_id_for_pdf, index_document
from src.conversations import create_conversation
from src.atlas_provider import AtlasError
from src.atlas_research import PublicResearch, ResearchRequest, research
from src.visualization import visualize
from src.visualization_models import AtlasRequest, AtlasResult, ExpandRequest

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

    except HistoryError:
        raise HTTPException(500, "Conversation storage error")

    except Exception:
        logger.exception("Unexpected chat failure")
        raise HTTPException(500, "Unexpected server error")
    
@app.post("/atlas/generate", response_model=AtlasResult)
def generate_atlas(request: AtlasRequest):
    return _atlas_response(request)


@app.post("/atlas/expand", response_model=AtlasResult)
def expand_atlas(request: ExpandRequest):
    return _atlas_response(request)


@app.post("/atlas/research", response_model=PublicResearch)
def research_atlas(request: ResearchRequest):
    return _atlas_response(request, operation=research)


def _atlas_response(request, *, operation=visualize):
    try:
        return operation(request)
    except AtlasError as exc:
        raise HTTPException(exc.status, str(exc), headers={"X-Atlas-Error": exc.code}) from None
    except HistoryAccessError:
        raise HTTPException(403, "Conversation access denied. Reopen the correct document.", headers={"X-Atlas-Error": "access_denied"}) from None
    except FileNotFoundError:
        raise HTTPException(404, "Document conversation was not found. Reopen the PDF.", headers={"X-Atlas-Error": "conversation_missing"}) from None
    except (HistoryError, OSError):
        raise HTTPException(503, "Atlas storage is temporarily unavailable. Try again later.", headers={"X-Atlas-Error": "storage_unavailable"}) from None
    except Exception:
        logger.error("Unexpected visualization failure")
        raise HTTPException(500, "Unknown Atlas failure. Contact the operator.", headers={"X-Atlas-Error": "atlas_unknown"}) from None


class UrlRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


@app.post("/upload-url")
def upload_url(request: UrlRequest):
    from src.web_import import ImportFailure, index_webpage
    try:
        document_id, count, title, source_url = index_webpage(request.url)
        conversation_id = create_conversation(document_id)
        return {"document_id": document_id, "conversation_id": conversation_id,
                "chunk_count": count, "title": title, "source_url": source_url, "status": "indexed"}
    except ImportFailure as exc:
        raise HTTPException(exc.status, str(exc)) from None
    except Exception:
        logger.exception("Webpage indexing failed")
        raise HTTPException(500, "Webpage indexing failed. Try again.") from None


@app.post("/upload")
def upload_document(file: UploadFile = File(...)):

    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Only PDF files are supported"
        )

    contents = file.file.read(20 * 1024 * 1024 + 1)

    if len(contents) > 20 * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail="PDF exceeds 20 MB limit"
        )

    if not contents.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=400,
            detail="Invalid PDF file"
        )

    path = UPLOAD_DIR / f"{uuid4()}.pdf"

    path.write_bytes(contents)

    document_id = document_id_for_pdf(path)

    chunk_count = index_document(path)

    conversation_id = create_conversation(document_id)

    return {
        "filename": file.filename,
        "document_id": document_id,
        "conversation_id": conversation_id,
        "chunk_count": chunk_count,
        "status": "indexed"
    }
