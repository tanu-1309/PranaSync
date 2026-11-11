"""Photos and scanned PDFs are read on this computer by OCR, and every value they give is marked for checking."""
import io

import pytest

from prana.risk import extract, ocr, review

pytestmark = pytest.mark.skipif(not ocr.available(), reason="the on-device text reader is not installed (pip install rapidocr-onnxruntime pypdfium2)")
LINES = ["Report date: 12 September 2026", "Patient: Ravi Kumar   Sex: Male   Age: 58 years", "Fasting glucose        148 mg/dL      (70-99)", "HbA1c                  7.1 %          (4.0-5.6)",
         "LDL cholesterol        162 mg/dL      (< 100)", "Total cholesterol      245 mg/dL      (< 200)", "Blood pressure: 152/94 mmHg"]


def picture(quality=None):
    from PIL import Image, ImageDraw, ImageFont
    font = None
    for name in ("consola.ttf", "DejaVuSansMono.ttf", "cour.ttf", "arial.ttf"):
        try:
            font = ImageFont.truetype(name, 26)
            break
        except OSError:
            continue
    font = font or ImageFont.load_default(size=26)
    im = Image.new("RGB", (1100, 60 + 44 * len(LINES)), "white")
    d = ImageDraw.Draw(im)
    for i, ln in enumerate(LINES):
        d.text((30, 30 + 44 * i), ln, fill=(30, 30, 30), font=font)
    return im.rotate(1.2, expand=True, fillcolor="white")


def values(ex):
    return {o["param"]: o["value"] for o in ex.observations}


def test_a_photo_is_read_and_every_value_is_marked_as_read_from_an_image():
    buf = io.BytesIO()
    picture().save(buf, "PNG")
    ex = extract.extract("report.png", buf.getvalue(), use_ai=False)
    v = values(ex)
    assert not ex.error and v["fasting_glucose"] == 148 and v["hba1c"] == 7.1 and v["ldl"] == 162 and v["total_chol"] == 245 and v["sbp"] == 152 and v["age"] == 58
    assert ex.observations and all(o.get("by_ocr") for o in ex.observations) and any("read from a picture" in n for n in ex.notes) and "148 mg/dL" in ex.text
    assert all(e["read_by"] == "image" for e in review.new_document("p", "d", "report.png", 1, "x" * 64, ".png", "k", ex.observations, ex.notes, ex.text)["values"])


def test_a_compressed_photo_and_a_picture_only_pdf_are_read_too():
    jpg = io.BytesIO()
    picture().save(jpg, "JPEG", quality=65)
    assert values(extract.extract("report.jpg", jpg.getvalue(), use_ai=False))["fasting_glucose"] == 148
    pdf = io.BytesIO()
    picture().save(pdf, "PDF")
    ex = extract.extract("scan.pdf", pdf.getvalue(), use_ai=False)
    assert not ex.error and values(ex)["hba1c"] == 7.1 and ex.via_ocr


def test_a_picture_with_no_text_or_a_damaged_file_is_refused_with_a_reason():
    from PIL import Image
    blank = io.BytesIO()
    Image.new("RGB", (400, 200), "white").save(blank, "PNG")
    assert "No text could be read" in extract.extract("blank.png", blank.getvalue(), use_ai=False).error
    assert "could not be read as an image" in extract.extract("bad.jpg", b"not really a jpeg at all, just text", use_ai=False).error


def test_ocr_text_that_ran_words_together_still_matches_the_names():
    ex = extract.from_text("Totalcholesterol 245 mg/dL\nLDLcholesterol 162 mg/dL\nBloodpressure:152/94mmHg\nAge:58years\n", loose=True)
    v = values(ex)
    assert v["total_chol"] == 245 and v["ldl"] == 162 and v["sbp"] == 152 and v["age"] == 58
