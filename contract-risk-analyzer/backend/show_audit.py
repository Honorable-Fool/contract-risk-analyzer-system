"""
show_audit.py — Print the latest audit log entries
Usage (in backend\ with the venv active):
    python show_audit.py            # last 20 events
    python show_audit.py 50         # last 50 events
"""

import sys

from sqlalchemy import select

from database import SessionLocal, init_db
from models import AuditLog

limit = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 20

init_db()
with SessionLocal() as db:
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)).all()

if not rows:
    print("The audit log is empty.")
else:
    print(f"{'WHEN (UTC)':<20} {'EVENT':<18} {'EMAIL':<28} {'IP':<16} DETAIL")
    print("-" * 100)
    for r in reversed(rows):                      # oldest first, newest at the bottom
        when = r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else "?"
        print(f"{when:<20} {r.event:<18} {(r.email or '-'):<28} {(r.ip or '-'):<16} {r.detail or ''}")