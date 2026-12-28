"""Extract text from uploaded thyroid reports (PDF, JPG/JPEG, PNG, DOCX, TXT).

- PDF: PyMuPDF for embedded text; scanned pages are rendered and OCR'd.
- Images: Tesseract OCR via pytesseract.
- DOCX: python-docx (paragraphs and tables).
"""

import io
import re

SUPPORTED_TYPES = ["pdf", "jpg", "jpeg", "png", "docx", "txt"]


def _ocr_image_bytes(image_bytes):
    import pytesseract
    from PIL import Image

    image = Image.open(io.BytesIO(image_bytes))
    return pytesseract.image_to_string(image)


def _extract_pdf(file_bytes):
    import fitz  # PyMuPDF

    text_parts = []
    with fitz.open(stream=file_bytes, filetype="pdf") as doc:
        for page in doc:
            page_text = page.get_text().strip()
            if len(page_text) < 20:  # likely scanned: fall back to OCR
                pix = page.get_pixmap(dpi=250)
                page_text = _ocr_image_bytes(pix.tobytes("png"))
            text_parts.append(page_text)
    return "\n".join(text_parts)


def _extract_docx(file_bytes):
    from docx import Document

    doc = Document(io.BytesIO(file_bytes))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text.strip() for cell in row.cells))
    return "\n".join(parts)


def extract_text(filename, file_bytes):
    """Return the raw text of an uploaded report."""
    ext = filename.rsplit(".", 1)[-1].lower()
    if ext == "pdf":
        return _extract_pdf(file_bytes)
    if ext in ("jpg", "jpeg", "png"):
        return _ocr_image_bytes(file_bytes)
    if ext == "docx":
        return _extract_docx(file_bytes)
    if ext == "txt":
        return file_bytes.decode("utf-8", errors="ignore")
    raise ValueError(f"Unsupported file type: .{ext}")


# ---------- lab value parsing ----------

# Each entry: (display name, regex patterns that identify the test)
TEST_PATTERNS = {
    "TSH": [r"\bTSH\b(?!\s*receptor)", r"thyroid[\s-]*stimulating hormone"],
    "Free T4": [r"free\s*t4\b", r"\bft4\b", r"free thyroxine"],
    "Total T4": [r"(?<!free\s)\bt4\b(?!\s*(?:free|ft4))", r"thyroxine"],
    "Free T3": [r"free\s*t3\b", r"\bft3\b", r"free triiodothyronine"],
    "Total T3": [r"(?<!free\s)\bt3\b(?!\s*(?:free|ft3))", r"triiodothyronine"],
    "Anti-TPO Antibodies": [r"anti[\s-]*tpo", r"thyroid peroxidase", r"\bTPO\b"],
    "Anti-Thyroglobulin": [r"anti[\s-]*thyroglobulin", r"\bTg\s*antibod"],
}

NUMBER = r"(-?\d+(?:\.\d+)?)"
REF_RANGE = r"(\d+(?:\.\d+)?)\s*(?:-|–|to)\s*(\d+(?:\.\d+)?)"


def parse_lab_values(text):
    """Find test values, units and reference ranges in report text.

    Returns a list of dicts: name, value, unit, ref_low, ref_high (None if absent).
    """
    results = []
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for test_name, patterns in TEST_PATTERNS.items():
        for line in lines:
            if not any(re.search(p, line, re.I) for p in patterns):
                continue
            if test_name.startswith("Total") and re.search(r"\bfree\b", line, re.I):
                continue  # a "Free" line belongs to the Free T3/T4 entry
            # Remove the test name so its own digits (e.g. "T4") are not read as values
            cleaned = line
            for p in patterns:
                cleaned = re.sub(p, " ", cleaned, flags=re.I)
            value_match = re.search(NUMBER, cleaned)
            if not value_match:
                continue
            value = float(value_match.group(1))
            rest = cleaned[value_match.end():]
            ref = re.search(REF_RANGE, rest)
            unit_match = re.search(
                r"(mIU/L|µIU/mL|uIU/mL|mIU/mL|ng/dL|pg/mL|ng/mL|pmol/L|IU/mL|U/mL|%)",
                line,
                re.I,
            )
            results.append(
                {
                    "name": test_name,
                    "value": value,
                    "unit": unit_match.group(1) if unit_match else "",
                    "ref_low": float(ref.group(1)) if ref else None,
                    "ref_high": float(ref.group(2)) if ref else None,
                    "raw_line": line,
                }
            )
            break  # first matching line per test
    return results


def find_patient_hints(text):
    """Best-effort detection of report date and patient name (shown for confirmation only)."""
    hints = {}
    m = re.search(r"(?:patient name|name)\s*[:\-]\s*([A-Za-z][A-Za-z .'-]{1,50})", text, re.I)
    if m:
        hints["name"] = m.group(1).strip()
    m = re.search(r"(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})", text)
    if m:
        hints["date"] = m.group(1)
    return hints
