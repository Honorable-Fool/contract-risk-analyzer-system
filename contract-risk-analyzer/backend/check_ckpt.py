import sys, numpy as np, torch
from datasets import load_dataset
from transformers import AutoModelForSequenceClassification, AutoTokenizer
from baseline_ledgar import load_mapping, map_labels

ckpt, N = sys.argv[1], 1500
cat_map, cats = load_mapping()
l2i = {c: i for i, c in enumerate(cats)}
ds = load_dataset("coastalcph/lex_glue", "ledgar")
names = ds["train"].features["label"].names
test = ds["test"].shuffle(seed=1).select(range(N))
y = map_labels(test, names, cat_map, l2i)

tok = AutoTokenizer.from_pretrained("models/legal-bert")
model = AutoModelForSequenceClassification.from_pretrained(ckpt).eval()
print("model id2label:", model.config.id2label)
print("expected      :", dict(enumerate(cats)))
pred = []
texts = test["text"]
for i in range(0, N, 32):
    enc = tok(texts[i:i+32], truncation=True, max_length=512, padding=True, return_tensors="pt")
    with torch.no_grad():
        pred += model(**enc).logits.argmax(-1).tolist()
pred = np.array(pred)
print("accuracy:", round(float((pred == y).mean()), 4))
print("predicted class counts:", {cats[i]: int((pred == i).sum()) for i in range(len(cats))})
print("true class counts     :", {cats[i]: int((y == i).sum()) for i in range(len(cats))})