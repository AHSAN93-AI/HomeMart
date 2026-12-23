"""SQLAlchemy database models for HomeMart Secure."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from backend.crypto_utils import decrypt_field, mask_phone
from backend.extensions import db

ROLES = ("cashier", "manager", "it_admin")
CLEARANCE_LEVELS = ("Public", "Confidential", "Secret")
CLEARANCE_RANK = {level: idx for idx, level in enumerate(CLEARANCE_LEVELS)}


def utcnow_naive() -> datetime:
    """Return current UTC datetime without tzinfo for consistent SQLite storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def utc_iso(dt: datetime | None = None) -> str:
    """Return UTC timestamp formatted as ISO-8601 string."""
    target = dt or datetime.now(timezone.utc)
    if target.tzinfo is not None:
        target = target.astimezone(timezone.utc)
    return target.strftime("%Y-%m-%dT%H:%M:%SZ")


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(32), nullable=False)
    clearance = db.Column(db.String(32), nullable=False)
    totp_secret_enc = db.Column(db.Text, nullable=True)
    totp_enabled = db.Column(db.Boolean, default=False, nullable=False)
    failed_login_attempts = db.Column(db.Integer, default=0, nullable=False)
    locked = db.Column(db.Boolean, default=False, nullable=False)
    locked_until = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.String(40), nullable=False, default=utc_iso)

    def is_currently_locked(self, now: datetime | None = None) -> bool:
        current = now or utcnow_naive()
        if self.locked:
            return True
        if self.locked_until is not None and self.locked_until > current:
            return True
        return False

    def to_auth_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "username": self.username,
            "role": self.role,
            "clearance": self.clearance,
        }

    def to_admin_dict(self, now: datetime | None = None) -> dict[str, Any]:
        return {
            "id": self.id,
            "username": self.username,
            "role": self.role,
            "clearance": self.clearance,
            "locked": self.is_currently_locked(now),
        }


class UserSession(db.Model):
    __tablename__ = "user_sessions"

    sid = db.Column(db.String(128), primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    pending_mfa = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow_naive)
    last_active_at = db.Column(db.DateTime, nullable=False, default=utcnow_naive)
    revoked = db.Column(db.Boolean, default=False, nullable=False)


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(64), unique=True, nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False)
    price = db.Column(db.Float, nullable=False)
    stock = db.Column(db.Integer, nullable=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "sku": self.sku,
            "name": self.name,
            "price": round(float(self.price), 2),
            "stock": int(self.stock),
        }


class Customer(db.Model):
    __tablename__ = "customers"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    phone_enc = db.Column(db.Text, nullable=False)
    address_enc = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.String(40), nullable=False, default=utc_iso)

    def to_dict(self, data_key: bytes) -> dict[str, Any]:
        phone_plain = decrypt_field(self.phone_enc, data_key)
        address_plain = decrypt_field(self.address_enc, data_key)
        return {
            "id": self.id,
            "name": self.name,
            "phone": mask_phone(phone_plain),
            "address": address_plain,
        }


class Bill(db.Model):
    __tablename__ = "bills"

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id"), nullable=False)
    cashier_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    discount_percent = db.Column(db.Float, nullable=False, default=0.0)
    subtotal = db.Column(db.Float, nullable=False)
    total = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="paid")
    void_reason = db.Column(db.Text, nullable=True)
    voided_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    voided_at = db.Column(db.String(40), nullable=True)
    created_at = db.Column(db.String(40), nullable=False, default=utc_iso)

    items = db.relationship(
        "BillItem",
        backref="bill",
        lazy="selectin",
        cascade="all, delete-orphan",
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "customer_id": self.customer_id,
            "cashier_id": self.cashier_id,
            "discount_percent": round(float(self.discount_percent), 2),
            "subtotal": round(float(self.subtotal), 2),
            "total": round(float(self.total), 2),
            "status": self.status,
            "void_reason": self.void_reason,
            "voided_by": self.voided_by,
            "voided_at": self.voided_at,
            "created_at": self.created_at,
            "items": [item.to_dict() for item in self.items],
        }


class BillItem(db.Model):
    __tablename__ = "bill_items"

    id = db.Column(db.Integer, primary_key=True)
    bill_id = db.Column(
        db.Integer,
        db.ForeignKey("bills.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False)
    sku = db.Column(db.String(64), nullable=False)
    product_name = db.Column(db.String(200), nullable=False)
    unit_price = db.Column(db.Float, nullable=False)
    qty = db.Column(db.Integer, nullable=False)
    line_total = db.Column(db.Float, nullable=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "product_id": self.product_id,
            "sku": self.sku,
            "name": self.product_name,
            "unit_price": round(float(self.unit_price), 2),
            "qty": int(self.qty),
            "line_total": round(float(self.line_total), 2),
        }


class Supplier(db.Model):
    __tablename__ = "suppliers"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    public_key_pem = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.String(40), nullable=False, default=utc_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "public_key_pem": self.public_key_pem,
        }


class PurchaseOrder(db.Model):
    __tablename__ = "purchase_orders"

    id = db.Column(db.Integer, primary_key=True)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"), nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    items_json = db.Column(db.Text, nullable=False)
    payload_json = db.Column(db.Text, nullable=False)
    signature = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.String(40), nullable=False, default=utc_iso)

    def to_dict(self) -> dict[str, Any]:
        import json

        return {
            "id": self.id,
            "supplier_id": self.supplier_id,
            "created_by": self.created_by,
            "items": json.loads(self.items_json),
            "order": json.loads(self.payload_json),
            "signature": self.signature,
            "created_at": self.created_at,
        }


class Document(db.Model):
    __tablename__ = "documents"

    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255), nullable=False)
    stored_name = db.Column(db.String(255), unique=True, nullable=False)
    level = db.Column(db.String(32), nullable=False)
    sha256 = db.Column(db.String(64), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    uploaded_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.String(40), nullable=False, default=utc_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "filename": self.filename,
            "level": self.level,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "uploaded_by": self.uploaded_by,
            "created_at": self.created_at,
        }


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    time = db.Column(db.String(40), nullable=False, default=utc_iso)
    username = db.Column(db.String(64), nullable=False)
    ip = db.Column(db.String(64), nullable=False)
    action = db.Column(db.String(64), nullable=False)
    target = db.Column(db.String(128), nullable=False)
    detail = db.Column(db.Text, nullable=False)
    prev_hash = db.Column(db.String(64), nullable=False, unique=True)
    entry_hash = db.Column(db.String(64), nullable=False, unique=True)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "time": self.time,
            "username": self.username,
            "ip": self.ip,
            "action": self.action,
            "target": self.target,
            "detail": self.detail,
            "prev_hash": self.prev_hash,
            "entry_hash": self.entry_hash,
        }


class SecurityAlert(db.Model):
    __tablename__ = "security_alerts"

    id = db.Column(db.Integer, primary_key=True)
    time = db.Column(db.String(40), nullable=False, default=utc_iso)
    type = db.Column(db.String(64), nullable=False, index=True)
    severity = db.Column(db.String(20), nullable=False)
    ip = db.Column(db.String(64), nullable=False)
    username = db.Column(db.String(64), nullable=False)
    detail = db.Column(db.Text, nullable=False)
    resolved = db.Column(db.Boolean, default=False, nullable=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "time": self.time,
            "type": self.type,
            "severity": self.severity,
            "ip": self.ip,
            "username": self.username,
            "detail": self.detail,
        }


class BlockedIP(db.Model):
    __tablename__ = "blocked_ips"

    id = db.Column(db.Integer, primary_key=True)
    ip = db.Column(db.String(64), unique=True, nullable=False, index=True)
    reason = db.Column(db.Text, nullable=False)
    created_by = db.Column(db.String(64), nullable=False)
    created_at = db.Column(db.String(40), nullable=False, default=utc_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ip": self.ip,
            "reason": self.reason,
            "created_at": self.created_at,
        }


class RateLimitEvent(db.Model):
    __tablename__ = "rate_limit_events"

    id = db.Column(db.Integer, primary_key=True)
    bucket_key = db.Column(db.String(160), index=True, nullable=False)
    created_at = db.Column(db.DateTime, index=True, nullable=False, default=utcnow_naive)
