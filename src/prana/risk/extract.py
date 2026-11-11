# ruff: noqa: E702
"""Read the values the risk model uses out of one uploaded document.

Supported: PDF and Word documents that contain text, plain text, CSV, and Excel workbooks (including the project's 11-sheet format).
Not supported: photographs and scans of paper (no text layer). That needs OCR, which is not installed, and the answer says so rather than guessing.

Nothing is guessed. A value is kept only when the document states it next to a name we recognise, in a plausible range, and every kept value
carries the line it was read from so the person can check it. Units are converted (mmol/L to mg/dL, HbA1c mmol/mol to %).
"""
from __future__ import annotations

import io
import re
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from prana.risk import extract_ai, mask, ocr
from prana.risk.params import PARAMS, group, plausible

MAX_BYTES = 10 * 1024 * 1024
MAX_UNZIPPED = 80 * 1024 * 1024
MAX_PDF_PAGES = 40
SUPPORTED = (".pdf", ".docx", ".txt", ".md", ".csv", ".xlsx") + ocr.IMAGE_TYPES

NUM = r"(\d[\d,]*(?:\.\d+)?)"
# parameter -> names it goes by in reports
ALIASES: dict[str, str] = {
    "fasting_glucose": r"fasting\s+(?:blood\s+)?(?:glucose|sugar)|fasting\s+plasma\s+glucose|\bFBG\b|\bFBS\b|\bFPG\b|glucose\s*[\(,]?\s*fasting\)?",
    "hba1c": r"hba1c|hb\s*a1c|\ba1c\b|glyc(?:at|osyl)ed\s+h(?:a)?emoglobin",
    "ldl": r"\bLDL(?:[\s\-]*C(?:holesterol)?|\s+cholesterol)?\b|low[\s\-]density\s+lipoprotein",
    "hdl": r"(?<!non[\s\-])\bHDL(?:[\s\-]*C(?:holesterol)?|\s+cholesterol)?\b|high[\s\-]density\s+lipoprotein",
    "total_chol": r"total\s+cholesterol|cholesterol[,\s]+total|\bT\.?\s*chol\b",
    "triglycerides": r"triglycerides?|\bTRIG\b|\bTG\b",
    "bmi": r"\bBMI\b|body\s+mass\s+index",
    "resting_hr": r"resting\s+heart\s+rate|resting\s+pulse|heart\s+rate|\bpulse\b|\bresting\s+HR\b|\bHR\b",
    "steps": r"(?:daily\s+|average\s+)?steps(?:\s+per\s+day)?",
    "active_minutes": r"active\s+minutes(?:\s+per\s+day)?",
    "sleep_hours": r"sleep(?:\s+hours|\s+duration)?",
    "alcohol": r"alcohol(?:\s+intake|\s+consumption)?",
    "exercise_sessions": r"exercise(?:\s+sessions?)?",
    "testosterone": r"(?<!free\s)(?:total\s+)?testosterone(?:[,\s]+total)?",
    "lh": r"\bLH\b(?!\s*[:/]\s*FSH)|luteini[sz]ing\s+hormone",
    "fsh": r"(?<![:/])\bFSH\b|follicle[\s\-]stimulating\s+hormone",
    "lh_fsh_ratio": r"\bLH\s*[:/]\s*FSH(?:\s+ratio)?|LH\s+to\s+FSH(?:\s+ratio)?",
    "tsh": r"\bTSH\b|thyroid[\s\-]stimulating\s+hormone",
    "vitamin_d": r"(?:25[\s\-]?(?:\(?OH\)?|hydroxy)\s*)?vitamin\s*D(?>(?:[,\s]*\(?25[\s\-]?(?:OH|hydroxy)\)?)?)",
    "egfr": r"\beGFR\b|estimated\s+GFR|glomerular\s+filtration\s+rate",
    "fasting_insulin": r"fasting\s+insulin|insulin[,\s]+fasting",
}
BP = re.compile(r"(?i)(?:blood\s*pressure|\bBP\b)[^0-9\n]{0,25}(\d{2,3})\s*/\s*(\d{2,3})")
AGE = re.compile(r"(?i)\bage\b[^0-9\n]{0,15}(\d{1,3})(?!\d)")
DOB = re.compile(r"(?i)(?:date\s+of\s+birth|\bDOB\b)[^0-9\n]{0,10}(\d{4}-\d{2}-\d{2})")
SEX = re.compile(r"(?i)\b(?:sex|gender)\b[^A-Za-z\n]{0,8}(male|female|man|woman|M|F)\b")
HEIGHT = re.compile(r"(?i)(?:height|stands?)[^0-9\n]{0,12}(\d+(?:[.,]\d+)?)\s*(cm|m)\b|(\d+(?:[.,]\d+)?)\s*(cm|m)\s+tall")
WEIGHT = re.compile(r"(?i)(?:weight|weighs|weighing)[^0-9\n]{0,12}(\d+(?:[.,]\d+)?)\s*(kg|lbs?)\b")
SMOKE = re.compile(r"(?i)\b(non[\s\-]?smoker|never\s+smok\w*|ex[\s\-]?smoker|former\s+smoker|quit\s+smoking|current\s+smoker|smoker|smoking)\b[^A-Za-z\n]{0,12}(never|former|current|yes|no|none)?")
FAMILY_LINE = re.compile(r"(?i)family\s+history|\b(?:mother|father|parent|sibling|brother|sister)s?\b")
FAMILY_NONE = re.compile(r"(?i)no\s+(?:significant\s+|major\s+)?family\s+history")
FAMILY_KEYS = {"fh_cardio": r"heart|cardio|coronary|stroke", "fh_htn": r"hypertens|high\s+blood\s+pressure", "fh_diabetes": r"diabet"}
DATE_ISO = re.compile(r"\b(20\d{2}|19\d{2})-(\d{2})-(\d{2})\b")
DATE_TXT = re.compile(r"(?i)\b(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s+(20\d{2})\b")
DATE_TXT2 = re.compile(r"(?i)\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2}),?\s+(20\d{2})\b")
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
RANGE_NOTE = re.compile(r"\([^)]*\d[^)]*\)")      # a bracket holding digits: a reference range, a target or a unit note
COMPILED = {k: re.compile(rf"(?:{v})[^0-9\n]{{0,30}}?{NUM}[\s|:,;]*(%|mg/dl|mmol/l|mmol/mol|bpm|kg/m2|kg/m²|ng/dl|nmol/l|ng/ml|miu/ml|miu/l|iu/l|ml/min|µiu/ml|uiu/ml)?", re.I) for k, v in ALIASES.items()}
COMPILED_LOOSE = {k: re.compile(rf"(?:{v.replace(chr(92) + 's+', chr(92) + 's*')})[^0-9\n]{{0,30}}?{NUM}[\s|:,;]*(%|mg/dl|mmol/l|mmol/mol|bpm|kg/m2|kg/m²|ng/dl|nmol/l|ng/ml|miu/ml|miu/l|iu/l|ml/min|µiu/ml|uiu/ml)?", re.I) for k, v in ALIASES.items()}   # for OCR text, which drops spaces


@dataclass
class Extraction:
    observations: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    kind: str = ""
    error: str | None = None
    text: str = ""            # the text the values were read from, kept so the person can see what we saw
    via_ocr: bool = False     # read from a photo or a scan: less exact, so every value is marked for checking


def _num(s: str) -> float:
    if re.fullmatch(r"\d+,\d{1,2}", s):        # a comma followed by one or two digits is a decimal comma (6,1); three digits is a thousands separator (12,500)
        return float(s.replace(",", "."))
    return float(s.replace(",", ""))


def find_date(text: str) -> date | None:
    for m in DATE_ISO.finditer(text):
        try:
            d = date(int(m[1]), int(m[2]), int(m[3]))
            if d <= date.today():
                return d
        except ValueError:
            continue
    for rx, order in ((DATE_TXT, "dmy"), (DATE_TXT2, "mdy")):
        for m in rx.finditer(text):
            try:
                day, mon = (int(m[1]), MONTHS[m[2][:3].lower()]) if order == "dmy" else (int(m[2]), MONTHS[m[1][:3].lower()])
                d = date(int(m[3]), mon, day)
                if d <= date.today():
                    return d
            except (ValueError, KeyError):
                continue
    return None


def _convert(key: str, v: float, unit: str | None) -> float:
    u = (unit or "").lower()
    if "mmol/mol" in u and key == "hba1c":
        return round(v * 0.09148 + 2.152, 1)
    if "mmol/l" in u:
        if key == "fasting_glucose":
            return round(v * 18.016, 1)
        if key in ("ldl", "hdl", "total_chol"):
            return round(v * 38.67, 1)
        if key == "triglycerides":
            return round(v * 88.57, 1)
    if "nmol/l" in u:
        if key == "testosterone":
            return round(v * 28.84, 1)               # nmol/L to ng/dL
        if key == "vitamin_d":
            return round(v / 2.496, 1)               # nmol/L to ng/mL
    return v


UNIT_LINE = re.compile(r"(?i)^(%|mg/dl|mmol/l|mmol/mol|bpm|mmhg|kg/m2|kg/m²|steps|h|hours|ng/dl|nmol/l|ng/ml|miu/ml|miu/l|iu/l|ml/min|µiu/ml|uiu/ml)$")
NAME_NUMBER = re.compile(r"(?i)\(?25[\s\-]?(?:OH|hydroxy)\)?")      # the 25 in "Vitamin D (25-OH)" belongs to the test's name, it is not a result
VALUE_LINE = re.compile(r"^\d{1,4}(?:[.,]\d+)?(?:\s*/\s*\d{2,3})?$")


def stitch(text: str) -> str:
    """PDF tables come out one cell per line (name, value, unit, reference). Put a name, its value and its unit back on one line."""
    lines, out, i = [ln.strip() for ln in text.splitlines()], [], 0
    while i < len(lines):
        ln = lines[i]
        if ln and len(ln) <= 48 and not re.search(r"(?<![A-Za-z])\d", NAME_NUMBER.sub("", ln)) and i + 1 < len(lines) and VALUE_LINE.match(lines[i + 1]):
            ln = f"{ln} {lines[i + 1]}"
            i += 1
            if i + 1 < len(lines) and UNIT_LINE.match(lines[i + 1]):
                ln += f" {lines[i + 1]}"
                i += 1
        out.append(ln)
        i += 1
    return "\n".join(out)


def from_text(text: str, default_date: date | None = None, loose: bool = False) -> Extraction:
    """Values from free text or from rows turned into text."""
    text = stitch(text)
    ex = Extraction()
    seen: dict[str, dict] = {}
    no_birth = "\n".join(ln for ln in text.splitlines() if not re.search(r"(?i)birth|\bDOB\b", ln))      # a birth date is not the date of the readings
    doc_date = find_date(no_birth) or default_date

    def add(key: str, value: float, unit: str, line: str, on: date | None):
        if key in seen:                       # the first mention in a report is the result; later ones are usually ranges or history
            return
        if not plausible(key, value):
            ex.notes.append(f"Ignored {PARAMS[key][0]} = {value:g}: outside the range a real reading can take.")
            return
        seen[key] = {"param": key, "value": float(value), "unit": PARAMS[key][1], "observed_on": on or doc_date, "source_text": line.strip()[:160]}

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        line_date = None if re.search(r"(?i)birth|DOB", line) else find_date(line)
        on = line_date or doc_date
        m = BP.search(line)
        if m:
            add("sbp", float(m[1]), "mmHg", line, on); add("dbp", float(m[2]), "mmHg", line, on)
        bare = RANGE_NOTE.sub(" ", line)             # "Fasting glucose (70-99 mg/dL) 131": the usual range is not the result, so look past it
        for key, rx in (COMPILED_LOOSE if loose else COMPILED).items():
            first_bad = None
            for where in ((bare, line) if bare != line else (line,)):          # (not `text`: that is the whole document)
                m = rx.search(where)
                if not m:
                    continue
                if key == "sleep_hours" and not re.search(r"(?i)h(ou)?rs?|hours", line):
                    continue
                if key == "exercise_sessions" and not re.search(r"(?i)sessions?|times|per\s+week|/\s*w(ee)?k", line):
                    continue                     # "exercise 30 minutes daily" is not a count of sessions
                v = _convert(key, _num(m[1]), m[2])
                if not plausible(key, v):
                    first_bad = first_bad or v   # maybe the number after the bracket is the real one: try the whole line before giving up
                    continue
                add(key, v, "", line, on)
                first_bad = None
                break
            if first_bad is not None:
                add(key, first_bad, "", line, on)        # nothing usable: this records the "ignored, impossible value" note
        m = AGE.search(line)
        if m:
            if seen.get("age", {}).get("derived"):
                del seen["age"]                       # an age the document states outright beats one worked out from a birth date on an earlier line
            add("age", float(m[1]), "years", line, on)
        m = DOB.search(line)
        if m and "age" not in seen:
            try:
                b = datetime.strptime(m[1], "%Y-%m-%d").date()
                add("age", float((date.today() - b).days // 365), "years", line, on)
                if "age" in seen:
                    seen["age"]["derived"] = True
            except ValueError:
                pass
        m = SEX.search(line)
        if m:
            add("sex_male", 1.0 if m[1].lower() in ("male", "man", "m") else 0.0, "", line, on)
        m = SMOKE.search(line)
        if m:
            word = (m[1] + " " + (m[2] or "")).lower()
            level = 0 if re.search(r"non[\s\-]?smoker|never|\bno\b|none", word) else 1 if re.search(r"ex[\s\-]?smoker|former|quit", word) else 2
            add("smoking", float(level), "", line, on)
        if FAMILY_NONE.search(line):
            for k in FAMILY_KEYS:
                add(k, 0.0, "", line, on)
        elif FAMILY_LINE.search(line):
            for k, words in FAMILY_KEYS.items():
                if re.search(words, line, re.I):
                    add(k, 1.0, "", line, on)
    if "lh_fsh_ratio" not in seen and "lh" in seen and "fsh" in seen and seen["fsh"]["value"] > 0:      # the ratio a PCOS check asks for, worked out from the two results
        add("lh_fsh_ratio", round(seen["lh"]["value"] / seen["fsh"]["value"], 2), "ratio", f"LH {seen['lh']['value']:g} / FSH {seen['fsh']['value']:g}", doc_date)
    h, w = HEIGHT.search(text), WEIGHT.search(text)
    if "bmi" not in seen and h and w:
        h_val, h_unit = (h[1], h[2]) if h[1] else (h[3], h[4])
        hm = _num(h_val.replace(".", ",") if "," in h_val else h_val) / (100 if h_unit.lower() == "cm" else 1)
        kg = _num(w[1]) * (0.4536 if w[2].lower().startswith("lb") else 1)
        if hm > 0:
            add("bmi", round(kg / hm ** 2, 1), "kg/m²", f"height {h[0]}, weight {w[0]}", doc_date)
    ex.observations = list(seen.values())
    return ex


# ---------------------------------------------------------------------------------------------- readers
def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    r = PdfReader(io.BytesIO(data))
    if len(r.pages) > MAX_PDF_PAGES:
        raise ValueError(f"The PDF has {len(r.pages)} pages. Please upload up to {MAX_PDF_PAGES}.")
    return "\n".join((p.extract_text() or "") for p in r.pages)


def _docx_text(data: bytes) -> str:
    import docx
    d = docx.Document(io.BytesIO(data))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(parts)


def _check_zip(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                raise ValueError("This file expands to far more than expected, so it was not opened.")
    except zipfile.BadZipFile as e:
        raise ValueError("This file is not a valid Word or Excel document.") from e


HEADER_ALIAS = {k: re.compile(rf"(?i)^(?:{v})\s*(?:\(.*\))?$") for k, v in {
    **ALIASES, "sbp": r"systolic(?:\s+bp)?(?:\s+blood\s+pressure)?|sbp", "dbp": r"diastolic(?:\s+bp)?(?:\s+blood\s+pressure)?|dbp"}.items()}
LAB_KEYS = {"fasting_glucose", "hba1c", "ldl", "hdl", "total_chol", "triglycerides"}


def _sheet_text_and_columns(df: pd.DataFrame, ex: Extraction, doc_date: date | None) -> str:
    """Rows become text lines (test | result | unit); wide tables of daily readings are read by column."""
    df = df.dropna(how="all").dropna(axis=1, how="all")
    if df.empty:
        return ""
    dates = None
    for c in df.columns:
        if re.search(r"(?i)date", str(c)):
            dates = pd.to_datetime(df[c], errors="coerce")
            break
    for c in df.columns:
        key = next((k for k, rx in HEADER_ALIAS.items() if rx.match(str(c).strip())), None)
        if key is None:
            continue
        s = pd.to_numeric(df[c], errors="coerce")
        ok = s.notna()
        if ok.sum() < 1:
            continue
        if dates is not None and dates.notna().any():
            order = dates[ok].sort_values().index
            s = s.loc[order]
            last_date = dates.loc[order].iloc[-1].date()
        else:
            s, last_date = s[ok], doc_date
        v = float(s.iloc[-1]) if key in LAB_KEYS else float(s.tail(90).mean())
        if plausible(key, v):
            ex.observations.append({"param": key, "value": v, "unit": PARAMS[key][1], "observed_on": last_date, "source_text": f"column '{c}' ({int(ok.sum())} readings)"})
    lines = [" | ".join(str(x) for x in row if pd.notna(x)) for row in df.itertuples(index=False, name=None)]
    return "\n".join(lines)


def from_workbook(data: bytes, filename: str) -> Extraction:
    from prana.data.loader import load_workbook
    from prana.risk.features import from_record
    _check_zip(data)
    xl = pd.read_excel(io.BytesIO(data), sheet_name=None, engine="openpyxl", header=0)
    ex = Extraction()
    if {"Patient Profile", "Lab Results"} <= set(xl):         # the project's 11-sheet format
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "upload.xlsx"
            p.write_bytes(data)
            rec = load_workbook(p)
        on = rec.window[1].date() if rec.window and pd.notna(rec.window[1]) else date.today()
        for k, v in from_record(rec).items():
            ex.observations.append({"param": k, "value": float(v), "unit": PARAMS[k][1], "observed_on": on, "source_text": "project workbook (averages and latest lab values)"})
        ex.kind = "workbook"
        ex.text = "Project workbook (11 sheets). The values below are averages of the daily signals and the latest lab results, computed from the whole workbook."
        return ex
    text_parts = []
    for name, df in xl.items():
        text_parts.append(_sheet_text_and_columns(df, ex, None))
    t = from_text("\n".join(text_parts))
    have = {o["param"] for o in ex.observations}
    ex.observations += [o for o in t.observations if o["param"] not in have]
    ex.notes += t.notes
    ex.text = "\n".join(text_parts)
    return ex


def extract(filename: str, data: bytes, use_ai: bool | None = None, expected_sex: str | None = None, names=()) -> Extraction:
    """Read one uploaded document.

    expected_sex ("Male" or "Female", from the person's profile): a document that clearly states the other sex is refused with a message asking for the right file.
    names (the person's registered name): masked, with the other personal details, in the text and source lines that are kept.
    """
    ext = Path(filename).suffix.lower()
    ex = Extraction()
    if ext not in SUPPORTED:
        ex.error = f"This file type ({ext or 'unknown'}) is not supported. Please upload a PDF, Word document, text file, CSV, Excel workbook, or a photo or scan (PNG, JPG, TIFF, BMP, WEBP)."
        return ex
    if len(data) > MAX_BYTES:
        ex.error = "This file is larger than 10 MB."
        return ex
    if len(data) < 20:
        ex.error = "This file is empty."
        return ex
    try:
        if ext == ".pdf":
            if not data.startswith(b"%PDF"):
                raise ValueError("This file is not a real PDF.")
            text = _pdf_text(data)
            if len(text.strip()) < 20:                                   # no real text: a scan or a photo saved as a PDF
                if not ocr.available():
                    ex.error = "This PDF has no readable text (it looks like a scan or photo) and the on-device text reader is not installed. Please upload a text-based PDF or type the values into a text file."
                    return ex
                text = ocr.read_scanned_pdf(data)
                if len(text.strip()) < 20:
                    ex.error = "No text could be read from this scan. Try a sharper, well-lit, upright picture."
                    return ex
                ex = from_text(text, loose=True)
                ex.text = text
                ex.via_ocr = True
            else:
                ex = from_text(text)
                ex.text = text
        elif ext in ocr.IMAGE_TYPES:
            if not ocr.available():
                ex.error = "Photos and scans need the on-device text reader, which is not installed (pip install rapidocr-onnxruntime pypdfium2). Please upload a text-based document instead."
                return ex
            text = ocr.read_image(data)
            if len(text.strip()) < 10:
                ex.error = "No text could be read from this picture. Try a sharper, well-lit, upright photo of the whole page."
                return ex
            ex = from_text(text, loose=True)
            ex.text = text
            ex.via_ocr = True
        elif ext == ".docx":
            _check_zip(data)
            text = _docx_text(data)
            ex = from_text(text)
            ex.text = text
        elif ext in (".txt", ".md"):
            text = data.decode("utf-8", "ignore")
            ex = from_text(text)
            ex.text = text
        elif ext == ".csv":
            df = pd.read_csv(io.BytesIO(data), nrows=20000, on_bad_lines="skip")
            ex = Extraction()
            text = _sheet_text_and_columns(df, ex, None)
            t = from_text(text)
            have = {o["param"] for o in ex.observations}
            ex.observations += [o for o in t.observations if o["param"] not in have]
            ex.notes += t.notes
            ex.text = text
        elif ext == ".xlsx":
            ex = from_workbook(data, filename)
    except ValueError as e:
        ex.error = str(e)
        return ex
    except Exception:
        ex.error = "This file could not be read. It may be damaged or password-protected."
        return ex
    if ex.via_ocr:
        for o in ex.observations:
            o["by_ocr"] = True
        if ex.observations:
            ex.notes.append("This was read from a picture, so it can contain mistakes. Every value is marked “read from an image”: please check each one.")
    wrong_sex = mask.sex_mismatch(expected_sex, ex.text, ex.observations)       # checked on the original text, before anything is masked or sent to a model
    if wrong_sex:
        ex.error = wrong_sex
        return ex
    if use_ai is None:
        use_ai = extract_ai.enabled()
    if use_ai and ex.text:                      # the optional second reader: it only ever adds values it can prove are on a line of the document
        extra, note = extract_ai.second_pass(ex.text, {o["param"] for o in ex.observations})
        ex.observations += extra
        if note:
            ex.notes.append(note)
    if not ex.observations:
        ex.error = "We could not find any of the values we use (blood pressure, glucose, HbA1c, cholesterol, BMI, age and similar). Check that the document states them as text next to their names."
        return ex
    if not ex.kind:
        groups = []
        for o in ex.observations:
            g = group(o["param"])
            if g not in groups:
                groups.append(g)
        ex.kind = ", ".join(groups[:2])[:32]
    for o in ex.observations:
        o["observed_on"] = o.get("observed_on") or date.today()
    ex.text = mask.mask_text(ex.text[:200_000], names)                  # names, birth dates, addresses, phones, emails and IDs are not kept
    mask.mask_observations(ex.observations, names)
    return ex
