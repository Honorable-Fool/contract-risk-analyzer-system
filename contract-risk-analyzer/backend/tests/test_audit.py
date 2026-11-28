"""
Audit log tests.
Run from backend/:   python -m pytest tests -v
"""
from sqlalchemy import select

import audit
from database import SessionLocal
from models import AuditLog
from tests.conftest import PDF


def upload(client, name="contract.pdf", data=PDF):
    return client.post("/contracts/analyze", files={"file": (name, data, "application/pdf")})


def rows_for(email):
    """Every audit row for one email address, oldest first (tests share one database,
    so each test filters by its own unique email)."""
    with SessionLocal() as db:
        return list(db.scalars(select(AuditLog).where(AuditLog.email == email).order_by(AuditLog.id)))


def events_for(email):
    return [r.event for r in rows_for(email)]


def everything(rows):
    """All stored values of the given rows as one string, to check nothing sensitive is in there."""
    return " ".join(str(v) for r in rows for v in (r.event, r.user_id, r.email, r.ip, r.target_id, r.detail))


# ───────────────────────── Sign-in events ─────────────────────────

def test_register_login_logout_are_logged(client_factory, make_user):
    c, email, pw = make_user()
    other = client_factory()
    assert other.post("/auth/login", json={"email": email, "password": pw}).status_code == 200
    assert other.post("/auth/logout").status_code == 204

    assert events_for(email) == ["register", "verify_email_sent", "login_success", "logout"]
    assert all(r.user_id for r in rows_for(email))          # every row knows which user it belongs to


def test_failed_login_is_logged_and_never_stores_the_password(client_factory, make_user):
    _, email, _ = make_user()
    c = client_factory()
    bad_password = "totally-wrong-pass-777"
    assert c.post("/auth/login", json={"email": email, "password": bad_password}).status_code == 401

    failed = [r for r in rows_for(email) if r.event == "login_failed"]
    assert len(failed) == 1
    assert failed[0].user_id                                  # known account
    assert bad_password not in everything(rows_for(email))


def test_failed_login_for_unknown_email_is_logged_without_a_user(client_factory):
    c = client_factory()
    ghost = "ghost-nobody@example.com"
    assert c.post("/auth/login", json={"email": ghost, "password": "wrong-pass-123"}).status_code == 401
    rows = rows_for(ghost)
    assert [r.event for r in rows] == ["login_failed"]
    assert rows[0].user_id is None


def test_lockout_is_logged(client_factory, make_user):
    _, email, _ = make_user()
    c = client_factory()
    codes = [c.post("/auth/login", json={"email": email, "password": "bad-pass-1234"}).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    events = events_for(email)
    assert events.count("login_failed") == 5
    assert events.count("login_blocked") == 1


def test_ip_comes_from_the_cloudflare_header(client_factory):
    c = client_factory()
    email = "tunnel-user@example.com"
    r = c.post("/auth/register", headers={"CF-Connecting-IP": "203.0.113.7"},
               json={"email": email, "password": "Str0ng-pass-123", "display_name": "T"})
    assert r.status_code == 201
    assert rows_for(email)[0].ip == "203.0.113.7"


# ───────────────────────── Contract events ─────────────────────────

def test_contract_actions_are_logged_with_the_contract_id_only(make_user):
    a, email, _ = make_user()
    cid = upload(a, "alice-secret-lease.pdf").json()["contract_id"]
    assert a.get(f"/contracts/{cid}/file").status_code == 200
    assert a.post(f"/contracts/{cid}/reanalyze").status_code == 200
    assert a.delete(f"/contracts/{cid}").status_code == 204

    rows = rows_for(email)
    assert [r.event for r in rows] == [
        "register", "verify_email_sent", "contract_uploaded", "contract_downloaded",
        "contract_reanalyzed", "contract_deleted",
    ]
    for r in rows[2:]:
        assert r.target_id == cid
    assert rows[2].detail.startswith("pdf")                   # format and size, nothing else

    text = everything(rows)
    assert "alice-secret-lease" not in text                   # no file name
    assert "SECRET TEXT" not in text                          # no contract text


def test_rejected_upload_is_logged(make_user):
    a, email, _ = make_user()
    assert upload(a, "notes.txt", b"hello").status_code == 400
    rejected = [r for r in rows_for(email) if r.event == "upload_rejected"]
    assert len(rejected) == 1
    assert "Unsupported" in rejected[0].detail
    assert rejected[0].target_id is None                      # nothing was stored


def test_other_users_contract_attempts_leave_no_trace_on_their_log(make_user):
    a, a_email, _ = make_user()
    b, b_email, _ = make_user()
    cid = upload(a).json()["contract_id"]
    assert b.get(f"/contracts/{cid}/file").status_code == 404
    assert b.delete(f"/contracts/{cid}").status_code == 404

    assert "contract_downloaded" not in events_for(b_email)    # nothing happened, so nothing is claimed
    assert "contract_deleted" not in events_for(b_email)
    assert "contract_deleted" not in events_for(a_email)       # and A's contract is still there


# ───────────────────────── Profile events ─────────────────────────

def test_password_events_are_logged_and_passwords_are_not(make_user):
    a, email, pw = make_user()
    new_pw = "N3w-pass-456-xyz"
    assert a.post("/me/password", json={"current_password": "wrong-one-999", "new_password": new_pw}).status_code == 400
    assert a.post("/me/password", json={"current_password": pw, "new_password": new_pw}).status_code == 204
    assert a.patch("/me", json={"display_name": "Renamed"}).status_code == 200

    rows = rows_for(email)
    assert [r.event for r in rows] == [
        "register", "verify_email_sent", "password_change_failed", "password_changed", "profile_updated",
    ]
    text = everything(rows)
    for secret in (pw, new_pw, "wrong-one-999", "Renamed"):
        assert secret not in text


def test_history_survives_account_deletion(client_factory, make_user):
    a, email, pw = make_user()
    assert a.request("DELETE", "/me", json={"password": "wrong-pass-999"}).status_code == 400
    assert a.request("DELETE", "/me", json={"password": pw}).status_code == 204

    events = events_for(email)
    assert events == ["register", "verify_email_sent", "account_delete_failed", "account_deleted"]
    assert client_factory().post("/auth/login", json={"email": email, "password": pw}).status_code == 401


# ───────────────────────── Safety properties ─────────────────────────

def test_a_failing_audit_log_never_breaks_the_request(client_factory, make_user, monkeypatch):
    a, email, pw = make_user()

    def boom(*args, **kwargs):
        raise RuntimeError("audit table is broken")
    monkeypatch.setattr(audit, "AuditLog", boom)

    other = client_factory()
    assert other.post("/auth/login", json={"email": email, "password": pw}).status_code == 200
    assert upload(other).status_code == 201
    # nothing new was written after the break, and nothing crashed
    assert events_for(email) == ["register", "verify_email_sent"]


def test_no_endpoint_exposes_the_audit_log(make_user):
    a, _, _ = make_user()
    for path in ("/audit", "/audit_log", "/audit-log", "/me/audit", "/admin/audit", "/auth/audit"):
        assert a.get(path).status_code in (404, 405)