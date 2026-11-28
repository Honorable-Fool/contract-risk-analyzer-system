"""
routers/auth.py — Register, login, logout, current user, email verification, password reset
Contract Risk Analyzer System
backend/routers/auth.py

Audit events: register, login_success, login_failed, login_blocked, logout,
verify_email_sent, email_verified, verify_failed, reset_requested,
reset_completed, reset_failed. Tokens are never written to the log.
"""

import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import config
import mailer
from audit import client_ip, log_event
from database import get_db
from email_tokens import (
    RESET, VERIFY, consume_token, create_token, forgot_limiter,
    invalidate_unused, link_for, resend_limiter, token_fail_limiter,
)
from models import User, UserSession, utcnow
from schemas import (
    ForgotPasswordRequest, LoginRequest, MessageOut, RegisterRequest,
    ResetPasswordRequest, UserOut, VerifyEmailRequest,
)
from security import (
    clear_session_cookie, create_session, get_current_user, hash_password,
    hash_token, login_limiter, needs_rehash, set_session_cookie,
    verify_password_or_dummy,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

BAD_LINK = "This link is invalid or has expired. Please request a new one."
FORGOT_REPLY = "If an account exists for that email, we have sent a link to reset the password."


def _send_verification(db: Session, user: User, request: Request, background: BackgroundTasks) -> None:
    """Create a verification token and queue the email (sent after the response)."""
    raw = create_token(db, user, VERIFY)
    link = link_for("verify-email", raw)
    background.add_task(mailer.send_verification_email, user.email, user.display_name, link)
    log_event(db, "verify_email_sent", request=request, user=user)


@router.post("/register", response_model=UserOut, status_code=201)
def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    email = body.email.strip().lower()

    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    user = User(
        email=email,
        password_hash=hash_password(body.password),
        display_name=body.display_name,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:           # two simultaneous registrations of the same email
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    token = create_session(db, user, request)
    set_session_cookie(response, token)
    log_event(db, "register", request=request, user=user)
    _send_verification(db, user, request, background)
    return user


@router.post("/login", response_model=UserOut)
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    key = ((client_ip(request) or "unknown"), email)

    try:
        login_limiter.check(key)
    except HTTPException:
        # too many failed attempts: record it, then refuse as before
        log_event(db, "login_blocked", request=request, email=email, detail="too many failed attempts")
        raise

    user = db.scalar(select(User).where(User.email == email))
    password_ok = verify_password_or_dummy(user, body.password)   # always runs (timing)

    if not (user and password_ok and user.is_active):
        login_limiter.record_failure(key)
        # Same message for unknown email and wrong password
        log_event(db, "login_failed", request=request, user_id=user.id if user else None, email=email)
        raise HTTPException(status_code=401, detail="Incorrect email or password.")

    login_limiter.reset(key)

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    user.last_login_at = utcnow()
    db.commit()

    # Housekeeping: drop this user's expired sessions
    db.execute(delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at <= utcnow()))
    db.commit()

    token = create_session(db, user, request)      # fresh token every login
    set_session_cookie(response, token)
    log_event(db, "login_success", request=request, user=user)
    return user


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(config.SESSION_COOKIE_NAME)
    if token:
        token_hash = hash_token(token)
        session = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash))
        who = db.get(User, session.user_id) if session else None   # look up before the session is deleted
        db.execute(delete(UserSession).where(UserSession.token_hash == token_hash))
        db.commit()
        if who is not None:
            log_event(db, "logout", request=request, user=who)
    clear_session_cookie(response)
    response.status_code = 204
    return response


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


# ---------------------------------------------------------------------------
# Email verification
# ---------------------------------------------------------------------------

@router.post("/verify-email", response_model=MessageOut)
def verify_email(body: VerifyEmailRequest, request: Request, db: Session = Depends(get_db)):
    """Opened from the email link. No login needed (the link may open in another browser)."""
    ip = client_ip(request) or "unknown"
    token_fail_limiter.check(ip)

    row = consume_token(db, body.token, VERIFY)
    if row is None:
        token_fail_limiter.record_failure(ip)
        log_event(db, "verify_failed", request=request, detail="invalid or expired link")
        raise HTTPException(status_code=400, detail=BAD_LINK)

    user = db.get(User, row.user_id)
    if user is None:
        raise HTTPException(status_code=400, detail=BAD_LINK)
    user.email_verified = True
    db.commit()
    log_event(db, "email_verified", request=request, user=user)
    return MessageOut(detail="Your email is verified. Thank you.")


@router.post("/resend-verification", response_model=MessageOut)
def resend_verification(
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.email_verified:
        return MessageOut(detail="Your email is already verified.")
    resend_limiter.check(user.id)
    resend_limiter.record_failure(user.id)      # counts every request, not only failures
    _send_verification(db, user, request, background)
    return MessageOut(detail="We sent a new verification link. Please check your inbox and Spam folder.")


# ---------------------------------------------------------------------------
# Forgot / reset password
# ---------------------------------------------------------------------------

@router.post("/forgot-password", response_model=MessageOut)
def forgot_password(
    body: ForgotPasswordRequest,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Always gives the same reply, whether or not the email has an account."""
    ip = client_ip(request) or "unknown"
    forgot_limiter.check(ip)
    forgot_limiter.record_failure(ip)           # counts every request

    email = body.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))

    if user is not None and user.is_active:
        raw = create_token(db, user, RESET)
        link = link_for("reset-password", raw)
        background.add_task(mailer.send_reset_email, user.email, user.display_name, link)
        log_event(db, "reset_requested", request=request, user=user)
    else:
        log_event(db, "reset_requested", request=request, email=email[:254], detail="no active account")

    return MessageOut(detail=FORGOT_REPLY)


@router.post("/reset-password", response_model=MessageOut)
def reset_password(body: ResetPasswordRequest, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request) or "unknown"
    token_fail_limiter.check(ip)

    row = consume_token(db, body.token, RESET)
    if row is None:
        token_fail_limiter.record_failure(ip)
        log_event(db, "reset_failed", request=request, detail="invalid or expired link")
        raise HTTPException(status_code=400, detail=BAD_LINK)

    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=400, detail=BAD_LINK)

    user.password_hash = hash_password(body.new_password)
    user.email_verified = True                  # they proved they own the inbox
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))   # log out everywhere
    invalidate_unused(db, user.id, RESET)       # any other reset links stop working
    db.commit()

    login_limiter.reset()                       # clear failed-login counters so they can sign in now
    log_event(db, "reset_completed", request=request, user=user)
    return MessageOut(detail="Your password was changed. Please log in with the new password.")