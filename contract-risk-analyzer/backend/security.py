"""
security.py — Passwords, sessions, login throttling, CSRF origin check
Contract Risk Analyzer System
backend/security.py

Session design: on login we create a random token, store ONLY its SHA-256 hash
in the `sessions` table, and send the raw token to the browser in an
HttpOnly cookie. Logout deletes the row, so a session can really be revoked.
"""
import re
import hashlib
import logging
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

import config
from database import SessionLocal, get_db
from models import User, UserSession, utcnow

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Passwords (Argon2id)
# ---------------------------------------------------------------------------

_hasher = PasswordHasher()   # argon2-cffi defaults = Argon2id with sane parameters

# Verified against when the email is unknown, so "no such user" and
# "wrong password" take about the same time (prevents user enumeration by timing).
_DUMMY_HASH = _hasher.hash("dummy-password-for-timing-only")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(stored_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def verify_password_or_dummy(user: User | None, password: str) -> bool:
    return verify_password(user.password_hash if user else _DUMMY_HASH, password)


def needs_rehash(stored_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(stored_hash)
    except InvalidHashError:
        return False


# ---------------------------------------------------------------------------
# Session tokens
# ---------------------------------------------------------------------------

def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _as_utc(dt: datetime) -> datetime:
    """SQLite returns naive datetimes; treat them as UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def create_session(db: Session, user: User, request: Request) -> str:
    """Create a brand-new session (new token on every login) and return the raw token."""
    token = secrets.token_urlsafe(32)
    db.add(UserSession(
        user_id=user.id,
        token_hash=hash_token(token),
        expires_at=utcnow() + timedelta(days=config.SESSION_TTL_DAYS),
        user_agent=(request.headers.get("user-agent") or "")[:255] or None,
    ))
    db.commit()
    return token


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=config.SESSION_COOKIE_NAME,
        value=token,
        max_age=config.SESSION_TTL_DAYS * 24 * 3600,
        httponly=True,                       # JavaScript cannot read it (XSS-resistant)
        secure=config.COOKIE_SECURE,         # True when served over HTTPS
        samesite=config.COOKIE_SAMESITE,     # not sent on cross-site POSTs
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=config.SESSION_COOKIE_NAME, path="/")


def purge_expired_sessions() -> None:
    with SessionLocal() as db:
        db.execute(delete(UserSession).where(UserSession.expires_at <= utcnow()))
        db.commit()


# ---------------------------------------------------------------------------
# Current-user dependency — put this on EVERY protected route
# ---------------------------------------------------------------------------

def _unauthorized() -> HTTPException:
    return HTTPException(status_code=401, detail="Not authenticated. Please log in.")


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(config.SESSION_COOKIE_NAME)
    if not token:
        raise _unauthorized()

    session = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
    if session is None:
        raise _unauthorized()

    if _as_utc(session.expires_at) <= utcnow():
        db.delete(session)
        db.commit()
        raise _unauthorized()

    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        raise _unauthorized()
    return user


# ---------------------------------------------------------------------------
# Login throttling (in-memory; per client IP + email)
# ---------------------------------------------------------------------------

class LoginRateLimiter:
    def __init__(self, max_failures: int, window_seconds: int):
        self.max_failures = max_failures
        self.window = window_seconds
        self._failures: dict = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key) -> deque:
        q = self._failures[key]
        cutoff = time.monotonic() - self.window
        while q and q[0] < cutoff:
            q.popleft()
        return q

    def check(self, key) -> None:
        with self._lock:
            q = self._prune(key)
            if len(q) >= self.max_failures:
                retry = max(1, int(self.window - (time.monotonic() - q[0])))
                raise HTTPException(
                    status_code=429,
                    detail="Too many failed login attempts. Please try again later.",
                    headers={"Retry-After": str(retry)},
                )

    def record_failure(self, key) -> None:
        with self._lock:
            self._prune(key).append(time.monotonic())

    def reset(self, key=None) -> None:
        with self._lock:
            if key is None:
                self._failures.clear()
            else:
                self._failures.pop(key, None)


login_limiter = LoginRateLimiter(config.LOGIN_MAX_FAILURES, config.LOGIN_WINDOW_SECONDS)


# ---------------------------------------------------------------------------
# CSRF defence: reject state-changing requests from foreign origins
# ---------------------------------------------------------------------------

_ORIGIN_PATTERN = re.compile(config.ALLOWED_ORIGIN_REGEX) if config.ALLOWED_ORIGIN_REGEX else None


def _origin_allowed(origin: str) -> bool:
    if origin in config.ALLOWED_ORIGINS:
        return True
    # fullmatch: the WHOLE origin must match, so 'https://x.trycloudflare.com.evil.com' fails
    return bool(_ORIGIN_PATTERN and _ORIGIN_PATTERN.fullmatch(origin))


class OriginCheckMiddleware(BaseHTTPMiddleware):
    """
    Browsers always attach an Origin header to cross-site POST/PUT/PATCH/DELETE.
    If it is present and not allowed, reject. Allowed = listed in ALLOWED_ORIGINS,
    or fully matching ALLOWED_ORIGIN_REGEX (empty unless set for a tunnel session).
    Combined with SameSite=Lax cookies this is adequate CSRF protection for this project.
    (Non-browser clients send no Origin and do not auto-attach cookies.)
    """
    UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}

    async def dispatch(self, request: Request, call_next):
        if request.method in self.UNSAFE:
            origin = request.headers.get("origin")
            if origin is not None and not _origin_allowed(origin):
                return JSONResponse(status_code=403, content={"detail": "Request origin not allowed."})
        return await call_next(request)
