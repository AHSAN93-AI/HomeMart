"""Tests for the seed script and AUTO_SEED_DEMO synthetic dataset."""

from __future__ import annotations

import base64
import secrets

from cryptography.hazmat.primitives import serialization

from app import create_app
from backend.models import (
    Bill,
    BlockedIP,
    Customer,
    Document,
    Product,
    PurchaseOrder,
    SecurityAlert,
    Supplier,
    User,
)
from backend.security import verify_audit_chain
from seed import seed_database


def _configure_seed_env(monkeypatch, tmp_path, rsa_order_private_key) -> None:
    pem_b64 = base64.b64encode(
        rsa_order_private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    ).decode("ascii")

    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("LOCAL_HTTP", "1")
    monkeypatch.setenv("SECRET_KEY", secrets.token_urlsafe(48))
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", base64.b64encode(secrets.token_bytes(32)).decode("ascii"))
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", base64.b64encode(secrets.token_bytes(32)).decode("ascii"))
    monkeypatch.setenv("ORDER_SIGNING_PRIVATE_KEY_PEM", pem_b64)
    monkeypatch.setenv("INSTANCE_DIR", str(tmp_path / "inst"))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'seed.db').as_posix()}")

    monkeypatch.setenv("SEED_CASHIER_PASSWORD", "CashierSeed#123")
    monkeypatch.setenv("SEED_MANAGER_PASSWORD", "ManagerSeed#123")
    monkeypatch.setenv("SEED_ADMIN_PASSWORD", "AdminSeed#123")


def test_seed_script_creates_three_roles_and_demo_data(tmp_path, monkeypatch, rsa_order_private_key):
    _configure_seed_env(monkeypatch, tmp_path, rsa_order_private_key)

    seed_database(with_demo_data=True)
    # Second run must be idempotent.
    seed_database(with_demo_data=True)

    app = create_app({"SKIP_DOTENV": True})
    with app.app_context():
        users = {u.username: u for u in User.query.all()}
        assert set(users.keys()) == {"cashier", "manager", "admin"}
        assert users["cashier"].role == "cashier"
        assert users["cashier"].clearance == "Public"
        assert users["manager"].role == "manager"
        assert users["manager"].clearance == "Secret"
        assert users["admin"].role == "it_admin"
        assert users["admin"].clearance == "Confidential"
        assert all(u.password_hash.startswith("$argon2id$") for u in users.values())
        assert Product.query.count() == 100
        assert Customer.query.count() == 5
        assert Supplier.query.count() == 2
        assert Bill.query.count() == 3
        assert PurchaseOrder.query.count() == 2
        assert Document.query.count() == 3
        assert BlockedIP.query.count() == 2
        assert SecurityAlert.query.count() >= 6
        assert verify_audit_chain() == {"valid": True, "first_broken_id": None}


def test_auto_seed_demo_and_vercel_tmp_defaults(tmp_path, monkeypatch, rsa_order_private_key):
    _configure_seed_env(monkeypatch, tmp_path, rsa_order_private_key)
    monkeypatch.setenv("AUTO_SEED_DEMO", "1")
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("INSTANCE_DIR", raising=False)
    monkeypatch.delenv("UPLOAD_DIR", raising=False)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'vercel_demo.db').as_posix()}")

    # Override instance/upload safely inside tmp_path after testing VERCEL path detection via config
    app = create_app(
        {
            "SKIP_DOTENV": True,
            "INSTANCE_DIR": str(tmp_path / "v_inst"),
            "UPLOAD_DIR": str(tmp_path / "v_uploads"),
        }
    )
    assert app.config["BEHIND_PROXY"] is True
    assert app.config["AUTO_SEED_DEMO"] is True
    with app.app_context():
        assert User.query.count() == 3
        assert Product.query.count() == 100
        assert Bill.query.count() == 3
        assert verify_audit_chain() == {"valid": True, "first_broken_id": None}

    # Verify api/index.py Vercel entrypoint instantiates Flask app cleanly without touching real /tmp.
    import importlib
    monkeypatch.setenv("INSTANCE_DIR", str(tmp_path / "v_api_inst"))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "v_api_uploads"))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'vercel_api.db').as_posix()}")
    vercel_mod = importlib.import_module("api.index")
    assert vercel_mod.app is not None
    res = vercel_mod.app.test_client().get("/")
    assert res.status_code == 200
