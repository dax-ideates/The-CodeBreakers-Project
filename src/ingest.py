"""PDF extraction with local OCR only for pages with no embedded text."""

import warnings
from pathlib import Path
from time import monotonic

import pymupdf

from .ocr import OCRProcessingError, OCRUnavailableError, recognize_page

ROOT = Path(__file__).resolve().parent.parent
file_path = ROOT / "data" / "laws" / "sample.pdf"


class PDFReadError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class UnreadablePDFError(PDFReadError):
    def __init__(self):
        super().__init__("pdf_unreadable", "No readable text was found. Try a clearer or text-based PDF.")


class SkippedPDFPagesWarning(UserWarning):
    """Partial extraction with original PDF page numbers and safe reasons."""

    def __init__(self, reasons):
        self.reasons = dict(reasons)
        self.skipped_pages = tuple(reasons)
        super().__init__(f"PDF partially read; skipped pages (1-based): {self.reasons}")


MAX_OCR_SECONDS = 45


def extract_pdf(file_path, strict=False, *, skipped_pages=None):
    """Extract selectable text and recognize blank-text pages with optional OCR."""
    path = Path(file_path)
    pages, skipped = [], {}
    ocr_started = None
    ocr_unavailable = False
    try:
        if not path.is_file() or path.suffix.lower() != ".pdf":
            raise PDFReadError("pdf_invalid", "Choose a readable PDF file.")
        with pymupdf.open(path) as doc:
            if not doc.is_pdf:
                raise PDFReadError("pdf_invalid", "Choose a readable PDF file.")
            if doc.needs_pass:
                raise PDFReadError("pdf_locked", "Upload an unlocked copy of this PDF.")
            for page_number, page in enumerate(doc, start=1):
                text = page.get_text(sort=True)
                if not text.strip():
                    if ocr_unavailable:
                        skipped[page_number] = "ocr_unavailable"
                        continue
                    if ocr_started is None:
                        ocr_started = monotonic()
                    if monotonic() - ocr_started >= MAX_OCR_SECONDS:
                        skipped[page_number] = "ocr_limit"
                        continue
                    try:
                        text = recognize_page(page)
                    except OCRUnavailableError:
                        ocr_unavailable = True
                        skipped[page_number] = "ocr_unavailable"
                        continue
                    except OCRProcessingError:
                        skipped[page_number] = "ocr_failed"
                        continue
                if text.strip():
                    pages.append({"source": path.name, "page": page_number, "text": text})
                else:
                    skipped[page_number] = "unreadable"
    except PDFReadError:
        if strict:
            raise
        return []
    except (RuntimeError, OSError, ValueError):
        if strict:
            raise PDFReadError("pdf_read_failed", "Could not read this PDF. Export a fresh copy and try again.") from None
        return []

    if not pages and strict:
        if ocr_unavailable:
            raise OCRUnavailableError("Scan recognition is unavailable. Upload a text-based PDF or ask the operator to enable OCR.")
        if "ocr_failed" in skipped.values():
            raise OCRProcessingError("Could not recognize the scan. Try a clearer or text-based PDF.")
        raise UnreadablePDFError()
    if pages and skipped:
        if skipped_pages is not None:
            skipped_pages.update(skipped)
        else:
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
