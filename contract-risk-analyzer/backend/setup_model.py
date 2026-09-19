"""
setup_model.py
Run this once to download and configure Legal-BERT for your 6 categories.

Usage:
    python setup_model.py
"""

from transformers import AutoTokenizer, AutoModelForSequenceClassification

CATEGORIES = [
    "PENALTY",
    "AUTO_RENEWAL",
    "LIABILITY_WAIVER",
    "ARBITRATION",
    "UNILATERAL_AMENDMENT",
    "NO_RISK",
]

LABEL2ID = {cat: idx for idx, cat in enumerate(CATEGORIES)}
ID2LABEL = {idx: cat for idx, cat in enumerate(CATEGORIES)}
SAVE_PATH = "./models/legal-bert"

print("Step 1/3: Downloading Legal-BERT tokenizer...")
tokenizer = AutoTokenizer.from_pretrained("nlpaueb/legal-bert-base-uncased")

print("Step 2/3: Downloading Legal-BERT model and configuring 6 categories...")
model = AutoModelForSequenceClassification.from_pretrained(
    "nlpaueb/legal-bert-base-uncased",
    num_labels=6,
    id2label=ID2LABEL,
    label2id=LABEL2ID,
    ignore_mismatched_sizes=True,
)

print(f"Step 3/3: Saving to {SAVE_PATH}...")
model.save_pretrained(SAVE_PATH)
tokenizer.save_pretrained(SAVE_PATH)

print("")
print("Done! Legal-BERT is ready.")
print("Restart your backend and check /health for num_labels: 6")