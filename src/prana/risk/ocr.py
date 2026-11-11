"""Reading text from photos and scanned pages, on this computer (RapidOCR with ONNX Runtime). Nothing leaves the machine.

OCR is less exact than reading real text, so every value that comes from it is marked "read from an image" and the person is asked to check it on the review page.
It is optional: when the libraries are not installed, images and scanned PDFs are refused with a clear message, as before.
"""
from __future__ import annotations

import io
import threading
from statistics import median

IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp")
MAX_PIXELS = 25_000_000
MAX_SCAN_PAGES = 6
_engine = None
_lock = threading.Lock()


def available() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def _ocr():
    global _engine
    with _lock:
        if _engine is None:
            from rapidocr_onnxruntime import RapidOCR
            _engine = RapidOCR()
        return _engine


def _rows(boxes) -> str:
    """OCR returns pieces of text with positions. Put the pieces that sit on the same line back together, left to right, and the lines top to bottom."""
    items = []
    for box, text, conf in boxes:
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        items.append({"y": (min(ys) + max(ys)) / 2, "h": max(ys) - min(ys), "x": min(xs), "t": str(text).strip(), "c": float(conf)})
    items = [i for i in items if i["t"] and i["c"] >= 0.3]
    if not items:
        return ""
    tol = max(6.0, 0.55 * median(i["h"] for i in items))
    items.sort(key=lambda i: (i["y"], i["x"]))
    lines, cur = [], [items[0]]
    for it in items[1:]:
        if abs(it["y"] - sum(c["y"] for c in cur) / len(cur)) <= tol:
            cur.append(it)
        else:
            lines.append(cur)
            cur = [it]
    lines.append(cur)
    return "\n".join("  ".join(i["t"] for i in sorted(row, key=lambda i: i["x"])) for row in lines)


def image_text(img) -> str:
    import numpy as np
    arr = np.asarray(img.convert("RGB"))
    boxes, _ = _ocr()(arr)
    return _rows(boxes or [])


def read_image(data: bytes) -> str:
    """Text from a photo or a scan. Raises ValueError with a sentence a person can act on."""
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception as e:
        raise ValueError("This file could not be read as an image. It may be damaged.") from e
    if im.width * im.height > MAX_PIXELS:
        raise ValueError("This image is very large. Please take a smaller photo or scan at a lower resolution.")
    return image_text(im)


def read_scanned_pdf(data: bytes) -> str:
    """Text from a PDF made of page images: each page is drawn and read. Only the first pages are read."""
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(data)
    out = []
    for i in range(min(len(pdf), MAX_SCAN_PAGES)):
        out.append(image_text(pdf[i].render(scale=2.2).to_pil()))
    return "\n".join(out)
