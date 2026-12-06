"""Opt-in real local OCR smoke, synthetic PDFs, CLI indexing with fake storage."""
import io
import runpy
import sys
import tempfile
import warnings
from contextlib import redirect_stdout
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pymupdf
from src.ingest import extract_pdf, SkippedPDFPagesWarning


def main():
    phrase = "The notice period is 30 days."
    with tempfile.TemporaryDirectory(prefix="clearclause-smoke-") as tmp:
        scan = Path(tmp) / "synthetic-scan.pdf"
        mixed = Path(tmp) / "synthetic-mixed.pdf"
        with pymupdf.open() as source:
            page = source.new_page(width=600, height=300)
            page.insert_text((40, 100), phrase, fontsize=22)
            png = page.get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png")
        for path in (scan, mixed):
            with pymupdf.open() as pdf:
                if path == mixed:
                    pdf.new_page().insert_text((40, 50), "Direct page.")
                page = pdf.new_page(width=600, height=300)
                page.insert_image(page.rect, stream=png)
                if path == mixed:
                    pdf.new_page()  # explicitly report partial coverage
                pdf.save(path)
        with pymupdf.open(scan) as pdf:
            assert not pdf[0].get_text().strip(), "Fixture must be image-only"
        pages = extract_pdf(scan)
        assert phrase in pages[0]["text"], pages
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            pages = extract_pdf(mixed)
        assert [p["page"] for p in pages] == [1, 2], pages
        assert isinstance(caught[0].message, SkippedPDFPagesWarning)
        assert caught[0].message.reasons == {3: "unreadable"}
        captured = []
        store = ModuleType("src.store")
        store.collection = SimpleNamespace(get=lambda **kwargs: {"ids": []})
        store.generate_embeddings = lambda chunks: [[0.0] for _ in chunks]
        store.store_chunks = lambda chunks, vectors, **kwargs: captured.extend(chunks)
        with patch.dict(sys.modules, {"src.store": store}), \
                patch.object(sys, "argv", ["index_documents.py", str(scan)]), \
                redirect_stdout(io.StringIO()) as output:
            runpy.run_path(str(Path(__file__).resolve().parents[1] / "index_documents.py"),
                           run_name="__main__")
        assert "Indexed 1 chunks" in output.getvalue(), output.getvalue()
        assert captured[0]["page"] == 1 and phrase in captured[0]["text"]
        print("PASS: real image-only OCR, mixed page numbers/skip report, indexing CLI")
        print(output.getvalue().strip())
        print("Storage/embeddings substituted; no LLM calls or dotenv loading.")


if __name__ == "__main__":
    main()
