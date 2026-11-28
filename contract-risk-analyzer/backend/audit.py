"""
audit.py — Audit log writer
Contract Risk Analyzer System
backend/audit.py

log_event() adds one row to the audit_log table. It never raises: if writing the
log fails for any reason, the request that triggered it still goes through.

IP address: behind the Cloudflare tunnel every request reaches the backend from
127.0.0.1, so the real visitor address is read from the CF-Connecting-IP header
when it is present. That header can only be trusted because the backend is reached
through the tunnel (or localhost). Do not expose uvicorn directly to the internet
and keep relying on it.
"""

import logging
from typing import Optional

from fastapi import Request
from sqlalchemy.orm import Session

from models import AuditLog, User

logger = logging.getLogger(__name__)


def client_ip(request: Optional[Request]) -> Optional[str]:
    if request is None:
        return None
    ip = (
        request.headers.get("cf-connecting-ip")
        or (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        or (request.client.host if request.client else None)
    )
    return ip[:45] if ip else None


def log_event(
    db: Session,
    event: str,
    *,
    request: Optional[Request] = None,
    user: Optional[User] = None,
    user_id: Optional[str] = None,
    email: Optional[str] = None,
    target_id: Optional[str] = None,
    detail: Optional[str] = None,
) -> None:
    """Record one event. Pass `user` when you have it, or user_id / email when you do not."""
    try:
        if user is not None:
            user_id = user_id or user.id
            email = email or user.email
        db.add(AuditLog(
            event=event[:40],
            user_id=user_id,
            email=email[:254] if email else None,
            ip=client_ip(request),
            target_id=target_id,
            detail=detail[:255] if detail else None,
        ))
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Could not write audit event '%s'", event)