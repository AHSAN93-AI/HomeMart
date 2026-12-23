"""Tests for server-side RBAC and document clearance enforcement across all routes."""

from __future__ import annotations

import io

from backend.models import SecurityAlert
from tests.conftest import TEST_PASSWORDS, api_delete, api_post, api_put, login_with_mfa


def test_unauthenticated_access_blocked_everywhere(client):
    for method, path in [
        ("GET", "/api/auth/me"),
        ("GET", "/api/users"),
        ("GET", "/api/products"),
        ("GET", "/api/bills"),
        ("GET", "/api/customers"),
        ("GET", "/api/suppliers"),
        ("GET", "/api/orders"),
        ("GET", "/api/documents"),
        ("GET", "/api/audit"),
        ("GET", "/api/security/summary"),
    ]:
        r = client.open(path, method=method)
        assert r.status_code == 401, (method, path, r.status_code)


def test_role_matrix_enforced_and_alerts_raised(app):
    cashier_c = app.test_client()
    manager_c = app.test_client()
    admin_c = app.test_client()

    login_with_mfa(cashier_c, "cashier", TEST_PASSWORDS["cashier"])
    login_with_mfa(manager_c, "manager", TEST_PASSWORDS["manager"])
    login_with_mfa(admin_c, "admin", TEST_PASSWORDS["admin"])

    # Cashier: denied from product write, customer update, suppliers, orders, users, security, audit, backups.
    assert api_post(cashier_c, "/api/products", json={"sku": "X1", "name": "X", "price": 10, "stock": 1}).status_code == 403
    assert api_put(cashier_c, "/api/customers/1", json={"name": "A", "phone": "03001234567", "address": "Addr"}).status_code == 403
    assert cashier_c.get("/api/suppliers").status_code == 403
    assert cashier_c.get("/api/orders").status_code == 403
    assert api_post(cashier_c, "/api/orders/verify", json={"order": {}, "signature": "x"}).status_code == 403
    assert cashier_c.get("/api/users").status_code == 403
    assert cashier_c.get("/api/audit").status_code == 403
    assert cashier_c.get("/api/security/alerts").status_code == 403
    assert api_post(cashier_c, "/api/backup").status_code == 403

    # Manager: cannot create bills (cashier only), cannot access users/audit/security/backup.
    assert api_post(manager_c, "/api/bills", json={"customer_id": 1, "items": [{"product_id": 1, "qty": 1}], "discount_percent": 0}).status_code == 403
    assert manager_c.get("/api/users").status_code == 403
    assert manager_c.get("/api/audit").status_code == 403
    assert manager_c.get("/api/security/summary").status_code == 403
    assert api_post(manager_c, "/api/backup").status_code == 403

    # IT Admin: none on billing, products, customers, suppliers, order creation; allowed on /api/orders/verify and admin endpoints.
    assert admin_c.get("/api/products").status_code == 403
    assert admin_c.get("/api/bills").status_code == 403
    assert admin_c.get("/api/customers").status_code == 403
    assert admin_c.get("/api/suppliers").status_code == 403
    assert admin_c.get("/api/orders").status_code == 403
    assert api_delete(cashier_c, "/api/security/blocked-ips/1.2.3.4").status_code == 403

    with app.app_context():
        forbidden_alerts = SecurityAlert.query.filter_by(type="forbidden_access").count()
        assert forbidden_alerts >= 10


def test_document_clearance_enforcement(app):
    cashier_c = app.test_client()   # Public
    admin_c = app.test_client()     # Confidential
    manager_c = app.test_client()   # Secret

    login_with_mfa(cashier_c, "cashier", TEST_PASSWORDS["cashier"])
    login_with_mfa(admin_c, "admin", TEST_PASSWORDS["admin"])
    login_with_mfa(manager_c, "manager", TEST_PASSWORDS["manager"])

    # Manager uploads one document at each clearance level.
    ids = {}
    for lvl in ("Public", "Confidential", "Secret"):
        resp = api_post(
            manager_c,
            "/api/documents",
            data={"file": (io.BytesIO(f"{lvl} doc".encode()), f"{lvl.lower()}.txt"), "level": lvl},
        )
        assert resp.status_code == 201
        ids[lvl] = resp.get_json()["document"]["id"]

    # Cashier (Public) sees only Public; upload/download/check on higher levels return 403.
    c_docs = cashier_c.get("/api/documents").get_json()["documents"]
    assert {d["level"] for d in c_docs} == {"Public"}
    assert cashier_c.get(f"/api/documents/{ids['Confidential']}/download").status_code == 403
    assert cashier_c.get(f"/api/documents/{ids['Secret']}/download").status_code == 403
    assert api_post(
        cashier_c,
        f"/api/documents/{ids['Secret']}/check",
        data={"file": (io.BytesIO(b"x"), "x.txt")},
    ).status_code == 403
    assert api_post(
        cashier_c,
        "/api/documents",
        data={"file": (io.BytesIO(b"x"), "x.txt"), "level": "Confidential"},
    ).status_code == 403

    # Admin (Confidential) sees Public & Confidential, denied on Secret.
    a_docs = admin_c.get("/api/documents").get_json()["documents"]
    assert {d["level"] for d in a_docs} == {"Public", "Confidential"}
    assert admin_c.get(f"/api/documents/{ids['Confidential']}/download").status_code == 200
    assert admin_c.get(f"/api/documents/{ids['Secret']}/download").status_code == 403
    assert api_post(
        admin_c,
        "/api/documents",
        data={"file": (io.BytesIO(b"x"), "x.txt"), "level": "Secret"},
    ).status_code == 403

    # Manager (Secret) sees all three.
    m_docs = manager_c.get("/api/documents").get_json()["documents"]
    assert {d["level"] for d in m_docs} == {"Public", "Confidential", "Secret"}


def test_user_creation_and_product_update_with_reason(app):
    admin_c = app.test_client()
    manager_c = app.test_client()
    login_with_mfa(admin_c, "admin", TEST_PASSWORDS["admin"])
    login_with_mfa(manager_c, "manager", TEST_PASSWORDS["manager"])

    created_u = api_post(
        admin_c,
        "/api/users",
        json={"username": "cashier2", "password": "Cashier2#Pass", "role": "cashier", "clearance": "Public"},
    )
    assert created_u.status_code == 201
    assert created_u.get_json()["user"]["username"] == "cashier2"

    p = api_post(
        manager_c,
        "/api/products",
        json={"sku": "UPD-1", "name": "Detergent", "price": 500, "stock": 20},
    ).get_json()["product"]

    # Missing reason rejected.
    bad_upd = api_put(
        manager_c,
        f"/api/products/{p['id']}",
        json={"name": "Detergent 2kg", "price": 550, "stock": 25, "reason": ""},
    )
    assert bad_upd.status_code == 400

    ok_upd = api_put(
        manager_c,
        f"/api/products/{p['id']}",
        json={"name": "Detergent 2kg", "price": 550, "stock": 25, "reason": "Supplier cost revision"},
    )
    assert ok_upd.status_code == 200
    assert ok_upd.get_json()["product"]["price"] == 550.0
    assert ok_upd.get_json()["product"]["stock"] == 25
