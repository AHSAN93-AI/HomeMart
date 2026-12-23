"""Tests for server-side billing calculation, stock management, discount alerts, and voiding."""

from __future__ import annotations

from backend.extensions import db
from backend.models import Product, SecurityAlert
from tests.conftest import TEST_PASSWORDS, api_post, login_with_mfa


def test_server_calculates_totals_ignores_client_price_and_alerts_on_discount_and_void(app):
    cashier_c = app.test_client()
    manager_c = app.test_client()
    login_with_mfa(cashier_c, "cashier", TEST_PASSWORDS["cashier"])
    login_with_mfa(manager_c, "manager", TEST_PASSWORDS["manager"])

    prod = api_post(
        manager_c,
        "/api/products",
        json={"sku": "OL-01", "name": "Cooking Oil 1L", "price": 500, "stock": 10},
    ).get_json()["product"]

    cust = api_post(
        cashier_c,
        "/api/customers",
        json={"name": "Tariq Mahmood", "phone": "03001112233", "address": "Street 5"},
    ).get_json()["customer"]

    # Client tries to inject fake price/total -> server must ignore and compute 500 * 3 * 0.90 = 1350.0.
    bill_resp = api_post(
        cashier_c,
        "/api/bills",
        json={
            "customer_id": cust["id"],
            "items": [{"product_id": prod["id"], "qty": 3, "price": 1, "unit_price": 1}],
            "discount_percent": 10,
            "total": 1,
            "subtotal": 3,
        },
    )
    assert bill_resp.status_code == 201
    bill = bill_resp.get_json()["bill"]
    assert bill["subtotal"] == 1500.0
    assert bill["total"] == 1350.0

    with app.app_context():
        assert db.session.get(Product, prod["id"]).stock == 7
        assert SecurityAlert.query.filter_by(type="large_discount").count() == 0

    # Discount > 20% must raise large_discount alert.
    big_disc = api_post(
        cashier_c,
        "/api/bills",
        json={
            "customer_id": cust["id"],
            "items": [{"product_id": prod["id"], "qty": 2}],
            "discount_percent": 25,
        },
    )
    assert big_disc.status_code == 201
    assert big_disc.get_json()["bill"]["total"] == 750.0

    with app.app_context():
        assert db.session.get(Product, prod["id"]).stock == 5
        assert SecurityAlert.query.filter_by(type="large_discount").count() == 1

    # Ordering more than remaining stock must fail cleanly (400).
    too_much = api_post(
        cashier_c,
        "/api/bills",
        json={
            "customer_id": cust["id"],
            "items": [{"product_id": prod["id"], "qty": 99}],
            "discount_percent": 0,
        },
    )
    assert too_much.status_code == 400

    # Manager voids bill -> restores stock and raises bill_voided alert.
    void_resp = api_post(
        manager_c,
        f"/api/bills/{bill['id']}/void",
        json={"reason": "Customer returned items"},
    )
    assert void_resp.status_code == 200
    assert void_resp.get_json()["bill"]["status"] == "void"

    with app.app_context():
        assert db.session.get(Product, prod["id"]).stock == 8
        assert SecurityAlert.query.filter_by(type="bill_voided").count() == 1

    # Voiding already voided bill fails with 400.
    void_again = api_post(
        manager_c,
        f"/api/bills/{bill['id']}/void",
        json={"reason": "Duplicate"},
    )
    assert void_again.status_code == 400
