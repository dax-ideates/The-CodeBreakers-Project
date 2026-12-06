"""PDF extraction with local OCR only for pages with no embedded text."""

import warnings
from pathlib import Path

import pymupdf

from .ocr import OCRProcessingError, OCRUnavailableError, recognize_page

ROOT = Path(__file__).resolve().parent.parent
file_path = ROOT / "data" / "laws" / "sample.pdf"


class InvalidPDFError(ValueError):
    """Invalid, damaged, or password-protected PDF."""


class UnreadablePDFError(ValueError):
    """No page yielded usable text, including after OCR."""


class SkippedPDFPagesWarning(UserWarning):
    """Partial extraction; page numbers and safe reason codes are available to callers."""

    def __init__(self, reasons):
        self.reasons = dict(reasons)
        self.skipped_pages = tuple(reasons)
        super().__init__(f"PDF partially read; skipped pages (1-based): {self.reasons}")


def extract_pdf(file_path):
    """Return existing source/page/text dictionaries; warn if any pages are skipped.

    OCR is synchronous and bounded per page. Run indexing in an API worker.
    Errors propagate through index_document before embeddings/storage are loaded.
    """
    file_path = Path(file_path)
    if not file_path.is_file():
        raise FileNotFoundError(file_path)
    if file_path.suffix.lower() != ".pdf":
        raise InvalidPDFError("The document must be a PDF")

    pages, skipped, failures = [], {}, []
    try:
        with pymupdf.open(file_path) as doc:
            if not doc.is_pdf or doc.needs_pass:
                raise InvalidPDFError("Invalid or password-protected PDF")
            for index, page in enumerate(doc):
                text = page.get_text(sort=True)
                if not text.strip():
                    try:
                        text = recognize_page(page)
                    except OCRUnavailableError as exc:
                        skipped[index + 1] = "ocr_unavailable"
                        failures.append(exc)
                        continue
                    except OCRProcessingError as exc:
                        skipped[index + 1] = "ocr_failed"
                        failures.append(exc)
                        continue
                if not text.strip():
                    skipped[index + 1] = "unreadable"
                    continue
                pages.append({"source": file_path.name, "page": index + 1, "text": text})
    except (RuntimeError, OSError, ValueError) as exc:
        if isinstance(exc, InvalidPDFError):
            raise
        raise InvalidPDFError("Could not read the PDF") from None

    if not pages:
        # Missing setup takes precedence over failed/empty recognition.
        for failure_type in (OCRUnavailableError, OCRProcessingError):
            if any(isinstance(exc, failure_type) for exc in failures):
                raise failure_type("No text extracted: " + next(
                    str(exc) for exc in failures if isinstance(exc, failure_type)))
        raise UnreadablePDFError("The PDF contains no readable text, including after OCR")
    if skipped:
        warnings.warn(SkippedPDFPagesWarning(skipped), stacklevel=2)
    return pages


def chunk_text(text, chunk_size=100, overlap=20):
    chunks = []
    words = text.split()                #words is a list
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Invalid chunk size or overlap")
    
    step = chunk_size - overlap

    for i in range(0,len(words),step):
        chunks.append(" ".join(words[i:i+chunk_size]))
        if(i+chunk_size>=len(words)):
            break
    
    return chunks

def create_chunks(pages, chunk_size=100, overlap=20):
    all_chunks = []

    for page in pages:
        page_chunks = chunk_text(page.get("text", ""), chunk_size, overlap)

        for index, chunk in enumerate(page_chunks):
            all_chunks.append({
                "source": page.get("source", ""),
                "page": page.get("page", 1),
                "text": chunk,
                "chunk_index": index
            })

    return all_chunks

if __name__ == "__main__":
    pages = extract_pdf(file_path)
    chunks = create_chunks(pages)

    print("Total pages:", len(pages))
    print("Total chunks:", len(chunks))

    for chunk in chunks:
        print(chunk)
        print("-" * 50)
