"""
finetune.py — Legal-BERT Fine-Tuning Script
Contract Risk Analyzer System
backend/finetune.py

IMPORTANT: Do NOT run this on your laptop.
Run this on Google Colab with a T4 GPU.

Step-by-step Colab instructions:
  1. Go to https://colab.research.google.com
  2. Create a new notebook
  3. Set Runtime > Change runtime type > T4 GPU
  4. In the first cell, install dependencies:
         !pip install transformers datasets scikit-learn accelerate -q
  5. Upload this file using the Files panel (folder icon on the left)
  6. In a new cell, run:
         !python finetune.py
  7. When training finishes, zip and download the saved model:
         !zip -r legal-bert-model.zip ./models/legal-bert
     Then click the zip file in the Files panel to download it.
  8. Unzip it and place the contents in:
         backend/models/legal-bert/
  9. Restart your backend — the classifier will automatically
     switch from heuristic fallback to Legal-BERT inference.

Expected training time on Colab T4 GPU: ~60-90 minutes for 3 epochs.
Expected training time on CPU: 12-48+ hours (do not do this).
"""

import os
import json
import logging
import numpy as np

from datasets import load_dataset, DatasetDict
from transformers import (
    AutoTokenizer,
    AutoModelForSequenceClassification,
    TrainingArguments,
    Trainer,
    EarlyStoppingCallback,
    set_seed,
)
from sklearn.metrics import (
    f1_score,
    precision_score,
    recall_score,
    classification_report,
    confusion_matrix,
)

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Reproducibility
# Set a fixed seed so results are reproducible across runs.
# Important for thesis — your reported metrics should be reproducible.
# ---------------------------------------------------------------------------
set_seed(42)

# ---------------------------------------------------------------------------
# Configuration
# All tunable parameters in one place for easy thesis documentation.
# ---------------------------------------------------------------------------

BASE_MODEL    = "nlpaueb/legal-bert-base-uncased"
SAVE_PATH     = "./models/legal-bert"
LOGS_PATH     = "./logs"
RESULTS_PATH  = "./models/legal-bert/eval_results.json"  # saved after eval

MAX_LENGTH    = 512     # Legal-BERT max token length
BATCH_SIZE    = 16      # Reduce to 8 if Colab runs out of GPU memory
EPOCHS        = 3       # 3 is standard for BERT fine-tuning
LEARNING_RATE = 2e-5    # Standard BERT fine-tuning learning rate
WARMUP_RATIO  = 0.1     # 10% of steps used for learning rate warmup
WEIGHT_DECAY  = 0.01    # L2 regularization to prevent overfitting

# ---------------------------------------------------------------------------
# Category Definitions
#
# LEDGAR has 60+ label types. We map them down to our 5 risk categories.
# Anything that does not match any keyword goes to NO_RISK.
#
# IMPORTANT mapping note:
#   "governing law" is intentionally NOT mapped to ARBITRATION.
#   Governing law clauses specify which jurisdiction's law applies —
#   they are distinct from arbitration clauses which remove court access.
#   Conflating them would reduce classification precision.
#
# If you want to adjust the mapping, edit CATEGORY_MAP below.
# After changing it, delete any cached tokenized data and re-run.
# ---------------------------------------------------------------------------

CATEGORY_MAP = {
    # PENALTY — financial consequences for breach
    "termination":           "PENALTY",
    "penalties":             "PENALTY",
    "liquidated damages":    "PENALTY",
    "fees":                  "PENALTY",
    "damages":               "PENALTY",
    # Health contract penalty signals
    "contribution":          "PENALTY",    # missed PhilHealth/SSS/Pag-IBIG contributions
    "deductible":            "PENALTY",    # deductible triggers on claims
    "co-payment":            "PENALTY",    # co-pay obligations
    "surcharge":             "PENALTY",    # late payment surcharges
    "forfeiture":            "PENALTY",    # benefit forfeiture on non-compliance

    # AUTO_RENEWAL — automatic extension traps
    "renewal":               "AUTO_RENEWAL",
    "term":                  "AUTO_RENEWAL",
    "evergreen":             "AUTO_RENEWAL",
    # Health contract auto-renewal signals
    "waiting period":        "AUTO_RENEWAL",   # waiting period before coverage kicks in
    "premium":               "AUTO_RENEWAL",   # auto premium increases
    "enrollment":            "AUTO_RENEWAL",   # auto re-enrollment clauses
    "membership":            "AUTO_RENEWAL",   # auto membership renewal
    "coverage period":       "AUTO_RENEWAL",   # coverage period auto-extension

    # LIABILITY_WAIVER — limits or removes accountability
    "indemnification":       "LIABILITY_WAIVER",
    "limitation of liability": "LIABILITY_WAIVER",
    "waiver":                "LIABILITY_WAIVER",
    "disclaimer":            "LIABILITY_WAIVER",
    "indemnity":             "LIABILITY_WAIVER",
    # Health contract liability signals
    "benefits":              "LIABILITY_WAIVER",   # benefit limitation clauses
    "insurance":             "LIABILITY_WAIVER",   # coverage exclusions
    "coverage":              "LIABILITY_WAIVER",   # what they won't cover
    "exclusions":            "LIABILITY_WAIVER",   # explicit exclusion lists
    "pre-existing":          "LIABILITY_WAIVER",   # pre-existing condition exclusions
    "not covered":           "LIABILITY_WAIVER",   # explicit non-coverage clauses
    "benefit limit":         "LIABILITY_WAIVER",   # per-illness or annual benefit caps
    "maximum benefit":       "LIABILITY_WAIVER",   # maximum benefit limits
    "network":               "LIABILITY_WAIVER",   # network-only provider restrictions

    # ARBITRATION — removes court access
    "arbitration":           "ARBITRATION",
    "dispute resolution":    "ARBITRATION",
    "jury trial":            "ARBITRATION",
    "class action":          "ARBITRATION",
    # Health contract arbitration signals
    "claims":                "ARBITRATION",    # claims dispute resolution process
    "appeal":                "ARBITRATION",    # limited appeal rights on denied claims
    "grievance":             "ARBITRATION",    # grievance procedure restrictions
    "mediation":             "ARBITRATION",    # forced mediation before any legal action

    # UNILATERAL_AMENDMENT — one-sided right to change terms
    "amendments":            "UNILATERAL_AMENDMENT",
    "modifications":         "UNILATERAL_AMENDMENT",
    "updates":               "UNILATERAL_AMENDMENT",
    "changes":               "UNILATERAL_AMENDMENT",
    # Health contract amendment signals
    "portability":           "UNILATERAL_AMENDMENT",  # benefit portability changes
    "plan changes":          "UNILATERAL_AMENDMENT",  # unilateral plan modifications
    "formulary":             "UNILATERAL_AMENDMENT",  # drug formulary changes
    "schedule of benefits":  "UNILATERAL_AMENDMENT",  # benefit schedule modifications
    "rate adjustment":       "UNILATERAL_AMENDMENT",  # unilateral premium rate changes
}

TARGET_CATEGORIES = [
    "PENALTY",
    "AUTO_RENEWAL",
    "LIABILITY_WAIVER",
    "ARBITRATION",
    "UNILATERAL_AMENDMENT",
    "NO_RISK",
]

LABEL2ID = {cat: idx for idx, cat in enumerate(TARGET_CATEGORIES)}
ID2LABEL = {idx: cat for idx, cat in enumerate(TARGET_CATEGORIES)}

# ---------------------------------------------------------------------------
# Step 1: Load LEDGAR dataset
# ---------------------------------------------------------------------------

logger.info("Loading LEDGAR dataset from HuggingFace Hub...")
dataset = load_dataset("coastalcph/lex_glue", "ledgar")
logger.info(
    f"Dataset loaded — "
    f"train: {len(dataset['train'])} | "
    f"validation: {len(dataset['validation'])} | "
    f"test: {len(dataset['test'])}"
)

# Get original LEDGAR label names
original_labels = dataset["train"].features["label"].names
logger.info(f"Original LEDGAR label count: {len(original_labels)}")

# ---------------------------------------------------------------------------
# Step 2: Remap LEDGAR labels to our 5 categories
# ---------------------------------------------------------------------------

def remap_label(example):
    """
    Map a single LEDGAR example's label to one of our 5 risk categories.

    Strategy:
      - Convert original label name to lowercase
      - Check if any CATEGORY_MAP keyword appears in the label name
      - First match wins (order in CATEGORY_MAP matters)
      - No match -> NO_RISK

    Returns the example with a new "mapped_label" field containing
    the integer ID for our target category.
    """
    original_name = original_labels[example["label"]].lower()
    mapped = "NO_RISK"

    for keyword, category in CATEGORY_MAP.items():
        if keyword in original_name:
            mapped = category
            break

    example["mapped_label"] = LABEL2ID[mapped]
    return example


logger.info("Remapping LEDGAR labels to risk categories...")
dataset = dataset.map(remap_label, desc="Remapping labels")

# Log the class distribution to check for severe imbalance
# Severe imbalance (e.g. NO_RISK 95%, others 1% each) may require
# class weighting — see the WeightedTrainer section below.
for split in ["train", "validation", "test"]:
    counts = {}
    for example in dataset[split]:
        label = ID2LABEL[example["mapped_label"]]
        counts[label] = counts.get(label, 0) + 1
    logger.info(f"{split} label distribution: {counts}")

# ---------------------------------------------------------------------------
# Step 3: Tokenize
# ---------------------------------------------------------------------------

logger.info(f"Loading tokenizer from {BASE_MODEL}...")
tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL)


def tokenize(batch):
    """
    Tokenize a batch of contract text samples.
    truncation=True and max_length=512 are required for Legal-BERT.
    padding="max_length" ensures uniform tensor shapes in each batch.
    """
    return tokenizer(
        batch["text"],
        truncation=True,
        max_length=MAX_LENGTH,
        padding="max_length",
    )


logger.info("Tokenizing dataset (this may take a few minutes)...")
tokenized = dataset.map(tokenize, batched=True, desc="Tokenizing")

# Rename our mapped label column to "labels" — required by HuggingFace Trainer
tokenized = tokenized.rename_column("mapped_label", "labels")

# Set format to PyTorch tensors for training
tokenized.set_format(
    type="torch",
    columns=["input_ids", "attention_mask", "labels"],
)

# ---------------------------------------------------------------------------
# Step 4: Load Legal-BERT model
# ---------------------------------------------------------------------------

logger.info(f"Loading Legal-BERT model from {BASE_MODEL}...")
model = AutoModelForSequenceClassification.from_pretrained(
    BASE_MODEL,
    num_labels=len(TARGET_CATEGORIES),
    id2label=ID2LABEL,
    label2id=LABEL2ID,
    ignore_mismatched_sizes=True,   # required when replacing the classification head
)
logger.info("Model loaded.")

# ---------------------------------------------------------------------------
# Step 5: Metrics
#
# compute_metrics is called by the Trainer after each evaluation epoch.
# We report:
#   f1_weighted  — primary metric (accounts for class imbalance)
#   f1_macro     — treats all classes equally (important for thesis fairness)
#   precision    — weighted precision
#   recall       — weighted recall
#
# These directly feed the Classification Performance Analysis in the thesis:
#   Precision, Recall, F1-score per risk category
#   Confusion matrix across clause types
#   Comparison against baseline (TF-IDF + SVM)
# ---------------------------------------------------------------------------

def compute_metrics(eval_pred):
    """
    Compute classification metrics from Trainer evaluation predictions.

    Args:
        eval_pred: EvalPrediction namedtuple (predictions, label_ids)

    Returns:
        dict of metric_name -> float
    """
    logits, labels = eval_pred
    preds = np.argmax(logits, axis=1)

    return {
        "f1_weighted": round(
            f1_score(labels, preds, average="weighted", zero_division=0), 4
        ),
        "f1_macro": round(
            f1_score(labels, preds, average="macro", zero_division=0), 4
        ),
        "precision_weighted": round(
            precision_score(labels, preds, average="weighted", zero_division=0), 4
        ),
        "recall_weighted": round(
            recall_score(labels, preds, average="weighted", zero_division=0), 4
        ),
    }

# ---------------------------------------------------------------------------
# Step 6: Training Arguments
#
# fp16=True  — mixed precision training, requires GPU. Do NOT run on CPU.
# load_best_model_at_end=True — saves the checkpoint with best f1_weighted
#                               across all epochs (not just the last epoch).
# EarlyStoppingCallback(patience=2) — stops training if f1_weighted does not
#                               improve for 2 consecutive evaluation epochs.
# ---------------------------------------------------------------------------

os.makedirs(SAVE_PATH, exist_ok=True)
os.makedirs(LOGS_PATH,  exist_ok=True)

training_args = TrainingArguments(
    output_dir                  = SAVE_PATH,
    num_train_epochs            = EPOCHS,
    per_device_train_batch_size = BATCH_SIZE,
    per_device_eval_batch_size  = BATCH_SIZE,
    learning_rate               = LEARNING_RATE,
    warmup_ratio                = WARMUP_RATIO,
    weight_decay                = WEIGHT_DECAY,
    eval_strategy               = "epoch",
    save_strategy               = "epoch",
    load_best_model_at_end      = True,
    metric_for_best_model       = "f1_weighted",
    greater_is_better           = True,
    logging_dir                 = LOGS_PATH,
    logging_steps               = 50,
    fp16                        = True,
    save_total_limit            = 2,
    report_to                   = "none",
    seed                        = 42,
)

# ---------------------------------------------------------------------------
# Step 7: Trainer
# ---------------------------------------------------------------------------

trainer = Trainer(
    model           = model,
    args            = training_args,
    train_dataset   = tokenized["train"],
    eval_dataset    = tokenized["validation"],
    compute_metrics = compute_metrics,
    callbacks       = [EarlyStoppingCallback(early_stopping_patience=2)],
)

# ---------------------------------------------------------------------------
# Step 8: Train
# ---------------------------------------------------------------------------

logger.info("=" * 60)
logger.info("Starting fine-tuning...")
logger.info(f"  Base model     : {BASE_MODEL}")
logger.info(f"  Epochs         : {EPOCHS}")
logger.info(f"  Batch size     : {BATCH_SIZE}")
logger.info(f"  Learning rate  : {LEARNING_RATE}")
logger.info(f"  Max length     : {MAX_LENGTH}")
logger.info(f"  Categories     : {TARGET_CATEGORIES}")
logger.info("=" * 60)

train_result = trainer.train()
logger.info(f"Training complete — {train_result.metrics}")

# ---------------------------------------------------------------------------
# Step 9: Full evaluation on test set
#
# This is the data you report in your thesis:
#   - Per-category precision, recall, F1
#   - Confusion matrix
#   - Overall weighted and macro F1
# ---------------------------------------------------------------------------

logger.info("\nEvaluating on held-out test set...")
test_result = trainer.predict(tokenized["test"])
preds       = np.argmax(test_result.predictions, axis=1)
labels      = test_result.label_ids

# Full per-category classification report
report_str = classification_report(
    labels,
    preds,
    target_names=TARGET_CATEGORIES,
    zero_division=0,
    digits=4,
)
logger.info("\n--- Per-Category Classification Report ---")
logger.info("\n" + report_str)

# Confusion matrix — rows = true labels, cols = predicted labels
cm = confusion_matrix(labels, preds)
logger.info("\n--- Confusion Matrix ---")
logger.info(f"Categories: {TARGET_CATEGORIES}")
logger.info("\n" + str(cm))

# Per-category F1 scores for thesis table
per_class_f1 = f1_score(labels, preds, average=None, zero_division=0)
per_class_precision = precision_score(labels, preds, average=None, zero_division=0)
per_class_recall    = recall_score(labels, preds, average=None, zero_division=0)

per_category_results = {
    cat: {
        "precision": round(float(per_class_precision[i]), 4),
        "recall":    round(float(per_class_recall[i]),    4),
        "f1":        round(float(per_class_f1[i]),        4),
    }
    for i, cat in enumerate(TARGET_CATEGORIES)
}

# Summary metrics
summary_metrics = {
    "f1_weighted":        round(float(f1_score(labels, preds, average="weighted", zero_division=0)), 4),
    "f1_macro":           round(float(f1_score(labels, preds, average="macro",    zero_division=0)), 4),
    "precision_weighted": round(float(precision_score(labels, preds, average="weighted", zero_division=0)), 4),
    "recall_weighted":    round(float(recall_score(labels, preds, average="weighted",    zero_division=0)), 4),
}

logger.info("\n--- Summary Metrics ---")
for k, v in summary_metrics.items():
    logger.info(f"  {k}: {v}")

# ---------------------------------------------------------------------------
# Step 10: Save evaluation results to JSON
#
# Saved alongside the model so you can reference exact numbers
# when writing the thesis results chapter without re-running evaluation.
# ---------------------------------------------------------------------------

eval_output = {
    "base_model":            BASE_MODEL,
    "dataset":               "coastalcph/lex_glue ledgar",
    "categories":            TARGET_CATEGORIES,
    "training_config": {
        "epochs":         EPOCHS,
        "batch_size":     BATCH_SIZE,
        "learning_rate":  LEARNING_RATE,
        "max_length":     MAX_LENGTH,
        "warmup_ratio":   WARMUP_RATIO,
        "weight_decay":   WEIGHT_DECAY,
        "seed":           42,
    },
    "per_category_results":  per_category_results,
    "summary_metrics":       summary_metrics,
    "confusion_matrix":      cm.tolist(),   # convert numpy array to JSON-serializable list
    "train_metrics":         train_result.metrics,
}

with open(RESULTS_PATH, "w") as f:
    json.dump(eval_output, f, indent=2)
logger.info(f"Evaluation results saved to {RESULTS_PATH}")

# ---------------------------------------------------------------------------
# Step 11: Save model and tokenizer
# ---------------------------------------------------------------------------

logger.info(f"\nSaving fine-tuned model to {SAVE_PATH}...")
trainer.save_model(SAVE_PATH)
tokenizer.save_pretrained(SAVE_PATH)

logger.info("=" * 60)
logger.info("Fine-tuning complete.")
logger.info(f"Model saved to: {SAVE_PATH}")
logger.info(f"Eval results saved to: {RESULTS_PATH}")
logger.info("")
logger.info("Next steps:")
logger.info("  1. Run: !zip -r legal-bert-model.zip ./models/legal-bert")
logger.info("  2. Download legal-bert-model.zip from the Colab Files panel")
logger.info("  3. Unzip and place contents in: backend/models/legal-bert/")
logger.info("  4. Restart your backend server")
logger.info("  5. Call GET /health to confirm Legal-BERT is loaded")
logger.info("=" * 60)