"""
test_mail.py — send one test email to check the SMTP settings.

Usage (venv active):
    python test_mail.py someone@gmail.com
"""

import sys
sys.path.insert(0, ".")

import config
import mailer

if len(sys.argv) < 2:
    print("Usage: python test_mail.py recipient@example.com")
    sys.exit(1)

print("SMTP_HOST         :", config.SMTP_HOST)
print("SMTP_PORT         :", config.SMTP_PORT)
print("SMTP_USER         :", config.SMTP_USER or "(empty)")
print("SMTP_PASSWORD set :", bool(config.SMTP_PASSWORD), f"({len(config.SMTP_PASSWORD)} chars; Google app passwords are 16)")
print("MAIL_FROM         :", config.MAIL_FROM or "(empty)")
print("FRONTEND_BASE_URL :", config.FRONTEND_BASE_URL)
print()

ok = mailer.send_reset_email(
    sys.argv[1], "Test User",
    f"{config.FRONTEND_BASE_URL}/reset-password?token=THIS-IS-ONLY-A-TEST",
)
print("Sent:", ok)