"""
parser.py — Document Parser Module
Contract Risk Analyzer System
backend/modules/parser.py

Supports:
  - Digital PDFs (text-layer extraction via pdfminer)
  - Scanned PDFs (OCR via pytesseract + pdf2image)
  - DOCX files (python-docx)

OCR is triggered automatically when pdfminer extracts fewer than
50 characters from a PDF — this reliably detects scanned documents
without requiring the user to specify the file type.

Tesseract path is hardcoded for Windows installs where Tesseract
is not in PATH. Change TESSERACT_PATH if your install location differs.
"""

import io
import logging

from pdfminer.high_level import extract_pages
from pdfminer.layout import LTTextContainer
from docx import Document

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Tesseract path — hardcoded for Windows
# Change this if Tesseract is installed elsewhere on your machine.
# On Mac/Linux with Tesseract in PATH this line is not needed.
# ---------------------------------------------------------------------------
TESSERACT_PATH = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

# Poppler bin path — required by pdf2image to convert PDF pages to images.
# Set to your actual Poppler install location.
POPPLER_PATH = r"C:\Users\josha\Downloads\Release-25.12.0-0\poppler-25.12.0\Library\bin"

# Minimum characters extracted by pdfminer before we consider the PDF
# to have a real text layer. Below this threshold we treat it as scanned.
OCR_FALLBACK_THRESHOLD = 50


# ---------------------------------------------------------------------------
# OCR Setup
# ---------------------------------------------------------------------------

def _setup_tesseract():
    """
    Configure pytesseract to use the hardcoded Tesseract path.
    Called once before any OCR operation.
    Logs a warning if Tesseract is not found at the expected path.
    """
    try:
        import pytesseract
        import os
        if os.path.exists(TESSERACT_PATH):
            pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH
            return True
        else:
            logger.warning(
                f"Tesseract not found at '{TESSERACT_PATH}'. "
                "OCR will not be available for scanned PDFs. "
                "Install Tesseract from https://github.com/UB-Mannheim/tesseract/wiki"
            )
            return False
    except ImportError:
        logger.warning("pytesseract not installed. OCR unavailable.")
        return False


# ---------------------------------------------------------------------------
# PDF Parsing — Digital (pdfminer)
# ---------------------------------------------------------------------------

def _extract_text_pdfminer(file_bytes: bytes) -> tuple:
    """
    Extract text from a digital PDF using pdfminer.
    Returns (full_text, pages_list, is_text_rich).

    is_text_rich is True if the extracted text exceeds OCR_FALLBACK_THRESHOLD,
    meaning the PDF has a proper text layer and OCR is not needed.
    """
    text_by_page = []
    full_text    = ""
    pdf_file     = io.BytesIO(file_bytes)

    try:
        for page_num, page_layout in enumerate(extract_pages(pdf_file), start=1):
            page_text = ""
            for element in page_layout:
                if isinstance(element, LTTextContainer):
                    page_text += element.get_text()
            cleaned = page_text.strip()
            if cleaned:
                full_text += f"[PAGE:{page_num}] {cleaned}\n"
                text_by_page.append({"page": page_num, "text": cleaned})
    except Exception as e:
        logger.warning(f"pdfminer extraction error: {e}")

    is_text_rich = len(full_text.strip()) >= OCR_FALLBACK_THRESHOLD
    return full_text, text_by_page, is_text_rich


# ---------------------------------------------------------------------------
# PDF Parsing — Scanned (OCR via pytesseract + pdf2image)
# ---------------------------------------------------------------------------

def _extract_text_ocr(file_bytes: bytes) -> tuple:
    """
    Extract text from a scanned PDF using OCR.

    Process:
      1. Convert each PDF page to a PIL image using pdf2image
      2. Run pytesseract OCR on each image
      3. Assemble full text with [PAGE:N] markers

    Returns (full_text, pages_list).
    Raises RuntimeError if pdf2image or pytesseract are unavailable.
    """
    try:
        import pytesseract
        from pdf2image import convert_from_bytes
    except ImportError as e:
        raise RuntimeError(
            f"OCR dependencies not installed: {e}. "
            "Run: pip install pytesseract pdf2image pillow"
        )

    _setup_tesseract()

    logger.info("Scanned PDF detected — running OCR (this may take 10-30 seconds)...")

    # Convert PDF pages to images at 300 DPI for good OCR accuracy
    try:
        images = convert_from_bytes(file_bytes, dpi=300, poppler_path=POPPLER_PATH)
    except Exception as e:
        raise RuntimeError(
            f"pdf2image failed to convert PDF: {e}. "
            "Make sure poppler is installed. "
            "Download from: https://github.com/oschwartz10612/poppler-windows/releases"
        )

    text_by_page = []
    full_text    = ""

    for page_num, image in enumerate(images, start=1):
        try:
            page_text = pytesseract.image_to_string(image, lang="eng")
            cleaned   = page_text.strip()
            if cleaned:
                full_text += f"[PAGE:{page_num}] {cleaned}\n"
                text_by_page.append({"page": page_num, "text": cleaned})
                logger.info(f"OCR page {page_num}/{len(images)} complete")
        except Exception as e:
            logger.warning(f"OCR failed on page {page_num}: {e}")
            continue

    return full_text, text_by_page


# ---------------------------------------------------------------------------
# Public: PDF Parser
# ---------------------------------------------------------------------------

def parse_pdf(file_bytes: bytes) -> dict:
    """
    Parse a PDF file — digital or scanned.

    Strategy:
      1. Try pdfminer text extraction first (fast, accurate for digital PDFs)
      2. If extracted text is below OCR_FALLBACK_THRESHOLD, treat as scanned
         and fall back to OCR automatically
      3. If OCR also fails, raise a clear error with actionable instructions

    Returns a parsed dict with:
        format       : "pdf"
        source       : "digital" | "ocr"
        full_text    : full extracted text with [PAGE:N] markers
        pages        : list of {page, text} dicts
        word_count   : int
        char_count   : int
    """
    # Step 1: Try pdfminer
    full_text, text_by_page, is_text_rich = _extract_text_pdfminer(file_bytes)

    source = "digital"

    # Step 2: Fall back to OCR if text layer is missing or too sparse
    if not is_text_rich:
        logger.info(
            f"pdfminer extracted only {len(full_text.strip())} chars "
            f"(threshold: {OCR_FALLBACK_THRESHOLD}) — falling back to OCR."
        )
        try:
            full_text, text_by_page = _extract_text_ocr(file_bytes)
            source = "ocr"
        except RuntimeError as e:
            # OCR failed — raise a clear error explaining why
            raise ValueError(
                f"This appears to be a scanned PDF but OCR failed: {e}"
            )

    # Step 3: Final check — if still no text after OCR, give up cleanly
    if not full_text.strip():
        raise ValueError(
            "No text could be extracted from this PDF. "
            "The file may be corrupted, password-protected, or contain only images "
            "without any recognizable text."
        )

    return {
        "format":     "pdf",
        "source":     source,
        "full_text":  full_text,
        "pages":      text_by_page,
        "word_count": len(full_text.split()),
        "char_count": len(full_text),
    }


# ---------------------------------------------------------------------------
# Public: DOCX Parser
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
# Public: Main Entry Point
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