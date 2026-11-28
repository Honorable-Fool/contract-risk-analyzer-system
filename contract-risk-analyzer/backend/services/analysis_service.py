"""
analysis_service.py — The existing 7-stage pipeline, lifted out of app.py
Contract Risk Analyzer System
backend/services/analysis_service.py

This is the SAME logic that used to live inside the /analyze route
(parse -> segment -> classify -> score -> explain -> gate -> assemble).
No pipeline module (parser, segmenter, classifier, scorer, explainer, gate,
report) was modified. The only difference: the report's session_id is the
analysis id, and the result is returned to the caller instead of being kept
in an in-memory dict.

Pipeline modules are imported inside the function so this file (and the
account/ownership tests) can be loaded without spaCy / torch installed.
"""

import logging
import time

logger = logging.getLogger(__name__)


class PipelineError(Exception):
    """A user-presentable failure (message is safe to show to the client)."""
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def run_pipeline(file_bytes: bytes, filename: str, analysis_id: str) -> dict:
    """
    Returns:
        {
          "report":      dict  — exactly what assemble_report() returns,
          "all_clauses": list  — every explained clause (flagged + clean),
          "file_format": str,
          "timings":     dict
        }
    """
    from modules.parser     import parse_contract
    from modules.segmenter  import segment_contract
    from modules.classifier import classify_all
    from modules.scorer     import score_clauses
    from modules.explainer  import explain_all
    from modules.gate       import run_gate
    from modules.report     import assemble_report

    timings = {}

    # 1. Parse
    t0 = time.perf_counter()
    try:
        parsed = parse_contract(file_bytes, filename)
    except ValueError as e:
        # Full detail stays in the log; the client gets a clean message.
        logger.warning("[%s] Parse failed: %s", analysis_id, e)
        raise PipelineError(
            "This document could not be read. It may be corrupted, password-protected, "
            "or an unreadable scan. Try a different copy of the file."
        )
    timings["parsing"] = round(time.perf_counter() - t0, 4)

    # 2. Segment
    t0 = time.perf_counter()
    clauses = segment_contract(parsed)
    timings["segmenting"] = round(time.perf_counter() - t0, 4)
    if not clauses:
        raise PipelineError(
            "No clauses could be extracted from this document. "
            "The file may be empty, image-based (scanned PDF), or contain no readable text."
        )

    # 3. Classify
    t0 = time.perf_counter()
    classified = classify_all(clauses)
    timings["classifying"] = round(time.perf_counter() - t0, 4)

    # 4. Score
    t0 = time.perf_counter()
    scored_output = score_clauses(classified)
    timings["scoring"] = round(time.perf_counter() - t0, 4)

    # 5. Explain
    t0 = time.perf_counter()
    explain_output = explain_all(
        scored_clauses   = scored_output["scored_clauses"],
        cluster_warnings = scored_output.get("cluster_warnings", []),
    )
    timings["explaining"] = round(time.perf_counter() - t0, 4)

    # 6. Gate
    t0 = time.perf_counter()
    gate_result = run_gate(
        scored_output = scored_output,
        clauses       = clauses,
        full_text     = parsed["full_text"],
    )
    timings["gate"] = round(time.perf_counter() - t0, 4)

    # 7. Assemble
    t0 = time.perf_counter()
    report = assemble_report(
        session_id       = analysis_id,          # report["session_id"] == analysis id
        filename         = filename,
        file_format      = parsed["format"],
        explain_output   = explain_output,
        scored_output    = scored_output,
        gate_result      = gate_result,
        word_count       = parsed.get("word_count", 0),
        char_count       = parsed.get("char_count", 0),
        pipeline_timings = timings,
    )
    timings["assembling"] = round(time.perf_counter() - t0, 4)
    timings["total"]      = round(sum(timings.values()), 4)
    report["analysis_metadata"]["pipeline_timings"] = timings

    # Keep the OCR flag the frontend already looks for
    report.setdefault("document_stats", {})["source"] = parsed.get("source", "digital")

    return {
        "report":      report,
        "all_clauses": explain_output.get("explained_clauses", []),
        "file_format": parsed["format"],
        "timings":     timings,
    }
