"""
schemas.py — Request / response models for the account endpoints
Contract Risk Analyzer System
backend/schemas.py
"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

PASSWORD_MIN = 8
PASSWORD_MAX = 128


def _check_password(v: str) -> str:
    if len(v) < PASSWORD_MIN:
        raise ValueError(f"Password must be at least {PASSWORD_MIN} characters.")
    if len(v) > PASSWORD_MAX:
        raise ValueError(f"Password must be at most {PASSWORD_MAX} characters.")
    if v.isdigit() or v.isalpha():
        raise ValueError("Password must mix letters with numbers or symbols.")
    return v


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    display_name: str

    @field_validator("password")
    @classmethod
    def _pw(cls, v):
        return _check_password(v)

    @field_validator("display_name")
    @classmethod
    def _name(cls, v):
        v = v.strip()
        if not (1 <= len(v) <= 80):
            raise ValueError("Display name must be 1–80 characters.")
        return v


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=PASSWORD_MAX)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    display_name: str
    created_at: datetime
    last_login_at: Optional[datetime] = None
    email_verified: bool = False


class ProfileUpdate(BaseModel):
    display_name: str

    @field_validator("display_name")
    @classmethod
    def _name(cls, v):
        v = v.strip()
        if not (1 <= len(v) <= 80):
            raise ValueError("Display name must be 1–80 characters.")
        return v


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=PASSWORD_MAX)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def _pw(cls, v):
        return _check_password(v)


class AccountDelete(BaseModel):
    password: str = Field(max_length=PASSWORD_MAX)


# --- Email verification and password reset ---------------------------------

class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(max_length=254)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def _pw(cls, v):
        return _check_password(v)


class MessageOut(BaseModel):
    detail: str