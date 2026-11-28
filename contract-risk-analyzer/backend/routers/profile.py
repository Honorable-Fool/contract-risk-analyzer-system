"""
routers/profile.py — Update profile, change password, delete account
Contract Risk Analyzer System
backend/routers/profile.py

AUDIT LOG: profile edits, password changes and account deletions (including the
attempts that fail because the password was wrong) are recorded with log_event().
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete
from sqlalchemy.orm import Session

import config
from audit import log_event
from database import get_db
from models import User, UserSession
from modules import storage
from schemas import AccountDelete, PasswordChange, ProfileUpdate, UserOut
from security import (
    clear_session_cookie, get_current_user, hash_password, hash_token,
    verify_password,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/me", tags=["profile"])


@router.patch("", response_model=UserOut)
def update_profile(
    body: ProfileUpdate,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user.display_name = body.display_name
    db.add(user)
    db.commit()
    log_event(db, "profile_updated", request=request, user=user)
    return user


@router.post("/password", status_code=204)
def change_password(
    body: PasswordChange,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(user.password_hash, body.current_password):
        log_event(db, "password_change_failed", request=request, user=user, detail="wrong current password")
        raise HTTPException(status_code=400, detail="Current password is incorrect.")

    user.password_hash = hash_password(body.new_password)
    db.add(user)

    # Log out every OTHER device/session; keep the one making this request.
    current_hash = hash_token(request.cookies.get(config.SESSION_COOKIE_NAME, ""))
    db.execute(
        delete(UserSession).where(
            UserSession.user_id == user.id,
            UserSession.token_hash != current_hash,
        )
    )
    db.commit()
    log_event(db, "password_changed", request=request, user=user)
    return Response(status_code=204)


@router.delete("", status_code=204)
def delete_account(
    body: AccountDelete,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Permanently delete the account, all its contracts, analyses, sessions and files."""
    if not verify_password(user.password_hash, body.password):
        log_event(db, "account_delete_failed", request=request, user=user, detail="wrong password")
        raise HTTPException(status_code=400, detail="Password is incorrect.")

    user_id, email = user.id, user.email       # keep these: the user row is about to be deleted
    db.delete(user)          # sessions, contracts, analyses go with it (ON DELETE CASCADE)
    db.commit()
    log_event(db, "account_deleted", request=request, user_id=user_id, email=email)

    storage.delete_user_dir(user_id)
    clear_session_cookie(response)
    response.status_code = 204
    return response