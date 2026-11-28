"""
reset_password.py — Admin tool: reset a user's password from the command line
Contract Risk Analyzer System
backend/reset_password.py

Usage (venv active, inside backend\\):
    python reset_password.py user@example.com
"""

import getpass
import sys

from sqlalchemy import delete, select

from database import SessionLocal
from models import User, UserSession
from schemas import _check_password
from security import hash_password


def main():
    if len(sys.argv) != 2:
        print("Usage: python reset_password.py <email>")
        return

    email = sys.argv[1].strip().lower()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            print(f"No account found for {email}")
            return

        pw = getpass.getpass("New password: ")
        if pw != getpass.getpass("Repeat new password: "):
            print("Passwords do not match.")
            return
        try:
            _check_password(pw)          # same rules as registration
        except ValueError as e:
            print(e)
            return

        user.password_hash = hash_password(pw)
        db.execute(delete(UserSession).where(UserSession.user_id == user.id))
        db.commit()
        print("Password updated. All old sessions were logged out.")


if __name__ == "__main__":
    main()