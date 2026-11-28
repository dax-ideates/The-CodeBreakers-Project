import pymupdf
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

file_path = ROOT / "data" / "laws" / "sample.pdf"


def extract_pdf(file_path):
    file_path = Path(file_path)

    if not file_path.is_file():
        print("Error: File not found")
        return []

    if file_path.suffix.lower() != ".pdf":
        print("Error: Unsupported file format")
        return []

    pages = []

    try:
        with pymupdf.open(file_path) as doc:

            if not doc.is_pdf:
                print("Error: Invalid PDF")
                return []

            if doc.needs_pass:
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
        print(f"Error extracting PDF: {e}")
        return []

    return pages



if __name__ == "__main__":
    pages = extract_pdf(file_path)
    print(pages)