"""Tests for CSV validation, formula injection neutralization, demo CSV/price list, and RSA-PSS price lists."""

from __future__ import annotations

import io
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from backend.models import Product, SecurityAlert
from tests.conftest import TEST_PASSWORDS, api_post, login_with_mfa

BASE_DIR = Path(__file__).resolve().parent.parent


def test_csv_import_validation_and_formula_neutralization(app):
    manager_c = app.test_client()
    login_with_mfa(manager_c, "manager", TEST_PASSWORDS["manager"])

    # Invalid headers must be rejected with 400.
    bad_hdr = api_post(
        manager_c,
        "/api/products/import",
        data={"file": (io.BytesIO(b"code,title,cost,qty\nA,B,10,5\n"), "bad.csv")},
    )
    assert bad_hdr.status_code == 400

    # Mixed valid, formula-injected, and invalid rows.
    csv_data = (
        "sku,name,price,stock\n"
        "RC-01,Basmati Rice 5kg,1850.5,20\n"
        "FM-01,=CMD|' /C calc'!A0,500,5\n"
        "FM-02,+SUM(1;1),250,3\n"
        "FM-03,@HYPERLINK(\"http://evil\"),100,2\n"
        "BAD-PRICE,Cooking Oil,not_a_number,10\n"
        "NEG-PRICE,Sugar,-50,10\n"
        "BAD-STOCK,Tea,300,4.5\n"
        "BAD-COLS,Salt,100\n"
    ).encode("utf-8")

    res = api_post(
        manager_c,
        "/api/products/import",
        data={"file": (io.BytesIO(csv_data), "products.csv")},
    )
    assert res.status_code == 200
    body = res.get_json()
    assert body["added"] == 4
    assert body["updated"] == 0
    assert len(body["rejected"]) == 4

    with app.app_context():
        p1 = Product.query.filter_by(sku="FM-01").first()
        p2 = Product.query.filter_by(sku="FM-02").first()
        p3 = Product.query.filter_by(sku="FM-03").first()
        assert p1.name.startswith("'=")
        assert p2.name.startswith("'+")
        assert p3.name.startswith("'@")


def test_demo_100_products_and_signed_supplier_price_list(app):
    manager_c = app.test_client()
    login_with_mfa(manager_c, "manager", TEST_PASSWORDS["manager"])

    # Import shipped 100 demo products CSV.
    demo_csv = (BASE_DIR / "data" / "demo_products.csv").read_bytes()
    imp = api_post(
        manager_c,
        "/api/products/import",
        data={"file": (io.BytesIO(demo_csv), "demo_products.csv")},
    )
    assert imp.status_code == 200
    imp_json = imp.get_json()
    assert imp_json["added"] == 100
    assert imp_json["rejected"] == []

    # Register demo supplier public key and import shipped signed price list.
    pub_pem = (BASE_DIR / "data" / "demo_supplier_public.pem").read_text(encoding="utf-8")
    sup = api_post(
        manager_c,
        "/api/suppliers",
        json={"name": "Demo Supplier", "public_key_pem": pub_pem},
    )
    assert sup.status_code == 201
    sup_id = sup.get_json()["supplier"]["id"]

    price_csv = (BASE_DIR / "data" / "demo_supplier_price_list.csv").read_bytes()
    price_sig = (BASE_DIR / "data" / "demo_supplier_price_list.sig").read_bytes()

    ok = api_post(
        manager_c,
        f"/api/suppliers/{sup_id}/price-list",
        data={
            "file": (io.BytesIO(price_csv), "price_list.csv"),
            "signature": (io.BytesIO(price_sig), "price_list.sig"),
        },
    )
    assert ok.status_code == 200
    assert ok.get_json()["valid"] is True
    assert ok.get_json()["updated"] == 8

    # Verify price updated in DB.
    with app.app_context():
        p = Product.query.filter_by(sku="HM-001").first()
        assert p.price == 1920.0
        assert p.stock == 55

    # Tamper one byte in the CSV -> verification must reject and preserve DB price.
    tampered_csv = price_csv.replace(b"1920.00", b"1.00")
    bad = api_post(
        manager_c,
        f"/api/suppliers/{sup_id}/price-list",
        data={
            "file": (io.BytesIO(tampered_csv), "price_list.csv"),
            "signature": (io.BytesIO(price_sig), "price_list.sig"),
        },
    )
    assert bad.status_code == 200
    assert bad.get_json()["valid"] is False
    assert bad.get_json()["updated"] == 0

    with app.app_context():
        p = Product.query.filter_by(sku="HM-001").first()
        assert p.price == 1920.0
        assert SecurityAlert.query.filter_by(type="invalid_signature").count() >= 1


def test_reject_weak_supplier_key_and_test_custom_signed_list(app):
    manager_c = app.test_client()
    login_with_mfa(manager_c, "manager", TEST_PASSWORDS["manager"])

    weak_key = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    weak_pem = weak_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")
    res = api_post(
        manager_c,
        "/api/suppliers",
        json={"name": "Weak Key Corp", "public_key_pem": weak_pem},
    )
    assert res.status_code == 400
