"""Tests for Argon2id, TOTP MFA, lockout, session rotation, idle timeout, and cookie security."""

from __future__ import annotations

import base64
import secrets
from datetime import timedelta

import pyotp
import pytest

from app import create_app
from backend.extensions import db
from backend.models import SecurityAlert, User, UserSession, utcnow_naive
from tests.conftest import TEST_PASSWORDS, api_post, api_put, login_with_mfa


def test_argon2id_hashing_and_encrypted_totp_secret(app, client):
    with app.app_context():
        cashier = User.query.filter_by(username="cashier").first()
        assert cashier.password_hash.startswith("$argon2id$")
        assert TEST_PASSWORDS["cashier"] not in cashier.password_hash

    user, secret = login_with_mfa(client, "cashier", TEST_PASSWORDS["cashier"])
    assert user["username"] == "cashier"
    assert user["role"] == "cashier"

    # Secret in SQLite must be AES-256-GCM encrypted, never plaintext base32.
    with app.app_context():
        cashier = User.query.filter_by(username="cashier").first()
        assert cashier.totp_enabled is True
        assert cashier.totp_secret_enc.startswith("v1:")
        assert secret not in cashier.totp_secret_enc

    # Already-enrolled user cannot access /api/auth/mfa/setup again.
    api_post(client, "/api/auth/logout")
    resp = api_post(
        client,
        "/api/auth/login",
        json={"username": "cashier", "password": TEST_PASSWORDS["cashier"]},
    )
    assert resp.status_code == 200
    assert resp.get_json()["next"] == "mfa_verify"
    setup_again = client.get("/api/auth/mfa/setup")
    assert setup_again.status_code == 403


def test_mfa_setup_returns_qr_data_url_and_blocks_premfa_access(client):
    resp = api_post(
        client,
        "/api/auth/login",
        json={"username": "manager", "password": TEST_PASSWORDS["manager"]},
    )
    assert resp.status_code == 200
    assert resp.get_json()["next"] == "mfa_setup"

    # Cannot access protected endpoints before MFA verification.
    me_before = client.get("/api/auth/me")
    assert me_before.status_code == 401

    setup = client.get("/api/auth/mfa/setup")
    assert setup.status_code == 200
    body = setup.get_json()
    assert body["qr_data_url"].startswith("data:image/png;base64,")
    assert len(body["secret"]) >= 16

    bad_mfa = api_post(client, "/api/auth/mfa/verify", json={"code": "000000"})
    if pyotp.TOTP(body["secret"]).now() != "000000":
        assert bad_mfa.status_code == 401


def test_lock_after_5_failed_logins_and_unlock_paths(app, client):
    for _ in range(5):
        r = api_post(
            client,
            "/api/auth/login",
            json={"username": "cashier", "password": "WrongPassword999"},
        )
        assert r.status_code == 401

    # 6th attempt even with the correct password must be locked (423).
    locked_resp = api_post(
        client,
        "/api/auth/login",
        json={"username": "cashier", "password": TEST_PASSWORDS["cashier"]},
    )
    assert locked_resp.status_code == 423

    with app.app_context():
        alerts = SecurityAlert.query.filter_by(type="failed_login").all()
        assert len(alerts) >= 5
        assert any("locked" in a.detail.lower() for a in alerts)

    # Admin unlocks the user via API.
    admin_client = app.test_client()
    login_with_mfa(admin_client, "admin", TEST_PASSWORDS["admin"])
    users_resp = admin_client.get("/api/users")
    cashier_rec = next(u for u in users_resp.get_json()["users"] if u["username"] == "cashier")
    assert cashier_rec["locked"] is True

    unlock_resp = api_put(
        admin_client,
        f"/api/users/{cashier_rec['id']}",
        json={"role": "cashier", "clearance": "Public", "locked": False},
    )
    assert unlock_resp.status_code == 200
    assert unlock_resp.get_json()["user"]["locked"] is False

    # Cashier can now log in again.
    user, _ = login_with_mfa(client, "cashier", TEST_PASSWORDS["cashier"])
    assert user["username"] == "cashier"

    # Simulate 15-minute lock expiration directly on DB timestamp.
    with app.app_context():
        cashier = User.query.filter_by(username="cashier").first()
        cashier.locked_until = utcnow_naive() - timedelta(seconds=1)
        cashier.failed_login_attempts = 5
        db.session.commit()

    api_post(client, "/api/auth/logout")
    expired_lock_login = api_post(
        client,
        "/api/auth/login",
        json={"username": "cashier", "password": TEST_PASSWORDS["cashier"]},
    )
    assert expired_lock_login.status_code == 200


def test_session_rotation_logout_invalidation_and_idle_timeout(app, client):
    # Pre-login cookie
    client.get("/api/csrf")
    pre_cookie = client.get_cookie("homemart_session").value

    resp = api_post(
        client,
        "/api/auth/login",
        json={"username": "cashier", "password": TEST_PASSWORDS["cashier"]},
    )
    assert resp.status_code == 200
    mid_cookie = client.get_cookie("homemart_session").value
    assert mid_cookie != pre_cookie

    secret = client.get("/api/auth/mfa/setup").get_json()["secret"]
    code = pyotp.TOTP(secret).now()
    verify = api_post(client, "/api/auth/mfa/verify", json={"code": code})
    assert verify.status_code == 200
    post_cookie = client.get_cookie("homemart_session").value
    assert post_cookie != mid_cookie

    # Simulate 31-minute idle timeout in SQLite session store.
    with app.app_context():
        sess = UserSession.query.filter_by(revoked=False).first()
        assert sess is not None
        sess.last_active_at = utcnow_naive() - timedelta(minutes=31)
        db.session.commit()

    timed_out = client.get("/api/auth/me")
    assert timed_out.status_code == 401
    assert "expired" in timed_out.get_json()["error"].lower()

    # Re-login and verify logout invalidates session replay.
    login_with_mfa(client, "cashier", TEST_PASSWORDS["cashier"], totp_secret=secret)
    saved_cookie = client.get_cookie("homemart_session").value
    logout_resp = api_post(client, "/api/auth/logout")
    assert logout_resp.status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    # Replay old valid cookie -> still rejected because sid is revoked in SQLite.
    client.set_cookie("homemart_session", saved_cookie)
    assert client.get("/api/auth/me").status_code == 401


def test_production_cookie_flags_debug_off_and_env_keys_required(tmp_path, rsa_order_private_key, monkeypatch):
    # Missing keys must fail closed rather than using hardcoded defaults.
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("DATA_ENCRYPTION_KEY", raising=False)
    monkeypatch.delenv("BACKUP_ENCRYPTION_KEY", raising=False)
    with pytest.raises(RuntimeError):
        create_app({"SKIP_DOTENV": True})

    prod_app = create_app(
        {
            "SKIP_DOTENV": True,
            "TESTING": False,
            "APP_ENV": "production",
            "LOCAL_HTTP": "0",
            "FLASK_DEBUG": "1",
            "SECRET_KEY": secrets.token_urlsafe(48),
            "DATA_ENCRYPTION_KEY": base64.b64encode(secrets.token_bytes(32)).decode("ascii"),
            "BACKUP_ENCRYPTION_KEY": base64.b64encode(secrets.token_bytes(32)).decode("ascii"),
            "ORDER_PRIVATE_KEY_OBJ": rsa_order_private_key,
            "INSTANCE_DIR": str(tmp_path / "prod_inst"),
            "UPLOAD_DIR": str(tmp_path / "prod_up"),
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'prod.db').as_posix()}",
        }
    )
    assert prod_app.debug is False
    assert prod_app.config["SESSION_COOKIE_SECURE"] is True
    assert prod_app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert prod_app.config["SESSION_COOKIE_SAMESITE"] == "Lax"

    prod_client = prod_app.test_client()
    r = prod_client.get("/api/csrf", base_url="https://example.pythonanywhere.com")
    assert r.status_code == 200
    set_cookie = r.headers.get("Set-Cookie", "")
    assert "Secure" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=Lax" in set_cookie
    assert "Strict-Transport-Security" in r.headers
