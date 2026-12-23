"""Shared pytest fixtures and test helpers for HomeMart Secure."""

from __future__ import annotations

import base64
import secrets
from typing import Any

import pyotp
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app import create_app
from backend.crypto_utils import hash_password
from backend.extensions import db
from backend.models import User

TEST_PASSWORDS = {
    "cashier": "Cashier#Pass123",
    "manager": "Manager#Pass123",
    "admin": "Admin#Pass123",
}


@pytest.fixture(scope="session")
def rsa_order_private_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture()
def app(tmp_path, rsa_order_private_key):
    instance_dir = tmp_path / "instance"
    upload_dir = tmp_path / "uploads"
    data_key = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    backup_key = base64.b64encode(secrets.token_bytes(32)).decode("ascii")

    application = create_app(
        {
            "SKIP_DOTENV": True,
            "TESTING": True,
            "APP_ENV": "development",
            "LOCAL_HTTP": "1",
            "SECRET_KEY": secrets.token_urlsafe(48),
            "DATA_ENCRYPTION_KEY": data_key,
            "BACKUP_ENCRYPTION_KEY": backup_key,
            "ORDER_PRIVATE_KEY_OBJ": rsa_order_private_key,
            "INSTANCE_DIR": str(instance_dir),
            "UPLOAD_DIR": str(upload_dir),
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(instance_dir / 'test.db').as_posix()}",
            "AUTH_RATE_LIMIT": 50,
            "API_RATE_LIMIT": 500,
        }
    )

    with application.app_context():
        users = [
            User(
                username="cashier",
                password_hash=hash_password(TEST_PASSWORDS["cashier"]),
                role="cashier",
                clearance="Public",
            ),
            User(
                username="manager",
                password_hash=hash_password(TEST_PASSWORDS["manager"]),
                role="manager",
                clearance="Secret",
            ),
            User(
                username="admin",
                password_hash=hash_password(TEST_PASSWORDS["admin"]),
                role="it_admin",
                clearance="Confidential",
            ),
        ]
        db.session.add_all(users)
        db.session.commit()

    yield application


@pytest.fixture()
def client(app):
    return app.test_client()


def get_csrf(client, remote_addr: str = "127.0.0.1") -> str:
    resp = client.get("/api/csrf", environ_base={"REMOTE_ADDR": remote_addr})
    assert resp.status_code == 200
    return resp.get_json()["csrf_token"]


def api_post(
    client,
    path: str,
    *,
    json: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    remote_addr: str = "127.0.0.1",
    content_type: str | None = None,
):
    token = get_csrf(client, remote_addr=remote_addr)
    kwargs: dict[str, Any] = {
        "headers": {"X-CSRF-Token": token},
        "environ_base": {"REMOTE_ADDR": remote_addr},
    }
    if json is not None:
        kwargs["json"] = json
    if data is not None:
        kwargs["data"] = data
    if content_type is not None:
        kwargs["content_type"] = content_type
    return client.post(path, **kwargs)


def api_put(client, path: str, *, json: dict[str, Any], remote_addr: str = "127.0.0.1"):
    token = get_csrf(client, remote_addr=remote_addr)
    return client.put(
        path,
        json=json,
        headers={"X-CSRF-Token": token},
        environ_base={"REMOTE_ADDR": remote_addr},
    )


def api_delete(client, path: str, *, remote_addr: str = "127.0.0.1"):
    token = get_csrf(client, remote_addr=remote_addr)
    return client.delete(
        path,
        headers={"X-CSRF-Token": token},
        environ_base={"REMOTE_ADDR": remote_addr},
    )


def login_with_mfa(
    client,
    username: str,
    password: str,
    totp_secret: str | None = None,
    remote_addr: str = "127.0.0.1",
) -> tuple[dict[str, Any], str]:
    resp = api_post(
        client,
        "/api/auth/login",
        json={"username": username, "password": password},
        remote_addr=remote_addr,
    )
    assert resp.status_code == 200, resp.get_json()
    next_step = resp.get_json()["next"]

    if next_step == "mfa_setup":
        setup_resp = client.get("/api/auth/mfa/setup", environ_base={"REMOTE_ADDR": remote_addr})
        assert setup_resp.status_code == 200, setup_resp.get_json()
        totp_secret = setup_resp.get_json()["secret"]
    else:
        assert totp_secret is not None

    code = pyotp.TOTP(totp_secret).now()
    verify_resp = api_post(
        client,
        "/api/auth/mfa/verify",
        json={"code": code},
        remote_addr=remote_addr,
    )
    assert verify_resp.status_code == 200, verify_resp.get_json()
    return verify_resp.get_json()["user"], totp_secret
