"""
app.py — FastAPI Entry Point
Contract Risk Analyzer System
backend/app.py

Improvements over v1:
  1. explain_all() called correctly — passes cluster_warnings from scorer
  2. assemble_report() called with correct explain_output dict signature
  3. pipeline_timings measured and passed to report assembler
  4. File size checked before reading into memory via content-length header
  5. /clause/{session_id}/{clause_id} endpoint for browsing clean clauses
  6. In-memory session store (session_id -> report + full clause list)
  7. /health returns status of all pipeline modules, not just classifier
  8. Internal errors are logged in full but client receives clean messages
  9. ASGI-level body size limit middleware added
"""

import uuid
import time
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, UploadFile, File, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from modules.parser     import parse_contract
from modules.segmenter  import segment_contract
from modules.classifier import classify_all, get_classifier_status
from modules.scorer     import score_clauses
from modules.explainer  import explain_all
from modules.gate       import run_gate
from modules.report     import assemble_report

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration Constants
# ---------------------------------------------------------------------------

# Maximum upload size enforced at BOTH middleware level and handler level
MAX_FILE_SIZE_MB    = 10
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024

# Supported file extensions
ALLOWED_EXTENSIONS = (".pdf", ".docx")

# Maximum number of sessions to keep in memory at once.
# Oldest sessions are evicted when this limit is reached.
# For a thesis demo this is sufficient — a production system
# would use Redis or a database-backed session store.
MAX_SESSIONS = 50


# ---------------------------------------------------------------------------
# In-Memory Session Store
#
# Stores the full analysis output per session so the /clause endpoint
# can serve individual clause details without re-running the pipeline.
#
# Structure:
#   _session_store[session_id] = {
#       "report":           <assembled report dict>,
#       "all_clauses":      <list of all explained clause dicts>,
#       "created_at":       <ISO timestamp string>,
#   }
# ---------------------------------------------------------------------------

_session_store: dict = {}


def _store_session(session_id: str, report: dict, all_clauses: list) -> None:
    """
    Save a completed analysis to the in-memory session store.
    Evicts the oldest session if MAX_SESSIONS is reached.
    """
    if len(_session_store) >= MAX_SESSIONS:
        # Evict the oldest entry by insertion order (Python 3.7+ dicts are ordered)
        oldest_key = next(iter(_session_store))
        del _session_store[oldest_key]
        logger.info(f"Session store full — evicted oldest session: {oldest_key}")

    _session_store[session_id] = {
        "report":      report,
        "all_clauses": all_clauses,
        "created_at":  datetime.now(timezone.utc).isoformat(),
    }


def _get_session(session_id: str) -> dict | None:
    """Retrieve a session from the store. Returns None if not found."""
    return _session_store.get(session_id)


# ---------------------------------------------------------------------------
# ASGI Body Size Limit Middleware
#
# FastAPI/uvicorn buffers the entire request body before the route handler
# runs. Without this middleware, a 500MB file will be fully loaded into
# server memory before our handler can reject it.
# This middleware reads the Content-Length header and rejects oversized
# requests immediately, before any body bytes are read.
# ---------------------------------------------------------------------------

class MaxBodySizeMiddleware(BaseHTTPMiddleware):
    """
    Rejects requests whose Content-Length header exceeds MAX_FILE_SIZE_BYTES.
    Returns HTTP 413 Request Entity Too Large immediately.

    Note: Content-Length can be spoofed — the handler-level check in
    /analyze provides a second line of defence for chunked uploads.
    """
    async def dispatch(self, request: Request, call_next):
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > MAX_FILE_SIZE_BYTES:
                    return JSONResponse(
                        status_code=413,
                        content={
                            "detail": (
                                f"File exceeds the {MAX_FILE_SIZE_MB}MB size limit. "
                                f"Please upload a smaller file."
                            )
                        },
                    )
            except ValueError:
                pass   # malformed Content-Length — let the handler deal with it
        return await call_next(request)


# ---------------------------------------------------------------------------
# Module Health Checks
#
# Called by /health to verify each pipeline module is ready.
# Each check returns (module_name, status_dict).
# ---------------------------------------------------------------------------

def _check_spacy() -> dict:
    """Verify spaCy and the en_core_web_sm model are loaded."""
    try:
        import spacy
        nlp = spacy.load("en_core_web_sm")
        return {"status": "ok", "model": "en_core_web_sm"}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


def _check_parser() -> dict:
    """Verify pdfminer and python-docx are importable."""
    try:
        from pdfminer.high_level import extract_pages   # noqa: F401
        from docx import Document                       # noqa: F401
        return {"status": "ok"}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


def _check_torch() -> dict:
    """Verify PyTorch is available and report the active device."""
    try:
        import torch
        device = (
            "cuda"  if torch.cuda.is_available() else
            "mps"   if hasattr(torch.backends, "mps") and torch.backends.mps.is_available() else
            "cpu"
        )
        return {"status": "ok", "device": device, "torch_version": torch.__version__}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


# ---------------------------------------------------------------------------
# Lifespan — startup and shutdown events
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Runs once at startup to pre-warm the classifier.
    Pre-loading Legal-BERT at startup avoids a cold-start delay on the
    first /analyze request — important for thesis demo sessions.
    """
    logger.info("Starting Contract Risk Analyzer API...")
    try:
        status = get_classifier_status()
        if status["model_loaded"]:
            logger.info(f"Legal-BERT pre-loaded on {status['device']}")
        else:
            logger.warning(
                "Legal-BERT model not found at startup — "
                "heuristic fallback will be used until model is available."
            )
    except Exception as e:
        logger.error(f"Classifier pre-warm failed: {e}")
    yield
    # Shutdown
    logger.info("Shutting down — clearing session store.")
    _session_store.clear()


# ---------------------------------------------------------------------------
# FastAPI App
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Contract Risk Analyzer API",
    description=(
        "Automated detection of high-risk clauses in PDF and DOCX contracts "
        "using Legal-BERT and rule-based NLP. "
        "Built for the CICS De La Salle University – Dasmariñas thesis project."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# --- Middleware ---

# ASGI-level body size check (must be added before CORS)
app.add_middleware(MaxBodySizeMiddleware)

# CORS — allow the Vite dev server and any future production domain
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",   # Vite dev server
        "http://localhost:4173",   # Vite preview
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/health", summary="Health check for all pipeline modules")
def health():
    """
    Returns the operational status of every pipeline module.

    Checks:
      - parser    : pdfminer + python-docx importable
      - segmenter : spaCy en_core_web_sm loaded
      - classifier: Legal-BERT model status + active device
      - torch     : PyTorch version + device

    Used during thesis demos to diagnose issues quickly
    without restarting the server.
    """
    classifier_status = get_classifier_status()

    return {
        "status":    "ok",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "modules": {
            "parser":     _check_parser(),
            "segmenter":  _check_spacy(),
            "classifier": classifier_status,
            "torch":      _check_torch(),
        },
        "session_store": {
            "active_sessions": len(_session_store),
            "max_sessions":    MAX_SESSIONS,
        },
    }


@app.post("/analyze", summary="Analyze a contract document")
async def analyze_contract(file: UploadFile = File(...)):
    """
    Main analysis endpoint. Accepts a PDF or DOCX contract file.

    Pipeline stages (timed individually for thesis benchmarks):
        1. Parse     — extract text from PDF or DOCX
        2. Segment   — detect clause boundaries
        3. Classify  — Legal-BERT clause risk classification
        4. Score     — compute severity and CRI
        5. Explain   — generate plain-language explanations
        6. Gate      — intelligent review escalation check
        7. Assemble  — build final report JSON

    Returns:
        Full structured risk report (see report.py for schema).
        Report is also stored in the session store for clause browsing.
    """
    session_id = str(uuid.uuid4())
    logger.info(
        f"Analysis request — session: {session_id} | file: {file.filename}"
    )

    # ------------------------------------------------------------------
    # Validate file extension
    # Check before reading bytes to fail fast on obviously wrong files.
    # ------------------------------------------------------------------
    if not file.filename.lower().endswith(ALLOWED_EXTENSIONS):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported file format '{file.filename.split('.')[-1]}'. "
                f"Please upload a PDF or DOCX file."
            ),
        )

    # ------------------------------------------------------------------
    # Read file bytes
    # Handler-level size check provides second line of defence after
    # the middleware check (handles chunked uploads without Content-Length).
    # ------------------------------------------------------------------
    file_bytes = await file.read()

    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds the {MAX_FILE_SIZE_MB}MB size limit.",
        )

    if len(file_bytes) == 0:
        raise HTTPException(
            status_code=400,
            detail="The uploaded file is empty.",
        )

    # ------------------------------------------------------------------
    # Pipeline execution with per-stage timing
    # timings dict is passed to assemble_report() for thesis benchmarks.
    # ------------------------------------------------------------------
    timings = {}

    try:

        # Step 1: Parse
        logger.info(f"[{session_id}] Step 1: Parsing...")
        t0     = time.perf_counter()
        parsed = parse_contract(file_bytes, file.filename)
        timings["parsing"] = round(time.perf_counter() - t0, 4)
        logger.info(
            f"[{session_id}] Parsed — "
            f"{parsed.get('word_count', 0)} words | "
            f"format: {parsed.get('format')} | "
            f"time: {timings['parsing']}s"
        )

        # Step 2: Segment
        logger.info(f"[{session_id}] Step 2: Segmenting...")
        t0      = time.perf_counter()
        clauses = segment_contract(parsed)
        timings["segmenting"] = round(time.perf_counter() - t0, 4)

        if not clauses:
            raise HTTPException(
                status_code=422,
                detail=(
                    "No clauses could be extracted from this document. "
                    "The file may be empty, image-based (scanned PDF), "
                    "or contain no readable text."
                ),
            )

        logger.info(
            f"[{session_id}] Segmented — "
            f"{len(clauses)} clauses | "
            f"time: {timings['segmenting']}s"
        )

        # Step 3: Classify
        logger.info(f"[{session_id}] Step 3: Classifying {len(clauses)} clauses...")
        t0         = time.perf_counter()
        classified = classify_all(clauses)
        timings["classifying"] = round(time.perf_counter() - t0, 4)
        logger.info(
            f"[{session_id}] Classified — time: {timings['classifying']}s"
        )

        # Step 4: Score
        logger.info(f"[{session_id}] Step 4: Scoring...")
        t0             = time.perf_counter()
        scored_output  = score_clauses(classified)
        timings["scoring"] = round(time.perf_counter() - t0, 4)
        logger.info(
            f"[{session_id}] Scored — "
            f"CRI: {scored_output.get('cri_score')} ({scored_output.get('cri_band')}) | "
            f"flagged: {scored_output.get('flagged_count')} | "
            f"time: {timings['scoring']}s"
        )

        # Step 5: Explain
        # Pass BOTH scored_clauses AND cluster_warnings to explain_all()
        # so cluster explanations are generated correctly.
        logger.info(f"[{session_id}] Step 5: Explaining...")
        t0             = time.perf_counter()
        explain_output = explain_all(
            scored_clauses   = scored_output["scored_clauses"],
            cluster_warnings = scored_output.get("cluster_warnings", []),
        )
        timings["explaining"] = round(time.perf_counter() - t0, 4)
        logger.info(
            f"[{session_id}] Explained — "
            f"flagged: {explain_output.get('flagged_count')} | "
            f"clusters: {len(explain_output.get('cluster_explanations', []))} | "
            f"time: {timings['explaining']}s"
        )

        # Step 6: Gate
        logger.info(f"[{session_id}] Step 6: Running gate...")
        t0          = time.perf_counter()
        gate_result = run_gate(
            scored_output = scored_output,
            clauses       = clauses,
            full_text     = parsed["full_text"],
        )
        timings["gate"] = round(time.perf_counter() - t0, 4)
        logger.info(
            f"[{session_id}] Gate — "
            f"escalation: {gate_result.get('escalation')} | "
            f"level: {gate_result.get('escalation_level')} | "
            f"time: {timings['gate']}s"
        )

        # Step 7: Assemble report
        # Pass explain_output (full dict), not just the clause list.
        logger.info(f"[{session_id}] Step 7: Assembling report...")
        t0     = time.perf_counter()
        report = assemble_report(
            session_id       = session_id,
            filename         = file.filename,
            file_format      = parsed["format"],
            explain_output   = explain_output,        # full dict from explain_all()
            scored_output    = scored_output,
            gate_result      = gate_result,
            word_count       = parsed.get("word_count", 0),
            char_count       = parsed.get("char_count", 0),
            pipeline_timings = timings,               # per-stage benchmark data
        )
        timings["assembling"] = round(time.perf_counter() - t0, 4)
        timings["total"]      = round(sum(timings.values()), 4)

        # Update the timings in the report now that assembling time is known
        report["analysis_metadata"]["pipeline_timings"] = timings

        # ------------------------------------------------------------------
        # Store session for /clause endpoint
        # all_clauses includes both flagged and not-flagged with full text.
        # ------------------------------------------------------------------
        _store_session(
            session_id  = session_id,
            report      = report,
            all_clauses = explain_output.get("explained_clauses", []),
        )

        logger.info(
            f"[{session_id}] Analysis complete — "
            f"CRI: {scored_output.get('cri_score')} | "
            f"total time: {timings['total']}s"
        )

        return report

    except HTTPException:
        # Re-raise validation errors as-is (400, 413, 422)
        raise

    except Exception as e:
        # Log the full exception internally but send a clean message to the client.
        # Never expose internal paths, module names, or stack traces to the frontend.
        logger.exception(
            f"[{session_id}] Analysis failed — file: {file.filename} | error: {e}"
        )
        raise HTTPException(
            status_code=500,
            detail=(
                "An unexpected error occurred during analysis. "
                "Please try again or contact support if the problem persists. "
                f"(Reference: {session_id})"
            ),
        )


@app.get(
    "/clause/{session_id}/{clause_id}",
    summary="Fetch full details of a single clause by session and clause ID",
)
def get_clause(session_id: str, clause_id: str):
    """
    Returns the full details of a single clause from a completed analysis session.

    This endpoint exists because assemble_report() intentionally omits the
    full text of non-flagged clauses from the main report response to save
    bandwidth. Users who want to browse clean clauses can fetch them here.

    The session store keeps results in memory for the lifetime of the server
    process (up to MAX_SESSIONS concurrent sessions).

    Args:
        session_id : the session_id returned in the /analyze response
        clause_id  : the clause_id (e.g. "clause_001") from the report

    Returns:
        Full clause dict with all fields including clause_text,
        normalized_text, annotations, and classification details.
    """
    session = _get_session(session_id)

    if session is None:
        raise HTTPException(
            status_code=404,
            detail=(
                f"Session '{session_id}' not found. "
                "Sessions are stored in memory and are lost on server restart. "
                "Please re-upload the contract to start a new analysis."
            ),
        )

    # Search for the clause by ID across all clauses in the session
    all_clauses = session.get("all_clauses", [])
    for clause in all_clauses:
        if clause.get("clause_id") == clause_id:
            return clause

    raise HTTPException(
        status_code=404,
        detail=f"Clause '{clause_id}' not found in session '{session_id}'.",
    )


@app.get(
    "/report/{session_id}",
    summary="Re-fetch a completed report by session ID",
)
def get_report(session_id: str):
    """
    Returns the full assembled report for a completed session.

    Allows the frontend to re-fetch a report without re-running
    the pipeline — useful if the user navigates away and returns,
    or if the initial response was interrupted.

    Args:
        session_id : the session_id returned in the /analyze response

    Returns:
        The same report dict originally returned by /analyze.
    """
    session = _get_session(session_id)

    if session is None:
        raise HTTPException(
            status_code=404,
            detail=(
                f"Session '{session_id}' not found. "
                "Please re-upload the contract to generate a new report."
            ),
        )

    return session["report"]