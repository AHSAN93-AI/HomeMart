"""Tests for hash-chained audit log, WAF filtering, IP blocklist, SQLite rate limiting, and alerts."""

from __future__ import annotations

from backend.extensions import db
from backend.models import AuditLog, RateLimitEvent, SecurityAlert
from tests.conftest import TEST_PASSWORDS, api_delete, api_post, login_with_mfa


def test_hash_chained_audit_log_and_tamper_detection(app):
    admin_c = app.test_client()
    manager_c = app.test_client()
    login_with_mfa(admin_c, "admin", TEST_PASSWORDS["admin"])
    login_with_mfa(manager_c, "manager", TEST_PASSWORDS["manager"])

    api_post(
        manager_c,
        "/api/products",
        json={"sku": "AUD-1", "name": "Audit Test Item", "price": 100, "stock": 5},
    )

    verify_ok = admin_c.get("/api/audit/verify")
    assert verify_ok.status_code == 200
    assert verify_ok.get_json() == {"valid": True, "first_broken_id": None}

    entries = admin_c.get("/api/audit").get_json()["entries"]
    assert len(entries) >= 3

    # Tamper directly with an entry in SQLite -> verify must catch exact broken entry.
    with app.app_context():
        row = AuditLog.query.order_by(AuditLog.id.asc()).offset(1).first()
        broken_id = row.id
        row.detail = "TAMPERED DETAIL"
        db.session.commit()

    verify_bad = admin_c.get("/api/audit/verify")
    assert verify_bad.status_code == 200
    assert verify_bad.get_json() == {"valid": False, "first_broken_id": broken_id}


def test_waf_filters_sqli_xss_traversal_and_allows_legitimate_text(app):
    cashier_c = app.test_client()
    admin_c = app.test_client()
    login_with_mfa(cashier_c, "cashier", TEST_PASSWORDS["cashier"])
    login_with_mfa(admin_c, "admin", TEST_PASSWORDS["admin"])

    # SQL injection on login and query string.
    sqli1 = api_post(
        app.test_client(),
        "/api/auth/login",
        json={"username": "admin' OR 1=1 --", "password": "anything"},
    )
    assert sqli1.status_code == 400

    sqli2 = cashier_c.get("/api/products?search=1 UNION SELECT * FROM users")
    assert sqli2.status_code == 400

    # XSS on JSON body.
    xss = api_post(
        cashier_c,
        "/api/customers",
        json={"name": "<script>alert(1)</script>", "phone": "03001234567", "address": "Street 1"},
    )
    assert xss.status_code == 400

    # Path traversal on URL path & query string.
    trav1 = cashier_c.get("/api/documents/../../etc/passwd")
    assert trav1.status_code == 400
    trav2 = cashier_c.get("/api/products?file=%2e%2e%2f%2e%2e%2fetc%2fpasswd")
    assert trav2.status_code == 400

    # Legitimate apostrophe in address must NOT trigger SQLi false positive.
    ok_cust = api_post(
        cashier_c,
        "/api/customers",
        json={"name": "O'Connor", "phone": "03001234567", "address": "People's Colony"},
    )
    assert ok_cust.status_code == 201

    with app.app_context():
        assert SecurityAlert.query.filter_by(type="filtered_request").count() >= 5


def test_blocked_ips_and_sqlite_rate_limiting(app):
    admin_c = app.test_client()
    login_with_mfa(admin_c, "admin", TEST_PASSWORDS["admin"])

    attacker_ip = "203.0.113.77"
    blk = api_post(
        admin_c,
        "/api/security/blocked-ips",
        json={"ip": attacker_ip, "reason": "Brute force attack"},
    )
    assert blk.status_code == 201

    blocked_resp = app.test_client().get("/api/csrf", environ_base={"REMOTE_ADDR": attacker_ip})
    assert blocked_resp.status_code == 403

    # Unblock IP and verify access works again.
    unblk = api_delete(admin_c, f"/api/security/blocked-ips/{attacker_ip}")
    assert unblk.status_code == 200
    assert app.test_client().get("/api/csrf", environ_base={"REMOTE_ADDR": attacker_ip}).status_code == 200

    # SQLite-backed rate limit test from dedicated client IP.
    app.config["AUTH_RATE_LIMIT"] = 3
    rl_ip = "198.51.100.42"
    rl_client = app.test_client()
    for _ in range(3):
        r = api_post(
            rl_client,
            "/api/auth/login",
            json={"username": "nobody", "password": "BadPassword123"},
            remote_addr=rl_ip,
        )
        assert r.status_code == 401

    limited = api_post(
        rl_client,
        "/api/auth/login",
        json={"username": "nobody", "password": "BadPassword123"},
        remote_addr=rl_ip,
    )
    assert limited.status_code == 429

    with app.app_context():
        assert RateLimitEvent.query.filter_by(bucket_key=f"auth:{rl_ip}").count() == 3
        assert SecurityAlert.query.filter_by(type="rate_limit").count() >= 1

    # Security summary & alerts endpoints reflect recorded events.
    summary = admin_c.get("/api/security/summary").get_json()
    assert summary["failed_logins"] >= 3
    assert summary["blocked_requests"] >= 2
    assert summary["open_alerts"] >= 5
    alerts = admin_c.get("/api/security/alerts").get_json()["alerts"]
    assert all(
        {"id", "time", "type", "severity", "ip", "username", "detail"}.issubset(a.keys())
        for a in alerts
    )
