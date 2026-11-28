"""
routers/contracts.py — Upload + analyze, history, details, download, delete
Contract Risk Analyzer System
backend/routers/contracts.py

OWNERSHIP RULE: every query below filters by the authenticated user's id, and
that id comes from the session cookie — never from the URL, body or query string.
Someone else's contract looks exactly like a contract that does not exist (404).

AUDIT LOG: uploads, rejected uploads, failed analyses, re-analyses, downloads and
deletions are recorded with log_event(). Only the contract's id is stored, never
its name or contents.
"""

import logging
import re
import uuid
import hashlib
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

import config
from audit import log_event
from database import get_db
from models import Analysis, Contract, User
from modules import storage
from security import get_current_user
from services import analysis_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/contracts", tags=["contracts"])

MEDIA_TYPES = {
    "pdf":  "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


# ---------------------------------------------------------------------------
# Ownership helpers — the single place access control lives
# ---------------------------------------------------------------------------

def get_owned_contract_or_404(db: Session, user: User, contract_id: str) -> Contract:
    contract = db.scalar(
        select(Contract).where(Contract.id == contract_id, Contract.user_id == user.id)
    )
    if contract is None:
        raise HTTPException(status_code=404, detail="Contract not found.")
    return contract


def _latest_analysis(db: Session, user: User, contract: Contract) -> Analysis | None:
    return db.scalar(
        select(Analysis)
        .where(Analysis.contract_id == contract.id, Analysis.user_id == user.id)
        .order_by(Analysis.created_at.desc())
        .limit(1)
    )

UNVERIFIED_MSG = (
    "Please verify your email before analyzing contracts. "
    "Check your inbox (and Spam) for the link, or request a new one."
)


def get_verified_user(user: User = Depends(get_current_user)) -> User:
    """Same as get_current_user, but refuses accounts whose email is not verified yet."""
    if not user.email_verified:
        raise HTTPException(status_code=403, detail=UNVERIFIED_MSG)
    return user


# ---------------------------------------------------------------------------
# Upload validation
# ---------------------------------------------------------------------------

def _clean_filename(name: str | None) -> str:
    name = re.split(r"[\\/]", name or "contract")[-1]          # drop any path parts
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()        # drop control characters
    return (name or "contract")[:255]


def _validate_upload(filename: str, data: bytes) -> str:
    """Check extension, size and real file signature. Returns "pdf" or "docx"."""
    lower = filename.lower()
    if not lower.endswith(config.ALLOWED_EXTENSIONS):
        raise HTTPException(status_code=400, detail="Unsupported file format. Please upload a PDF or DOCX file.")
    if len(data) == 0:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(data) > config.MAX_FILE_SIZE_BYTES:
        raise HTTPException(status_code=413, detail=f"File exceeds the {config.MAX_FILE_SIZE_MB}MB size limit.")

    if lower.endswith(".pdf"):
        if b"%PDF-" not in data[:1024]:
            raise HTTPException(status_code=400, detail="This file is not a valid PDF.")
        return "pdf"
    if data[:4] != b"PK\x03\x04":                              # DOCX is a ZIP container
        raise HTTPException(status_code=400, detail="This file is not a valid DOCX.")
    return "docx"


# ---------------------------------------------------------------------------
# Serialisation
# ---------------------------------------------------------------------------

def _analysis_summary(a: Analysis | None) -> dict | None:
    if a is None:
        return None
    return {
        "analysis_id":      a.id,
        "cri_score":        a.cri_score,
        "cri_band":         a.cri_band,
        "flagged_count":    a.flagged_count,
        "total_clauses":    a.total_clauses,
        "escalation_level": a.escalation_level,
        "classifier_source": a.classifier_source,
        "analyzed_at":      a.created_at,
    }


def _contract_dict(c: Contract, latest: Analysis | None = None) -> dict:
    return {
        "id":                c.id,
        "original_filename": c.original_filename,
        "format":            c.format,
        "file_size":         c.file_size,
        "status":            c.status,
        "error_message":     c.error_message,
        "uploaded_at":       c.uploaded_at,
        "latest_analysis":   _analysis_summary(latest),
    }


def _classifier_source(report: dict) -> str:
    src = report.get("analysis_metadata", {}).get("classifier_sources", {})
    bert, heur = src.get("legal_bert", 0), src.get("heuristic_fallback", 0)
    if bert and not heur:
        return "legal_bert"
    if heur and not bert:
        return "heuristic_fallback"
    return "mixed" if (bert or heur) else "unknown"


# ---------------------------------------------------------------------------
# Run pipeline + persist (shared by upload and re-analyze)
# ---------------------------------------------------------------------------

def _run_and_store(db: Session, user: User, contract: Contract, file_bytes: bytes, request: Request) -> dict:
    analysis_id = str(uuid.uuid4())
    try:
        result = analysis_service.run_pipeline(file_bytes, contract.original_filename, analysis_id)
    except analysis_service.PipelineError as e:
        contract.status, contract.error_message = "failed", e.message[:500]
        db.commit()
        log_event(db, "analysis_failed", request=request, user=user, target_id=contract.id,
                  detail="pipeline error")
        raise HTTPException(status_code=e.status_code, detail=e.message)
    except Exception:
        logger.exception("[%s] Analysis failed — contract %s", analysis_id, contract.id)
        contract.status, contract.error_message = "failed", "Unexpected error during analysis."
        db.commit()
        log_event(db, "analysis_failed", request=request, user=user, target_id=contract.id,
                  detail="unexpected error")
        raise HTTPException(
            status_code=500,
            detail=(
                "An unexpected error occurred during analysis. "
                f"Please try again or contact support. (Reference: {analysis_id})"
            ),
        )

    report = result["report"]
    report["contract_id"] = contract.id
    report["analysis_id"] = analysis_id

    risk = report.get("risk_index", {})
    db.add(Analysis(
        id=analysis_id,
        contract_id=contract.id,
        user_id=user.id,                                    # from the session, not the request
        cri_score=risk.get("cri_score", 0.0),
        cri_band=risk.get("cri_band", "UNKNOWN"),
        flagged_count=report.get("document_stats", {}).get("total_flagged", 0),
        total_clauses=report.get("document_stats", {}).get("total_clauses", 0),
        escalation_level=(report.get("escalation") or {}).get("escalation_level"),
        classifier_source=_classifier_source(report),
        report_json=report,
        clauses_json=result["all_clauses"],
        pipeline_timings=result.get("timings"),
    ))
    contract.status, contract.error_message = "completed", None
    db.commit()
    return report


# ---------------------------------------------------------------------------
# Routes
# (plain `def`, not `async def`: FastAPI runs them in a worker thread, so a slow
#  Legal-BERT/OCR analysis does not freeze the server for other users)
# ---------------------------------------------------------------------------

@router.post("/analyze", status_code=201)
def upload_and_analyze(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(get_verified_user),
    db: Session = Depends(get_db),
):
    filename = _clean_filename(file.filename)
    data = file.file.read(config.MAX_FILE_SIZE_BYTES + 1)      # bounded read
    try:
        fmt = _validate_upload(filename, data)
    except HTTPException as e:
        log_event(db, "upload_rejected", request=request, user=user, detail=str(e.detail))
        raise

    stored_key = storage.save_file(user.id, data)
    contract = Contract(
        user_id=user.id,
        original_filename=filename,
        stored_key=stored_key,
        file_size=len(data),
        file_sha256=hashlib.sha256(data).hexdigest(),
        format=fmt,
        status="processing",
    )
    db.add(contract)
    db.commit()
    log_event(db, "contract_uploaded", request=request, user=user, target_id=contract.id,
              detail=f"{fmt}, {len(data) // 1024} KB")

    return _run_and_store(db, user, contract, data, request)


@router.get("")
def list_contracts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The logged-in user's history, newest first. Reads summary columns only."""
    contracts = db.scalars(
        select(Contract).where(Contract.user_id == user.id).order_by(Contract.uploaded_at.desc())
    ).all()

    latest: dict[str, Analysis] = {}
    rows = db.execute(
        select(
            Analysis.id, Analysis.contract_id, Analysis.cri_score, Analysis.cri_band,
            Analysis.flagged_count, Analysis.total_clauses, Analysis.escalation_level,
            Analysis.classifier_source, Analysis.created_at,
        )
        .where(Analysis.user_id == user.id)
        .order_by(Analysis.created_at.desc())
    ).all()
    for r in rows:
        latest.setdefault(r.contract_id, r)                    # first row per contract = newest

    out = []
    for c in contracts:
        r = latest.get(c.id)
        summary = None
        if r is not None:
            summary = {
                "analysis_id": r.id, "cri_score": r.cri_score, "cri_band": r.cri_band,
                "flagged_count": r.flagged_count, "total_clauses": r.total_clauses,
                "escalation_level": r.escalation_level, "classifier_source": r.classifier_source,
                "analyzed_at": r.created_at,
            }
        d = _contract_dict(c)
        d["latest_analysis"] = summary
        out.append(d)
    return out


@router.get("/{contract_id}")
def get_contract(contract_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    contract = get_owned_contract_or_404(db, user, contract_id)
    analysis = _latest_analysis(db, user, contract)
    return {
        "contract": _contract_dict(contract, analysis),
        "report":   analysis.report_json if analysis else None,
    }


@router.get("/{contract_id}/clauses/{clause_id}")
def get_clause(contract_id: str, clause_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    contract = get_owned_contract_or_404(db, user, contract_id)
    analysis = _latest_analysis(db, user, contract)
    if analysis is not None:
        for clause in analysis.clauses_json:
            if clause.get("clause_id") == clause_id:
                return clause
    raise HTTPException(status_code=404, detail="Clause not found.")


@router.get("/{contract_id}/file")
def download_file(
    contract_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    contract = get_owned_contract_or_404(db, user, contract_id)
    try:
        data = storage.read_file(contract.stored_key)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="The stored file is no longer available.")

    log_event(db, "contract_downloaded", request=request, user=user, target_id=contract.id)
    ascii_name = re.sub(r"[^A-Za-z0-9._ -]", "_", contract.original_filename) or "contract"
    return Response(
        content=data,
        media_type=MEDIA_TYPES.get(contract.format, "application/octet-stream"),
        headers={
            "Content-Disposition": (
                f'attachment; filename="{ascii_name}"; '
                f"filename*=UTF-8''{quote(contract.original_filename)}"
            ),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/{contract_id}/reanalyze")
def reanalyze(
    contract_id: str,
    request: Request,
    user: User = Depends(get_verified_user),
    db: Session = Depends(get_db),
):
    """Re-run the pipeline on the stored file (e.g. after retraining Legal-BERT)."""
    contract = get_owned_contract_or_404(db, user, contract_id)
    try:
        data = storage.read_file(contract.stored_key)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="The stored file is no longer available.")
    contract.status = "processing"
    db.commit()
    report = _run_and_store(db, user, contract, data, request)
    log_event(db, "contract_reanalyzed", request=request, user=user, target_id=contract.id)
    return report


@router.delete("/{contract_id}", status_code=204)
def delete_contract(
    contract_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    contract = get_owned_contract_or_404(db, user, contract_id)
    stored_key = contract.stored_key
    db.delete(contract)                       # analyses go with it (ON DELETE CASCADE)
    db.commit()
    log_event(db, "contract_deleted", request=request, user=user, target_id=contract_id)
    storage.delete_file(stored_key)           # DB first: worst case is an orphaned encrypted file
    return Response(status_code=204)