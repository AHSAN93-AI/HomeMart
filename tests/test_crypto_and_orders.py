"""Tests for AES-256-GCM customer encryption, phone masking, and RSA-PSS purchase order signing."""

from __future__ import annotations

import json

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from backend.models import Customer
from tests.conftest import TEST_PASSWORDS, api_post, api_put, login_with_mfa


def test_customer_aes_gcm_encryption_and_phone_masking(app):
    cashier_c = app.test_client()
    manager_c = app.test_client()
    login_with_mfa(cashier_c, "cashier", TEST_PASSWORDS["cashier"])
    login_with_mfa(manager_c, "manager", TEST_PASSWORDS["manager"])

    r1 = api_post(
        cashier_c,
        "/api/customers",
        json={"name": "Sana Tariq", "phone": "03001234567", "address": "People's Colony, Faisalabad"},
    )
    assert r1.status_code == 201
    c1 = r1.get_json()["customer"]
    assert c1["phone"] == "0300****567"
    assert c1["address"] == "People's Colony, Faisalabad"

    # Second customer with identical phone & address must produce distinct random-nonce ciphertexts.
    r2 = api_post(
        cashier_c,
        "/api/customers",
        json={"name": "Amina Khan", "phone": "03001234567", "address": "People's Colony, Faisalabad"},
    )
    assert r2.status_code == 201

    with app.app_context():
        rows = Customer.query.order_by(Customer.id.asc()).all()
        assert len(rows) == 2
        assert rows[0].phone_enc.startswith("v1:")
        assert rows[0].address_enc.startswith("v1:")
        assert "03001234567" not in rows[0].phone_enc
        assert "People's Colony" not in rows[0].address_enc
        assert rows[0].phone_enc != rows[1].phone_enc
        assert rows[0].address_enc != rows[1].address_enc

    # Manager updates customer details and re-encrypts.
    upd = api_put(
        manager_c,
        f"/api/customers/{c1['id']}",
        json={"name": "Sana Tariq", "phone": "03219998877", "address": "Gulberg III, Lahore"},
    )
    assert upd.status_code == 200
    assert upd.get_json()["customer"]["phone"] == "0321****877"
    assert upd.get_json()["customer"]["address"] == "Gulberg III, Lahore"


def test_purchase_order_rsa_pss_signing_download_and_verification(app):
    manager_c = app.test_client()
    admin_c = app.test_client()
    login_with_mfa(manager_c, "manager", TEST_PASSWORDS["manager"])
    login_with_mfa(admin_c, "admin", TEST_PASSWORDS["admin"])

    sup_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    sup_pub_pem = sup_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")

    sup_resp = api_post(
        manager_c,
        "/api/suppliers",
        json={"name": "Chenab Traders", "public_key_pem": sup_pub_pem},
    )
    assert sup_resp.status_code == 201
    supplier_id = sup_resp.get_json()["supplier"]["id"]

    prod_resp = api_post(
        manager_c,
        "/api/products",
        json={"sku": "HM-001", "name": "Basmati Rice 5kg", "price": 1850, "stock": 40},
    )
    assert prod_resp.status_code == 201
    product_id = prod_resp.get_json()["product"]["id"]

    order_resp = api_post(
        manager_c,
        "/api/orders",
        json={"supplier_id": supplier_id, "items": [{"product_id": product_id, "qty": 10}]},
    )
    assert order_resp.status_code == 201
    order = order_resp.get_json()["order"]
    assert order["order"]["order_id"] == order["id"]
    assert order["order"]["created_at"]
    assert order["signature"]

    dl = manager_c.get(f"/api/orders/{order['id']}/download")
    assert dl.status_code == 200
    bundle = json.loads(dl.data.decode("utf-8"))
    assert set(bundle.keys()) == {"order", "signature"}

    # IT Admin can verify valid order signature.
    v_ok = api_post(admin_c, "/api/orders/verify", json=bundle)
    assert v_ok.status_code == 200
    assert v_ok.get_json()["valid"] is True

    # Tamper quantity -> verification must fail.
    tampered = json.loads(json.dumps(bundle))
    tampered["order"]["items"][0]["qty"] = 999
    v_bad_qty = api_post(admin_c, "/api/orders/verify", json=tampered)
    assert v_bad_qty.status_code == 200
    assert v_bad_qty.get_json()["valid"] is False

    # Tamper timestamp -> verification must fail.
    tampered_ts = json.loads(json.dumps(bundle))
    tampered_ts["order"]["created_at"] = "2099-01-01T00:00:00Z"
    v_bad_ts = api_post(manager_c, "/api/orders/verify", json=tampered_ts)
    assert v_bad_ts.status_code == 200
    assert v_bad_ts.get_json()["valid"] is False
