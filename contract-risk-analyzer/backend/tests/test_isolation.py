"""
Data-isolation and security tests.
Run from backend/:   python -m pytest tests -v
"""
from pathlib import Path

import config
from tests.conftest import DOCX, PDF


def upload(client, name="contract.pdf", data=PDF):
    return client.post("/contracts/analyze", files={"file": (name, data, "application/pdf")})


# ───────────────────────── Authentication ─────────────────────────

def test_register_login_logout_flow(client_factory, make_user):
    c, email, pw = make_user()
    assert c.get("/auth/me").json()["email"] == email

    assert c.post("/auth/logout").status_code == 204
    assert c.get("/auth/me").status_code == 401

    other = client_factory()
    assert other.post("/auth/login", json={"email": email, "password": pw}).status_code == 200
    assert other.get("/auth/me").status_code == 200


def test_session_cookie_is_httponly(client_factory):
    c = client_factory()
    r = c.post("/auth/register", json={"email": "cookie@example.com", "password": "Str0ng-pass-123", "display_name": "C"})
    assert "httponly" in r.headers["set-cookie"].lower()
    assert "samesite=lax" in r.headers["set-cookie"].lower()


def test_wrong_password_and_unknown_email_look_identical(client_factory, make_user):
    _, email, _ = make_user()
    c = client_factory()
    a = c.post("/auth/login", json={"email": email, "password": "wrong-pass-999"})
    b = c.post("/auth/login", json={"email": "nobody@example.com", "password": "wrong-pass-999"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_login_is_rate_limited(client_factory, make_user):
    _, email, _ = make_user()
    c = client_factory()
    codes = [c.post("/auth/login", json={"email": email, "password": "bad-pass-1234"}).status_code for _ in range(7)]
    assert codes[:5] == [401] * 5
    assert codes[5] == 429


def test_weak_passwords_rejected(client_factory):
    c = client_factory()
    for pw in ("short1", "onlyletterslong", "1234567890"):
        r = c.post("/auth/register", json={"email": "w@example.com", "password": pw, "display_name": "W"})
        assert r.status_code == 422


def test_duplicate_email_rejected(client_factory, make_user):
    _, email, _ = make_user()
    r = client_factory().post("/auth/register", json={"email": email.upper(), "password": "Str0ng-pass-123", "display_name": "Dup"})
    assert r.status_code == 409


def test_password_is_hashed_not_stored(make_user):
    from database import SessionLocal
    from models import User
    from sqlalchemy import select
    _, email, pw = make_user()
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == email))
        assert pw not in u.password_hash and u.password_hash.startswith("$argon2id$")


# ───────────────────────── Unauthenticated access ─────────────────────────

def test_anonymous_cannot_use_any_contract_endpoint(client_factory, make_user):
    owner, _, _ = make_user()
    cid = upload(owner).json()["contract_id"]
    anon = client_factory()

    assert anon.post("/contracts/analyze", files={"file": ("x.pdf", PDF)}).status_code == 401
    assert anon.get("/contracts").status_code == 401
    assert anon.get(f"/contracts/{cid}").status_code == 401
    assert anon.get(f"/contracts/{cid}/file").status_code == 401
    assert anon.get(f"/contracts/{cid}/clauses/clause_001").status_code == 401
    assert anon.post(f"/contracts/{cid}/reanalyze").status_code == 401
    assert anon.delete(f"/contracts/{cid}").status_code == 401
    assert anon.get("/health/details").status_code == 401


def test_old_unauthenticated_routes_are_gone(client_factory):
    c = client_factory()
    assert c.post("/analyze", files={"file": ("x.pdf", PDF)}).status_code in (404, 405)
    assert c.get("/report/anything").status_code == 404
    assert c.get("/clause/anything/clause_001").status_code == 404


# ───────────────────────── THE KEY REQUIREMENT: isolation ─────────────────────────

def test_user_b_cannot_touch_user_a_contract(make_user):
    a, _, _ = make_user("Alice")
    b, _, _ = make_user("Bob")

    cid = upload(a, "alice-secret.pdf").json()["contract_id"]

    # A can see it
    assert a.get(f"/contracts/{cid}").status_code == 200

    # B gets 404 on every operation — same as a contract that doesn't exist
    assert b.get(f"/contracts/{cid}").status_code == 404
    assert b.get(f"/contracts/{cid}/file").status_code == 404
    assert b.get(f"/contracts/{cid}/clauses/clause_001").status_code == 404
    assert b.post(f"/contracts/{cid}/reanalyze").status_code == 404
    assert b.delete(f"/contracts/{cid}").status_code == 404

    # B's history is empty and A's contract is untouched
    assert b.get("/contracts").json() == []
    assert [c["id"] for c in a.get("/contracts").json()] == [cid]
    assert a.get(f"/contracts/{cid}/file").content == PDF


def test_404_for_other_users_contract_matches_nonexistent(make_user):
    a, _, _ = make_user()
    b, _, _ = make_user()
    cid = upload(a).json()["contract_id"]
    real = b.get(f"/contracts/{cid}")
    fake = b.get("/contracts/00000000-0000-0000-0000-000000000000")
    assert real.status_code == fake.status_code == 404
    assert real.json() == fake.json()


def test_each_user_sees_only_their_own_history(make_user):
    a, _, _ = make_user()
    b, _, _ = make_user()
    upload(a, "a1.pdf"); upload(a, "a2.pdf"); upload(b, "b1.pdf")
    assert sorted(c["original_filename"] for c in a.get("/contracts").json()) == ["a1.pdf", "a2.pdf"]
    assert [c["original_filename"] for c in b.get("/contracts").json()] == ["b1.pdf"]


def test_client_cannot_inject_user_id(make_user):
    a, _, _ = make_user()
    b, _, _ = make_user()
    b_id = b.get("/auth/me").json()["id"]
    r = a.post(f"/contracts/analyze?user_id={b_id}", data={"user_id": b_id},
               files={"file": ("x.pdf", PDF, "application/pdf")})
    cid = r.json()["contract_id"]
    assert b.get(f"/contracts/{cid}").status_code == 404
    assert b.get("/contracts").json() == []


def test_history_survives_logout_and_login(client_factory, make_user):
    a, email, pw = make_user()
    cid = upload(a).json()["contract_id"]
    a.post("/auth/logout")
    assert a.get("/contracts").status_code == 401

    again = client_factory()
    again.post("/auth/login", json={"email": email, "password": pw})
    listing = again.get("/contracts").json()
    assert [c["id"] for c in listing] == [cid]
    assert listing[0]["latest_analysis"]["cri_band"] == "HIGH RISK"
    detail = again.get(f"/contracts/{cid}").json()
    assert detail["report"]["flagged_clauses"][0]["clause_id"] == "clause_001"


def test_logged_out_session_token_is_really_dead(client_factory, make_user):
    a, _, _ = make_user()
    stolen = a.cookies.get(config.SESSION_COOKIE_NAME)
    a.post("/auth/logout")
    thief = client_factory()
    thief.cookies.set(config.SESSION_COOKIE_NAME, stolen)
    assert thief.get("/auth/me").status_code == 401


# ───────────────────────── File storage ─────────────────────────

def test_files_are_encrypted_on_disk_and_download_round_trips(make_user):
    a, _, _ = make_user()
    cid = upload(a, "plain.pdf").json()["contract_id"]
    on_disk = [p for p in config.STORAGE_DIR.rglob("*") if p.is_file()]
    assert on_disk, "no stored file found"
    for p in on_disk:
        assert PDF[:20] not in p.read_bytes(), "contract stored in plaintext!"
    r = a.get(f"/contracts/{cid}/file")
    assert r.status_code == 200 and r.content == PDF
    assert "attachment" in r.headers["content-disposition"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "no-store" in r.headers["cache-control"]


def test_malicious_filename_cannot_escape_storage(make_user):
    a, _, _ = make_user()
    r = upload(a, "../../../evil.pdf")
    assert r.status_code == 201
    assert r.json()["filename"] == "evil.pdf"
    root = config.STORAGE_DIR.resolve()
    for p in root.rglob("*"):
        assert root in p.resolve().parents or p.resolve() == root
    assert not (root.parent / "evil.pdf").exists()


def test_storage_rejects_path_traversal_keys():
    from modules import storage
    import pytest
    with pytest.raises(ValueError):
        storage.read_file("../../etc/passwd")


def test_upload_validation(make_user):
    a, _, _ = make_user()
    assert upload(a, "x.txt", b"hello").status_code == 400
    assert upload(a, "fake.pdf", b"this is not a pdf at all").status_code == 400
    assert upload(a, "fake.docx", b"%PDF-1.4 nope").status_code == 400
    assert upload(a, "empty.pdf", b"").status_code == 400
    assert upload(a, "ok.docx", DOCX).status_code == 201


def test_delete_removes_row_and_file(make_user):
    a, _, _ = make_user()
    cid = upload(a).json()["contract_id"]
    assert any(p.is_file() for p in config.STORAGE_DIR.rglob("*"))
    assert a.delete(f"/contracts/{cid}").status_code == 204
    assert a.get(f"/contracts/{cid}").status_code == 404
    assert not any(p.is_file() for p in config.STORAGE_DIR.rglob("*.enc") if p.parent.name == a.get("/auth/me").json()["id"])


def test_reanalyze_adds_a_new_analysis(make_user):
    a, _, _ = make_user()
    cid = upload(a).json()["contract_id"]
    r = a.post(f"/contracts/{cid}/reanalyze")
    assert r.status_code == 200
    from database import SessionLocal
    from models import Analysis
    from sqlalchemy import func, select
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Analysis).where(Analysis.contract_id == cid)) == 2


# ───────────────────────── Profile / account ─────────────────────────

def test_update_profile(make_user):
    a, _, _ = make_user()
    assert a.patch("/me", json={"display_name": "  New Name "}).json()["display_name"] == "New Name"


def test_change_password_logs_out_other_sessions(client_factory, make_user):
    a, email, pw = make_user()
    other = client_factory()
    other.post("/auth/login", json={"email": email, "password": pw})
    assert other.get("/auth/me").status_code == 200

    assert a.post("/me/password", json={"current_password": "wrong", "new_password": "N3w-pass-456"}).status_code == 400
    assert a.post("/me/password", json={"current_password": pw, "new_password": "N3w-pass-456"}).status_code == 204

    assert a.get("/auth/me").status_code == 200        # current session kept
    assert other.get("/auth/me").status_code == 401    # other device logged out
    assert client_factory().post("/auth/login", json={"email": email, "password": "N3w-pass-456"}).status_code == 200


def test_delete_account_removes_only_that_users_data(client_factory, make_user):
    a, email, pw = make_user()
    b, _, _ = make_user()
    upload(a); a_cid2 = upload(a).json()["contract_id"]
    b_cid = upload(b).json()["contract_id"]
    a_id = a.get("/auth/me").json()["id"]

    assert a.request("DELETE", "/me", json={"password": "wrong"}).status_code == 400
    assert a.request("DELETE", "/me", json={"password": pw}).status_code == 204

    assert a.get("/auth/me").status_code == 401
    assert client_factory().post("/auth/login", json={"email": email, "password": pw}).status_code == 401
    assert not (config.STORAGE_DIR / a_id).exists()
    # B untouched
    assert b.get(f"/contracts/{b_cid}").status_code == 200
    assert b.get(f"/contracts/{b_cid}/file").content == PDF


# ───────────────────────── CSRF origin check & health ─────────────────────────

def test_foreign_origin_is_rejected_on_state_changing_requests(make_user):
    a, _, _ = make_user()
    bad = {"Origin": "https://evil.example"}
    assert a.post("/auth/logout", headers=bad).status_code == 403
    assert a.post("/contracts/analyze", headers=bad, files={"file": ("x.pdf", PDF)}).status_code == 403
    good = {"Origin": "http://localhost:5173"}
    assert a.patch("/me", headers=good, json={"display_name": "Ok"}).status_code == 200


def test_public_health_leaks_nothing_sensitive(client_factory):
    body = client_factory().get("/health").json()
    assert set(body) == {"status", "model_loaded", "inference_mode"}
