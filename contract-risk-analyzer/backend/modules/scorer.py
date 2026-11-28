"""
scorer.py — Risk Scoring Module
Contract Risk Analyzer System
backend/modules/scorer.py

Improvements over v1:
  1. Corrected CRI formula — based on flagged clause density, not raw sum / total*3
  2. Position and density weighting — late-buried clauses flagged, cluster detection
  3. Compound risk pairing weights — dangerous category combinations score higher
  4. Per-category base risk weights — LIABILITY_WAIVER > PENALTY > others
  5. LOW severity clauses contribute proportionally to CRI
  6. Confidence-weighted severity scores — 0.95 confidence != 0.66 confidence
  7. flagged_ratio, density_warning, cluster_warnings added to output
"""

import logging
import math

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Category Base Weights
# Reflects how inherently dangerous each category is regardless of confidence.
# Scale: 1.0 (baseline) to 2.0 (most severe)
# ---------------------------------------------------------------------------

CATEGORY_BASE_WEIGHTS = {
    "LIABILITY_WAIVER":     2.0,   # removes legal recourse entirely
    "PENALTY":              1.8,   # direct financial harm
    "ARBITRATION":          1.6,   # removes court access
    "UNILATERAL_AMENDMENT": 1.5,   # one-sided power imbalance
    "AUTO_RENEWAL":         1.2,   # financial trap but more recoverable
    "NO_RISK":              0.0,
    "DEFAULT_REMEDIES":     1.7,
    "INTEREST_CHARGES":     1.5,
    "INDEMNIFICATION":      1.6,
    "NON_REFUNDABLE":       1.3,
}

# ---------------------------------------------------------------------------
# Severity Rubric — per-category confidence thresholds
# ---------------------------------------------------------------------------

SEVERITY_RUBRIC = {
    "PENALTY":              {"HIGH": 0.60, "MEDIUM": 0.50},
    "AUTO_RENEWAL":         {"HIGH": 0.58, "MEDIUM": 0.50},
    "LIABILITY_WAIVER":     {"HIGH": 0.60, "MEDIUM": 0.50},
    "ARBITRATION":          {"HIGH": 0.58, "MEDIUM": 0.50},
    "UNILATERAL_AMENDMENT": {"HIGH": 0.55, "MEDIUM": 0.50},
}

# Numeric severity levels (used in weighted scoring)
SEVERITY_NUMERIC = {"HIGH": 3, "MEDIUM": 2, "LOW": 1, "NOT_FLAGGED": 0}

# ---------------------------------------------------------------------------
# Dangerous Category Pairings
# If a clause has multiple active_labels matching a pair, apply a multiplier.
# ---------------------------------------------------------------------------

COMPOUND_RISK_PAIRS = {
    frozenset(["LIABILITY_WAIVER", "ARBITRATION"]):          1.5,  # no damages + no court
    frozenset(["PENALTY", "UNILATERAL_AMENDMENT"]):          1.4,  # penalty that can be changed
    frozenset(["AUTO_RENEWAL", "PENALTY"]):                  1.3,  # trapped + penalized for leaving
    frozenset(["LIABILITY_WAIVER", "UNILATERAL_AMENDMENT"]): 1.3,  # waived + terms can change
    frozenset(["ARBITRATION", "PENALTY"]):                   1.2,  # can't sue + owes money
}

# ---------------------------------------------------------------------------
# CRI Bands
# ---------------------------------------------------------------------------

CRI_BANDS = [
    (0,   20,  "LOW RISK",      "Contract appears standard. Review flagged items for personal relevance."),
    (21,  45,  "MODERATE RISK", "Several concerning clauses detected. Legal review recommended."),
    (46,  70,  "HIGH RISK",     "Multiple high-severity clauses detected. Do not sign without legal advice."),
    (71,  100, "CRITICAL RISK", "Contract contains predatory or highly unusual terms. Strongly advise against signing without a lawyer."),
]

# Density threshold: if more than this fraction of clauses are flagged, add density penalty
DENSITY_PENALTY_THRESHOLD = 0.30   # 30% of clauses flagged triggers warning
DENSITY_PENALTY_BONUS     = 8.0    # extra CRI points added when threshold exceeded

# Cluster window: N consecutive clauses — if majority are flagged, it's a risk cluster
CLUSTER_WINDOW = 5
CLUSTER_TRIGGER_RATIO = 0.6  # 3 out of 5 consecutive clauses flagged = cluster

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _get_compound_multiplier(active_labels: list) -> float:
    """
    Check if any dangerous pairing exists in active_labels.
    Returns the highest matching multiplier, or 1.0 if none.
    """
    if not active_labels or len(active_labels) < 2:
        return 1.0

    label_set = set(active_labels)
    best = 1.0
    for pair, multiplier in COMPOUND_RISK_PAIRS.items():
        if pair.issubset(label_set):
            best = max(best, multiplier)
    return best


def _get_severity(
    category: str,
    confidence: float,
    active_labels: list,
) -> tuple:
    """
    Returns (severity_label, base_severity_score).
    Compound risk with specific dangerous pairings upgrades to HIGH.
    """
    if category == "NO_RISK":
        return "NOT_FLAGGED", 0

    # Compound risk with dangerous pairing = automatic HIGH
    compound_mult = _get_compound_multiplier(active_labels)
    if compound_mult > 1.0 and len(active_labels) >= 2:
        return "HIGH", 3

    rubric = SEVERITY_RUBRIC.get(category, {"HIGH": 0.80, "MEDIUM": 0.65})
    if confidence >= rubric["HIGH"]:
        return "HIGH", 3
    elif confidence >= rubric["MEDIUM"]:
        return "MEDIUM", 2
    else:
        return "LOW", 1


def _confidence_weight(confidence: float) -> float:
    """
    Maps confidence score to a weight multiplier in range [0.7, 1.0].
    Higher confidence = higher weight. Uses a mild log curve so that
    the difference between 0.90 and 0.95 is meaningful but not extreme.
    """
    # Clamp to valid range
    confidence = max(0.0, min(1.0, confidence))
    # Log curve: weight = 0.7 + 0.3 * log10(1 + 9 * confidence)
    return round(0.7 + 0.3 * math.log10(1 + 9 * confidence), 4)


def _position_weight(clause_index: int, total_clauses: int) -> float:
    """
    Clauses buried in the final 20% of a contract get a 1.15x position penalty.
    Clauses in the middle 60% are neutral (1.0x).
    Clauses in the first 20% get a slight bonus (1.05x) — they set the tone.
    """
    if total_clauses == 0:
        return 1.0
    ratio = clause_index / total_clauses
    if ratio >= 0.80:
        return 1.15   # buried at end — higher risk
    elif ratio <= 0.20:
        return 1.05   # front-loaded terms
    return 1.0


def _detect_clusters(scored_clauses: list) -> list:
    """
    Scan with a sliding window of CLUSTER_WINDOW clauses.
    If >= CLUSTER_TRIGGER_RATIO are flagged, record the cluster.
    Returns a list of cluster dicts: {start_index, end_index, clause_ids}
    """
    clusters = []
    n = len(scored_clauses)

    for i in range(n - CLUSTER_WINDOW + 1):
        window = scored_clauses[i: i + CLUSTER_WINDOW]
        flagged = [c for c in window if c["severity"] != "NOT_FLAGGED"]
        if len(flagged) / CLUSTER_WINDOW >= CLUSTER_TRIGGER_RATIO:
            clusters.append({
                "start_index": i,
                "end_index":   i + CLUSTER_WINDOW - 1,
                "clause_ids":  [c["clause_id"] for c in window],
                "flagged_ids": [c["clause_id"] for c in flagged],
                "page_numbers": list({
                    c.get("page_number") for c in flagged
                    if c.get("page_number") is not None
                }),
            })

    # Merge overlapping clusters
    if not clusters:
        return []
    merged = [clusters[0]]
    for c in clusters[1:]:
        if c["start_index"] <= merged[-1]["end_index"]:
            merged[-1]["end_index"]   = max(merged[-1]["end_index"], c["end_index"])
            merged[-1]["clause_ids"]  = list(dict.fromkeys(
                merged[-1]["clause_ids"] + c["clause_ids"]
            ))
            merged[-1]["flagged_ids"] = list(dict.fromkeys(
                merged[-1]["flagged_ids"] + c["flagged_ids"]
            ))
        else:
            merged.append(c)
    return merged


def _get_cri_band(cri: float) -> dict:
    for lo, hi, band, interp in CRI_BANDS:
        if lo <= cri <= hi:
            return {"band": band, "interpretation": interp}
    return {"band": "UNKNOWN", "interpretation": ""}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# CRI whole-contract settings
# CRI = severity_component * (BREADTH_FLOOR + (1 - BREADTH_FLOOR) * breadth)
#   severity_component : 0-100, how severe the flagged clauses are on average
#   breadth            : 0-1, flagged_ratio / CRI_BREADTH_FULL_AT (capped at 1)
# ---------------------------------------------------------------------------

CRI_BREADTH_FULL_AT = 0.30   # 30% of clauses flagged = full breadth
CRI_BREADTH_FLOOR   = 0.40   # a contract with very few flags still keeps 40% of its severity


def score_clauses(classified: list) -> dict:
    """
    Accepts the output of classifier.classify_all().

    CRI Formula (whole-contract version):
        weighted      = severity_numeric * category_weight * confidence_weight
                        * compound_multiplier * position_weight   (per flagged clause)
        severity_cmp  = (sum of weighted / (flagged_count * 3 * 2.0 * 1.15)) * 100
        breadth       = min(1, flagged_ratio / CRI_BREADTH_FULL_AT)
        cri           = severity_cmp * (CRI_BREADTH_FLOOR + (1 - CRI_BREADTH_FLOOR) * breadth)

    Returns:
        scored_clauses, cri_score, cri_band, cri_interpretation,
        severity_distribution, category_summary, flagged_count, total_clauses,
        flagged_ratio, density_warning, cluster_warnings, cri_breakdown
    """
    if not classified:
        return {
            "scored_clauses":        [],
            "cri_score":             0.0,
            "cri_band":              "LOW RISK",
            "cri_interpretation":    CRI_BANDS[0][3],
            "severity_distribution": {"HIGH": 0, "MEDIUM": 0, "LOW": 0},
            "category_summary":      {},
            "flagged_count":         0,
            "total_clauses":         0,
            "flagged_ratio":         0.0,
            "density_warning":       False,
            "cluster_warnings":      [],
            "cri_breakdown":         {"severity_component": 0.0, "breadth": 0.0, "breadth_factor": 0.0},
        }

    total_clauses = len(classified)
    scored        = []
    raw_score     = 0.0
    max_possible  = 0.0
    category_summary = {}

    for idx, clause in enumerate(classified):
        category      = clause.get("predicted_category", "NO_RISK")
        confidence    = clause.get("confidence_score", 0.0)
        active_labels = clause.get("active_labels", [])
        is_high_risk  = clause.get("is_high_risk", False)

        if not is_high_risk or category == "NO_RISK":
            scored.append({
                **clause,
                "severity":            "NOT_FLAGGED",
                "severity_score":      0,
                "weighted_risk_score": 0.0,
            })
            continue

        # --- Compute weighted risk score ---
        severity_label, severity_num = _get_severity(category, confidence, active_labels)
        if clause.get("rule_severity") in ("HIGH", "MEDIUM", "LOW"):
            severity_label = clause["rule_severity"]
            severity_num   = SEVERITY_NUMERIC[severity_label]
        cat_weight      = CATEGORY_BASE_WEIGHTS.get(category, 1.0)
        conf_w          = _confidence_weight(confidence)
        compound_mult   = _get_compound_multiplier(active_labels)
        pos_w           = _position_weight(idx, total_clauses)

        weighted = severity_num * cat_weight * conf_w * compound_mult * pos_w
        raw_score    += weighted
        max_possible += 3 * 2.0 * 1.0 * 1.0 * 1.15   # max severity * max weight * max conf * max compound * max pos

        category_summary[category] = category_summary.get(category, 0) + 1

        # Also account for secondary active labels in category summary
        for label in active_labels:
            if label != category:
                category_summary[label] = category_summary.get(label, 0) + 1

        scored.append({
            **clause,
            "severity":            severity_label,
            "severity_score":      severity_num,
            "weighted_risk_score": round(weighted, 4),
        })

    # --- CRI Calculation (whole contract) ---
    flagged_clauses = [c for c in scored if c["severity"] != "NOT_FLAGGED"]
    flagged_count   = len(flagged_clauses)
    flagged_ratio   = round(flagged_count / total_clauses, 4) if total_clauses > 0 else 0.0

    # Severity: how bad are the flagged clauses (0-100)
    if max_possible > 0:
        severity_component = (raw_score / max_possible) * 100
    else:
        severity_component = 0.0

    # Breadth: how much of the whole contract is flagged (0-1)
    breadth        = min(1.0, flagged_ratio / CRI_BREADTH_FULL_AT)
    breadth_factor = CRI_BREADTH_FLOOR + (1.0 - CRI_BREADTH_FLOOR) * breadth

    cri = round(min(100.0, severity_component * breadth_factor), 1)

    # density_warning is still reported (frontend/thesis), but no longer adds points
    density_warning = flagged_ratio > DENSITY_PENALTY_THRESHOLD

    # --- Cluster detection ---
    cluster_warnings = _detect_clusters(scored)

    # --- Severity distribution ---
    severity_distribution = {
        "HIGH":   sum(1 for c in scored if c["severity"] == "HIGH"),
        "MEDIUM": sum(1 for c in scored if c["severity"] == "MEDIUM"),
        "LOW":    sum(1 for c in scored if c["severity"] == "LOW"),
    }

    cri_info = _get_cri_band(cri)

    logger.info(
        f"Scoring complete — CRI: {cri} ({cri_info['band']}) | "
        f"severity: {severity_component:.1f} x breadth factor: {breadth_factor:.2f} | "
        f"Flagged: {flagged_count}/{total_clauses} ({flagged_ratio*100:.1f}%) | "
        f"HIGH: {severity_distribution['HIGH']} | "
        f"MEDIUM: {severity_distribution['MEDIUM']} | "
        f"LOW: {severity_distribution['LOW']} | "
        f"Clusters: {len(cluster_warnings)} | "
        f"Density warning: {density_warning}"
    )

    return {
        "scored_clauses":        scored,
        "cri_score":             cri,
        "cri_band":              cri_info["band"],
        "cri_interpretation":    cri_info["interpretation"],
        "severity_distribution": severity_distribution,
        "category_summary":      category_summary,
        "flagged_count":         flagged_count,
        "total_clauses":         total_clauses,
        "flagged_ratio":         flagged_ratio,
        "density_warning":       density_warning,
        "cluster_warnings":      cluster_warnings,
        "cri_breakdown": {
            "severity_component": round(severity_component, 1),
            "breadth":            round(breadth, 3),
            "breadth_factor":     round(breadth_factor, 3),
        },
    }