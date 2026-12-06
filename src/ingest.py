import pymupdf
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

file_path = ROOT / "data" / "laws" / "sample.pdf"


class PDFReadError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def extract_pdf(file_path, strict=False):
    file_path = Path(file_path)

    if not file_path.is_file():
        print("Error: File not found")
        return []

    if file_path.suffix.lower() != ".pdf":
        print("Error: Unsupported file format")
        return []

    pages = []                                              #pages is a list, of dictionaries

    try:
        with pymupdf.open(file_path) as doc:

            if not doc.is_pdf:
                if strict:
                    raise PDFReadError("pdf_invalid", "Choose a readable PDF file.")
                print("Error: Invalid PDF")
                return []

            if doc.needs_pass:
                if strict:
                    raise PDFReadError("pdf_locked", "Upload an unlocked copy of this PDF.")
                print("Error: Password-protected PDF")
                return []

            for index, page in enumerate(doc):

                text = page.get_text(sort=True)

                if not text.strip():
                    continue

                pages.append({
                    "source": file_path.name,
                    "page": index + 1,
                    "text": text
                })

        print(len(pages), "pages extracted successfully")

    except (RuntimeError, OSError) as e:
        if strict:
            raise PDFReadError("pdf_read_failed", "Could not read this PDF. Export a fresh copy and try again.") from None
        print(f"Error extracting PDF: {e}")
        return []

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
