"""
Email verification and password reset tests.
"""
import re
from datetime import timedelta

from sqlalchemy import select, update

from database import SessionLocal
from models import AuditLog, EmailToken, utcnow
from tests.conftest import PDF

NEW_PW = "Br4nd-new-pass-77"


def upload(client, name="contract.pdf", data=PDF):
    return client.post("/contracts/analyze", files={"file": (name, data, "application/pdf")})


def token_from(outbox, email):
    """The raw token in the most recent email sent to this address."""
    mails = [m for m in outbox if m["to"] == email]
    assert mails, "no email was sent to " + email
    return re.search(r"token=([\w-]+)", mails[-1]["text"]).group(1)


def mails_to(outbox, email):
    return [m for m in outbox if m["to"] == email]


# ───────────────────────── Verification ─────────────────────────

def test_unverified_user_cannot_upload(make_user):
    c, email, _ = make_user(verified=False)
    r = upload(c)
    assert r.status_code == 403
    assert "verify your email" in r.json()["detail"].lower()


def test_unverified_user_can_still_see_their_account_and_history(make_user):
    c, email, _ = make_user(verified=False)
    me = c.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["email_verified"] is False
    assert c.get("/contracts").status_code == 200


def test_verifying_with_the_emailed_link_unlocks_upload(make_user, outbox):
    c, email, _ = make_user(verified=False)
    assert upload(c).status_code == 403

    token = token_from(outbox, email)
    r = c.post("/auth/verify-email", json={"token": token})
    assert r.status_code == 200
    assert c.get("/auth/me").json()["email_verified"] is True
    assert upload(c).status_code == 201

    # a link works only once
    assert c.post("/auth/verify-email", json={"token": token}).status_code == 400


def test_verify_with_garbage_token_fails(client_factory):
    c = client_factory()
    r = c.post("/auth/verify-email", json={"token": "not-a-real-token-123456"})
    assert r.status_code == 400


def test_expired_verification_link_is_rejected(make_user, outbox):
    c, email, _ = make_user(verified=False)
    token = token_from(outbox, email)
    with SessionLocal() as db:
        db.execute(update(EmailToken).values(expires_at=utcnow() - timedelta(minutes=1)))
        db.commit()
    assert c.post("/auth/verify-email", json={"token": token}).status_code == 400


def test_resend_verification_sends_a_new_link_and_kills_the_old_one(make_user, outbox):
    c, email, _ = make_user(verified=False)
    old = token_from(outbox, email)
    assert c.post("/auth/resend-verification").status_code == 200
    assert len(mails_to(outbox, email)) == 2
    new = token_from(outbox, email)
    assert new != old
    assert c.post("/auth/verify-email", json={"token": old}).status_code == 400
    assert c.post("/auth/verify-email", json={"token": new}).status_code == 200


def test_resend_is_rate_limited(make_user):
    c, email, _ = make_user(verified=False)
    codes = [c.post("/auth/resend-verification").status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_resend_does_nothing_for_verified_users(make_user, outbox):
    c, email, _ = make_user()
    before = len(mails_to(outbox, email))
    assert c.post("/auth/resend-verification").status_code == 200
    assert len(mails_to(outbox, email)) == before


# ───────────────────────── Tokens are stored safely ─────────────────────────

def test_only_the_token_hash_is_stored(make_user, outbox):
    c, email, _ = make_user(verified=False)
    token = token_from(outbox, email)
    with SessionLocal() as db:
        rows = list(db.scalars(select(EmailToken)))
    assert rows
    for r in rows:
        assert r.token_hash != token
        assert token not in r.token_hash


def test_tokens_never_appear_in_audit_log_or_api_responses(client_factory, make_user, outbox):
    c, email, _ = make_user(verified=False)
    token = token_from(outbox, email)
    r = c.post("/auth/verify-email", json={"token": token})
    assert token not in r.text

    f = client_factory()
    r2 = f.post("/auth/forgot-password", json={"email": email})
    reset_token = token_from(outbox, email)
    assert reset_token not in r2.text

    with SessionLocal() as db:
        text = " ".join(str(v) for a in db.scalars(select(AuditLog))
                        for v in (a.event, a.email, a.detail, a.target_id))
    assert token not in text
    assert reset_token not in text


# ───────────────────────── Forgot / reset password ─────────────────────────

def test_forgot_password_reply_is_the_same_for_unknown_emails(client_factory, make_user, outbox):
    _, email, _ = make_user()
    c = client_factory()
    known = c.post("/auth/forgot-password", json={"email": email})
    unknown = c.post("/auth/forgot-password", json={"email": "nobody-here@example.com"})
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()
    assert mails_to(outbox, "nobody-here@example.com") == []
    assert any("Reset your password" in m["subject"] for m in mails_to(outbox, email))


def test_forgot_password_is_rate_limited(client_factory):
    c = client_factory()
    codes = [c.post("/auth/forgot-password", json={"email": f"x{i}@example.com"}).status_code
             for i in range(6)]
    assert codes == [200] * 5 + [429]


def test_full_reset_flow(client_factory, make_user, outbox):
    a, email, old_pw = make_user()
    other_device = client_factory()
    assert other_device.post("/auth/login", json={"email": email, "password": old_pw}).status_code == 200

    anon = client_factory()
    assert anon.post("/auth/forgot-password", json={"email": email}).status_code == 200
    token = token_from(outbox, email)

    r = anon.post("/auth/reset-password", json={"token": token, "new_password": NEW_PW})
    assert r.status_code == 200

    # every old session is logged out
    assert a.get("/auth/me").status_code == 401
    assert other_device.get("/auth/me").status_code == 401

    # old password stops working, new one works
    fresh = client_factory()
    assert fresh.post("/auth/login", json={"email": email, "password": old_pw}).status_code == 401
    assert fresh.post("/auth/login", json={"email": email, "password": NEW_PW}).status_code == 200


def test_reset_link_works_only_once(client_factory, make_user, outbox):
    _, email, _ = make_user()
    c = client_factory()
    c.post("/auth/forgot-password", json={"email": email})
    token = token_from(outbox, email)
    assert c.post("/auth/reset-password", json={"token": token, "new_password": NEW_PW}).status_code == 200
    assert c.post("/auth/reset-password", json={"token": token, "new_password": "An0ther-pass-88"}).status_code == 400


def test_a_newer_reset_link_cancels_the_older_one(client_factory, make_user, outbox):
    _, email, _ = make_user()
    c = client_factory()
    c.post("/auth/forgot-password", json={"email": email})
    first = token_from(outbox, email)
    c.post("/auth/forgot-password", json={"email": email})
    second = token_from(outbox, email)
    assert first != second
    assert c.post("/auth/reset-password", json={"token": first, "new_password": NEW_PW}).status_code == 400
    assert c.post("/auth/reset-password", json={"token": second, "new_password": NEW_PW}).status_code == 200


def test_expired_reset_link_is_rejected(client_factory, make_user, outbox):
    _, email, _ = make_user()
    c = client_factory()
    c.post("/auth/forgot-password", json={"email": email})
    token = token_from(outbox, email)
    with SessionLocal() as db:
        db.execute(update(EmailToken).where(EmailToken.purpose == "reset")
                   .values(expires_at=utcnow() - timedelta(minutes=1)))
        db.commit()
    assert c.post("/auth/reset-password", json={"token": token, "new_password": NEW_PW}).status_code == 400


def test_reset_rejects_a_weak_password(client_factory, make_user, outbox):
    _, email, _ = make_user()
    c = client_factory()
    c.post("/auth/forgot-password", json={"email": email})
    token = token_from(outbox, email)
    assert c.post("/auth/reset-password", json={"token": token, "new_password": "12345678"}).status_code == 422
    # the weak attempt did not use up the link
    assert c.post("/auth/reset-password", json={"token": token, "new_password": NEW_PW}).status_code == 200


def test_reset_also_verifies_the_email(client_factory, make_user, outbox):
    _, email, _ = make_user(verified=False)
    c = client_factory()
    c.post("/auth/forgot-password", json={"email": email})
    token = token_from(outbox, email)
    c.post("/auth/reset-password", json={"token": token, "new_password": NEW_PW})
    me = c.post("/auth/login", json={"email": email, "password": NEW_PW})
    assert me.status_code == 200
    assert me.json()["email_verified"] is True


def test_reset_events_are_logged(client_factory, make_user, outbox):
    _, email, _ = make_user()
    c = client_factory()
    c.post("/auth/forgot-password", json={"email": email})
    token = token_from(outbox, email)
    c.post("/auth/reset-password", json={"token": token, "new_password": NEW_PW})
    c.post("/auth/reset-password", json={"token": token, "new_password": NEW_PW})   # reused link
    with SessionLocal() as db:
        events = [a.event for a in db.scalars(
            select(AuditLog).where(AuditLog.email == email).order_by(AuditLog.id))]
    assert "reset_requested" in events
    assert "reset_completed" in events


# ───────────────────────── Failures must not break requests ─────────────────────────

def test_smtp_failure_does_not_break_register_or_forgot(client_factory, monkeypatch):
    import mailer

    def boom(*a, **k):
        raise RuntimeError("mail server is down")
    monkeypatch.setattr(mailer, "send_email", boom)

    c = client_factory()
    r = c.post("/auth/register", json={"email": "smtp-down@example.com",
                                       "password": "Str0ng-pass-123", "display_name": "T"})
    assert r.status_code == 201
    assert c.post("/auth/forgot-password", json={"email": "smtp-down@example.com"}).status_code == 200