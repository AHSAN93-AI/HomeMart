"""User management routes (it_admin only)."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from backend.crypto_utils import hash_password
from backend.extensions import db
from backend.models import CLEARANCE_LEVELS, ROLES, User, UserSession
from backend.security import append_audit, require_auth
from backend.validators import validate_password_strength, validate_username

users_bp = Blueprint("users", __name__, url_prefix="/api")


@users_bp.get("/users")
@require_auth(["it_admin"])
def list_users():
    users = User.query.order_by(User.id.asc()).all()
    return jsonify({"users": [u.to_admin_dict() for u in users]})


@users_bp.post("/users")
@require_auth(["it_admin"])
def create_user():
    data = request.get_json(silent=True) or {}
    try:
        username = validate_username(data.get("username"))
        password = validate_password_strength(data.get("password"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    role = data.get("role")
    clearance = data.get("clearance")
    if role not in ROLES:
        return jsonify({"error": f"Role must be one of: {', '.join(ROLES)}"}), 400
    if clearance not in CLEARANCE_LEVELS:
        return jsonify({"error": f"Clearance must be one of: {', '.join(CLEARANCE_LEVELS)}"}), 400

    if User.query.filter_by(username=username).first() is not None:
        return jsonify({"error": "Username already exists"}), 400

    user = User(
        username=username,
        password_hash=hash_password(password),
        role=role,
        clearance=clearance,
    )
    db.session.add(user)
    db.session.flush()
    append_audit(
        "user_created",
        target=f"user:{user.username}",
        detail=f"role={role}, clearance={clearance}",
    )
    db.session.commit()
    return jsonify({"user": user.to_admin_dict()}), 201


@users_bp.put("/users/<int:user_id>")
@require_auth(["it_admin"])
def update_user(user_id: int):
    user = db.session.get(User, user_id)
    if user is None:
        return jsonify({"error": "User not found"}), 404

    data = request.get_json(silent=True) or {}
    role = data.get("role", user.role)
    clearance = data.get("clearance", user.clearance)
    locked = data.get("locked", user.is_currently_locked())

    if role not in ROLES:
        return jsonify({"error": f"Role must be one of: {', '.join(ROLES)}"}), 400
    if clearance not in CLEARANCE_LEVELS:
        return jsonify({"error": f"Clearance must be one of: {', '.join(CLEARANCE_LEVELS)}"}), 400
    if not isinstance(locked, bool):
        return jsonify({"error": "locked must be a boolean"}), 400

    user.role = role
    user.clearance = clearance
    if locked:
        user.locked = True
        UserSession.query.filter_by(user_id=user.id, revoked=False).update({"revoked": True})
    else:
        user.locked = False
        user.locked_until = None
        user.failed_login_attempts = 0

    append_audit(
        "user_updated",
        target=f"user:{user.username}",
        detail=f"role={role}, clearance={clearance}, locked={locked}",
    )
    db.session.commit()
    return jsonify({"user": user.to_admin_dict()})
