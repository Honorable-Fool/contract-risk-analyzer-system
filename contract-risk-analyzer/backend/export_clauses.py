"""
export_clauses.py — dump every contract's clauses into one CSV for labeling.

Put contracts (PDF/DOCX) in:   backend\labeling\contracts_in\
Run:                           python export_clauses.py
Creates:
  backend\labeling\clauses_all.csv    <- send me rows from this (no filenames inside)
  backend\labeling\contracts_key.csv  <- private: maps C001 etc. to real filenames. Do NOT send.
"""

import csv
import re
import sys
from pathlib import Path

sys.path.insert(0, ".")
from modules.parser import parse_contract
from modules.segmenter import segment_contract

IN_DIR = Path("labeling/contracts_in")
OUT_DIR = Path("labeling")
CATEGORIES = [
    "PENALTY", "AUTO_RENEWAL", "LIABILITY_WAIVER", "ARBITRATION",
    "UNILATERAL_AMENDMENT", "INTEREST_CHARGES", "DEFAULT_REMEDIES",
    "INDEMNIFICATION", "NON_REFUNDABLE",
]

_MARKERS = re.compile(r"\[PAGE:\d+\]|\[HEADING:\d+\]")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<!\d)(?:\+?63|0)?9\d{9}(?!\d)|(?<!\d)\(?0\d{1,2}\)?[\s-]?\d{3,4}[\s-]?\d{4}(?!\d)")
_LONGNUM = re.compile(r"(?<!\d)\d{9,}(?!\d)")


def light_anonymize(text: str) -> str:
    """Only catches emails, phone numbers and long ID-like numbers. NAMES AND ADDRESSES NEED A HUMAN CHECK."""
    text = _MARKERS.sub(" ", text)
    text = _EMAIL.sub("[EMAIL]", text)
    text = _PHONE.sub("[PHONE]", text)
    text = _LONGNUM.sub("[NUMBER]", text)
    return re.sub(r"\s+", " ", text).strip()


def main():
    files = sorted(p for p in IN_DIR.glob("*") if p.suffix.lower() in (".pdf", ".docx"))
    if not files:
        print(f"No PDF/DOCX files found in {IN_DIR.resolve()}")
        return

    OUT_DIR.mkdir(exist_ok=True)
    header = ["contract_id", "clause_id", "page", "clause_text"] + CATEGORIES + ["notes", "second_labeler"]

    with open(OUT_DIR / "clauses_all.csv", "w", newline="", encoding="utf-8-sig") as f_out, \
         open(OUT_DIR / "contracts_key.csv", "w", newline="", encoding="utf-8-sig") as f_key:
        w = csv.writer(f_out)
        k = csv.writer(f_key)
        w.writerow(header)
        k.writerow(["contract_id", "filename"])

        total = 0
        for i, path in enumerate(files, start=1):
            cid = f"C{i:03d}"
            try:
                parsed = parse_contract(path.read_bytes(), path.name)
                clauses = segment_contract(parsed)
            except Exception as e:
                print(f"  SKIPPED {path.name}: {e}")
                continue
            k.writerow([cid, path.name])
            for c in clauses:
                row = [cid, c["clause_id"], c.get("page_number") or "", light_anonymize(c["clause_text"])]
                row += [""] * len(CATEGORIES) + ["", ""]
                w.writerow(row)
            total += len(clauses)
            print(f"  {cid}: {len(clauses)} clauses")

    print(f"Done. {total} clauses total -> {(OUT_DIR / 'clauses_all.csv').resolve()}")


if __name__ == "__main__":
    main()