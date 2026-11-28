"""
report.py — Report Assembly Module
Contract Risk Analyzer System
backend/modules/report.py

The Report Assembler is the final stage of the pipeline before the FastAPI
response is sent to the frontend. It collects outputs from every upstream
module and assembles them into a single, structured JSON report.

Pipeline flow:
    parser -> segmenter -> classifier -> scorer -> explainer -> gate -> report

Improvements over v1:
  1. Accepts full explain_all() output dict (not a flat list) — includes
     cluster_explanations which were previously silently dropped
  2. Cluster explanations included in report output
  3. risk_highlights — top 3 most dangerous clauses for frontend quick-read
  4. density_warning and flagged_ratio from scorer included in report header
  5. analysis_version and classifier_source tracked for thesis evaluation
  6. not_flagged_clauses replaced with not_flagged_count — avoids sending
     full clause text for every clean clause over the wire
  7. pipeline_timings field added for thesis processing time benchmarks
"""

import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module version — increment when pipeline logic changes significantly.
# Recorded in every report so thesis evaluation results can be traced
# back to the exact version of the system that produced them.
# ---------------------------------------------------------------------------

REPORT_VERSION = "1.0.0"

# ---------------------------------------------------------------------------
# Severity rank map — used for sorting and highlight selection.
# Defined here so it is consistent across all helper functions.
# ---------------------------------------------------------------------------

SEVERITY_RANK = {"HIGH": 3, "MEDIUM": 2, "LOW": 1, "NOT_FLAGGED": 0}

# ---------------------------------------------------------------------------
# Display colors per severity level.
# Duplicated from explainer.py intentionally — the report assembler should
# be self-contained so display logic does not depend on explainer being called.
# ---------------------------------------------------------------------------

SEVERITY_COLORS = {
    "HIGH":        "#E05C5C",
    "MEDIUM":      "#E08C3A",
    "LOW":         "#C8A930",
    "NOT_FLAGGED": "#888888",
}


# ---------------------------------------------------------------------------
# Internal Helpers
# ---------------------------------------------------------------------------

def _sort_flagged(clauses: list) -> list:
    """
    Sort flagged clauses by severity descending, then confidence descending
    within the same severity level.

    This ordering ensures the most dangerous, most certain clauses appear
    first in the report — which is the correct reading order for a non-legal
    user scanning results quickly.
    """
    return sorted(
        clauses,
        key=lambda c: (
            SEVERITY_RANK.get(c.get("severity"), 0),
            c.get("confidence_score", 0.0),
        ),
        reverse=True,
    )


def _build_risk_highlights(flagged_sorted: list, top_n: int = 3) -> list:
    """
    Extract the top N most dangerous clauses for the frontend quick-read panel.

    Each highlight contains only the fields needed for a compact card display:
    clause_id, plain_category_label, severity_badge, display_color,
    plain_summary, recommended_action, confidence_score, and page_number.

    Sending a trimmed highlight rather than the full clause dict keeps the
    top-of-report section lightweight even for large contracts.

    Args:
        flagged_sorted : clauses already sorted by severity + confidence
        top_n          : number of highlights to return (default: 3)

    Returns:
        list of trimmed highlight dicts, length <= top_n
    """
    highlights = []
    for clause in flagged_sorted[:top_n]:
        highlights.append({
            "clause_id":           clause.get("clause_id"),
            "plain_category_label":clause.get("plain_category_label",
                                              clause.get("predicted_category", "UNKNOWN")),
            "severity":            clause.get("severity"),
            "severity_badge":      clause.get("severity_badge",
                                              clause.get("severity", "Risk Detected")),
            "display_color":       clause.get("display_color",
                                              SEVERITY_COLORS.get(clause.get("severity"), "#888888")),
            "plain_summary":       clause.get("plain_summary"),
            "recommended_action":  clause.get("recommended_action"),
            "confidence_score":    clause.get("confidence_score", 0.0),
            "page_number":         clause.get("page_number"),
        })
    return highlights


def _build_category_summary(flagged: list) -> dict:
    """
    Count how many flagged clauses belong to each risk category.

    Example output:
        {"PENALTY": 2, "AUTO_RENEWAL": 1, "LIABILITY_WAIVER": 3}

    Used in the report header and by the frontend for the category breakdown chart.
    """
    summary = {}
    for clause in flagged:
        cat = clause.get("predicted_category", "UNKNOWN")
        summary[cat] = summary.get(cat, 0) + 1
    return summary


def _build_active_label_summary(flagged: list) -> dict:
    """
    Count compound risk occurrences across all flagged clauses.

    Unlike category_summary which counts the primary predicted category,
    this counts every active label (including secondary labels from the
    classifier's multi-label output). A clause with active_labels
    ["LIABILITY_WAIVER", "ARBITRATION"] contributes 1 to each.

    Used in the report to show which risk types appear most frequently
    when accounting for compound risk — a stronger signal than primary
    category alone.
    """
    summary = {}
    for clause in flagged:
        for label in clause.get("active_labels", []):
            summary[label] = summary.get(label, 0) + 1
    return summary


def _collect_classifier_sources(explained_clauses: list) -> dict:
    """
    Counts how many clauses were classified by Legal-BERT vs the heuristic
    fallback. Used for thesis evaluation — allows filtering results by
    inference mode when reporting precision/recall.

    Returns a dict like:
        {"legal_bert": 38, "heuristic_fallback": 4, "unknown": 0}
    """
    sources = {"legal_bert": 0, "heuristic_fallback": 0, "unknown": 0}
    for clause in explained_clauses:
        src = clause.get("classifier_source", "unknown")
        if src in sources:
            sources[src] += 1
        else:
            sources["unknown"] += 1
    return sources


def _build_not_flagged_summary(not_flagged: list) -> dict:
    """
    Count, IDs, and a short plain-language entry per clean clause.

    The old fields (count, clause_ids) stay, so the current frontend keeps working.
    The new "clauses" list lets the frontend show an explanation for every clause
    that was not flagged.
    """
    return {
        "count":      len(not_flagged),
        "clause_ids": [c.get("clause_id") for c in not_flagged],
        "clauses": [
            {
                "clause_id":     c.get("clause_id"),
                "clause_title":  c.get("clause_title"),
                "page_number":   c.get("page_number"),
                "plain_summary": c.get("plain_summary"),
                "no_risk_note":  c.get("no_risk_note"),
                "verifier_note": c.get("verifier_note"),
                "clause_text":   c.get("clause_text"),
            }
            for c in not_flagged
        ],
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def assemble_report(
    session_id:      str,
    filename:        str,
    file_format:     str,
    explain_output:  dict,
    scored_output:   dict,
    gate_result:     dict,
    word_count:      int  = 0,
    char_count:      int  = 0,
    pipeline_timings: dict = None,
) -> dict:
    """
    Assembles the final contract risk report from all pipeline module outputs.

    This function is the single collection point for the entire pipeline.
    It should be called once per analysis session, after all upstream modules
    have completed. The output is returned directly as the FastAPI JSON response.

    Args:
        session_id       : unique session UUID (generated in main.py)
        filename         : original uploaded filename (e.g. "contract_v2.pdf")
        file_format      : "pdf" or "docx" — from parser output
        explain_output   : full dict returned by explainer.explain_all()
                           must contain keys:
                             "explained_clauses"    (list)
                             "cluster_explanations" (list)
                             "flagged_count"        (int)
                             "has_clusters"         (bool)
        scored_output    : full dict returned by scorer.score_clauses()
                           must contain keys:
                             "cri_score", "cri_band", "cri_interpretation",
                             "severity_distribution", "flagged_count",
                             "total_clauses", "flagged_ratio", "density_warning",
                             "cluster_warnings", "category_summary"
        gate_result      : full dict returned by gate.run_gate()
        word_count       : total word count from parser output
        char_count       : total character count from parser output
        pipeline_timings : optional dict of stage_name -> duration_seconds
                           for thesis processing time benchmarks.
                           Example:
                             {
                               "parsing":     0.42,
                               "segmenting":  0.18,
                               "classifying": 3.71,
                               "scoring":     0.05,
                               "explaining":  0.03,
                               "gate":        0.01
                             }

    Returns:
        A single structured dict representing the complete report.
        This is serialized directly to JSON by FastAPI.
    """

    # ------------------------------------------------------------------
    # Unpack explainer output
    # explain_all() returns a dict — extract the components we need.
    # ------------------------------------------------------------------
    explained_clauses    = explain_output.get("explained_clauses", [])
    cluster_explanations = explain_output.get("cluster_explanations", [])
    has_clusters         = explain_output.get("has_clusters", False)

    # ------------------------------------------------------------------
    # Separate flagged and not-flagged clauses
    # ------------------------------------------------------------------
    flagged = [
        c for c in explained_clauses
        if c.get("severity") not in ("NOT_FLAGGED", None)
    ]
    not_flagged = [
        c for c in explained_clauses
        if c.get("severity") in ("NOT_FLAGGED", None)
    ]

    # ------------------------------------------------------------------
    # Sort flagged clauses: HIGH > MEDIUM > LOW, then by confidence
    # ------------------------------------------------------------------
    flagged_sorted = _sort_flagged(flagged)

    # Ensure display_color is set on every flagged clause
    # (explainer sets this, but we guarantee it here as a safety fallback)
    for clause in flagged_sorted:
        if not clause.get("display_color"):
            clause["display_color"] = SEVERITY_COLORS.get(
                clause.get("severity"), "#888888"
            )

    # ------------------------------------------------------------------
    # Build report sections
    # ------------------------------------------------------------------

    # Top-3 risk highlights for the frontend quick-read panel
    risk_highlights = _build_risk_highlights(flagged_sorted, top_n=3)

    # Category and compound label summaries
    category_summary     = _build_category_summary(flagged_sorted)
    active_label_summary = _build_active_label_summary(flagged_sorted)

    # Lightweight summary of non-flagged clauses (count + IDs only)
    not_flagged_summary = _build_not_flagged_summary(not_flagged)

    # Classifier source breakdown for thesis evaluation
    classifier_sources = _collect_classifier_sources(explained_clauses)

    # Clause counts and percentages
    total_clauses   = len(explained_clauses)
    total_flagged   = len(flagged_sorted)
    percent_flagged = round(
        (total_flagged / total_clauses * 100) if total_clauses > 0 else 0.0,
        1
    )

    # ------------------------------------------------------------------
    # Assemble the final report dict
    # ------------------------------------------------------------------
    report = {

        # ---------------------------------------------------------------
        # IDENTITY
        # Uniquely identifies this analysis session and the source file.
        # ---------------------------------------------------------------
        "session_id":      session_id,
        "filename":        filename,
        "format":          file_format,
        "analyzed_at":     datetime.now(timezone.utc).isoformat(),
        "report_version":  REPORT_VERSION,

        # ---------------------------------------------------------------
        # DOCUMENT STATISTICS
        # Raw metrics from the parser — used in the thesis parsing
        # reliability analysis section.
        # ---------------------------------------------------------------
        "document_stats": {
            "word_count":  word_count,
            "char_count":  char_count,
            "total_clauses":   total_clauses,
            "total_flagged":   total_flagged,
            "percent_flagged": percent_flagged,
            # flagged_ratio and density_warning from scorer
            # (flagged_ratio is 0.0-1.0 float; percent_flagged is 0-100)
            "flagged_ratio":   scored_output.get("flagged_ratio", 0.0),
            "density_warning": scored_output.get("density_warning", False),
        },

        # ---------------------------------------------------------------
        # CONTRACT RISK INDEX (CRI)
        # The primary risk signal — displayed prominently in the frontend.
        # ---------------------------------------------------------------
        "risk_index": {
            "cri_score":        scored_output.get("cri_score", 0.0),
            "cri_band":         scored_output.get("cri_band", "UNKNOWN"),
            "cri_interpretation": scored_output.get("cri_interpretation", ""),
        },

        # ---------------------------------------------------------------
        # RISK HIGHLIGHTS
        # Top 3 most dangerous clauses — compact cards for the report header.
        # Trimmed to essential fields only to keep the response lightweight.
        # ---------------------------------------------------------------
        "risk_highlights": risk_highlights,

        # ---------------------------------------------------------------
        # DISTRIBUTIONS & SUMMARIES
        # Used by the frontend for charts and breakdowns.
        # ---------------------------------------------------------------
        "severity_distribution": scored_output.get("severity_distribution", {}),
        "category_summary":      category_summary,
        "active_label_summary":  active_label_summary,

        # ---------------------------------------------------------------
        # FLAGGED CLAUSES
        # Full enriched clause dicts from the explainer, sorted by severity.
        # Each clause contains: clause_id, clause_text, normalized_text,
        # plain_category_label, severity, severity_badge, display_color,
        # plain_summary, risk_explanation, context_note, annotated_clause_text,
        # compound_risk_note, negotiation_tip, what_to_look_for,
        # recommended_action, context_signals, page_number,
        # boundary_type, boundary_confidence, word_count,
        # char_start, char_end, confidence_score, all_scores,
        # top_k_labels, active_labels, is_high_risk, classifier_source,
        # weighted_risk_score.
        # ---------------------------------------------------------------
        "flagged_clauses": flagged_sorted,

        # ---------------------------------------------------------------
        # NOT-FLAGGED CLAUSES SUMMARY
        # Count and IDs only — full text is not sent to save bandwidth.
        # The frontend can request individual clause details separately
        # via a dedicated endpoint if the user wants to browse clean clauses.
        # ---------------------------------------------------------------
        "not_flagged_summary": not_flagged_summary,

        # ---------------------------------------------------------------
        # CLUSTER EXPLANATIONS
        # Plain-language explanations of risk clusters detected by the scorer
        # and explained by the explainer. Empty list if no clusters found.
        # ---------------------------------------------------------------
        "cluster_explanations": cluster_explanations,
        "has_clusters":         has_clusters,

        # ---------------------------------------------------------------
        # ESCALATION GATE RESULT
        # Full gate output — escalation level, triggered conditions,
        # referral resource, contract type, jurisdiction, gate_metadata.
        # ---------------------------------------------------------------
        "escalation": gate_result,

        # ---------------------------------------------------------------
        # ANALYSIS METADATA
        # Records system-level details for thesis evaluation logging.
        # classifier_sources shows how many clauses used Legal-BERT vs
        # the heuristic fallback — essential for filtering evaluation results.
        # pipeline_timings records per-stage duration for processing time
        # benchmarks required by the thesis methodology.
        # ---------------------------------------------------------------
        "analysis_metadata": {
            "report_version":    REPORT_VERSION,
            "classifier_sources": classifier_sources,
            "pipeline_timings":  pipeline_timings or {},
            "gate_metadata":     gate_result.get("gate_metadata", {}),
        },
    }

    # ------------------------------------------------------------------
    # Log report summary
    # ------------------------------------------------------------------
    logger.info(
        f"Report assembled — "
        f"session: {session_id} | "
        f"file: {filename} | "
        f"clauses: {total_clauses} | "
        f"flagged: {total_flagged} ({percent_flagged}%) | "
        f"CRI: {report['risk_index']['cri_score']} ({report['risk_index']['cri_band']}) | "
        f"escalation: {gate_result.get('escalation', False)} | "
        f"clusters: {len(cluster_explanations)} | "
        f"bert_clauses: {classifier_sources.get('legal_bert', 0)} | "
        f"heuristic_clauses: {classifier_sources.get('heuristic_fallback', 0)}"
    )

    return report