"""
bert_vs_baseline.py — Legal-BERT vs TF-IDF+SVM on the LEDGAR test split (exact McNemar test)
Run AFTER baseline_ledgar.py:  python bert_vs_baseline.py
CPU takes a while on the ~10k test clauses; Colab/GPU is much faster.
"""
import json
from pathlib import Path

import numpy as np
import torch
from datasets import load_dataset
from scipy.stats import binomtest
from sklearn.metrics import accuracy_score, f1_score
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from baseline_ledgar import load_mapping, map_labels

MODEL_DIR = "models/legal-bert"
BATCH = 32

cat_map, cats = load_mapping()
label2id = {c: i for i, c in enumerate(cats)}
ds = load_dataset("coastalcph/lex_glue", "ledgar")
names = ds["train"].features["label"].names
texts = ds["test"]["text"]
y = map_labels(ds["test"], names, cat_map, label2id)

dev = "cuda" if torch.cuda.is_available() else "cpu"
tok = AutoTokenizer.from_pretrained(MODEL_DIR)
checkpoint = Path(MODEL_DIR) / "checkpoint-11250"
print(f"Loading Legal-BERT weights from: {checkpoint.resolve()}")
model = AutoModelForSequenceClassification.from_pretrained(checkpoint).to(dev).eval()

order = np.argsort([len(t) for t in texts])            # similar lengths together = faster
bert = np.zeros(len(texts), dtype=int)
for i in range(0, len(texts), BATCH):
    idx = order[i:i + BATCH]
    enc = tok([texts[j] for j in idx], truncation=True, max_length=512,
              padding=True, return_tensors="pt").to(dev)
    with torch.no_grad():
        bert[idx] = model(**enc).logits.argmax(-1).cpu().numpy()
    if (i // BATCH) % 20 == 0:
        print(f"{i}/{len(texts)}")
np.save("models/bert_test_predictions.npy", bert)

# Sanity check: does this model reproduce the numbers saved in eval_results.json?
saved = json.loads(Path(MODEL_DIR, "eval_results.json").read_text())["summary_metrics"]["f1_weighted"]
now = f1_score(y, bert, average="weighted", zero_division=0)
print(f"\nWeighted F1 now: {now:.4f} | in eval_results.json: {saved:.4f}")
if abs(now - saved) > 0.005:
    print("WARNING: these differ. The weights in models/legal-bert are probably NOT the ones that "
          "produced eval_results.json. Do not report results until this is resolved.")

base = np.load("models/baseline_test_predictions.npy")
assert len(base) == len(bert) == len(y)
b_ok, s_ok = bert == y, base == y
only_bert = int((b_ok & ~s_ok).sum())      # Legal-BERT right, baseline wrong
only_base = int((~b_ok & s_ok).sum())      # baseline right, Legal-BERT wrong
p = binomtest(min(only_bert, only_base), only_bert + only_base, 0.5).pvalue
print(f"\nAccuracy  Legal-BERT {accuracy_score(y, bert):.4f} | baseline {accuracy_score(y, base):.4f}")
print(f"Weighted F1  Legal-BERT {now:.4f} | baseline {f1_score(y, base, average='weighted', zero_division=0):.4f}")
print(f"Only Legal-BERT correct: {only_bert} | only baseline correct: {only_base}")
print(f"Exact McNemar test p-value (two-sided): {p:.6f}")