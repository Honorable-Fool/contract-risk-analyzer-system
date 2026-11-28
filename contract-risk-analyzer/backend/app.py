"""
app.py — FastAPI Entry Point (with user accounts)
Contract Risk Analyzer System
backend/app.py

What changed versus the previous version:
  * /analyze, /clause/{session_id}/... and /report/{session_id} are GONE.
    Their in-memory session store is replaced by the database.
  * New routers: /auth (register/login/logout/me), /contracts (upload+analyze,
    history, details, download, delete), /me (profile).
  * The 7-stage pipeline itself moved, unchanged, to services/analysis_service.py.
  * Public /health now reveals only whether the model is loaded; detailed
    module info moved to /health/details (login required).
  * Origin check middleware added for CSRF protection.
"""

import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

import config
from database import init_db
from models import User
from modules.classifier import get_classifier_status
from routers import auth, contracts, profile
from security import OriginCheckMiddleware, get_current_user, purge_expired_sessions

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# ASGI body size limit (unchanged): reject oversized uploads before reading them
# ---------------------------------------------------------------------------

class MaxBodySizeMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > config.MAX_FILE_SIZE_BYTES:
                    return JSONResponse(
                        status_code=413,
                        content={"detail": (
                            f"File exceeds the {config.MAX_FILE_SIZE_MB}MB size limit. "
                            f"Please upload a smaller file."
                        )},
                    )
            except ValueError:
                pass
        return await call_next(request)


# ---------------------------------------------------------------------------
# Module health checks (used by /health/details)
# ---------------------------------------------------------------------------

def _check_spacy() -> dict:
    try:
        import spacy
        spacy.load("en_core_web_sm")
        return {"status": "ok", "model": "en_core_web_sm"}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


def _check_parser() -> dict:
    try:
        from pdfminer.high_level import extract_pages   # noqa: F401
        from docx import Document                       # noqa: F401
        return {"status": "ok"}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


def _check_torch() -> dict:
    try:
        import torch
        device = (
            "cuda" if torch.cuda.is_available() else
            "mps"  if hasattr(torch.backends, "mps") and torch.backends.mps.is_available() else
            "cpu"
        )
        return {"status": "ok", "device": device, "torch_version": torch.__version__}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Contract Risk Analyzer API...")
    init_db()                        # create tables on first run
    purge_expired_sessions()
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
    logger.info("Shutting down.")


app = FastAPI(
    title="Contract Risk Analyzer API",
    description=(
        "Automated detection of high-risk clauses in PDF and DOCX contracts "
        "using Legal-BERT and rule-based NLP, with private per-user accounts. "
        "Built for the CICS De La Salle University – Dasmariñas thesis project."
    ),
    version="2.0.0",
    lifespan=lifespan,
)

# --- Middleware (last added runs first) ---
app.add_middleware(OriginCheckMiddleware)
app.add_middleware(MaxBodySizeMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,     # explicit list — required with cookies
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Routers ---
app.include_router(auth.router)
app.include_router(contracts.router)
app.include_router(profile.router)


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@app.get("/health", summary="Public liveness + model status")
def health():
    status = get_classifier_status()
    return {
        "status":         "ok",
        "model_loaded":   status["model_loaded"],
        "inference_mode": status["inference_mode"],
    }


@app.get("/health/details", summary="Detailed module status (login required)")
def health_details(_user: User = Depends(get_current_user)):
    return {
        "status":    "ok",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "modules": {
            "parser":     _check_parser(),
            "segmenter":  _check_spacy(),
            "classifier": get_classifier_status(),
            "torch":      _check_torch(),
        },
    }
