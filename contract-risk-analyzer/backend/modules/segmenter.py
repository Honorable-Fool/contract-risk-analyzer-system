"""
segmenter.py — Clause Segmentation Module
Contract Risk Analyzer System
backend/modules/segmenter.py

Improvements over v1:
  1. Smarter all-caps detection (filters preamble phrases & enforces word count)
  2. Page number metadata extracted and stored per clause
  3. Conjunction splitter enforces minimum sentence threshold before splitting
  4. normalize_for_bert() cleans clause text for Legal-BERT tokenizer input
  5. boundary_confidence field added for Parsing Reliability Analysis
"""

import re
import spacy

# ---------------------------------------------------------------------------
# Load spaCy model once at module level
# ---------------------------------------------------------------------------
nlp = spacy.load("en_core_web_sm")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Known preamble / boilerplate all-caps phrases that are NOT clause headings
ALLCAPS_PREAMBLE_BLACKLIST = {
    "THIS AGREEMENT",
    "THIS CONTRACT",
    "THIS AGREEMENT IS ENTERED INTO",
    "THIS CONTRACT IS ENTERED INTO",
    "WHEREAS",
    "NOW THEREFORE",
    "NOW, THEREFORE",
    "IN WITNESS WHEREOF",
    "IN WITNESS THEREOF",
    "AGREED AND ACCEPTED",
    "TERMS AND CONDITIONS",
    "BY SIGNING BELOW",
    "READ CAREFULLY",
    "IMPORTANT NOTICE",
    "PLEASE READ",
}

# Numbered heading patterns — ordered from most specific to least
NUMBERED_HEADING_PATTERNS = [
    re.compile(r"^\s*\d+\.\d+\.\d+\s+[A-Z]"),        # 1.1.1 Heading
    re.compile(r"^\s*\d+\.\d+\s+[A-Z]"),              # 1.1 Heading
    re.compile(r"^\s*\d+\.\s+[A-Z]"),                 # 1. Heading
    re.compile(r"^\s*Section\s+\d+", re.IGNORECASE),  # Section 1
    re.compile(r"^\s*ARTICLE\s+[IVXLCDM]+\b"),        # ARTICLE I
    re.compile(r"^\s*Clause\s+\d+", re.IGNORECASE),   # Clause 1
    re.compile(r"^\s*[IVXivxl1|]{1,7}\.\s+(?:[A-Z]{3,}|[A-Z]{2,}\s+[A-Z]{3,})"),
    re.compile(r"^\s*\([a-z]{1,4}\)\s"),              # (a) / (iv)
    re.compile(r"^\s*\(\d+\)\s"),                     # (1)
]

SUBITEM_PATTERN = re.compile(r"^\s*(?:\([a-z]{1,4}\)|\(\d+\))\s")   # (a) (iv) (1)


def _clean_heading(line: str) -> str:
    """Short heading text: strips markers, cuts before the body sentence starts."""
    text = PAGE_MARKER_PATTERN.sub(" ", line)
    text = DOCX_HEADING_PATTERN.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    m = re.match(r"^(.*?)(?=\s+[A-Z]?[a-z]{2,}|$)", text)
    return ((m.group(1) if m else text) or text)[:80]

DOCX_HEADING_PATTERN = re.compile(r"^\[HEADING:(\d+)\]")
PAGE_MARKER_PATTERN  = re.compile(r"\[PAGE:(\d+)\]")

# Legal conjunctions that act as intra-clause split points
LEGAL_CONJUNCTIONS = [
    "provided that",
    "provided, however",
    "notwithstanding the foregoing",
    "notwithstanding",
    "subject to",
    "except that",
    "in the event that",
    "unless and until",
    "to the extent that",
    "except as otherwise",
    "it being understood that",
]

# Boundary type -> confidence mapping
BOUNDARY_CONFIDENCE = {
    "docx_heading":      "high",
    "numbered_heading":  "high",
    "allcaps_heading":   "medium",
    "double_linebreak":  "low",
    "legal_conjunction": "medium",
    "start":             "high",
}

# Minimum sentences in a segment before a conjunction split is attempted
MIN_SENTENCES_FOR_SPLIT = 2

# Minimum words for a clause to stand alone
MIN_CLAUSE_WORDS = 5


# ---------------------------------------------------------------------------
# Helper: Boundary detection
# ---------------------------------------------------------------------------

def _is_numbered_heading(line: str) -> bool:
    for pattern in NUMBERED_HEADING_PATTERNS:
        if pattern.match(line):
            return True
    return False


def _is_docx_heading(line: str):
    """Returns (is_heading, level_str_or_None)."""
    m = DOCX_HEADING_PATTERN.match(line.strip())
    if m:
        return True, m.group(1)
    return False, None


def _is_allcaps_heading(line: str) -> bool:
    stripped = line.strip()

    # Must have alphabetic content
    if not any(c.isalpha() for c in stripped):
        return False

    # Length guard: between 3 and 79 characters
    if not (3 < len(stripped) < 80):
        return False

    # Must be uppercase
    if stripped != stripped.upper():
        return False

    # Must have at least 2 words (filters single-word noise)
    words = stripped.split()
    if len(words) < 2:
        return False

    # Needs enough letters to be a real heading ("5 AAP" is OCR noise)
    if sum(c.isalpha() for c in stripped) < 8:
        return False

    # Must not be a blacklisted preamble phrase
    for phrase in ALLCAPS_PREAMBLE_BLACKLIST:
        if stripped == phrase or stripped.startswith(phrase):
            return False

    # Amounts written in words are not headings
    # e.g. "FOUR THOUSAND SIX HUNDRED FORTY-NINE PESOS AND THIRTY-FOUR"
    if re.search(r"\b(?:PESOS?|CENTAVOS?|DOLLARS?|CENTS?|THOUSAND|HUNDRED|MILLION)\b", stripped):
        return False

    # A line that ends with a hyphen continues on the next line
    if stripped.endswith("-"):
        return False

    return True


# ---------------------------------------------------------------------------
# Helper: Page number extraction
# ---------------------------------------------------------------------------

def _extract_page_number(text: str):
    """
    Extracts the first [PAGE:N] marker found in a text segment.
    Returns the page number as int, or None if not found.
    """
    m = PAGE_MARKER_PATTERN.search(text)
    if m:
        return int(m.group(1))
    return None


# ---------------------------------------------------------------------------
# Helper: Normalization for Legal-BERT
# ---------------------------------------------------------------------------

def normalize_for_bert(text: str) -> str:
    """
    Clean clause text for Legal-BERT tokenizer input:
      - Strip [PAGE:N] and [HEADING:N] markers
      - Collapse excessive whitespace and newlines
      - Remove non-printable / zero-width characters
      - Normalize smart quotes and dashes to ASCII equivalents
      - Strip leading/trailing whitespace
    """
    # Remove structural markers
    text = PAGE_MARKER_PATTERN.sub(" ", text)
    text = DOCX_HEADING_PATTERN.sub(" ", text)

    # Normalize unicode punctuation
    text = text.replace("\u2018", "'").replace("\u2019", "'")   # smart single quotes
    text = text.replace("\u201c", '"').replace("\u201d", '"')   # smart double quotes
    text = text.replace("\u2013", "-").replace("\u2014", "-")   # en/em dash
    text = text.replace("\u00a0", " ")                          # non-breaking space
    text = text.replace("\u200b", "")                           # zero-width space

    # Collapse whitespace
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n+", " ", text)

    # Remove non-printable characters (keep standard ASCII + common unicode letters)
    text = re.sub(r"[^\x20-\x7E\u00C0-\u024F]", "", text)

    return text.strip()


# ---------------------------------------------------------------------------
# Step 1: Rule-based splitting
# ---------------------------------------------------------------------------

def _split_by_rules(full_text: str) -> list:
    lines = full_text.splitlines(keepends=True)
    segments = []
    current_lines = []
    current_boundary = "start"
    current_page = None
    current_parent = None    # heading that applies to the segment being built
    last_heading = None      # most recent real heading (not a sub-item)

    def flush():
        raw = "".join(current_lines).strip()
        if raw:
            page = _extract_page_number(raw) or current_page
            segments.append({
                "text": raw,
                "boundary_type": current_boundary,
                "boundary_confidence": BOUNDARY_CONFIDENCE.get(current_boundary, "low"),
                "page_number": page,
                "parent_heading": current_parent,
            })

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        match_line = PAGE_MARKER_PATTERN.sub("", stripped, count=1).strip()

        page_in_line = _extract_page_number(stripped)
        if page_in_line is not None:
            current_page = page_in_line

        is_dh, _ = _is_docx_heading(stripped)
        if is_dh:
            flush()
            last_heading = _clean_heading(stripped)
            current_parent = None
            current_lines = [line]
            current_boundary = "docx_heading"
            i += 1
            continue

        if _is_numbered_heading(match_line):
            flush()
            if SUBITEM_PATTERN.match(match_line):
                current_parent = last_heading          # sub-item keeps its parent
            else:
                last_heading = _clean_heading(stripped)
                current_parent = None
            current_lines = [line]
            current_boundary = "numbered_heading"
            i += 1
            continue

        if _is_allcaps_heading(match_line):
            flush()
            last_heading = _clean_heading(stripped)
            current_parent = None
            current_lines = [line]
            current_boundary = "allcaps_heading"
            i += 1
            continue

        if stripped == "" and i + 1 < len(lines) and lines[i + 1].strip() == "":
            flush()
            current_lines = []
            current_parent = last_heading
            current_boundary = "double_linebreak"
            while i < len(lines) and lines[i].strip() == "":
                i += 1
            continue

        current_lines.append(line)
        i += 1

    flush()
    return [s for s in segments if s["text"]]


_PAGE_START = re.compile(r"^\s*\[PAGE:\d+\]")
_ENDS_SENTENCE = re.compile(r"[.;:][\s\"'\u201d\u2019)\]]*$")


def _stitch_page_breaks(segments: list) -> list:
    """
    Rejoin a sentence that runs across a page break (or is cut by OCR junk at the
    bottom of a page): if a non-heading segment starts with a page marker and the
    segment before it does not end like a finished sentence, merge them.
    """
    heading_types = ("docx_heading", "numbered_heading", "allcaps_heading")
    stitched = []
    for seg in segments:
        if (
            stitched
            and seg["boundary_type"] not in heading_types
            and _PAGE_START.match(seg["text"])
            and not _ENDS_SENTENCE.search(stitched[-1]["text"].rstrip())
        ):
            stitched[-1]["text"] = stitched[-1]["text"].rstrip() + " " + seg["text"]
            continue
        stitched.append(seg)
    return stitched

    def flush():
        raw = "".join(current_lines).strip()
        if raw:
            page = _extract_page_number(raw) or current_page
            segments.append({
                "text": raw,
                "boundary_type": current_boundary,
                "boundary_confidence": BOUNDARY_CONFIDENCE.get(current_boundary, "low"),
                "page_number": page,
                "parent_heading": current_parent,
            })

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        match_line = PAGE_MARKER_PATTERN.sub("", stripped, count=1).strip()

        page_in_line = _extract_page_number(stripped)
        if page_in_line is not None:
            current_page = page_in_line

        is_dh, _ = _is_docx_heading(stripped)
        if is_dh:
            flush()
            last_heading = _clean_heading(stripped)
            current_parent = None
            current_lines = [line]
            current_boundary = "docx_heading"
            i += 1
            continue

        if _is_numbered_heading(match_line):
            flush()
            if SUBITEM_PATTERN.match(match_line):
                current_parent = last_heading          # sub-item keeps its parent
            else:
                last_heading = _clean_heading(stripped)
                current_parent = None
            current_lines = [line]
            current_boundary = "numbered_heading"
            i += 1
            continue

        if _is_allcaps_heading(match_line):
            flush()
            last_heading = _clean_heading(stripped)
            current_parent = None
            current_lines = [line]
            current_boundary = "allcaps_heading"
            i += 1
            continue

        if stripped == "" and i + 1 < len(lines) and lines[i + 1].strip() == "":
            flush()
            current_lines = []
            current_parent = last_heading
            current_boundary = "double_linebreak"
            while i < len(lines) and lines[i].strip() == "":
                i += 1
            continue

        current_lines.append(line)
        i += 1

    flush()
    return [s for s in segments if s["text"]]


# ---------------------------------------------------------------------------
# Step 2: spaCy refinement — split long segments at legal conjunctions
# ---------------------------------------------------------------------------

def _count_sentences(text: str) -> int:
    doc = nlp(text)
    return len(list(doc.sents))


def _refine_with_spacy(segments: list) -> list:
    """
    For segments longer than 6 sentences, attempt to split at legal conjunctions.
    Only splits if BOTH resulting halves would contain >= MIN_SENTENCES_FOR_SPLIT sentences.
    """
    refined = []

    for seg in segments:
        text = seg["text"]
        if _count_sentences(text) <= 6:
            refined.append(seg)
            continue

        lower_text = text.lower()
        split_positions = []

        for conj in LEGAL_CONJUNCTIONS:
            start = 0
            while True:
                pos = lower_text.find(conj, start)
                if pos == -1:
                    break
                if pos > 20:  # must not be at very start of segment
                    split_positions.append(pos)
                start = pos + len(conj)

        if not split_positions:
            refined.append(seg)
            continue

        split_positions = sorted(set(split_positions))
        sub_segments = []
        prev = 0

        for pos in split_positions:
            chunk = text[prev:pos].strip()
            if not chunk:
                prev = pos
                continue
            # Enforce minimum sentence threshold on BOTH sides before committing to split
            left_sents  = _count_sentences(chunk)
            right_sents = _count_sentences(text[pos:].strip())
            if left_sents < MIN_SENTENCES_FOR_SPLIT or right_sents < MIN_SENTENCES_FOR_SPLIT:
                continue  # skip this split point
            sub_segments.append({
                "text": chunk,
                "boundary_type": seg["boundary_type"] if prev == 0 else "legal_conjunction",
                "boundary_confidence": BOUNDARY_CONFIDENCE.get(
                    seg["boundary_type"] if prev == 0 else "legal_conjunction", "medium"
                ),
                "page_number": seg["page_number"],
                "parent_heading": seg.get("parent_heading"),
            })
            prev = pos

        # Add the final chunk
        last_chunk = text[prev:].strip()
        if last_chunk:
            sub_segments.append({
                "text": last_chunk,
                "boundary_type": "legal_conjunction" if sub_segments else seg["boundary_type"],
                "boundary_confidence": BOUNDARY_CONFIDENCE.get(
                    "legal_conjunction" if sub_segments else seg["boundary_type"], "medium"
                ),
                "page_number": seg["page_number"],
                "parent_heading": seg.get("parent_heading"),
            })

        refined.extend(sub_segments if len(sub_segments) > 1 else [seg])

    return refined


# ---------------------------------------------------------------------------
# Step 3: Merge short segments
# ---------------------------------------------------------------------------

def _merge_short_segments(segments: list) -> list:
    """
    Merge segments with fewer than MIN_CLAUSE_WORDS words into the adjacent segment.
    Prefers merging into the previous segment; falls back to the next.
    The higher-confidence boundary_type is preserved after a merge.
    """
    if not segments:
        return segments

    merged = list(segments)
    i = 0
    conf_order = {"high": 2, "medium": 1, "low": 0}

    while i < len(merged):
        word_count = len(merged[i]["text"].split())
        if word_count < MIN_CLAUSE_WORDS:
            if i > 0:
                prev = merged[i - 1]
                curr = merged[i]
                prev["text"] = prev["text"] + " " + curr["text"]
                # Keep the higher-confidence boundary type
                if conf_order.get(curr["boundary_confidence"], 0) > conf_order.get(prev["boundary_confidence"], 0):
                    prev["boundary_type"]       = curr["boundary_type"]
                    prev["boundary_confidence"] = curr["boundary_confidence"]
                merged.pop(i)
                i = max(0, i - 1)
            elif i + 1 < len(merged):
                nxt  = merged[i + 1]
                curr = merged[i]
                nxt["text"] = curr["text"] + " " + nxt["text"]
                merged.pop(i)
            else:
                i += 1
        else:
            i += 1

    return merged


# ---------------------------------------------------------------------------
# Step 4: Compute character offsets
# ---------------------------------------------------------------------------

def _compute_char_offsets(clauses: list, full_text: str) -> list:
    """
    Find char_start and char_end for each clause within full_text using a sliding cursor.
    Falls back to full search if sliding cursor misses (handles duplicates gracefully).
    """
    search_from = 0
    for clause in clauses:
        text = clause["clause_text"]
        pos = full_text.find(text, search_from)
        if pos == -1:
            pos = full_text.find(text)   # fallback: search from beginning
        if pos == -1:
            clause["char_start"] = -1
            clause["char_end"]   = -1
        else:
            clause["char_start"] = pos
            clause["char_end"]   = pos + len(text)
            search_from          = pos + len(text)
    return clauses


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def segment_contract(parsed: dict) -> list:
    """
    Main entry point. Accepts the parsed dict from parser.py.

    Returns a list of clause dicts, each containing:
        clause_id           (str)   e.g. "clause_001"
        clause_text         (str)   raw clause text (preserves markers)
        normalized_text     (str)   cleaned text ready for Legal-BERT tokenizer
        word_count          (int)
        char_start          (int)   character offset in original full_text (-1 if not found)
        char_end            (int)
        boundary_type       (str)   e.g. "numbered_heading", "double_linebreak"
        boundary_confidence (str)   "high" | "medium" | "low"
        page_number         (int|None)
    """
    full_text = parsed.get("full_text", "")
    if not full_text.strip():
        return []

    # Step 1: Rule-based splitting
    raw_segments = _split_by_rules(full_text)
    raw_segments = _stitch_page_breaks(raw_segments)

    # Step 2: Refine long segments with spaCy + legal conjunctions
    refined_segments = _refine_with_spacy(raw_segments)

    # Step 3: Merge short segments
    merged_segments = _merge_short_segments(refined_segments)

    # Step 4: Build clause dicts with normalization
    clauses = []
    for idx, seg in enumerate(merged_segments, start=1):
        raw_text = seg["text"]
        parent = seg.get("parent_heading")
        model_text = f"{parent}: {raw_text}" if parent else raw_text
        clauses.append({
            "clause_id":           f"clause_{idx:03d}",
            "clause_text":         raw_text,
            "normalized_text":     normalize_for_bert(model_text),
            "parent_heading":      parent,
            "word_count":          len(raw_text.split()),
            "char_start":          -1,
            "char_end":            -1,
            "boundary_type":       seg["boundary_type"],
            "boundary_confidence": seg["boundary_confidence"],
            "page_number":         seg["page_number"],
        })

    # Step 5: Compute char offsets against original full_text
    clauses = _compute_char_offsets(clauses, full_text)

    return clauses