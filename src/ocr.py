"""Small optional OCR adapter: OpenCV pixels, local Tesseract English recognition."""

import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

MAX_PIXELS = 4_000_000
MAX_SIDE = 3000
DPI = 200
OCR_TIMEOUT_SECONDS = 15


class OCRUnavailableError(RuntimeError):
    """Optional OpenCV/numpy, Tesseract executable, or English data unavailable."""


class OCRProcessingError(RuntimeError):
    """Rendering, local OCR execution, or OCR deadline failed."""


def recognize_page(page):
    """Recognize a blank-text PDF page; no network, dotenv, or global OCR state."""
    try:
        import cv2
        import numpy as np
        import pymupdf
    except ImportError:
        raise OCRUnavailableError("Install requirements-ocr.txt for scanned PDFs") from None
    executable = os.environ.get("CLEARCLAUSE_TESSERACT_CMD") or shutil.which("tesseract")
    if not executable or not Path(executable).is_file():
        raise OCRUnavailableError("Install Tesseract with English data; set CLEARCLAUSE_TESSERACT_CMD")

    width, height = page.rect.width, page.rect.height
    if not all(math.isfinite(v) and v > 0 for v in (width, height)):
        raise OCRProcessingError("Invalid page dimensions for OCR")
    # Leave room for renderer rounding; limit both total pixels and each side.
    scale = min(DPI / 72, MAX_SIDE / width, MAX_SIDE / height,
                math.sqrt(MAX_PIXELS / width / height)) * 0.99
    try:
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale),
                              colorspace=pymupdf.csGRAY, alpha=False)
        if pix.width * pix.height > MAX_PIXELS or max(pix.width, pix.height) > MAX_SIDE:
            raise OCRProcessingError("Rendered page exceeds OCR pixel limit")
        gray = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
        # Already grayscale: Otsu only, no resizing, denoising or deskew in v1.
        _, pixels = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        ok, png = cv2.imencode(".png", pixels)
        if not ok:
            raise OCRProcessingError("Could not prepare OCR image")
        with tempfile.TemporaryDirectory(prefix="clearclause-ocr-") as tmp:
            image = Path(tmp) / "page.png"
            image.write_bytes(png.tobytes())
            result = subprocess.run(
                [str(executable), str(image), "stdout", "-l", "eng", "--psm", "3"],
                capture_output=True, timeout=OCR_TIMEOUT_SECONDS, check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        if result.returncode:
            if b"Error opening data file" in result.stderr or b"Failed loading language" in result.stderr:
                raise OCRUnavailableError("Tesseract English language data is unavailable")
            raise OCRProcessingError("Tesseract could not recognize this page")
        return result.stdout.decode("utf-8", errors="replace").strip()
    except (OCRUnavailableError, OCRProcessingError):
        raise
    except FileNotFoundError:
        raise OCRUnavailableError("Tesseract executable or a required local file is unavailable") from None
    except subprocess.TimeoutExpired:
        raise OCRProcessingError("Tesseract exceeded the 15-second page deadline") from None
    except (OSError, RuntimeError, ValueError, cv2.error):
        raise OCRProcessingError("Could not render or process this page for OCR") from None
