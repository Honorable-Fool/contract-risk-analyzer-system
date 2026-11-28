import csv, os, sys
from collections import Counter
sys.path.insert(0, ".")
from dotenv import load_dotenv
load_dotenv()
from modules.classifier import classify_all

CATS = ["PENALTY", "AUTO_RENEWAL", "LIABILITY_WAIVER", "ARBITRATION", "UNILATERAL_AMENDMENT",
        "INTEREST_CHARGES", "DEFAULT_REMEDIES", "INDEMNIFICATION", "NON_REFUNDABLE"]
MODEL_CATS = CATS[:5]

rows = list(csv.DictReader(open("labeling/all_clauses_v3_crosschecked.csv", encoding="utf-8-sig")))
ph = {(r["contract_id"], r["clause_id"]): r
      for r in csv.DictReader(open("labeling/parent_headings.csv", encoding="utf-8-sig"))}

test = [r for r in rows if r["ai_agrees"] == "yes"]
print("Test rows:", len(test))

truth = [{c for c in CATS if str(r[c]) == "1"} for r in test]
clauses, missing = [], 0
for r in test:
    p = ph.get((r["contract_id"], r["clause_id"]))
    if p is None:
        missing += 1
        p = {"parent_heading": "", "normalized_text": r["clause_text"]}
    clauses.append({"clause_id": r["clause_id"], "clause_text": r["clause_text"],
                    "normalized_text": p["normalized_text"] or r["clause_text"],
                    "parent_heading": p["parent_heading"]})
print("Rows with a parent heading:", sum(1 for c in clauses if c["parent_heading"]),
      "| rows not found in parent_headings.csv:", missing)


def predict(mode):
    os.environ["RULES_ENABLED"] = mode
    out = classify_all([dict(c) for c in clauses])
    print(f"RULES_ENABLED={mode}: classifier sources", dict(Counter(o.get("classifier_source") for o in out)))
    preds = []
    for o in out:
        p = set(o.get("active_labels") or []) | set(o.get("rule_findings") or [])
        if o.get("is_high_risk") and o.get("predicted_category") not in (None, "NO_RISK"):
            p.add(o["predicted_category"])
        preds.append({c for c in p if c in CATS})
    return preds


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def score(preds, cats):
    res, T, F, N = {}, 0, 0, 0
    for c in cats:
        tp = sum(1 for t, p in zip(truth, preds) if c in t and c in p)
        fp = sum(1 for t, p in zip(truth, preds) if c not in t and c in p)
        fn = sum(1 for t, p in zip(truth, preds) if c in t and c not in p)
        res[c] = (sum(1 for t in truth if c in t),) + prf(tp, fp, fn)
        T += tp; F += fp; N += fn
    macro = sum(v[3] for v in res.values()) / len(cats)
    return res, prf(T, F, N)[2], macro


def any_risk(preds):
    tp = sum(1 for t, p in zip(truth, preds) if t and p)
    fp = sum(1 for t, p in zip(truth, preds) if not t and p)
    fn = sum(1 for t, p in zip(truth, preds) if t and not p)
    return prf(tp, fp, fn)


results = {}
for mode, name in (("0", "model only"), ("1", "model + rules")):
    preds = predict(mode)
    per, micro, macro = score(preds, CATS)
    results[name] = (per, micro, macro, any_risk(preds), score(preds, MODEL_CATS)[2])

with open("labeling/eval_results_ph_parent.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["setting", "category", "support", "precision", "recall", "f1"])
    for name, (per, micro, macro, anyr, m5) in results.items():
        for c, (n, p, r, f1) in per.items():
            w.writerow([name, c, n, round(p, 3), round(r, 3), round(f1, 3)])
        w.writerow([name, "ANY_RISK", "", round(anyr[0], 3), round(anyr[1], 3), round(anyr[2], 3)])

print()
for name, (per, micro, macro, anyr, m5) in results.items():
    print(f"=== {name} ===")
    print(f"{'category':22}{'n':>5}{'prec':>7}{'rec':>7}{'f1':>7}")
    for c, (n, p, r, f1) in per.items():
        print(f"{c:22}{n:>5}{p:>7.2f}{r:>7.2f}{f1:>7.2f}")
    print(f"any-risk  precision {anyr[0]:.2f}  recall {anyr[1]:.2f}  f1 {anyr[2]:.2f}")
    print(f"micro F1 (9 cats) {micro:.2f} | macro F1 (9 cats) {macro:.2f} | macro F1 (5 model cats) {m5:.2f}\n")
print("Saved labeling/eval_results_ph_parent.csv")