# baseline_tfidf_svm.py — TF-IDF + LinearSVC on the same LEDGAR splits and 6-class mapping
import json
import numpy as np
from datasets import load_dataset
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import LinearSVC
from sklearn.metrics import f1_score, accuracy_score, classification_report
from statsmodels.stats.contingency_tables import mcnemar

# Copy CATEGORY_MAP and TARGET_CATEGORIES from finetune.py (do NOT import it: it runs training on import)
from category_map import CATEGORY_MAP, TARGET_CATEGORIES  # paste them into this file

LABEL2ID = {c: i for i, c in enumerate(TARGET_CATEGORIES)}
ds = load_dataset("coastalcph/lex_glue", "ledgar")
names = ds["train"].features["label"].names

def remap(ex):
    n = names[ex["label"]].lower()
    cat = "NO_RISK"
    for kw, c in CATEGORY_MAP.items():
        if kw in n:
            cat = c
            break
    ex["y"] = LABEL2ID[cat]
    return ex

ds = ds.map(remap)
vec = TfidfVectorizer(ngram_range=(1, 2), max_features=100_000, sublinear_tf=True)  # SET TO YOUR SETTINGS
Xtr = vec.fit_transform(ds["train"]["text"])
Xte = vec.transform(ds["test"]["text"])
ytr, yte = np.array(ds["train"]["y"]), np.array(ds["test"]["y"])

svm = LinearSVC(C=1.0, random_state=42)                                             # SET TO YOUR SETTINGS
svm.fit(Xtr, ytr)
pred = svm.predict(Xte)

print("accuracy", accuracy_score(yte, pred))
print("weighted F1", f1_score(yte, pred, average="weighted"))
print(classification_report(yte, pred, target_names=TARGET_CATEGORIES, digits=4))
np.save("svm_test_preds.npy", pred)   # needed for McNemar vs Legal-BERT predictions

# McNemar (after saving Legal-BERT test preds as bert_test_preds.npy from trainer.predict):
# b = np.load("bert_test_preds.npy")
# a_ok, b_ok = pred == yte, b == yte
# table = [[(a_ok & b_ok).sum(), (a_ok & ~b_ok).sum()],
#          [(~a_ok & b_ok).sum(), (~a_ok & ~b_ok).sum()]]
# print(mcnemar(table, exact=True))