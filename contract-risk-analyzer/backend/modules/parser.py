"""
parser.py — Document Parser Module
Contract Risk Analyzer System
backend/modules/parser.py

Supports:
  - Digital PDFs (text-layer extraction via pdfminer)
  - Scanned PDFs (OCR via pytesseract + pdf2image)
  - Mixed PDFs (digital pages use the text layer; thin image-only pages are OCR'd)
  - DOCX files (python-docx)

Output format is unchanged ([PAGE:N] / [HEADING:N] markers), so the segmenter,
rules and report keep working. New: an "ocr" dict with per-page OCR confidence.

Settings (all optional, read from backend/.env):
  TESSERACT_PATH     path to tesseract (default: found on PATH, else the Windows install path)
  POPPLER_PATH       folder with pdftoppm (not needed on Linux if poppler-utils is installed)
  PARSER_MODE        "smart" (default) or "legacy" (old behavior: whole-document OCR only)
  OCR_CONFIDENCE     1/0  record OCR confidence (costs one extra OCR pass per page)
  OCR_CLEAN          1/0  drop lines that are pure scan noise
  OCR_DPI, OCR_LANG, OCR_LOW_CONF, PAGE_MIN_CHARS, OCR_FALLBACK_THRESHOLD
"""

import io
import logging
import os
import re
import shutil

from dotenv import load_dotenv
from pdfminer.high_level import extract_pages
from pdfminer.layout import LTFigure, LTImage, LTTextContainer, LTTextLine
from docx import Document

# Load backend/.env before the settings below are read
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _env_flag(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() not in ("0", "false", "no", "off")


PARSER_MODE = os.environ.get("PARSER_MODE", "smart").strip().lower()
LEGACY      = PARSER_MODE == "legacy"

TESSERACT_PATH = (
    os.environ.get("TESSERACT_PATH")
    or shutil.which("tesseract")
    or r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)
POPPLER_PATH = os.environ.get("POPPLER_PATH") or None

# Whole-document check: below this many characters the PDF is treated as scanned
OCR_FALLBACK_THRESHOLD = _env_int("OCR_FALLBACK_THRESHOLD", 50)
# Mixed PDFs: a page with fewer characters than this AND an image gets OCR'd
PAGE_MIN_CHARS = _env_int("PAGE_MIN_CHARS", 40)

OCR_DPI      = _env_int("OCR_DPI", 300)
OCR_LANG     = os.environ.get("OCR_LANG", "eng")
OCR_LOW_CONF = _env_int("OCR_LOW_CONF", 60)

OCR_MIXED_PAGES = not LEGACY
OCR_CONFIDENCE  = _env_flag("OCR_CONFIDENCE", True) and not LEGACY
OCR_CLEAN       = _env_flag("OCR_CLEAN", True) and not LEGACY


# ---------------------------------------------------------------------------
# OCR setup
# ---------------------------------------------------------------------------

def _setup_tesseract() -> bool:
    """Point pytesseract at the configured Tesseract. Returns False if not found."""
    try:
        import pytesseract
    except ImportError:
        logger.warning("pytesseract not installed. OCR unavailable.")
        return False

    if os.path.exists(TESSERACT_PATH):
        pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH
        return True

    logger.warning(
        f"Tesseract not found at '{TESSERACT_PATH}'. Set TESSERACT_PATH in backend/.env "
        "(Windows installer: https://github.com/UB-Mannheim/tesseract/wiki, "
        "Linux: apt install tesseract-ocr)."
    )
    return False


def _load_ocr():
    """Import the OCR libraries and check Tesseract. Raises RuntimeError with a clear message."""
    try:
        import pytesseract
        from pdf2image import convert_from_bytes, pdfinfo_from_bytes
    except ImportError as e:
        raise RuntimeError(
            f"OCR dependencies not installed: {e}. "
            "Run: pip install pytesseract pdf2image pillow"
        )
    if not _setup_tesseract():
        raise RuntimeError(
            f"Tesseract was not found at '{TESSERACT_PATH}'. "
            "Set TESSERACT_PATH in backend/.env."
        )
    return pytesseract, convert_from_bytes, pdfinfo_from_bytes


# ---------------------------------------------------------------------------
# OCR text cleanup (conservative: only pure-symbol scan noise)
# ---------------------------------------------------------------------------

_WORDISH     = re.compile(r"[A-Za-z0-9]{3,}")
_MARKER_LINE = re.compile(r"^\(?[A-Za-z0-9]{1,4}[.)]?$")      # (a)  iv.  14  — list markers stay


def _clean_ocr_text(text: str) -> str:
    """
    Drop short lines that contain no real word and are not list markers
    (stamp and signature fragments like '. 3' or '\\ 4 ''). Never touches normal lines.
    """
    kept = []
    for line in text.splitlines():
        s = line.strip()
        if s and len(s) <= 12 and not _WORDISH.search(s) and not _MARKER_LINE.match(s):
            continue
        kept.append(line)
    return "\n".join(kept).strip()


# ---------------------------------------------------------------------------
# PDF — digital text layer (pdfminer), page by page
# ---------------------------------------------------------------------------

def _page_fragments(layout) -> list:
    frags = []
    for el in layout:
        if isinstance(el, LTTextContainer):
            for ln in el:
                if isinstance(ln, LTTextLine):
                    t = re.sub(r"\s+", " ", ln.get_text()).strip()
                    if t:
                        frags.append({
                            "y": (ln.y0 + ln.y1) / 2, "x0": ln.x0, "x1": ln.x1,
                            "h": max(ln.height, 1.0), "t": t,
                        })
    return frags


def _find_gutter(frags: list, width: float):
    """x position of a clear empty gap down the page (two-column layout), or None."""
    if len(frags) < 16:
        return None
    best = None
    x = width * 0.35
    while x <= width * 0.65:
        left  = sum(1 for f in frags if f["x1"] <= x)
        right = sum(1 for f in frags if f["x0"] >= x)
        if len(frags) - left - right == 0 and left >= 8 and right >= 8:
            score = min(left, right)
            if best is None or score > best[0]:
                best = (score, x)
        x += 2
    return best[1] if best else None


def _rows_to_lines(frags: list) -> list:
    """Group text pieces that sit on the same visual line (e.g. '3.2' + its paragraph)."""
    frags = sorted(frags, key=lambda f: (-f["y"], f["x0"]))
    rows = []
    for f in frags:
        if rows and abs(rows[-1]["y"] - f["y"]) <= max(3.0, f["h"] * 0.4):
            rows[-1]["items"].append(f)
        else:
            rows.append({"y": f["y"], "items": [f]})
    lines = []
    for r in rows:
        r["items"].sort(key=lambda f: f["x0"])
        lines.append(" ".join(i["t"] for i in r["items"]))
    return lines


def _page_text_columns(layout) -> str:
    """Page text in true reading order: left column top to bottom, then right column."""
    frags  = _page_fragments(layout)
    gutter = _find_gutter(frags, layout.width)
    if gutter is None:
        return "\n".join(_rows_to_lines(frags))
    left  = [f for f in frags if f["x1"] <= gutter]
    right = [f for f in frags if f["x0"] >= gutter]
    return "\n".join(_rows_to_lines(left) + _rows_to_lines(right))


def _read_digital_pages(file_bytes: bytes) -> tuple:
    """
    Returns (pages, ok).
      pages : {page_number: {"text": str, "has_image": bool}} — includes empty pages
      ok    : False if pdfminer failed part-way
    """
    pages = {}
    try:
        for page_num, layout in enumerate(extract_pages(io.BytesIO(file_bytes)), start=1):
            if LEGACY:
                text = "".join(
                    el.get_text() for el in layout if isinstance(el, LTTextContainer)
                ).strip()
            else:
                text = _page_text_columns(layout).strip()
            has_image = any(isinstance(el, (LTFigure, LTImage)) for el in layout)
            pages[page_num] = {"text": text, "has_image": has_image}
    except Exception as e:
        logger.warning(f"pdfminer extraction error: {e}")
        return pages, False
    return pages, True


# ---------------------------------------------------------------------------
# PDF — OCR (pytesseract + pdf2image), one page at a time to keep memory low
# ---------------------------------------------------------------------------

def _poppler_page_count(file_bytes: bytes) -> int:
    _, _, pdfinfo_from_bytes = _load_ocr()
    try:
        return int(pdfinfo_from_bytes(file_bytes, poppler_path=POPPLER_PATH)["Pages"])
    except Exception as e:
        raise RuntimeError(
            f"Could not read the PDF page count: {e}. "
            "Make sure Poppler is installed and POPPLER_PATH is set in backend/.env "
            "(Linux: apt install poppler-utils)."
        )


def _ocr_pages(file_bytes: bytes, page_numbers: list) -> dict:
    """
    OCR the given pages. Returns {page: {"text": str, "confidence": float | None}}.
    Text comes from image_to_string, so it is the same text the old parser produced.
    Confidence (0-100) is the mean word confidence from image_to_data.
    """
    pytesseract, convert_from_bytes, _ = _load_ocr()
    results = {}
    total   = len(page_numbers)

    for done, page_num in enumerate(page_numbers, start=1):
        try:
            images = convert_from_bytes(
                file_bytes, dpi=OCR_DPI,
                first_page=page_num, last_page=page_num,
                poppler_path=POPPLER_PATH,
            )
        except Exception as e:
            raise RuntimeError(
                f"pdf2image failed to convert page {page_num}: {e}. "
                "Make sure Poppler is installed and POPPLER_PATH is set in backend/.env "
                "(Linux: apt install poppler-utils)."
            )
        if not images:
            continue
        image = images[0]

        try:
            text = pytesseract.image_to_string(image, lang=OCR_LANG).strip()
            if OCR_CLEAN:
                text = _clean_ocr_text(text)
        except Exception as e:
            logger.warning(f"OCR failed on page {page_num}: {e}")
            continue

        confidence = None
        if OCR_CONFIDENCE:
            try:
                data = pytesseract.image_to_data(
                    image, lang=OCR_LANG, output_type=pytesseract.Output.DICT
                )
                values = [
                    float(c) for c, w in zip(data["conf"], data["text"])
                    if str(w).strip() and float(c) >= 0
                ]
                confidence = round(sum(values) / len(values), 1) if values else None
            except Exception as e:
                logger.warning(f"OCR confidence unavailable for page {page_num}: {e}")

        results[page_num] = {"text": text, "confidence": confidence}
        logger.info(f"OCR page {done}/{total} complete (page {page_num}, confidence: {confidence})")

    return results


# ---------------------------------------------------------------------------
# Public: PDF parser
# ---------------------------------------------------------------------------

def parse_pdf(file_bytes: bytes) -> dict:
    """
    Parse a PDF — digital, scanned, or mixed.

    Strategy:
      1. Read the text layer page by page with pdfminer.
      2. If the whole document has almost no text, it is scanned: OCR every page.
      3. Otherwise (smart mode) OCR only pages that are nearly empty AND contain an
         image, and use the text layer for all other pages.

    Returns a dict with:
        format, source ("digital" | "ocr" | "mixed"), full_text, pages,
        word_count, char_count, and
        ocr: {used, mode, pages_ocr, pages_digital, mean_confidence,
              page_confidence, low_confidence_pages, low_confidence_threshold}
    """
    digital, ok   = _read_digital_pages(file_bytes)
    digital_chars = sum(len(p["text"]) for p in digital.values())
    scanned       = (not ok) or digital_chars < OCR_FALLBACK_THRESHOLD
    page_numbers  = sorted(digital)

    if scanned:
        logger.info(
            f"pdfminer extracted only {digital_chars} chars "
            f"(threshold: {OCR_FALLBACK_THRESHOLD}) — falling back to OCR."
        )
        logger.info("Scanned PDF detected — running OCR (this may take 10-30 seconds)...")
        ocr_targets = list(page_numbers)
    elif OCR_MIXED_PAGES:
        ocr_targets = [
            n for n in page_numbers
            if len(digital[n]["text"]) < PAGE_MIN_CHARS and digital[n]["has_image"]
        ]
        if ocr_targets:
            logger.info(f"Mixed PDF: running OCR on image-only pages {ocr_targets}")
    else:
        ocr_targets = []

    ocr_results = {}
    ocr_error   = None
    try:
        if scanned and not page_numbers:
            page_numbers = list(range(1, _poppler_page_count(file_bytes) + 1))
            ocr_targets  = list(page_numbers)
        if ocr_targets:
            ocr_results = _ocr_pages(file_bytes, ocr_targets)
    except RuntimeError as e:
        ocr_error = e

    if ocr_error:
        if scanned:
            raise ValueError(f"This appears to be a scanned PDF but OCR failed: {ocr_error}")
        logger.warning(f"OCR failed for some pages; using the text layer only: {ocr_error}")

    # Assemble the final text, keeping the [PAGE:N] format
    full_text, pages_out, ocr_used = "", [], []
    for n in page_numbers:
        if scanned:
            text, src = ocr_results.get(n, {}).get("text", ""), "ocr"
        else:
            o = ocr_results.get(n)
            if o and o["text"]:
                text, src = o["text"], "ocr"
            else:
                text, src = digital[n]["text"], "digital"
        if not text:
            continue
        full_text += f"[PAGE:{n}] {text}\n"
        pages_out.append({"page": n, "text": text, "source": src})
        if src == "ocr":
            ocr_used.append(n)

    if not full_text.strip():
        raise ValueError(
            "No text could be extracted from this PDF. "
            "The file may be corrupted, password-protected, or contain only images "
            "without any recognizable text."
        )

    if not ocr_used:
        source = "digital"
    elif len(ocr_used) == len(pages_out):
        source = "ocr"
    else:
        source = "mixed"

    confidences = {
        n: ocr_results[n]["confidence"] for n in ocr_used
        if ocr_results[n]["confidence"] is not None
    }
    mean_conf = round(sum(confidences.values()) / len(confidences), 1) if confidences else None
    low_pages = [n for n, c in confidences.items() if c < OCR_LOW_CONF]

    if ocr_used:
        logger.info(
            f"OCR summary — pages OCR'd: {len(ocr_used)} | "
            f"mean confidence: {mean_conf} | low-confidence pages: {low_pages}"
        )

    return {
        "format":     "pdf",
        "source":     source,
        "full_text":  full_text,
        "pages":      pages_out,
        "word_count": len(full_text.split()),
        "char_count": len(full_text),
        "ocr": {
            "used":                     bool(ocr_used),
            "mode":                     PARSER_MODE,
            "pages_ocr":                ocr_used,
            "pages_digital":            [p["page"] for p in pages_out if p["source"] == "digital"],
            "mean_confidence":          mean_conf,
            "page_confidence":          {str(n): c for n, c in confidences.items()},
            "low_confidence_pages":     low_pages,
            "low_confidence_threshold": OCR_LOW_CONF,
        },
    }


# ---------------------------------------------------------------------------
# Public: DOCX parser (unchanged)
# ---------------------------------------------------------------------------

def parse_docx(file_bytes: bytes) -> dict:
    """
    Parse a DOCX file using python-docx.

    Extracts text from all paragraphs, preserving heading structure
    with [HEADING:N] markers so the segmenter can use them as
    high-confidence clause boundaries.

    Returns a parsed dict with:
        format    : "docx"
        source    : "docx"
        full_text : full extracted text with [HEADING:N] markers
        sections  : list of {heading, level} dicts
        word_count: int
        char_count: int
    """
    docx_file = io.BytesIO(file_bytes)
    doc       = Document(docx_file)
    full_text = ""
    sections  = []

    for para in doc.paragraphs:
        if not para.text.strip():
            continue
        style = para.style.name
        if "Heading" in style:
            level = style.replace("Heading ", "").strip()
            full_text += f"[HEADING:{level}] {para.text.strip()}\n"
            sections.append({"heading": para.text.strip(), "level": level})
        else:
            full_text += para.text.strip() + "\n"

    if not full_text.strip():
        raise ValueError(
            "No text could be extracted from this DOCX file. "
            "The file may be empty or corrupted."
        )

    return {
        "format":     "docx",
        "source":     "docx",
        "full_text":  full_text,
        "sections":   sections,
        "word_count": len(full_text.split()),
        "char_count": len(full_text),
    }


# ---------------------------------------------------------------------------
# Public: main entry point (unchanged)
# ---------------------------------------------------------------------------

def parse_contract(file_bytes: bytes, filename: str) -> dict:
    """
    Main entry point for the parser module.
    Dispatches to the correct parser based on file extension.

    Args:
        file_bytes : raw bytes of the uploaded file
        filename   : original filename (used to determine format)

    Returns:
        Parsed dict ready for segmenter.segment_contract()

    Raises:
        ValueError: if the file format is unsupported or text extraction fails
    """
    ext = filename.lower().split(".")[-1]

    if ext == "pdf":
        logger.info(f"Parsing PDF: {filename}")
        return parse_pdf(file_bytes)

    elif ext in ("docx", "doc"):
        logger.info(f"Parsing DOCX: {filename}")
        return parse_docx(file_bytes)

    else:
        raise ValueError(
            f"Unsupported file format '.{ext}'. "
            "Please upload a PDF or DOCX file."
        )