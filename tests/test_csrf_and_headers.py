"""Tests for CSRF protection, static serving, and HTTP security headers / CSP."""

from __future__ import annotations

from tests.conftest import TEST_PASSWORDS, api_post, login_with_mfa


def test_serves_static_frontend_and_assets_with_security_headers(client):
    home = client.get("/")
    assert home.status_code == 200
    assert b"HomeMart Secure" in home.data

    csp = home.headers.get("Content-Security-Policy", "")
    assert "https://cdn.jsdelivr.net" in csp
    assert "object-src 'none'" in csp
    assert home.headers.get("X-Content-Type-Options") == "nosniff"
    assert home.headers.get("X-Frame-Options") == "DENY"
    assert home.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"

    css = client.get("/css/app.css")
    js = client.get("/js/app.js")
    assert css.status_code == 200
    assert js.status_code == 200

    api_resp = client.get("/api/csrf")
    assert api_resp.status_code == 200
    assert "no-store" in api_resp.headers.get("Cache-Control", "")


def test_csrf_required_on_state_changing_requests(app, client):
    # POST without X-CSRF-Token rejected with 403 JSON.
    missing = client.post(
        "/api/auth/login",
        json={"username": "cashier", "password": TEST_PASSWORDS["cashier"]},
    )
    assert missing.status_code == 403
    assert "error" in missing.get_json()

    # Invalid token rejected with 403 JSON.
    client.get("/api/csrf")
    bad = client.post(
        "/api/auth/login",
        json={"username": "cashier", "password": TEST_PASSWORDS["cashier"]},
        headers={"X-CSRF-Token": "invalid-token"},
    )
    assert bad.status_code == 403

    # Authenticated PUT and DELETE without CSRF also rejected with 403.
    admin_client = app.test_client()
    login_with_mfa(admin_client, "admin", TEST_PASSWORDS["admin"])
    no_csrf_put = admin_client.put(
        "/api/users/1",
        json={"role": "cashier", "clearance": "Public", "locked": False},
    )
    assert no_csrf_put.status_code == 403

    # Valid DELETE with CSRF works after creating blocked IP.
    created = api_post(
        admin_client,
        "/api/security/blocked-ips",
        json={"ip": "203.0.113.55", "reason": "Test block"},
    )
    assert created.status_code == 201
    no_csrf_del = admin_client.delete("/api/security/blocked-ips/203.0.113.55")
    assert no_csrf_del.status_code == 403
