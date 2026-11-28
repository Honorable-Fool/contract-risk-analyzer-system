"""
models.py — Database tables
Contract Risk Analyzer System
backend/models.py

users 1──N sessions
users 1──N contracts 1──N analyses
users 1──N email_tokens   (email verification + password reset links)
audit_log  (stand-alone history of events; no foreign keys on purpose)

analyses.user_id is deliberately duplicated from contracts.user_id so that every
ownership check is a single  WHERE id = ? AND user_id = ?  with no join to forget.
It is always copied from the authenticated user, never from the request.
"""

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(80))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    sessions = relationship("UserSession", cascade="all, delete-orphan", passive_deletes=True)
    contracts = relationship("Contract", cascade="all, delete-orphan", passive_deletes=True)
    email_tokens = relationship("EmailToken", cascade="all, delete-orphan", passive_deletes=True)


class UserSession(Base):
    """Server-side login session. Only a SHA-256 hash of the cookie token is stored."""
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    user_agent: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)


class EmailToken(Base):
    """
    One-time link token sent by email. purpose = "verify" | "reset".
    Only the SHA-256 hash of the token is stored (same idea as sessions), so a
    leaked database does not leak working reset links. Single use (used_at) and
    short-lived (expires_at).
    """
    __tablename__ = "email_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    purpose: Mapped[str] = mapped_column(String(10), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class Contract(Base):
    """One uploaded file. The file itself lives in private storage, not in the DB."""
    __tablename__ = "contracts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    original_filename: Mapped[str] = mapped_column(String(255))
    stored_key: Mapped[str] = mapped_column(String(255))     # server-generated, relative to STORAGE_DIR
    file_size: Mapped[int] = mapped_column(Integer)
    file_sha256: Mapped[str] = mapped_column(String(64))
    format: Mapped[str] = mapped_column(String(10))           # "pdf" | "docx"
    status: Mapped[str] = mapped_column(String(20), default="processing")  # processing | completed | failed
    error_message: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    analyses = relationship("Analysis", cascade="all, delete-orphan", passive_deletes=True)


class Analysis(Base):
    """One Legal-BERT analysis run of a contract (a contract can be re-analyzed)."""
    __tablename__ = "analyses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    contract_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("contracts.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )

    # Summary columns — the dashboard list reads only these, never the big JSON
    cri_score: Mapped[float] = mapped_column(Float, default=0.0)
    cri_band: Mapped[str] = mapped_column(String(20), default="UNKNOWN")
    flagged_count: Mapped[int] = mapped_column(Integer, default=0)
    total_clauses: Mapped[int] = mapped_column(Integer, default=0)
    escalation_level: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    classifier_source: Mapped[str] = mapped_column(String(30), default="unknown")

    # Full output of assemble_report() and every explained clause (for /clauses/{id})
    report_json: Mapped[dict] = mapped_column(JSON)
    clauses_json: Mapped[list] = mapped_column(JSON)
    pipeline_timings: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    """
    Who did what, and when (login, upload, delete, ...).

    Deliberately NOT linked to `users` by a foreign key: the history must survive
    when an account is deleted. It never stores passwords, contract text or file
    names. target_id is the contract's id, nothing more.
    """
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    event: Mapped[str] = mapped_column(String(40), index=True)       # e.g. "login_success"
    user_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    email: Mapped[Optional[str]] = mapped_column(String(254), nullable=True)
    ip: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    target_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)   # contract id
    detail: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)     # short note