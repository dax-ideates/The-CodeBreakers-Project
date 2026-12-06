"""Deterministic extraction/index tests; no OCR engine, dotenv or model calls."""
import subprocess
import tempfile
import unittest
import warnings
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch
import sys

import pymupdf

from src import ingest, ocr, pipeline


class ExtractionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "mixed.pdf"

    def pdf(self, texts):
        with pymupdf.open() as doc:
            for text in texts:
                page = doc.new_page()
                if text:
                    page.insert_text((40, 50), text)
            doc.save(self.path)

    def test_direct_text_bypasses_ocr(self):
        self.pdf(["Direct contract text."])
        with patch.object(ingest, "recognize_page") as recognize:
            pages = ingest.extract_pdf(self.path)
        recognize.assert_not_called()
        self.assertEqual(pages[0]["text"].strip(), "Direct contract text.")

    def test_mixed_page_numbers_source_and_skipped_report(self):
        self.pdf(["Direct", "", "", "Last"])
        with patch.object(ingest, "recognize_page", side_effect=["Scanned clause", "  "]), \
                warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            pages = ingest.extract_pdf(self.path)
        self.assertEqual([p["page"] for p in pages], [1, 2, 4])
        self.assertEqual([p["source"] for p in pages], ["mixed.pdf"] * 3)
        self.assertEqual([p["page"] for p in ingest.create_chunks(pages)], [1, 2, 4])
        self.assertEqual(caught[0].message.reasons, {3: "unreadable"})

    def test_blank_extraction_reaches_ocr(self):
        self.pdf([""])
        with patch.object(ingest, "recognize_page", return_value="Recognized notice: 30 days."):
            self.assertIn("30 days", ingest.extract_pdf(self.path)[0]["text"])

    def test_empty_or_whitespace_ocr_is_unreadable(self):
        self.pdf([""])
        with patch.object(ingest, "recognize_page", return_value=" \n"):
            with self.assertRaises(ingest.UnreadablePDFError):
                ingest.extract_pdf(self.path, strict=True)

    def test_missing_and_failed_ocr_remain_distinct_through_indexing(self):
        self.pdf([""])
        for error in (ocr.OCRUnavailableError, ocr.OCRProcessingError):
            with patch.object(ingest, "recognize_page", side_effect=error("test setup")):
                with self.assertRaises(error):
                    pipeline.index_document(self.path)

    def test_partial_missing_dependency_reports_skipped_page(self):
        self.pdf(["Direct", ""])
        with patch.object(ingest, "recognize_page", side_effect=ocr.OCRUnavailableError("missing")):
            with self.assertWarns(ingest.SkippedPDFPagesWarning) as caught:
                self.assertEqual(len(ingest.extract_pdf(self.path)), 1)
        self.assertEqual(caught.warning.reasons, {2: "ocr_unavailable"})

    def test_invalid_and_encrypted_pdf(self):
        self.path.write_bytes(b"not a PDF")
        with self.assertRaises(ingest.PDFReadError) as caught:
            ingest.extract_pdf(self.path, strict=True)
        self.assertEqual(caught.exception.code, "pdf_read_failed")
        with pymupdf.open() as doc:
            doc.new_page()
            doc.save(self.path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret")
        with self.assertRaises(ingest.PDFReadError) as caught:
            ingest.extract_pdf(self.path, strict=True)

        self.assertEqual(caught.exception.code, "pdf_locked")

    def test_index_entry_point_preserves_chunks(self):
        self.pdf(["Direct notice", ""])
        store = ModuleType("src.store")
        store.collection = SimpleNamespace(get=lambda **kwargs: {"ids": []})
        store.generate_embeddings = Mock(return_value=[[1], [2]])
        store.store_chunks = Mock()
        with patch.dict(sys.modules, {"src.store": store}), \
                patch.object(ingest, "recognize_page", return_value="Scanned notice"):
            self.assertEqual(pipeline.index_document(self.path), 2)
        chunks = store.store_chunks.call_args.args[0]
        self.assertEqual([c["page"] for c in chunks], [1, 2])
        self.assertEqual(store.store_chunks.call_args.kwargs["document_id"],
                         pipeline.document_id_for_pdf(self.path))


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.exe = Path(self.tmp.name) / "tesseract.exe"
        self.exe.touch()
        env = patch.dict("os.environ", {"CLEARCLAUSE_TESSERACT_CMD": str(self.exe)})
        env.start()
        self.addCleanup(env.stop)
        self.doc = pymupdf.open()
        self.addCleanup(self.doc.close)
        self.page = self.doc.new_page(width=2000, height=2000)

    def test_real_pixel_preparation_and_bounded_subprocess(self):
        try:
            import cv2
            import numpy
        except ImportError:
            self.skipTest("Optional OCR pixel dependencies unavailable")
        with patch.object(cv2, "imencode", wraps=cv2.imencode) as encode, \
                patch.object(ocr.subprocess, "run", return_value=SimpleNamespace(
                    returncode=0, stdout=b"Printed clause", stderr=b"")) as run:
            self.assertEqual(ocr.recognize_page(self.page), "Printed clause")
        pixels = encode.call_args.args[1]
        self.assertLessEqual(pixels.size, ocr.MAX_PIXELS)
        self.assertLessEqual(max(pixels.shape), ocr.MAX_SIDE)
        self.assertEqual(run.call_args.kwargs["timeout"], 15)
        self.assertEqual(run.call_args.args[0][-4:], ["-l", "eng", "--psm", "3"])

    def test_missing_executable(self):
        with patch.dict("os.environ", {"CLEARCLAUSE_TESSERACT_CMD": str(self.exe) + "missing"}):
            with self.assertRaises(ocr.OCRUnavailableError):
                ocr.recognize_page(self.page)

    def test_missing_python_dependency(self):
        with patch.dict(sys.modules, {"cv2": None}):
            with self.assertRaises(ocr.OCRUnavailableError):
                ocr.recognize_page(self.page)

    def test_timeout_and_missing_language(self):
        try:
            import cv2
        except ImportError:
            self.skipTest("Optional OpenCV unavailable")
        with patch.object(ocr.subprocess, "run", side_effect=subprocess.TimeoutExpired("ocr", 15)):
            with self.assertRaises(ocr.OCRProcessingError):
                ocr.recognize_page(self.page)
        result = SimpleNamespace(returncode=1, stdout=b"", stderr=b"Failed loading language eng")
        with patch.object(ocr.subprocess, "run", return_value=result):
            with self.assertRaises(ocr.OCRUnavailableError):
                ocr.recognize_page(self.page)


if __name__ == "__main__":
    unittest.main()
