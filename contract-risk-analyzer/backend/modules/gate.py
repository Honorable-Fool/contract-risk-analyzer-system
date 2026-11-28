"""
gate.py — Intelligent Review Gate Module
Contract Risk Analyzer System
backend/modules/gate.py

The Review Gate sits between the scorer/explainer and the report assembler.
Its job is to evaluate whether the automated analysis is sufficient on its own,
or whether the contract should be escalated for human (legal) review.

Improvements over v1:
  1. All-conditions evaluation — every condition is checked, not just the first
  2. Fixed OOD detection variable mismatch (total vs len(clauses))
  3. escalation_level added — "ADVISORY", "WARNING", "CRITICAL"
  4. Referrals are labeled by jurisdiction and made configurable via REFERRAL_CONFIG
  5. escalation_summary added — short one-liner for frontend banners
  6. Condition 4 now uses scorer's cluster_warnings instead of reinventing proximity detection
  7. gate_metadata returned for thesis evaluation and logging
"""

import logging

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Jurisdiction Configuration
# Referrals are grouped by jurisdiction so the system can be adapted for
# different countries without rewriting the gate logic.
# Default is set to Philippines (PH) based on the project's target users.
# ---------------------------------------------------------------------------

JURISDICTION = "PH"   # Change to "INT" for generic international referrals

REFERRAL_CONFIG = {
    # Philippine-specific referrals
    "PH": {
        "employment": "a DOLE regional office or a licensed labor lawyer",
        "lease":      "a tenant rights organization or the Housing and Land Use Regulatory Board (HLURB)",
        "service":    "a licensed lawyer or the Integrated Bar of the Philippines (IBP) legal aid office",
        "ofw":        "the POEA office or a licensed OFW legal assistance center",
        "health_hmo": "the Insurance Commission of the Philippines (IC) at www.insurance.gov.ph or your HMO's member services hotline",
        "health_philhealth": "the PhilHealth member portal at www.philhealth.gov.ph or your nearest PhilHealth branch",
        "health_sss": "the SSS member portal at www.sss.gov.ph or your nearest SSS branch",
        "health_pagibig": "the Pag-IBIG Fund portal at www.pagibig.gov.ph or your nearest Pag-IBIG branch",
        "default":    "a licensed lawyer or your nearest IBP legal aid chapter",
    },
    # Generic international referrals (used as fallback)
    "INT": {
        "employment": "a licensed employment lawyer or local labor authority",
        "lease":      "a tenant rights organization or housing lawyer",
        "service":    "a licensed lawyer or your nearest legal aid office",
        "ofw":        "an overseas worker protection agency or licensed immigration lawyer",
        "health_hmo": "your national health insurance regulator or a licensed insurance lawyer",
        "health_philhealth": "your national health insurance authority",
        "health_sss": "your national social security authority",
        "health_pagibig": "your national housing fund authority",
        "default":    "a licensed lawyer or your nearest university legal aid clinic",
    },
}

# Active referral map — resolved from JURISDICTION at module load
REFERRAL_MAP = REFERRAL_CONFIG.get(JURISDICTION, REFERRAL_CONFIG["INT"])


# ---------------------------------------------------------------------------
# Escalation Level Definitions
# Three levels of escalation, mapped to specific conditions.
# Used by the frontend to determine banner severity and wording.
# ---------------------------------------------------------------------------

# ADVISORY   — system flagged something unusual but analysis is likely still useful
# WARNING    — model confidence is questionable; human review recommended
# CRITICAL   — contract is too risky or too unusual for automated analysis alone

ESCALATION_LEVELS = {
    1: "CRITICAL",    # CRI >= 71 — contract is objectively high risk
    2: "WARNING",     # HIGH severity clause with low model confidence
    3: "WARNING",     # Document is outside the system's reliable processing range
    4: "CRITICAL",    # Risk cluster detected by scorer (proximity-based)
    5: "ADVISORY",    # Too many low-confidence NO_RISK predictions (silent uncertainty)
}

# Short one-liner summaries for each condition — used in frontend banners and badges
ESCALATION_SUMMARIES = {
    1: "Critical risk score detected — do not sign without professional legal review.",
    2: "High-risk clause detected with uncertain model confidence — human review recommended.",
    3: "Document structure is outside this system's reliable range — results may be incomplete.",
    4: "Multiple high-risk clauses detected in close proximity — professional review required.",
    5: "A significant portion of this contract could not be classified reliably — review advised.",
}


# ---------------------------------------------------------------------------
# Contract Type Detection
# Keyword-based heuristic to identify the type of contract being analyzed.
# Used to select the most relevant referral resource for the user.
# ---------------------------------------------------------------------------

_CONTRACT_TYPE_KEYWORDS = {
    "ofw": [
        "poea", "ofw", "overseas", "deployment", "manning agency",
        "foreign employer", "worksite", "principal",
    ],
    # PhilHealth — checked before generic health to be more specific
    "health_philhealth": [
        "philhealth", "phil health", "philippine health insurance",
        "nhip", "national health insurance program",
        "philhealth contribution", "philhealth premium",
    ],
    # SSS health/sickness benefits
    "health_sss": [
        "social security system", "sss sickness", "sss maternity",
        "sss disability", "sss benefit", "sss contribution",
    ],
    # Pag-IBIG health/calamity benefits
    "health_pagibig": [
        "pag-ibig", "pagibig", "hdmf", "home development mutual fund",
        "pag-ibig contribution", "multi-purpose loan",
    ],
    # HMO and private health insurance — checked after government programs
    "health_hmo": [
        "hmo", "health maintenance", "health insurance", "medicard",
        "intellicare", "maxicare", "avega", "carenet", "healthway",
        "kaiser", "allianz", "axa health", "prudential health",
        "insured", "insurer", "policyholder", "beneficiary",
        "hospitalization", "outpatient", "inpatient", "confinement",
        "pre-existing", "waiting period", "deductible", "co-payment",
        "schedule of benefits", "benefit limit", "coverage",
        "premium", "enrollment", "dependent", "member",
    ],
    "employment": [
        "employee", "employer", "salary", "dole", "employment",
        "resignation", "termination", "probationary", "regularization",
        "13th month", "separation pay", "leave credits",
    ],
    "lease": [
        "tenant", "landlord", "lessor", "lessee", "lease",
        "rent", "rental", "unit", "premises", "eviction",
        "security deposit", "monthly rental",
    ],
    "service": [
        "service", "client", "deliverable", "freelance",
        "contractor", "scope of work", "milestone", "invoice",
        "retainer", "project", "consultant",
    ],
}


def _detect_contract_type(full_text: str) -> str:
    """
    Identify the contract type from keyword evidence.

    Rules:
      1. OFW only if a STRONG OFW term appears (poea, ofw, manning agency...).
         Generic words like "principal" or "overseas" are not enough.
      2. Government programs (PhilHealth, SSS, Pag-IBIG) win if their own
         terms appear.
      3. Everything else is scored by how many different keywords match
         (whole words only), and a type needs a minimum number of hits.
         The type with the most hits wins; ties go to the earlier type.
    """
    import re

    text_lower = full_text.lower()

    def _hits(keywords):
        count = 0
        for kw in keywords:
            if re.search(r"\b" + re.escape(kw) + r"s?\b", text_lower):
                count += 1
        return count

    # 1. OFW: strong terms only
    ofw_strong = ["poea", "ofw", "manning agency", "overseas filipino"]
    if _hits(ofw_strong) >= 1:
        return "ofw"

    # 2. Government programs: their own names are specific enough
    for gov_type in ("health_philhealth", "health_sss", "health_pagibig"):
        if _hits(_CONTRACT_TYPE_KEYWORDS.get(gov_type, [])) >= 1:
            return gov_type

    # 3. Scored types, each with a minimum number of different keyword hits
    min_hits = {"health_hmo": 3, "employment": 2, "lease": 2, "service": 2}
    best_type, best_hits = "default", 0
    for contract_type, minimum in min_hits.items():
        keywords = _CONTRACT_TYPE_KEYWORDS.get(contract_type, [])
        n = _hits(keywords)
        if n >= minimum and n > best_hits:
            best_type, best_hits = contract_type, n

    return best_type

# ---------------------------------------------------------------------------
# Escalation Result Builders
# ---------------------------------------------------------------------------

def _make_escalation_result(
    condition: int,
    full_text: str,
    all_triggered: list,
) -> dict:
    """
    Builds a single escalation entry for a given condition number.

    Args:
        condition    : the condition number (1–5)
        full_text    : full contract text (used for contract type detection)
        all_triggered: list of all condition numbers that fired (for compound escalation)

    Returns a structured escalation entry dict.
    """
    contract_type = _detect_contract_type(full_text)
    referral      = REFERRAL_MAP.get(contract_type, REFERRAL_MAP["default"])
    level         = ESCALATION_LEVELS.get(condition, "ADVISORY")
    summary       = ESCALATION_SUMMARIES.get(condition, "Automated review flagged this contract.")

    reason = (
        f"{summary} "
        f"The system detected Condition {condition} during automated analysis. "
        f"We recommend consulting {referral} before signing."
    )

    return {
        "condition":      condition,
        "level":          level,       # "ADVISORY" | "WARNING" | "CRITICAL"
        "summary":        summary,     # short one-liner for frontend banner
        "reason":         reason,      # full paragraph for report
        "referral":       referral,
        "contract_type":  contract_type,
        "jurisdiction":   JURISDICTION,
    }


def _no_escalation() -> dict:
    """
    Returns the standard no-escalation result.
    proceed_to_report is always True — the report is generated regardless.
    """
    return {
        "escalation":          False,
        "escalation_level":    None,
        "escalation_summary":  None,
        "escalation_reason":   None,
        "triggered_conditions": [],
        "referral":            None,
        "contract_type":       None,
        "jurisdiction":        JURISDICTION,
        "proceed_to_report":   True,     # report always generated
        "gate_metadata":       {
            "conditions_checked": 5,
            "conditions_triggered": 0,
            "highest_level": None,
        },
    }


# ---------------------------------------------------------------------------
# Individual Condition Checks
# Each function returns (triggered: bool, condition_number: int, detail: str)
# Keeping each condition as its own function makes them easy to unit-test
# independently — important for the thesis performance testing chapter.
# ---------------------------------------------------------------------------

def _check_condition_1(cri: float) -> tuple:
    """
    Condition 1: Critical CRI Score
    Triggers when the Contract Risk Index reaches the CRITICAL band (>= 71).
    At this level, the contract has an objectively dangerous concentration
    of high-severity clauses that warrants mandatory human review.
    """
    if cri >= 71:
        return True, 1, f"CRI score is {cri} — in the CRITICAL band (threshold: 71)"
    return False, 1, None


def _check_condition_2(scored_clauses: list) -> tuple:
    """
    Condition 2: High-Severity Clause with Low Model Confidence
    Triggers when any clause is classified as HIGH severity but the model's
    confidence score is below 0.72. This means the model is not sure enough
    about a dangerous clause — a false negative here could be harmful.

    Confidence threshold of 0.72 is deliberately stricter than the
    general CONFIDENCE_THRESHOLD (0.65) used in the classifier.
    """
    LOW_CONFIDENCE_THRESHOLD = 0.72
    for clause in scored_clauses:
        confidence = clause.get("confidence_score", 1.0)
        severity   = clause.get("severity", "NOT_FLAGGED")
        if severity == "HIGH" and confidence < LOW_CONFIDENCE_THRESHOLD:
            return (
                True, 2,
                f"Clause '{clause.get('clause_id')}' is HIGH severity "
                f"but confidence is only {confidence:.2f} (threshold: {LOW_CONFIDENCE_THRESHOLD})"
            )
    return False, 2, None


def _check_condition_3(clauses: list) -> tuple:
    """
    Condition 3: Out-of-Distribution Document Structure
    Triggers when the document's structural characteristics fall outside the
    range of contracts the system was designed to process reliably.

    OOD signals:
        - Fewer than 5 clauses     : document may be too short / malformed
        - More than 120 clauses    : document is unusually long and complex
        - Average clause > 180 words: clauses are unusually verbose
        - Double-linebreak ratio > 30%: document is poorly structured

    Two or more signals firing together triggers escalation.
    Using the segmenter clause list (not scored_clauses) for structural analysis
    because scored_clauses may have merged or dropped segments.
    """
    n = len(clauses)
    if n == 0:
        # Empty document — always OOD
        return True, 3, "No clauses were extracted from the document"

    avg_words  = sum(c.get("word_count", 0) for c in clauses) / n
    para_breaks = sum(
        1 for c in clauses
        if c.get("boundary_type") == "double_linebreak"
    )
    para_ratio = para_breaks / n

    ood_signals = []
    if n < 5:            ood_signals.append(f"too few clauses ({n} < 5)")
    if n > 120:          ood_signals.append(f"too many clauses ({n} > 120)")
    if avg_words > 180:  ood_signals.append(f"avg clause length too high ({avg_words:.0f} words > 180)")
    if para_ratio > 0.30: ood_signals.append(f"high double-linebreak ratio ({para_ratio:.2%} > 30%)")

    if len(ood_signals) >= 2:
        return (
            True, 3,
            "OOD signals: " + "; ".join(ood_signals)
        )
    return False, 3, None


def _check_condition_4(cluster_warnings: list) -> tuple:
    """
    Condition 4: Proximity-Based Risk Cluster (from scorer output)
    Triggers when the scorer has detected one or more risk clusters —
    sections of the contract where multiple high-risk clauses appear
    in close proximity (defined in scorer.py via CLUSTER_WINDOW).

    Using the scorer's cluster_warnings directly is more accurate than
    re-counting distinct HIGH categories here, because it incorporates
    positional context that a simple category count ignores.
    """
    if cluster_warnings and len(cluster_warnings) > 0:
        n_clusters   = len(cluster_warnings)
        total_flagged = sum(len(cw.get("flagged_ids", [])) for cw in cluster_warnings)
        return (
            True, 4,
            f"{n_clusters} risk cluster(s) detected with {total_flagged} total flagged clauses in proximity"
        )
    return False, 4, None


def _check_condition_5(scored_clauses: list) -> tuple:
    """
    Condition 5: Silent Uncertainty (High NO_RISK Low-Confidence Rate)
    Triggers when more than 15% of clauses are classified as NO_RISK but
    with confidence below 0.60. This is the "silent failure" condition —
    the model is not flagging clauses, but it is also not confident about
    the fact that they are safe. This pattern often appears when the contract
    uses unusual language or domain-specific terminology the model has not seen.

    This condition is the most novel contribution of the gate module and
    is worth discussing in the thesis methodology and results sections.
    """
    total = len(scored_clauses)
    if total == 0:
        return False, 5, None

    silent_uncertain = sum(
        1 for c in scored_clauses
        if c.get("predicted_category") == "NO_RISK"
        and c.get("confidence_score", 1.0) < 0.60
    )
    ratio = silent_uncertain / total

    if ratio > 0.15:
        return (
            True, 5,
            f"{silent_uncertain}/{total} clauses ({ratio:.1%}) are NO_RISK with confidence < 0.60"
        )
    return False, 5, None


# ---------------------------------------------------------------------------
# Level Priority Helper
# Used to determine the highest escalation level across all triggered conditions
# ---------------------------------------------------------------------------

_LEVEL_PRIORITY = {"CRITICAL": 3, "WARNING": 2, "ADVISORY": 1}


def _highest_level(levels: list) -> str:
    """Returns the highest escalation level string from a list of level strings."""
    if not levels:
        return None
    return max(levels, key=lambda l: _LEVEL_PRIORITY.get(l, 0))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def run_gate(
    scored_output: dict,
    clauses: list,
    full_text: str,
) -> dict:
    """
    Evaluates ALL 5 escalation conditions and returns a comprehensive gate result.

    Unlike v1 which stopped at the first triggered condition, this version checks
    all conditions so the report assembler and frontend have the full picture.
    The highest-severity triggered condition determines the overall escalation level.

    Args:
        scored_output : full output dict from scorer.score_clauses()
        clauses       : raw clause list from segmenter.segment_contract()
                        (used for structural OOD detection in Condition 3)
        full_text     : full extracted contract text from parser.parse_contract()
                        (used for contract type detection)

    Returns a dict containing:
        escalation           (bool)  True if any condition triggered
        escalation_level     (str)   "CRITICAL" | "WARNING" | "ADVISORY" | None
        escalation_summary   (str)   short one-liner for frontend banner
        escalation_reason    (str)   full explanation for the report
        triggered_conditions (list)  list of all triggered condition dicts
        referral             (str)   recommended resource based on contract type
        contract_type        (str)   detected contract type
        jurisdiction         (str)   active jurisdiction config
        proceed_to_report    (bool)  always True — report is always generated
        gate_metadata        (dict)  structured data for thesis evaluation logging
    """
    # Extract inputs
    cri              = scored_output.get("cri_score", 0.0)
    scored_clauses   = scored_output.get("scored_clauses", [])
    cluster_warnings = scored_output.get("cluster_warnings", [])

    # ------------------------------------------------------------------
    # Run all 5 conditions — collect ALL that trigger
    # ------------------------------------------------------------------
    condition_checks = [
        _check_condition_1(cri),
        _check_condition_2(scored_clauses),
        _check_condition_3(clauses),                 # uses segmenter clauses, not scored
        _check_condition_4(cluster_warnings),        # uses scorer's cluster output
        _check_condition_5(scored_clauses),
    ]

    triggered = []   # list of (condition_number, detail_str)
    for fired, condition_num, detail in condition_checks:
        if fired:
            triggered.append((condition_num, detail))
            logger.warning(
                f"Gate Condition {condition_num} triggered — {detail}"
            )

    # ------------------------------------------------------------------
    # No escalation path
    # ------------------------------------------------------------------
    if not triggered:
        logger.info("Gate: all conditions clear — no escalation.")
        return _no_escalation()

    # ------------------------------------------------------------------
    # Build escalation entries for all triggered conditions
    # ------------------------------------------------------------------
    escalation_entries = [
        _make_escalation_result(cond_num, full_text, [c for c, _ in triggered])
        for cond_num, _ in triggered
    ]

    # ------------------------------------------------------------------
    # Determine overall escalation level (highest across all triggered)
    # ------------------------------------------------------------------
    all_levels    = [e["level"] for e in escalation_entries]
    highest       = _highest_level(all_levels)

    # Primary entry = highest-level condition (for the main report banner)
    primary_entry = max(
        escalation_entries,
        key=lambda e: _LEVEL_PRIORITY.get(e["level"], 0)
    )

    # ------------------------------------------------------------------
    # Build gate_metadata for thesis evaluation logging
    # Records which conditions fired across test contracts so you can
    # report condition frequency distributions in your results chapter.
    # ------------------------------------------------------------------
    gate_metadata = {
        "conditions_checked":   5,
        "conditions_triggered": len(triggered),
        "triggered_condition_numbers": [c for c, _ in triggered],
        "triggered_details":    {str(c): d for c, d in triggered},
        "highest_level":        highest,
        "cri_at_gate":          cri,
        "total_clauses":        len(clauses),
        "total_scored":         len(scored_clauses),
        "cluster_count":        len(cluster_warnings),
    }

    logger.warning(
        f"Gate escalation — Level: {highest} | "
        f"Conditions triggered: {[c for c, _ in triggered]} | "
        f"CRI: {cri}"
    )

    return {
        # Primary escalation fields (used by report assembler and frontend)
        "escalation":           True,
        "escalation_level":     highest,
        "escalation_summary":   primary_entry["summary"],
        "escalation_reason":    primary_entry["reason"],
        "referral":             primary_entry["referral"],
        "contract_type":        primary_entry["contract_type"],
        "jurisdiction":         JURISDICTION,

        # All triggered conditions — full detail for the report
        "triggered_conditions": escalation_entries,

        # Always True — the report is generated even when escalation fires
        "proceed_to_report":    True,

        # Structured metadata for thesis evaluation logging
        "gate_metadata":        gate_metadata,
    }