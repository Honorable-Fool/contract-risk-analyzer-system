"""
classifier.py — Legal-BERT Clause Classification Module
Contract Risk Analyzer System
backend/modules/classifier.py

Improvements over v1:
  1. Batched inference — processes multiple clauses in one forward pass
  2. Device handling — auto-detects CUDA / MPS / CPU
  3. Sigmoid instead of softmax — correct for multi-label classification
  4. Graceful fallback — if model not found, returns rule-based heuristic results
  5. MODEL_PATH from environment variable with config fallback
  6. Top-k secondary labels returned for richer risk scoring in Step 04
"""

import os
import logging
import numpy as np
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))
from modules.rules import apply_rules

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
MODEL_PATH = os.environ.get("LEGAL_BERT_MODEL_PATH", "./models/legal-bert")

CATEGORIES = [
    "PENALTY",
    "AUTO_RENEWAL",
    "LIABILITY_WAIVER",
    "ARBITRATION",
    "UNILATERAL_AMENDMENT",
    "NO_RISK",
]

# Sigmoid threshold: a category is "active" if its score exceeds this
CONFIDENCE_THRESHOLD = 0.50

# Top-k secondary labels to return alongside the primary prediction
TOP_K = 3

# Batch size for inference — tune down if you hit memory issues
BATCH_SIZE = 16

# ---------------------------------------------------------------------------
# Device selection
# ---------------------------------------------------------------------------

def _get_device():
    """Auto-select the best available device."""
    try:
        import torch
        if torch.cuda.is_available():
            logger.info("Classifier: using CUDA")
            return torch.device("cuda")
        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            logger.info("Classifier: using MPS (Apple Silicon)")
            return torch.device("mps")
    except ImportError:
        pass
    logger.info("Classifier: using CPU")
    return "cpu"

# ---------------------------------------------------------------------------
# Model loading — lazy with graceful fallback
# ---------------------------------------------------------------------------

_tokenizer = None
_model     = None
_device    = None
_model_loaded = False

def _load_model():
    """
    Load tokenizer and model once. Sets _model_loaded = False on failure
    so the heuristic fallback can be used transparently.
    """
    global _tokenizer, _model, _device, _model_loaded

    if _model_loaded:
        return True

    try:
        import torch
        from transformers import AutoTokenizer, AutoModelForSequenceClassification

        if not os.path.exists(MODEL_PATH):
            logger.warning(
                f"Model path '{MODEL_PATH}' not found. "
                "Classifier will use heuristic fallback until model is available."
            )
            _model_loaded = False
            return False

        logger.info(f"Loading Legal-BERT from '{MODEL_PATH}' ...")
        _device    = _get_device()
        _tokenizer = AutoTokenizer.from_pretrained(MODEL_PATH)
        _model     = AutoModelForSequenceClassification.from_pretrained(MODEL_PATH)
        _model.to(_device)
        _model.eval()
        _model_loaded = True
        logger.info("Legal-BERT loaded successfully.")
        return True

    except Exception as e:
        logger.error(f"Failed to load Legal-BERT: {e}")
        _model_loaded = False
        return False


# ---------------------------------------------------------------------------
# Heuristic fallback (keyword-based)
# Used when the fine-tuned model is not yet available
# ---------------------------------------------------------------------------

_HEURISTIC_KEYWORDS = {
    "PENALTY": [
        "penalty", "liquidated damages", "fine", "breach", "forfeit",
        "punitive", "damages shall", "liable for damages",
    ],
    "AUTO_RENEWAL": [
        "automatically renew", "auto-renew", "automatically extends",
        "renewal term", "unless terminated", "evergreen", "rolling term",
    ],
    "LIABILITY_WAIVER": [
        "waive", "waiver", "no liability", "not liable", "disclaim",
        "limitation of liability", "in no event shall", "exclude liability",
        "consequential damages",
    ],
    "ARBITRATION": [
        "arbitration", "arbitrate", "binding arbitration", "waive.*jury",
        "dispute resolution", "adr", "american arbitration",
        "jams", "class action waiver",
    ],
    "UNILATERAL_AMENDMENT": [
        "sole discretion", "may amend", "right to modify", "reserves the right",
        "may change", "without notice", "at any time", "unilaterally",
    ],
}

def _heuristic_classify(text: str) -> dict:
    """
    Keyword-based fallback classifier.
    Returns same schema as the model-based classifier.
    """
    import re
    text_lower = text.lower()
    scores = {cat: 0.0 for cat in CATEGORIES}

    for category, keywords in _HEURISTIC_KEYWORDS.items():
        hits = sum(1 for kw in keywords if re.search(kw, text_lower))
        if hits > 0:
            # Crude score: each hit adds 0.2, capped at 0.9
            scores[category] = min(0.2 * hits, 0.90)

    # NO_RISK gets a baseline score
    if all(v == 0.0 for cat, v in scores.items() if cat != "NO_RISK"):
        scores["NO_RISK"] = 0.85
    else:
        scores["NO_RISK"] = max(0.0, 0.5 - max(
            v for cat, v in scores.items() if cat != "NO_RISK"
        ))

    scores = {cat: round(float(v), 4) for cat, v in scores.items()}
    predicted = max(scores, key=scores.get)
    confidence = scores[predicted]

    sorted_scores = sorted(
        [{"category": c, "score": s} for c, s in scores.items()],
        key=lambda x: x["score"],
        reverse=True,
    )

    return {
        "predicted_category":   predicted,
        "confidence_score":     confidence,
        "all_scores":           scores,
        "top_k_labels":         sorted_scores[:TOP_K],
        "is_high_risk":         predicted != "NO_RISK" and confidence >= CONFIDENCE_THRESHOLD,
        "classifier_source":    "heuristic_fallback",
    }


# ---------------------------------------------------------------------------
# Core inference — single clause (used internally)
# ---------------------------------------------------------------------------

def _model_classify_batch(texts: list) -> list:
    """
    Run Legal-BERT inference on a batch of texts.
    Uses sigmoid (not softmax) — correct for multi-label classification
    where categories are not mutually exclusive.

    Returns a list of raw result dicts (one per text).
    """
    import torch

    inputs = _tokenizer(
        texts,
        return_tensors="pt",
        truncation=True,
        max_length=512,
        padding=True,
    )
    # Move inputs to the same device as the model
    inputs = {k: v.to(_device) for k, v in inputs.items()}

    with torch.no_grad():
        outputs = _model(**inputs)

    # sigmoid: each category is independent — a clause CAN be both PENALTY and ARBITRATION
    probs = torch.sigmoid(outputs.logits).cpu().numpy()  # shape: (batch, num_labels)

    results = []
    for row in probs:
        scores = {cat: round(float(p), 4) for cat, p in zip(CATEGORIES, row)}

        # Primary prediction: highest sigmoid score
        predicted  = max(scores, key=scores.get)
        confidence = scores[predicted]

        # Top-k: all categories sorted by score descending
        sorted_scores = sorted(
            [{"category": c, "score": s} for c, s in scores.items()],
            key=lambda x: x["score"],
            reverse=True,
        )

        # Active labels: all categories above threshold (multi-label output)
        active_labels = [
            entry["category"]
            for entry in sorted_scores
            if entry["score"] >= CONFIDENCE_THRESHOLD and entry["category"] != "NO_RISK"
        ]

        results.append({
            "predicted_category": predicted,
            "confidence_score":   confidence,
            "all_scores":         scores,
            "top_k_labels":       sorted_scores[:TOP_K],
            "active_labels":      active_labels,   # multi-label output for Step 04
            "is_high_risk":       len(active_labels) > 0,
            "classifier_source":  "legal_bert",
        })

    return results


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def classify_clause(clause_text: str) -> dict:
    """
    Classify a single clause string.
    Automatically uses Legal-BERT if available, heuristic fallback otherwise.

    Returns:
        predicted_category  (str)   highest-scoring category
        confidence_score    (float) sigmoid score of predicted category
        all_scores          (dict)  {category: score} for all categories
        top_k_labels        (list)  top-k [{category, score}] sorted by score
        active_labels       (list)  all categories above CONFIDENCE_THRESHOLD
        is_high_risk        (bool)  True if any non-NO_RISK label exceeds threshold
        classifier_source   (str)   "legal_bert" or "heuristic_fallback"
    """
    if _load_model():
        return _model_classify_batch([clause_text])[0]
    return _heuristic_classify(clause_text)


def classify_all(clauses: list, batch_size: int = BATCH_SIZE) -> list:
    """
    Classify a list of clause dicts (output of segmenter.segment_contract).
    Uses batched inference for efficiency.

    Each input clause dict is merged with its classification result.

    Args:
        clauses     : list of clause dicts from segmenter
        batch_size  : number of clauses per forward pass (default: BATCH_SIZE)

    Returns:
        list of clause dicts enriched with classification fields
    """
    if not clauses:
        return []

    model_available = _load_model()

    # Extract texts — prefer normalized_text (Legal-BERT ready), fall back to raw
    texts = [
        c.get("normalized_text") or c.get("clause_text", "")
        for c in clauses
    ]

    results = []

    if model_available:
        # Process in batches
        all_preds = []
        for i in range(0, len(texts), batch_size):
            batch_texts = texts[i: i + batch_size]
            batch_preds = _model_classify_batch(batch_texts)
            all_preds.extend(batch_preds)
            logger.info(
                f"Classified batch {i // batch_size + 1}/"
                f"{(len(texts) + batch_size - 1) // batch_size}"
            )
    else:
        # Heuristic fallback — clause by clause (fast enough without model)
        all_preds = [_heuristic_classify(t) for t in texts]

        # Merge clause metadata with classification results
    for clause, pred in zip(clauses, all_preds):
        results.append(apply_rules({**clause, **pred}))

    return results


def get_classifier_status() -> dict:
    """
    Returns the current status of the classifier.
    Useful for the /health endpoint in the FastAPI app (Step 08).
    """
    loaded = _load_model()
    return {
        "model_loaded":   loaded,
        "model_path":     MODEL_PATH,
        "device":         str(_device) if _device else "not initialized",
        "categories":     CATEGORIES,
        "threshold":      CONFIDENCE_THRESHOLD,
        "inference_mode": "legal_bert" if loaded else "heuristic_fallback",
    }