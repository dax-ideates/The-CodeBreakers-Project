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
