"""Tests for AES-256-GCM encrypted backup export and authenticated restore."""

from __future__ import annotations

import io

from backend.models import Product
from backend.security import verify_audit_chain
from tests.conftest import TEST_PASSWORDS, api_post, login_with_mfa


def test_encrypted_backup_contains_no_keys_or_plaintext_and_restores_cleanly(app):
    admin_c = app.test_client()
    manager_c = app.test_client()
    cashier_c = app.test_client()

    login_with_mfa(admin_c, "admin", TEST_PASSWORDS["admin"])
    _, mgr_secret = login_with_mfa(manager_c, "manager", TEST_PASSWORDS["manager"])
    _, cash_secret = login_with_mfa(cashier_c, "cashier", TEST_PASSWORDS["cashier"])

    prod = api_post(
        manager_c,
        "/api/products",
        json={"sku": "BK-01", "name": "Backup Rice 5kg", "price": 1800, "stock": 25},
    ).get_json()["product"]
    cust = api_post(
        cashier_c,
        "/api/customers",
        json={"name": "Zainab Ali", "phone": "03331234567", "address": "Secret Street 99"},
    ).get_json()["customer"]
    doc = api_post(
        manager_c,
        "/api/documents",
        data={"file": (io.BytesIO(b"Payroll 2026 confidential"), "payroll.txt"), "level": "Secret"},
    ).get_json()["document"]

    backup_resp = api_post(admin_c, "/api/backup")
    assert backup_resp.status_code == 200
    backup_blob = backup_resp.data
    assert backup_blob.startswith(b"HMBAK1")

    # Backup must not expose plaintext data or cryptographic secrets.
    assert b"Backup Rice 5kg" not in backup_blob
    assert b"03331234567" not in backup_blob
    assert b"Secret Street 99" not in backup_blob
    assert b"Payroll 2026" not in backup_blob
    assert app.config["SECRET_KEY"].encode("utf-8") not in backup_blob
    assert app.config["DATA_ENCRYPTION_KEY"] not in backup_blob
    assert app.config["BACKUP_ENCRYPTION_KEY"] not in backup_blob

    # Tampered backup must be rejected before touching DB.
    tampered = bytearray(backup_blob)
    tampered[-10] ^= 0xFF
    bad_restore = api_post(
        admin_c,
        "/api/backup/restore",
        data={"file": (io.BytesIO(bytes(tampered)), "bad.hmbak")},
    )
    assert bad_restore.status_code == 400

    # Mutate live DB after backup.
    api_post(
        manager_c,
        "/api/products",
        json={"sku": "AFTER-1", "name": "Post Backup Item", "price": 99, "stock": 1},
    )
    with app.app_context():
        assert Product.query.filter_by(sku="AFTER-1").first() is not None

    # Restore valid backup.
    ok_restore = api_post(
        admin_c,
        "/api/backup/restore",
        data={"file": (io.BytesIO(backup_blob), "backup.hmbak")},
    )
    assert ok_restore.status_code == 200
    assert ok_restore.get_json() == {"ok": True}

    # Verify post-backup item is gone and pre-backup items + document + audit chain are intact.
    with app.app_context():
        assert Product.query.filter_by(sku="AFTER-1").first() is None
        assert Product.query.filter_by(sku="BK-01").first() is not None
        assert verify_audit_chain() == {"valid": True, "first_broken_id": None}

    # Sessions from other users are invalidated on restore; verify re-login works with restored credentials + MFA.
    assert cashier_c.get("/api/customers").status_code == 401
    login_with_mfa(cashier_c, "cashier", TEST_PASSWORDS["cashier"], totp_secret=cash_secret)
    login_with_mfa(manager_c, "manager", TEST_PASSWORDS["manager"], totp_secret=mgr_secret)

    # Restored customer decrypts properly and restored document downloads with exact bytes.
    custs = cashier_c.get("/api/customers").get_json()["customers"]
    assert custs[0]["id"] == cust["id"]
    assert custs[0]["address"] == "Secret Street 99"
    dl = manager_c.get(f"/api/documents/{doc['id']}/download")
    assert dl.status_code == 200
    assert dl.data == b"Payroll 2026 confidential"
