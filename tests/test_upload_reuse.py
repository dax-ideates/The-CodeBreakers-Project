"""Exercise the upload route with real PDFs and an isolated, mocked encoder."""
import importlib
import asyncio
import os
import sys
import tempfile
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import httpx
import pymupdf

from test_pdf_retrieval import model_modules


def test_upload_reuse_and_partial_index_recovery():
    with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
        "CLEARCLAUSE_INDEX_DIR": directory + "/index", "CLEARCLAUSE_HISTORY_DIR": directory + "/history",
        "HF_TOKEN": "unused", "PYTHON_DOTENV_DISABLED": "1",
    }), patch.dict(sys.modules, model_modules()):
        from src import api
        import chromadb
        root = Path(directory)
        collection = chromadb.PersistentClient(path=str(root / "index")).get_or_create_collection("upload_test")
        store = importlib.import_module("src.store")
        with patch.object(api, "UPLOAD_DIR", root), patch.object(store, "collection", collection):
            async def verify():
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://test") as client:
                    async def upload(name, data):
                        started = perf_counter()
                        result = await client.post("/upload", files={"file": (name, data, "application/pdf")})
                        result.raise_for_status()
                        row = result.json()
                        print(name, round((perf_counter() - started) * 1000, 1), row["timings"])
                        return row

                    def pdf(text):
                        with pymupdf.open() as doc:
                            doc.new_page().insert_text((40, 50), text)
                            return doc.tobytes()

                    original = pdf("Signed May 2, 2024.")
                    first = await upload("cold.pdf", original)
                    warm = await upload("new.pdf", pdf("Signed May 3, 2024."))
                    repeat = await upload("renamed.pdf", original)
                    assert [row["timings"]["reused"] for row in (first, warm, repeat)] == [False, False, True]
                    assert first["document_id"] == repeat["document_id"] != warm["document_id"]
                    assert first["conversation_id"] != repeat["conversation_id"]
                    assert repeat["filename"] == "renamed.pdf"
                    collection.delete(where={"document_id": first["document_id"]})
                    assert not (await upload("repair.pdf", original))["timings"]["reused"]
            asyncio.run(verify())


def test_upload_ocr_contract_and_changed_extraction(tmp_path, monkeypatch):
    """Use the upload API with local PDF bytes and a temporary Chroma index."""
    import importlib.util
    import shutil
    from fastapi.testclient import TestClient
    import pytest

    monkeypatch.setenv("CLEARCLAUSE_INDEX_DIR", str(tmp_path / "index"))
    monkeypatch.setenv("CLEARCLAUSE_HISTORY_DIR", str(tmp_path / "history"))
    monkeypatch.setenv("HF_TOKEN", "unused")
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    from src import api, ingest, ocr
    import chromadb

    def pdf(text=None, *, raster=None, blank=False, locked=False):
        with pymupdf.open() as document:
            if text:
                document.new_page().insert_text((40, 50), text)
            if raster:
                page = document.new_page(width=600, height=300)
                page.insert_image(page.rect, stream=raster)
            if blank:
                document.new_page()
            if locked:
                return document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="test-lock")
            return document.tobytes()

    with pymupdf.open() as source:
        image_page = source.new_page(width=600, height=300)
        image_page.insert_text((40, 100), "The notice period is 30 days.", fontsize=22)
        raster = image_page.get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png")
    mixed = pdf("Direct page.", raster=raster)
    scan = pdf(raster=raster)
    store_collection = chromadb.PersistentClient(path=str(tmp_path / "index")).get_or_create_collection("test_scan")
    with patch.dict(sys.modules, model_modules()):
        store = importlib.import_module("src.store")
        with patch.object(api, "UPLOAD_DIR", tmp_path), patch.object(store, "collection", store_collection), TestClient(api.app) as client:
            def upload(data):
                return client.post("/upload", files={"file": ("test.pdf", data, "application/pdf")})

            with patch.object(ingest, "recognize_page", side_effect=ocr.OCRUnavailableError("missing")) as recognize:
                assert upload(pdf("Direct notice.")).status_code == 200
                recognize.assert_not_called()
                missing = upload(scan)
                assert missing.status_code == 503
                assert missing.json()["detail"]["code"] == "ocr_unavailable"
                partial = upload(mixed)
                assert partial.status_code == 200
                assert partial.json()["timeline"]["skipped_pages"] == {"2": "ocr_unavailable"}

            with patch.object(ingest, "recognize_page", return_value=""):
                unreadable = upload(scan)
                assert unreadable.status_code == 422
                assert unreadable.json()["detail"]["code"] == "pdf_unreadable"
            locked = upload(pdf("Locked text.", locked=True))
            assert locked.status_code == 422 and locked.json()["detail"]["code"] == "pdf_locked"
            damaged = upload(b"%PDF-1.7\ninvalid")
            assert damaged.status_code == 422 and damaged.json()["detail"]["code"] == "pdf_read_failed"

            if not shutil.which("tesseract") or importlib.util.find_spec("cv2") is None:
                pytest.skip("Real OCR assertions require local OpenCV and Tesseract")
            for content, page in ((scan, 1), (mixed, 2)):
                accepted = upload(content)
                assert accepted.status_code == 200, accepted.text
                data = accepted.json()
                impact = store_collection.get(where={"document_id": data["document_id"]})
                assert any(meta["page"] == page and "The notice period is 30 days." in text
                           for meta, text in zip(impact["metadatas"], impact["documents"]))
                assert not data["timings"]["reused"]
                if page == 2:
                    assert partial.json()["document_id"] == data["document_id"]
                assert upload(content).json()["timings"]["reused"]

            # An OCR output change can leave the chunk IDs and count identical.
            with patch.object(ingest, "recognize_page", return_value="New recognized text."):
                changed = upload(scan).json()
                assert not changed["timings"]["reused"]
                assert store_collection.get(where={"document_id": changed["document_id"]})["documents"] == [
                    "New recognized text."]
