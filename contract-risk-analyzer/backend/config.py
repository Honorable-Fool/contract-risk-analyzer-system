"""
config.py — Central settings for the accounts / storage layer
Contract Risk Analyzer System
backend/config.py

All values can be overridden with environment variables or a backend/.env file
(see .env.example). Paths are anchored to this file's folder, NOT the current
working directory, so the app behaves the same no matter where you launch it.
"""

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent / ".env")
except ImportError:          # python-dotenv is optional
    pass

BASE_DIR = Path(__file__).resolve().parent


def _env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


# --- Database ---------------------------------------------------------------
# SQLite file for the thesis demo. For PostgreSQL set e.g.
#   DATABASE_URL=postgresql+psycopg2://user:pass@localhost/contracts
DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    f"sqlite:///{(BASE_DIR / 'contract_analyzer.db').as_posix()}",
)

# --- File storage -----------------------------------------------------------
# Private folder. It must NEVER be mounted as a static/public directory.
STORAGE_DIR = Path(
    os.environ.get("CONTRACT_STORAGE_DIR", BASE_DIR / "storage" / "contracts")
).resolve()

# Fernet key used to encrypt contract files at rest.
# Generate one with:
#   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
ENCRYPTION_KEY = os.environ.get("CONTRACT_ENCRYPTION_KEY")
DEV_KEY_FILE = BASE_DIR / ".contract_key"      # dev-only fallback, git-ignored

# --- Upload limits ----------------------------------------------------------
MAX_FILE_SIZE_MB = 50
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024
ALLOWED_EXTENSIONS = (".pdf", ".docx")

# --- Sessions / cookies -----------------------------------------------------
SESSION_COOKIE_NAME = "cra_session"
SESSION_TTL_DAYS = int(os.environ.get("SESSION_TTL_DAYS", "7"))
COOKIE_SECURE = _env_bool("COOKIE_SECURE", False)   # set True when serving over HTTPS
COOKIE_SAMESITE = "lax"

# --- CORS / CSRF ------------------------------------------------------------
ALLOWED_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,"
        "http://localhost:8000,http://127.0.0.1:8000",
    ).split(",")
    if o.strip()
]

# Optional: also accept origins matching this regular expression (full match).
# Empty by default, so normal local use is unchanged. Used for Cloudflare quick
# tunnels, whose address changes on every start. Example (set in PowerShell
# before starting uvicorn):
#   $env:ALLOWED_ORIGIN_REGEX = 'https://[a-z0-9-]+\.trycloudflare\.com'
ALLOWED_ORIGIN_REGEX = os.environ.get("ALLOWED_ORIGIN_REGEX", "").strip()

# --- Login throttling -------------------------------------------------------
LOGIN_MAX_FAILURES = int(os.environ.get("LOGIN_MAX_FAILURES", "5"))
LOGIN_WINDOW_SECONDS = int(os.environ.get("LOGIN_WINDOW_SECONDS", "900"))

# --- Email (verification + password reset) ----------------------------------
# Gmail: SMTP_HOST=smtp.gmail.com, SMTP_PORT=587, SMTP_USER = the sender account,
# SMTP_PASSWORD = a 16-character Google App Password (NOT the real Gmail password).
# If SMTP_USER / SMTP_PASSWORD are empty, emails are not sent; the link is printed
# in the backend window instead (handy for local testing).
SMTP_HOST = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "").replace(" ", "")   # Google shows it in 4 blocks
MAIL_FROM = os.environ.get("MAIL_FROM", "").strip() or SMTP_USER

# Base address that email links point to. Set it in backend\.env and restart the
# backend whenever it changes (local: http://localhost:5173, otherwise your
# Cloudflare link or, later, your permanent domain). NEVER built from the request,
# so a forged Host header cannot make us send links to an attacker's site.
FRONTEND_BASE_URL = os.environ.get("FRONTEND_BASE_URL", "http://localhost:5173").strip().rstrip("/")

VERIFY_TOKEN_TTL_HOURS = int(os.environ.get("VERIFY_TOKEN_TTL_HOURS", "24"))
RESET_TOKEN_TTL_MINUTES = int(os.environ.get("RESET_TOKEN_TTL_MINUTES", "30"))