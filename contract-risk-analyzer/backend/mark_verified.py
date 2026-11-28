"""
mark_verified.py — Admin tool: mark accounts as email-verified
Contract Risk Analyzer System
backend/mark_verified.py

Usage (venv active, inside backend\\):
    python mark_verified.py --list
    python mark_verified.py a@example.com b@example.com
"""

import sys

from sqlalchemy import select

from database import SessionLocal, init_db
from models import User


def main():
    args = [a.strip().lower() for a in sys.argv[1:]]
    if not args:
        print("Usage: python mark_verified.py --list | <email> [<email> ...]")
        return

    init_db()
    with SessionLocal() as db:
        if args == ["--list"]:
            for u in db.scalars(select(User).order_by(User.created_at)):
                print(f"{'verified  ' if u.email_verified else 'UNVERIFIED'}  {u.email}")
            return

        for email in args:
            user = db.scalar(select(User).where(User.email == email))
            if user is None:
                print(f"No account found for {email}")
                continue
            user.email_verified = True
            print(f"Marked verified: {email}")
        db.commit()


if __name__ == "__main__":
    main()