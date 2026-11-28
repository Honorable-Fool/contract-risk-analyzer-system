"""
Test setup: every test run gets a throw-away database, storage folder and key.
The real Legal-BERT pipeline is replaced by a tiny fake so these tests exercise
ONLY accounts, ownership and storage (they need no GPU, model, spaCy or Tesseract).

Email: tests never talk to Gmail. SMTP settings are blanked before the app loads
(python-dotenv does not override variables that already exist), and mailer.send_email
is replaced by a recorder, so tests can read what "would have been sent" from `outbox`.
"""
import os
import sys
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet

_tmp = Path(tempfile.mkdtemp(prefix="cra_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["CONTRACT_STORAGE_DIR"] = str(_tmp / "contracts")
os.environ["CONTRACT_ENCRYPTION_KEY"] = Fernet.generate_key().decode("ascii")
os.environ["LOGIN_MAX_FAILURES"] = "5"
os.environ["LOGIN_WINDOW_SECONDS"] = "900"

# Tests run over plain http://testserver, so a Secure cookie would never be sent back
os.environ["COOKIE_SECURE"] = "0"
# Keep a tunnel regex from .env out of the CSRF tests
os.environ["ALLOWED_ORIGIN_REGEX"] = ""

# Never send real email from tests
os.environ["SMTP_USER"] = ""
os.environ["SMTP_PASSWORD"] = ""
os.environ["MAIL_FROM"] = ""
os.environ["FRONTEND_BASE_URL"] = "http://localhost:5173"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi.testclient import TestClient

from services import analysis_service


def fake_pipeline(file_bytes, filename, analysis_id):
    flagged = {"clause_id": "clause_001", "clause_text": f"SECRET TEXT OF {filename}",
               "severity": "HIGH", "predicted_category": "PENALTY", "confidence_score": 0.9}
    clean = {"clause_id": "clause_002", "clause_text": "boring clause", "severity": "NOT_FLAGGED"}
    report = {
        "session_id": analysis_id, "filename": filename, "format": "pdf",
        "document_stats": {"total_clauses": 2, "total_flagged": 1, "word_count": 10},
        "risk_index": {"cri_score": 55.5, "cri_band": "HIGH RISK", "cri_interpretation": "x"},
        "flagged_clauses": [flagged],
        "not_flagged_summary": {"count": 1, "clause_ids": ["clause_002"]},
        "escalation": {"escalation": True, "escalation_level": "WARNING"},
        "analysis_metadata": {"classifier_sources": {"legal_bert": 2}, "pipeline_timings": {"total": 0.1}},
    }
    return {"report": report, "all_clauses": [flagged, clean], "file_format": "pdf", "timings": {"total": 0.1}}


@pytest.fixture(scope="session")
def app():
    from app import app as fastapi_app
    return fastapi_app


@pytest.fixture(autouse=True)
def _patch_pipeline(monkeypatch):
    monkeypatch.setattr(analysis_service, "run_pipeline", fake_pipeline)


@pytest.fixture(autouse=True)
def outbox(monkeypatch):
    """Replaces the real mail sender. Each item: {"to", "subject", "text", "html"}."""
    import mailer
    sent = []

    def fake_send(to, subject, text_body, html_body=None):
        sent.append({"to": to, "subject": subject, "text": text_body, "html": html_body})
        return True

    monkeypatch.setattr(mailer, "send_email", fake_send)
    return sent


@pytest.fixture(autouse=True)
def _reset_limiter():
    from security import login_limiter
    from email_tokens import forgot_limiter, resend_limiter, token_fail_limiter
    for lim in (login_limiter, forgot_limiter, resend_limiter, token_fail_limiter):
        lim.reset()


@pytest.fixture()
def client_factory(app):
    clients = []

    def make():
        c = TestClient(app)
        c.__enter__()
        clients.append(c)
        return c
    yield make
    for c in clients:
        c.__exit__(None, None, None)


_counter = {"n": 0}


def verify_in_db(email):
    """Test shortcut: mark an account verified without going through the email link."""
    from sqlalchemy import update
    from database import SessionLocal
    from models import User
    with SessionLocal() as db:
        db.execute(update(User).where(User.email == email).values(email_verified=True))
        db.commit()


@pytest.fixture()
def make_user(client_factory):
    """Returns (client, email, password) for a freshly registered + logged-in user.
    Verified by default; pass verified=False to test the unverified behaviour."""
    def make(name="Tester", verified=True):
        _counter["n"] += 1
        email = f"user{_counter['n']}@example.com"
        pw = "Str0ng-pass-123"
        c = client_factory()
        r = c.post("/auth/register", json={"email": email, "password": pw, "display_name": name})
        assert r.status_code == 201, r.text
        if verified:
            verify_in_db(email)
        return c, email, pw
    return make


PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n" + b"A" * 200
DOCX = b"PK\x03\x04" + b"B" * 200