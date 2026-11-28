"""
make_tables.py — builds the Chapter 5.2 tables (Markdown) from your real result files.
Run from backend/:
  python make_tables.py --ph labeling/eval_results_ph_parent.csv --ph-n <test rows>
<test rows> is the "Test rows:" number printed by eval_on_labels.py.
"""
import argparse, csv, json
from pathlib import Path

PH_CATS = ["PENALTY", "AUTO_RENEWAL", "LIABILITY_WAIVER", "ARBITRATION", "UNILATERAL_AMENDMENT",
           "INTEREST_CHARGES", "DEFAULT_REMEDIES", "INDEMNIFICATION", "NON_REFUNDABLE"]
SHORT = {"precision": "p", "recall": "r", "f1": "f1"}


def f(x, d=3):
    return "n/a" if x is None else f"{x:.{d}f}"


def md(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def load_ph(path):
    def num(x):
        try:
            return float(x)
        except (TypeError, ValueError):
            return None
    data = {}
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            n = num(r["support"])
            data.setdefault(r["setting"], {})[r["category"]] = {
                "n": int(n) if n is not None else None,
                "p": num(r["precision"]), "r": num(r["recall"]), "f1": num(r["f1"])}
    return data


def cm_stats(cm):
    total = sum(map(sum, cm))
    return total, sum(cm[i][i] for i in range(len(cm))) / total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledgar", default="models/legal-bert/eval_results.json")
    ap.add_argument("--baseline", default="models/baseline_eval.json")
    ap.add_argument("--ph", default="labeling/eval_results_ph_parent.csv")
    ap.add_argument("--ph-n", type=int, default=None)
    ap.add_argument("--out", default="thesis_tables.md")
    a = ap.parse_args()

    led = json.loads(Path(a.ledgar).read_text(encoding="utf-8"))
    base = json.loads(Path(a.baseline).read_text(encoding="utf-8")) if Path(a.baseline).exists() else None
    ph = load_ph(a.ph) if Path(a.ph).exists() else {}
    cats = led["categories"]
    cm = led["confusion_matrix"]
    total, acc_bert = cm_stats(cm)
    out = []

    # Table 5.1
    out.append("**Table 5.1.** Evaluation datasets.\n")
    rows = [["LEDGAR test split (six-class mapping)", total]]
    any_ph = next(iter(ph.values()), {})
    if a.ph_n:
        rows.append(["Philippine sample contracts (clauses)", a.ph_n])
    out.append(md(["Dataset", "Number of clauses"], rows))

    # Table 5.2
    out.append("\n**Table 5.2.** Confusion matrix on the LEDGAR test split (rows = true, columns = predicted).\n")
    out.append(md(["True \\ Predicted"] + cats, [[cats[i]] + cm[i] for i in range(len(cats))]))

    # Tables 5.3 - 5.5 (per-category)
    def metric_table(num, title, key):
        rows = []
        for c in PH_CATS + ["NO_RISK"]:
            b = led["per_category_results"].get(c, {}).get(key)
            s = base["per_category_results"].get(c, {}).get(key) if base else None
            m = ph.get("model only", {}).get(c, {}).get(SHORT[key])
            r = ph.get("model + rules", {}).get(c, {}).get(SHORT[key])
            rows.append([c, f(b), f(s), f(m), f(r)])
        return (f"\n**Table {num}.** {title}\n\n" +
                md(["Category", "LEDGAR: Legal-BERT", "LEDGAR: TF-IDF+SVM", "PH: model only", "PH: model + rules"], rows))

    out.append(metric_table("5.3", "Per-category precision.", "precision"))
    out.append(metric_table("5.4", "Per-category recall.", "recall"))
    out.append(metric_table("5.5a", "Per-category F1-score.", "f1"))

    # Table 5.5b summary
    def ph_macro(setting):
        v = [d["f1"] for c, d in ph.get(setting, {}).items() if c in PH_CATS and d["f1"] is not None]
        return sum(v) / len(PH_CATS) if len(v) == len(PH_CATS) else None
    def ph_any(setting):
        return ph.get(setting, {}).get("ANY_RISK", {}).get("f1")
    sm = led["summary_metrics"]
    bs = base["summary_metrics"] if base else {}
    rows = [
        ["Weighted F1 (LEDGAR, six classes)", f(sm["f1_weighted"]), f(bs.get("f1_weighted")), "n/a", "n/a"],
        ["Macro F1 (LEDGAR six classes; PH nine categories)", f(sm["f1_macro"]), f(bs.get("f1_macro")),
         f(ph_macro("model only")), f(ph_macro("model + rules"))],
        ["Any-risk F1 (PH)", "n/a", "n/a", f(ph_any("model only")), f(ph_any("model + rules"))],
    ]
    out.append("\n**Table 5.5b.** Summary F1 scores. Micro F1 for the Philippine sample is printed by "
               "`eval_on_labels.py` (\"micro F1 (9 cats)\"); copy it in by hand.\n")
    out.append(md(["Measure", "LEDGAR: Legal-BERT", "LEDGAR: TF-IDF+SVM", "PH: model only", "PH: model + rules"], rows))

    # Table 5.6 accuracy
    rows = [["LEDGAR test, six-class accuracy", f(acc_bert, 4), f(base["accuracy"], 4) if base else "n/a"]]
    out.append("\n**Table 5.6.** Accuracy.\n")
    out.append(md(["Evaluation", "Legal-BERT", "TF-IDF+SVM"], rows))

    if a.ph_n and ph:
        N, rows = a.ph_n, []
        for c in PH_CATS:
            cells = [c]
            for setting in ("model only", "model + rules"):
                d = ph.get(setting, {}).get(c)
                if not d or not d["n"] or d["p"] in (None, 0) or d["r"] is None:
                    cells.append("n/a")
                    continue
                tp = round(d["r"] * d["n"]); fn = d["n"] - tp
                fp = round(tp / d["p"] - tp); tn = N - tp - fp - fn
                cells.append(f((tp + tn) / N))
            rows.append(cells)
        out.append("\n**Table 5.6b.** Per-category accuracy on the Philippine sample. Reconstructed from the "
                   "rounded precision and recall in the CSV, so each value can be off by a small amount. "
                   "Exact accuracy needs the raw TP/FP/FN/TN counts.\n")
        out.append(md(["Category", "Model only", "Model + rules"], rows))

    text = "\n".join(out) + "\n"
    Path(a.out).write_text(text, encoding="utf-8")
    print(text)
    print("Saved", a.out)


if __name__ == "__main__":
    main()