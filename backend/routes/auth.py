"""Authentication, CSRF, and TOTP MFA routes."""

from __future__ import annotations

import base64
import io
import secrets
from datetime import timedelta

import pyotp
import qrcode
from flask import Blueprint, current_app, g, jsonify, request, session
from flask_wtf.csrf import generate_csrf

from backend.crypto_utils import decrypt_field, encrypt_field, hash_password, verify_password
from backend.extensions import db
from backend.models import User, UserSession, utcnow_naive
from backend.security import (
    append_audit,
    create_alert,
    get_client_ip,
    require_auth,
    require_pending_auth,
)
from backend.validators import require_non_empty_str

auth_bp = Blueprint("auth", __name__, url_prefix="/api")


def _revoke_existing_session() -> None:
    old_sid = session.get("sid")
    if old_sid:
        old_sess = db.session.get(UserSession, old_sid)
        if old_sess is not None:
            old_sess.revoked = True


def _create_session(user: User, pending_mfa: bool) -> None:
    _revoke_existing_session()
    session.clear()
    now = utcnow_naive()
    new_sid = secrets.token_urlsafe(32)
    db.session.add(
        UserSession(
            sid=new_sid,
            user_id=user.id,
            pending_mfa=pending_mfa,
            created_at=now,
            last_active_at=now,
            revoked=False,
        )
    )
    session["sid"] = new_sid
    session.permanent = True


@auth_bp.get("/csrf")
def get_csrf_token():
    return jsonify({"csrf_token": generate_csrf()})


@auth_bp.post("/auth/login")
def login():
    data = request.get_json(silent=True) or {}
    try:
        username = require_non_empty_str(data.get("username"), "username", max_len=64)
        password = require_non_empty_str(data.get("password"), "password", max_len=128)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    now = utcnow_naive()
    client_ip = get_client_ip()
    user = User.query.filter_by(username=username).first()

    # Clear expired temporary lockouts automatically before checking credentials.
    if user is not None and not user.locked and user.locked_until is not None and user.locked_until <= now:
        user.locked_until = None
        user.failed_login_attempts = 0
        db.session.commit()

    if user is not None and user.is_currently_locked(now):
        create_alert(
            "failed_login",
            "medium",
            f"Login attempted while account '{username}' is locked",
            username=username,
            ip=client_ip,
        )
        append_audit(
            "login_locked",
            target=f"user:{username}",
            detail="Attempted login to locked account",
            username=username,
            ip=client_ip,
        )
        db.session.commit()
        return jsonify({"error": "Account locked. Ask IT to unlock it."}), 423

    valid_pw, needs_rehash = verify_password(user.password_hash if user else None, password)
    if not valid_pw or user is None:
        if user is not None:
            user.failed_login_attempts += 1
            max_failures = current_app.config["LOGIN_MAX_FAILURES"]
            lock_minutes = current_app.config["LOGIN_LOCK_MINUTES"]
            if user.failed_login_attempts >= max_failures:
                user.locked_until = now + timedelta(minutes=lock_minutes)
                create_alert(
                    "failed_login",
                    "high",
                    f"Account '{username}' locked for {lock_minutes} minutes after {user.failed_login_attempts} failed logins",
                    username=username,
                    ip=client_ip,
                )
                append_audit(
                    "account_locked",
                    target=f"user:{username}",
                    detail=f"Locked after {user.failed_login_attempts} failed login attempts",
                    username=username,
                    ip=client_ip,
                )
            else:
                create_alert(
                    "failed_login",
                    "medium",
                    f"Failed login attempt {user.failed_login_attempts}/{max_failures} for '{username}'",
                    username=username,
                    ip=client_ip,
                )
                append_audit(
                    "login_failed",
                    target=f"user:{username}",
                    detail="Invalid password",
                    username=username,
                    ip=client_ip,
                )
        else:
            create_alert(
                "failed_login",
                "medium",
                f"Failed login attempt for unknown username '{username}'",
                username=username,
                ip=client_ip,
            )
            append_audit(
                "login_failed",
                target=f"user:{username}",
                detail="Unknown username",
                username=username,
                ip=client_ip,
            )
        db.session.commit()
        return jsonify({"error": "Wrong username or password"}), 401

    user.failed_login_attempts = 0
    user.locked_until = None
    if needs_rehash:
        user.password_hash = hash_password(password)

    _create_session(user, pending_mfa=True)
    append_audit(
        "login_password_ok",
        target=f"user:{user.username}",
        detail="Password verified; awaiting MFA",
        username=user.username,
        ip=client_ip,
    )
    db.session.commit()

    next_step = "mfa_verify" if user.totp_enabled and user.totp_secret_enc else "mfa_setup"
    return jsonify({"next": next_step})


@auth_bp.get("/auth/mfa/setup")
@require_pending_auth
def mfa_setup():
    user = g.pending_user
    if user.totp_enabled:
        return jsonify({"error": "MFA is already enabled for this account"}), 403

    data_key = current_app.config["DATA_ENCRYPTION_KEY"]
    if user.totp_secret_enc:
        secret = decrypt_field(user.totp_secret_enc, data_key)
    else:
        secret = pyotp.random_base32()
        user.totp_secret_enc = encrypt_field(secret, data_key)
        append_audit(
            "mfa_setup",
            target=f"user:{user.username}",
            detail="Generated encrypted TOTP secret for enrollment",
            username=user.username,
        )
        db.session.commit()

    uri = pyotp.TOTP(secret).provisioning_uri(name=user.username, issuer_name="HomeMart Secure")
    qr_img = qrcode.make(uri)
    buf = io.BytesIO()
    qr_img.save(buf, format="PNG")
    qr_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return jsonify({"qr_data_url": f"data:image/png;base64,{qr_b64}", "secret": secret})


@auth_bp.post("/auth/mfa/verify")
@require_pending_auth
def mfa_verify():
    user = g.pending_user
    data = request.get_json(silent=True) or {}
    raw_code = str(data.get("code", "")).strip().replace(" ", "")
    if not raw_code.isdigit() or len(raw_code) != 6:
        create_alert(
            "failed_login",
            "medium",
            f"Malformed MFA code submitted for '{user.username}'",
            username=user.username,
        )
        append_audit(
            "mfa_failed",
            target=f"user:{user.username}",
            detail="Malformed 6-digit TOTP code",
            username=user.username,
        )
        db.session.commit()
        return jsonify({"error": "Enter a valid 6-digit verification code"}), 401

    if not user.totp_secret_enc:
        return jsonify({"error": "MFA setup has not been started"}), 400

    secret = decrypt_field(user.totp_secret_enc, current_app.config["DATA_ENCRYPTION_KEY"])
    if not pyotp.TOTP(secret).verify(raw_code, valid_window=1):
        create_alert(
            "failed_login",
            "high",
            f"Invalid MFA verification code for '{user.username}'",
            username=user.username,
        )
        append_audit(
            "mfa_failed",
            target=f"user:{user.username}",
            detail="Invalid TOTP code",
            username=user.username,
        )
        db.session.commit()
        return jsonify({"error": "Invalid verification code"}), 401

    user.totp_enabled = True
    _create_session(user, pending_mfa=False)
    append_audit(
        "login",
        target=f"user:{user.username}",
        detail="Authenticated via Argon2id + TOTP MFA",
        username=user.username,
    )
    db.session.commit()
    return jsonify({"user": user.to_auth_dict()})


@auth_bp.get("/auth/me")
@require_auth()
def me():
    return jsonify({"user": g.current_user.to_auth_dict()})


@auth_bp.post("/auth/logout")
def logout():
    actor = g.current_user or g.pending_user
    if g.user_session is not None:
        g.user_session.revoked = True
        if actor is not None:
            append_audit(
                "logout",
                target=f"user:{actor.username}",
                detail="User logged out",
                username=actor.username,
            )
        db.session.commit()
    session.clear()
    return jsonify({"ok": True})
