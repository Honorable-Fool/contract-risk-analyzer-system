"""
baseline_ledgar.py — TF-IDF + linear SVM baseline on the SAME LEDGAR split and label mapping as finetune.py
Run from backend/ :  python baseline_ledgar.py
Writes: models/baseline_eval.json, models/baseline_test_predictions.npy
"""
import ast, json
from pathlib import Path

import numpy as np
from datasets import load_dataset
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score,
                             precision_score, recall_score)
from sklearn.svm import LinearSVC


def load_mapping(path="finetune.py"):
    """Read CATEGORY_MAP and TARGET_CATEGORIES from finetune.py without running it."""
    found = {}
    for node in ast.parse(Path(path).read_text(encoding="utf-8")).body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id in ("CATEGORY_MAP", "TARGET_CATEGORIES")):
            found[node.targets[0].id] = ast.literal_eval(node.value)
    return found["CATEGORY_MAP"], found["TARGET_CATEGORIES"]


def map_labels(split, original_names, cat_map, label2id):
    """Same rule as remap_label() in finetune.py: first keyword found in the label name wins."""
    out = []
    for lab in split["label"]:
        name, mapped = original_names[lab].lower(), "NO_RISK"
        for keyword, category in cat_map.items():
            if keyword in name:
                mapped = category
                break
        out.append(label2id[mapped])
    return np.array(out)


def scores(y_true, y_pred, cats):
    ids = list(range(len(cats)))
    p = precision_score(y_true, y_pred, labels=ids, average=None, zero_division=0)
    r = recall_score(y_true, y_pred, labels=ids, average=None, zero_division=0)
    f = f1_score(y_true, y_pred, labels=ids, average=None, zero_division=0)
    return {
        "categories": cats,
        "per_category_results": {c: {"precision": round(float(p[i]), 4), "recall": round(float(r[i]), 4),
                                     "f1": round(float(f[i]), 4)} for i, c in enumerate(cats)},
        "summary_metrics": {
            "f1_weighted": round(float(f1_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
            "f1_macro": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
            "precision_weighted": round(float(precision_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
            "recall_weighted": round(float(recall_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
        },
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=ids).tolist(),
    }


def main():
    cat_map, cats = load_mapping()
    label2id = {c: i for i, c in enumerate(cats)}

    ds = load_dataset("coastalcph/lex_glue", "ledgar")
    names = ds["train"].features["label"].names
    y = {s: map_labels(ds[s], names, cat_map, label2id) for s in ("train", "validation", "test")}
    for s in y:
        print(s, {cats[i]: int((y[s] == i).sum()) for i in range(len(cats))})

    vec = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), sublinear_tf=True, min_df=2, max_features=300000)
    X_train = vec.fit_transform(ds["train"]["text"])          # fitted on TRAIN only
    X_val = vec.transform(ds["validation"]["text"])
    X_test = vec.transform(ds["test"]["text"])

    best = None
    for C in (0.1, 0.5, 1.0, 2.0):                            # chosen on validation, never on test
        clf = LinearSVC(C=C, max_iter=10000, random_state=42).fit(X_train, y["train"])
        f = f1_score(y["validation"], clf.predict(X_val), average="weighted", zero_division=0)
        print(f"C={C}: validation weighted F1 = {f:.4f}")
        if best is None or f > best[0]:
            best = (f, C, clf)
    _, C, clf = best
    print("Chosen C:", C)

    pred = clf.predict(X_test)
    result = scores(y["test"], pred, cats)
    result.update({"model": "TF-IDF (1-2 grams) + LinearSVC", "chosen_C": C,
                   "validation_weighted_f1": round(float(best[0]), 4)})

    Path("models").mkdir(exist_ok=True)
    Path("models/baseline_eval.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    np.save("models/baseline_test_predictions.npy", pred)
    print(json.dumps(result["summary_metrics"], indent=2), "accuracy:", result["accuracy"])
    print("Saved models/baseline_eval.json")


if __name__ == "__main__":
    main()