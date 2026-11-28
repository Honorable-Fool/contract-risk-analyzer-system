"""
email_tokens.py — One-time email link tokens (verify email, reset password)
Contract Risk Analyzer System
backend/email_tokens.py

Only the SHA-256 hash of a token is stored. A token can be used once and expires.
Raw tokens are never logged and never returned by the API.
"""

import secrets
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

import config
from models import EmailToken, User, utcnow
from security import LoginRateLimiter, _as_utc, hash_token

VERIFY = "verify"
RESET = "reset"

# In-memory limiters (same approach as the login throttle)
forgot_limiter = LoginRateLimiter(5, 900)      # 5 forgot-password requests / 15 min / IP
resend_limiter = LoginRateLimiter(3, 900)      # 3 resend requests / 15 min / user
token_fail_limiter = LoginRateLimiter(10, 900) # 10 bad token attempts / 15 min / IP


def _ttl(purpose: str) -> timedelta:
    if purpose == VERIFY:
        return timedelta(hours=config.VERIFY_TOKEN_TTL_HOURS)
    return timedelta(minutes=config.RESET_TOKEN_TTL_MINUTES)


def invalidate_unused(db: Session, user_id: str, purpose: str) -> None:
    """Mark every unused token of this purpose for this user as used."""
    db.execute(
        update(EmailToken)
        .where(
            EmailToken.user_id == user_id,
            EmailToken.purpose == purpose,
            EmailToken.used_at.is_(None),
        )
        .values(used_at=utcnow())
    )


def create_token(db: Session, user: User, purpose: str) -> str:
    """Create a new token (older unused ones of the same purpose stop working). Returns the raw token."""
    invalidate_unused(db, user.id, purpose)
    raw = secrets.token_urlsafe(32)
    db.add(EmailToken(
        user_id=user.id,
        purpose=purpose,
        token_hash=hash_token(raw),
        expires_at=utcnow() + _ttl(purpose),
    ))
    db.commit()
    return raw


def consume_token(db: Session, raw: str, purpose: str):
    """
    Use a token once. Returns the EmailToken row if it was valid, else None.
    The UPDATE ... WHERE used_at IS NULL makes it safe if two requests arrive together.
    """
    row = db.scalar(
        select(EmailToken).where(
            EmailToken.token_hash == hash_token(raw),
            EmailToken.purpose == purpose,
        )
    )
    if row is None or row.used_at is not None or _as_utc(row.expires_at) <= utcnow():
        return None

    result = db.execute(
        update(EmailToken)
        .where(EmailToken.id == row.id, EmailToken.used_at.is_(None))
        .values(used_at=utcnow())
    )
    db.commit()
    return row if result.rowcount == 1 else None


def link_for(path: str, raw_token: str) -> str:
    """Email links come from FRONTEND_BASE_URL only, never from the request."""
    return f"{config.FRONTEND_BASE_URL}/{path}?token={raw_token}"