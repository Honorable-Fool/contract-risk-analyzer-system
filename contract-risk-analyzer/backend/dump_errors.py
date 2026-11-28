"""
dump_errors.py — List every mistake the rules + model make on the Philippine test set
Run in the backend folder with the venv active:   python dump_errors.py

Writes labeling/errors_for_review.csv (no contract ids, no clause ids).
Read the file before sharing it: if a clause shows a real person's name, address
or ID number, blank that part out first.
"""
import csv, os, re, sys
from collections import Counter
sys.path.insert(0, ".")
from dotenv import load_dotenv
load_dotenv()
from modules.classifier import classify_all

CATS = ["PENALTY", "AUTO_RENEWAL", "LIABILITY_WAIVER", "ARBITRATION", "UNILATERAL_AMENDMENT",
        "INTEREST_CHARGES", "DEFAULT_REMEDIES", "INDEMNIFICATION", "NON_REFUNDABLE"]
MAX_TEXT = 600

rows = list(csv.DictReader(open("labeling/all_clauses_v3_crosschecked.csv", encoding="utf-8-sig")))
ph = {(r["contract_id"], r["clause_id"]): r
      for r in csv.DictReader(open("labeling/parent_headings.csv", encoding="utf-8-sig"))}

test = [r for r in rows if r["ai_agrees"] == "yes"]
truth = [{c for c in CATS if str(r[c]) == "1"} for r in test]

clauses = []
for r in test:
    p = ph.get((r["contract_id"], r["clause_id"])) or {"parent_heading": "", "normalized_text": r["clause_text"]}
    clauses.append({"clause_id": r["clause_id"], "clause_text": r["clause_text"],
                    "normalized_text": p["normalized_text"] or r["clause_text"],
                    "parent_heading": p["parent_heading"]})

os.environ["RULES_ENABLED"] = "1"
out = classify_all([dict(c) for c in clauses])

preds = []
for o in out:
    p = set(o.get("active_labels") or []) | set(o.get("rule_findings") or [])
    if o.get("is_high_risk") and o.get("predicted_category") not in (None, "NO_RISK"):
        p.add(o["predicted_category"])
    preds.append({c for c in p if c in CATS})


def tidy(text):
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT].rsplit(" ", 1)[0] + "…"


errors, counts = [], Counter()
for r, t, p, c in zip(test, truth, preds, clauses):
    for cat in CATS:
        kind = "MISSED (false negative)" if cat in t and cat not in p else \
               "WRONGLY FLAGGED (false positive)" if cat in p and cat not in t else None
        if not kind:
            continue
        counts[(cat, kind[:6])] += 1
        errors.append({
            "category": cat, "error": kind,
            "flagged_as_anything": "yes" if p else "no",
            "true_labels": " + ".join(sorted(t)) or "NONE",
            "predicted_labels": " + ".join(sorted(p)) or "NONE",
            "parent_heading": tidy(c["parent_heading"])[:120],
            "clause_text": tidy(r["clause_text"]),
        })

errors.sort(key=lambda e: (CATS.index(e["category"]), e["error"]))
with open("labeling/errors_for_review.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(errors[0].keys()) if errors else ["none"])
    w.writeheader()
    w.writerows(errors)

print(f"Test rows: {len(test)} | mistakes listed: {len(errors)}")
print(f"{'category':22}{'missed':>8}{'wrongly flagged':>18}")
for cat in CATS:
    print(f"{cat:22}{counts[(cat, 'MISSED')]:>8}{counts[(cat, 'WRONGL')]:>18}")
print("Saved labeling/errors_for_review.csv")