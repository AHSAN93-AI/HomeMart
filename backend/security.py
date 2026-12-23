"""Security middleware, WAF filtering, SQLite rate limiting, RBAC, audit logging, and alerts."""

from __future__ import annotations

import hmac
import re
from datetime import timedelta
from functools import wraps
from typing import Any, Callable
from urllib.parse import unquote_plus

from flask import current_app, g, jsonify, request, session
from sqlalchemy.exc import IntegrityError

from backend.crypto_utils import canonical_json_bytes, sha256_hex
from backend.extensions import audit_lock, db
from backend.models import (
    AuditLog,
    BlockedIP,
    CLEARANCE_RANK,
    RateLimitEvent,
    SecurityAlert,
    User,
    UserSession,
    utc_iso,
    utcnow_naive,
)

# Patterns for obvious path traversal, SQL injection, and XSS attacks.
_TRAVERSAL_PATTERNS = [
    re.compile(r"(\.\.[/\\]|[/\\]\.\.)"),
    re.compile(r"(%2e%2e|%252e%252e)", re.IGNORECASE),
    re.compile(r"\x00"),
    re.compile(r"(/etc/passwd|/etc/shadow|windows[/\\]system32|boot\.ini)", re.IGNORECASE),
]

_SQLI_PATTERNS = [
    re.compile(r"""(['"])\s*(or|and)\s+(['"]?\w+['"]?)\s*=\s*\3""", re.IGNORECASE),
    re.compile(r"""(['"])\s*(or|and)\s+\d+\s*[=<>!]+\s*\d+""", re.IGNORECASE),
    re.compile(r"\b(or|and)\s+1\s*=\s*1\b", re.IGNORECASE),
    re.compile(r"""(['";]\s*--(\s|$))"""),
    re.compile(r"/\*[\s\S]*?\*/"),
    re.compile(r"\bunion\s+(all\s+)?select\b", re.IGNORECASE),
    re.compile(
        r"\b(select\s+.+\s+from|insert\s+into|delete\s+from|drop\s+(table|database|schema)"
        r"|alter\s+table|truncate\s+table|update\s+\w+\s+set)\b",
        re.IGNORECASE,
    ),
    re.compile(r"(\b(sleep|benchmark)\s*\(\s*\d+|\bwaitfor\s+delay\b)", re.IGNORECASE),
]

_XSS_PATTERNS = [
    re.compile(r"<\s*script\b", re.IGNORECASE),
    re.compile(r"<\s*/\s*script\s*>", re.IGNORECASE),
    re.compile(r"\b(javascript|vbscript)\s*:", re.IGNORECASE),
    re.compile(r"<\s*(img|svg|iframe|object|embed|body|video|audio)\b[^>]*\bon\w+\s*=", re.IGNORECASE),
    re.compile(r"\bon(error|load|click|mouseover|focus|blur|submit|input|change)\s*=", re.IGNORECASE),
    re.compile(r"<\s*(iframe|object|embed)\b", re.IGNORECASE),
]

# Fields whose values are opaque secrets/PEMs/signatures and should skip SQLi regexes
# (still checked for XSS/traversal when applicable, or strictly parsed cryptographically).
_SQLI_SKIP_KEYS = {"password", "public_key_pem", "signature"}

SECURITY_CSP = (
    "default-src 'self'; "
    "script-src 'self' https://cdn.jsdelivr.net; "
    "style-src 'self' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'; "
    "form-action 'self'"
)


def get_client_ip() -> str:
    """Return client IP address."""
    return (request.remote_addr or "127.0.0.1").strip()


def _actor_username() -> str:
    user = getattr(g, "current_user", None) or getattr(g, "pending_user", None)
    if user is not None:
        return user.username
    return "anonymous"


def compute_audit_hash(entry: AuditLog) -> str:
    """Compute SHA-256 chain hash over an audit entry's fields."""
    payload = {
        "id": entry.id,
        "time": entry.time,
        "username": entry.username,
        "ip": entry.ip,
        "action": entry.action,
        "target": entry.target,
        "detail": entry.detail,
        "prev_hash": entry.prev_hash,
    }
    return sha256_hex(canonical_json_bytes(payload))


def append_audit(
    action: str,
    target: str = "",
    detail: str = "",
    username: str | None = None,
    ip: str | None = None,
) -> AuditLog:
    """Append a hash-chained entry to the current database session."""
    actor = username or _actor_username()
    client_ip = ip or get_client_ip()
    now_str = utc_iso()

    with audit_lock:
        for _attempt in range(3):
            last = AuditLog.query.order_by(AuditLog.id.desc()).first()
            prev_hash = last.entry_hash if last else "0" * 64
            entry = AuditLog(
                time=now_str,
                username=actor[:64],
                ip=client_ip[:64],
                action=action[:64],
                target=str(target)[:128],
                detail=str(detail),
                prev_hash=prev_hash,
                entry_hash="pending",
            )
            db.session.add(entry)
            try:
                db.session.flush()
                entry.entry_hash = compute_audit_hash(entry)
                db.session.flush()
                return entry
            except IntegrityError:
                db.session.rollback()
        raise RuntimeError("Failed to append hash-chained audit entry")


def verify_audit_chain() -> dict[str, Any]:
    """Verify integrity of the entire hash-chained audit log."""
    entries = AuditLog.query.order_by(AuditLog.id.asc()).all()
    expected_prev = "0" * 64
    for entry in entries:
        if entry.prev_hash != expected_prev:
            return {"valid": False, "first_broken_id": entry.id}
        expected_hash = compute_audit_hash(entry)
        if not hmac.compare_digest(entry.entry_hash, expected_hash):
            return {"valid": False, "first_broken_id": entry.id}
        expected_prev = entry.entry_hash
    return {"valid": True, "first_broken_id": None}


def create_alert(
    alert_type: str,
    severity: str,
    detail: str,
    username: str | None = None,
    ip: str | None = None,
) -> SecurityAlert:
    """Add a security alert to the current database session."""
    alert = SecurityAlert(
        time=utc_iso(),
        type=alert_type[:64],
        severity=severity[:20],
        ip=(ip or get_client_ip())[:64],
        username=(username or _actor_username())[:64],
        detail=str(detail),
        resolved=False,
    )
    db.session.add(alert)
    return alert


def record_security_event_committed(
    *,
    alert_type: str | None,
    severity: str,
    action: str,
    target: str,
    detail: str,
    username: str | None = None,
    ip: str | None = None,
) -> None:
    """Commit an audit log entry and optional alert safely after rolling back dirty state."""
    db.session.rollback()
    if alert_type:
        create_alert(alert_type, severity, detail, username=username, ip=ip)
    append_audit(action, target=target, detail=detail, username=username, ip=ip)
    db.session.commit()


def check_sqlite_rate_limit(bucket_key: str, limit: int, window_seconds: int) -> bool:
    """Enforce sliding-window rate limit stored in SQLite. Returns True if allowed."""
    now = utcnow_naive()
    cutoff = now - timedelta(seconds=window_seconds)

    RateLimitEvent.query.filter(RateLimitEvent.created_at < cutoff).delete(synchronize_session=False)
    recent_count = (
        RateLimitEvent.query.filter(
            RateLimitEvent.bucket_key == bucket_key,
            RateLimitEvent.created_at >= cutoff,
        ).count()
    )
    if recent_count >= limit:
        db.session.commit()
        return False

    db.session.add(RateLimitEvent(bucket_key=bucket_key, created_at=now))
    db.session.commit()
    return True


def _decode_variants(text: str) -> list[str]:
    once = unquote_plus(text)
    twice = unquote_plus(once)
    return [text, once, twice]


def _scan_value(value: str, check_sqli: bool = True, check_traversal: bool = True) -> str | None:
    for candidate in _decode_variants(value):
        if check_traversal:
            for pat in _TRAVERSAL_PATTERNS:
                if pat.search(candidate):
                    return "path_traversal"
        if check_sqli:
            for pat in _SQLI_PATTERNS:
                if pat.search(candidate):
                    return "sqli"
        for pat in _XSS_PATTERNS:
            if pat.search(candidate):
                return "xss"
    return None


def _scan_json_node(node: Any, key_name: str = "") -> str | None:
    if isinstance(node, str):
        check_sqli = key_name not in _SQLI_SKIP_KEYS
        check_traversal = key_name not in {"public_key_pem", "signature"}
        return _scan_value(node, check_sqli=check_sqli, check_traversal=check_traversal)
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(k, str):
                hit = _scan_value(k, check_sqli=True, check_traversal=True)
                if hit:
                    return hit
            hit = _scan_json_node(v, key_name=str(k))
            if hit:
                return hit
    elif isinstance(node, list):
        for item in node:
            hit = _scan_json_node(item, key_name=key_name)
            if hit:
                return hit
    return None


def detect_malicious_request() -> tuple[str, str] | None:
    """Inspect incoming request path, query, form, filenames, and JSON for obvious attacks."""
    raw_targets = [
        request.path or "",
        request.environ.get("RAW_URI", ""),
        request.environ.get("REQUEST_URI", ""),
        request.query_string.decode("utf-8", errors="ignore"),
    ]
    for raw in raw_targets:
        if raw:
            hit = _scan_value(raw, check_sqli=True, check_traversal=True)
            if hit:
                return hit, "URL/path"

    for k, v in request.args.items(multi=True):
        hit = _scan_value(k) or _scan_value(v)
        if hit:
            return hit, f"query:{k}"

    if request.form:
        for k, v in request.form.items(multi=True):
            hit = _scan_value(k) or _scan_value(v, check_sqli=(k not in _SQLI_SKIP_KEYS))
            if hit:
                return hit, f"form:{k}"

    if request.files:
        for field_name, storage in request.files.items():
            if storage and storage.filename:
                hit = _scan_value(storage.filename, check_sqli=True, check_traversal=True)
                if hit:
                    return hit, f"filename:{field_name}"

    if request.is_json:
        payload = request.get_json(silent=True)
        if payload is not None:
            hit = _scan_json_node(payload)
            if hit:
                return hit, "json"

    return None


def load_session_user() -> None:
    """Load authenticated or pending-MFA user from SQLite-backed session and enforce 30m idle timeout."""
    g.current_user = None
    g.pending_user = None
    g.user_session = None
    g.session_expired = False
    g.account_locked = False

    sid = session.get("sid")
    if not sid:
        return

    user_sess = UserSession.query.filter_by(sid=sid, revoked=False).first()
    if user_sess is None:
        session.clear()
        return

    now = utcnow_naive()
    idle_limit = timedelta(minutes=current_app.config["IDLE_TIMEOUT_MINUTES"])
    if now - user_sess.last_active_at > idle_limit:
        user_sess.revoked = True
        expired_user = db.session.get(User, user_sess.user_id)
        uname = expired_user.username if expired_user else "unknown"
        append_audit("session_expired", target=f"user:{uname}", detail="30-minute idle timeout", username=uname)
        db.session.commit()
        session.clear()
        g.session_expired = True
        return

    user = db.session.get(User, user_sess.user_id)
    if user is None or user.is_currently_locked(now):
        user_sess.revoked = True
        db.session.commit()
        session.clear()
        if user and user.is_currently_locked(now):
            g.account_locked = True
        return

    user_sess.last_active_at = now
    db.session.commit()

    g.user_session = user_sess
    if user_sess.pending_mfa:
        g.pending_user = user
    else:
        g.current_user = user


def run_security_before_request():
    """Global before_request hook: IP blocklist, WAF filter, rate limits, and session loading."""
    # Reset per-request context first.
    g.current_user = None
    g.pending_user = None
    g.user_session = None
    g.session_expired = False
    g.account_locked = False

    client_ip = get_client_ip()

    # 1. Blocked IP enforcement
    blocked = BlockedIP.query.filter_by(ip=client_ip).first()
    if blocked is not None:
        record_security_event_committed(
            alert_type="filtered_request",
            severity="high",
            action="blocked_ip_request",
            target=request.path,
            detail=f"Blocked IP {client_ip} attempted {request.method} {request.path}",
            username="anonymous",
            ip=client_ip,
        )
        return jsonify({"error": "Access denied: IP address is blocked"}), 403

    # 2. Input filtering (SQLi, XSS, path traversal)
    malicious = detect_malicious_request()
    if malicious is not None:
        kind, location = malicious
        load_session_user()
        record_security_event_committed(
            alert_type="filtered_request",
            severity="high",
            action="request_filtered",
            target=request.path,
            detail=f"Detected {kind} in {location} on {request.method} {request.path}",
        )
        return jsonify({"error": "Request blocked by security filter"}), 400

    # 3. Load session user so alerts/audit know the actor if authenticated
    load_session_user()

    # 4. SQLite-backed rate limiting for API endpoints
    if request.path.startswith("/api/"):
        window = current_app.config["RATE_LIMIT_WINDOW_SECONDS"]
        api_limit = current_app.config["API_RATE_LIMIT"]
        if not check_sqlite_rate_limit(f"api:{client_ip}", api_limit, window):
            record_security_event_committed(
                alert_type="rate_limit",
                severity="medium",
                action="rate_limited",
                target=request.path,
                detail=f"API rate limit exceeded ({api_limit}/{window}s) from {client_ip}",
            )
            resp = jsonify({"error": "Too many attempts. Wait a minute, then try again."})
            resp.status_code = 429
            resp.headers["Retry-After"] = str(window)
            return resp

        if request.path in ("/api/auth/login", "/api/auth/mfa/verify") and request.method == "POST":
            auth_limit = current_app.config["AUTH_RATE_LIMIT"]
            if not check_sqlite_rate_limit(f"auth:{client_ip}", auth_limit, window):
                record_security_event_committed(
                    alert_type="rate_limit",
                    severity="medium",
                    action="auth_rate_limited",
                    target=request.path,
                    detail=f"Auth rate limit exceeded ({auth_limit}/{window}s) from {client_ip}",
                )
                resp = jsonify({"error": "Too many attempts. Wait a minute, then try again."})
                resp.status_code = 429
                resp.headers["Retry-After"] = str(window)
                return resp

    return None


def apply_security_headers(response):
    """Attach security headers including CSP allowing cdn.jsdelivr.net."""
    response.headers["Content-Security-Policy"] = SECURITY_CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    if current_app.config.get("SESSION_COOKIE_SECURE"):
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


def require_auth(roles: tuple[str, ...] | list[str] | None = None) -> Callable:
    """Require an authenticated, MFA-verified session and optionally restrict by role."""

    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if g.get("account_locked"):
                return jsonify({"error": "Account locked. Ask IT to unlock it."}), 423
            if g.get("session_expired"):
                return jsonify({"error": "Session expired due to inactivity"}), 401
            if g.current_user is None:
                return jsonify({"error": "Not signed in"}), 401
            if roles is not None and g.current_user.role not in roles:
                record_security_event_committed(
                    alert_type="forbidden_access",
                    severity="high",
                    action="forbidden_access",
                    target=f"{request.method} {request.path}",
                    detail=f"Role '{g.current_user.role}' attempted forbidden endpoint {request.method} {request.path}",
                    username=g.current_user.username,
                )
                return jsonify({"error": "Forbidden: insufficient role permissions"}), 403
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def require_pending_auth(fn: Callable) -> Callable:
    """Require an active password-verified session awaiting MFA completion."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        if g.get("account_locked"):
            return jsonify({"error": "Account locked. Ask IT to unlock it."}), 423
        if g.get("session_expired"):
            return jsonify({"error": "Session expired due to inactivity"}), 401
        if g.pending_user is None:
            return jsonify({"error": "Authentication required before MFA step"}), 401
        return fn(*args, **kwargs)

    return wrapper


def has_clearance(user: User, level: str) -> bool:
    """Check whether user's security clearance dominates the requested level."""
    return CLEARANCE_RANK[user.clearance] >= CLEARANCE_RANK[level]
