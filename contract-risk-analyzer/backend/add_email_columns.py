"""
add_email_columns.py — one-time database upgrade for email verification / reset.

Safe to run more than once. Usage (backend stopped, venv active):
    python add_email_columns.py
"""

import sys
sys.path.insert(0, ".")

from sqlalchemy import inspect, text

from database import engine, init_db


def main():
    init_db()   # creates the new email_tokens table if missing; leaves old tables alone

    cols = [c["name"] for c in inspect(engine).get_columns("users")]
    if "email_verified" in cols:
        print("users.email_verified already exists — nothing to change.")
    else:
        with engine.begin() as conn:
            # SQLite syntax. Existing accounts start as NOT verified.
            conn.execute(text("ALTER TABLE users ADD COLUMN email_verified BOOLEAN NOT NULL DEFAULT 0"))
        print("Added users.email_verified (existing accounts set to NOT verified).")

    insp = inspect(engine)
    print("Tables now:", sorted(insp.get_table_names()))
    print("users columns:", [c["name"] for c in insp.get_columns("users")])


if __name__ == "__main__":
    main()