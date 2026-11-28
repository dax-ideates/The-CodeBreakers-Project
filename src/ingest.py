import pymupdf
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

file_path = ROOT / "data" / "laws" / "sample.pdf"

doc = pymupdf.open(file_path)

print("Total pages:", len(doc))
print(doc[0].get_text())

doc.close()