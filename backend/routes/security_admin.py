"""IT Admin routes: audit log + verification, security dashboard/alerts/IP blocks, and encrypted backup/restore."""

from __future__ import annotations

import base64
import ipaddress
import json
import zlib
from datetime import datetime
from pathlib import Path
from typing import Any

from flask import Blueprint, Response, current_app, g, jsonify, request, session

from backend.crypto_utils import decrypt_backup_blob, encrypt_backup_blob, sha256_hex
from backend.extensions import db
from backend.models import (
    AuditLog,
    Bill,
    BillItem,
    BlockedIP,
    Customer,
    Document,
    Product,
    PurchaseOrder,
    RateLimitEvent,
    SecurityAlert,
    Supplier,
    User,
    UserSession,
    utc_iso,
    utcnow_naive,
)
from backend.security import append_audit, require_auth, verify_audit_chain
from backend.validators import require_non_empty_str

security_admin_bp = Blueprint("security_admin", __name__, url_prefix="/api")


def _parse_iso_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    return datetime.fromisoformat(raw)


@security_admin_bp.get("/audit")
@require_auth(["it_admin"])
def list_audit_entries():
    entries = AuditLog.query.order_by(AuditLog.id.desc()).all()
    return jsonify({"entries": [e.to_dict() for e in entries]})


@security_admin_bp.get("/audit/verify")
@require_auth(["it_admin"])
def verify_audit():
    return jsonify(verify_audit_chain())


@security_admin_bp.get("/security/summary")
@require_auth(["it_admin"])
def security_summary():
    now = utcnow_naive()
    failed_logins = SecurityAlert.query.filter_by(type="failed_login").count()
    blocked_requests = SecurityAlert.query.filter(
        SecurityAlert.type.in_(["filtered_request", "rate_limit"])
    ).count()
    open_alerts = SecurityAlert.query.filter_by(resolved=False).count()
    locked_users = sum(1 for u in User.query.all() if u.is_currently_locked(now))
    return jsonify(
        {
            "failed_logins": failed_logins,
            "blocked_requests": blocked_requests,
            "open_alerts": open_alerts,
            "locked_users": locked_users,
        }
    )


@security_admin_bp.get("/security/alerts")
@require_auth(["it_admin"])
def list_alerts():
    alerts = SecurityAlert.query.order_by(SecurityAlert.id.desc()).all()
    return jsonify({"alerts": [a.to_dict() for a in alerts]})


@security_admin_bp.get("/security/blocked-ips")
@require_auth(["it_admin"])
def list_blocked_ips():
    ips = BlockedIP.query.order_by(BlockedIP.id.desc()).all()
    return jsonify({"ips": [item.to_dict() for item in ips]})


@security_admin_bp.post("/security/blocked-ips")
@require_auth(["it_admin"])
def add_blocked_ip():
    data = request.get_json(silent=True) or {}
    raw_ip = str(data.get("ip", "")).strip()
    try:
        normalized_ip = str(ipaddress.ip_address(raw_ip))
    except ValueError:
        return jsonify({"error": "Invalid IP address"}), 400

    try:
        reason = require_non_empty_str(data.get("reason"), "reason", max_len=300)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    if BlockedIP.query.filter_by(ip=normalized_ip).first() is not None:
        return jsonify({"error": "IP address is already blocked"}), 400

    record = BlockedIP(
        ip=normalized_ip,
        reason=reason,
        created_by=g.current_user.username,
    )
    db.session.add(record)
    append_audit(
        "ip_blocked",
        target=f"ip:{normalized_ip}",
        detail=f"reason={reason}",
    )
    db.session.commit()
    return jsonify({"ip": record.to_dict()}), 201


@security_admin_bp.delete("/security/blocked-ips/<path:ip_addr>")
@require_auth(["it_admin"])
def remove_blocked_ip(ip_addr: str):
    raw_ip = ip_addr.strip()
    try:
        lookup_ip = str(ipaddress.ip_address(raw_ip))
    except ValueError:
        lookup_ip = raw_ip

    record = BlockedIP.query.filter_by(ip=lookup_ip).first()
    if record is None:
        return jsonify({"error": "Blocked IP not found"}), 404

    db.session.delete(record)
    append_audit(
        "ip_unblocked",
        target=f"ip:{lookup_ip}",
        detail="Removed IP from blocklist",
    )
    db.session.commit()
    return jsonify({"ok": True})


@security_admin_bp.post("/backup")
@require_auth(["it_admin"])
def create_backup():
    append_audit(
        "backup_created",
        target="system:backup",
        detail=f"Encrypted AES-256-GCM backup exported by {g.current_user.username}",
    )
    db.session.commit()

    upload_dir = Path(current_app.config["UPLOAD_DIR"]).resolve()
    doc_blobs: dict[str, str] = {}
    for doc in Document.query.order_by(Document.id.asc()).all():
        file_path = (upload_dir / doc.stored_name).resolve()
        if file_path.parent == upload_dir and file_path.is_file():
            doc_blobs[doc.stored_name] = base64.b64encode(file_path.read_bytes()).decode("ascii")

    # Never include environment keys, session tokens, or configuration secrets in backups.
    snapshot: dict[str, Any] = {
        "version": 1,
        "exported_at": utc_iso(),
        "users": [
            {
                "id": u.id,
                "username": u.username,
                "password_hash": u.password_hash,
                "role": u.role,
                "clearance": u.clearance,
                "totp_secret_enc": u.totp_secret_enc,
                "totp_enabled": u.totp_enabled,
                "failed_login_attempts": u.failed_login_attempts,
                "locked": u.locked,
                "locked_until": u.locked_until.isoformat() if u.locked_until else None,
                "created_at": u.created_at,
            }
            for u in User.query.order_by(User.id.asc()).all()
        ],
        "products": [p.to_dict() for p in Product.query.order_by(Product.id.asc()).all()],
        "customers": [
            {
                "id": c.id,
                "name": c.name,
                "phone_enc": c.phone_enc,
                "address_enc": c.address_enc,
                "created_at": c.created_at,
            }
            for c in Customer.query.order_by(Customer.id.asc()).all()
        ],
        "bills": [
            {
                "id": b.id,
                "customer_id": b.customer_id,
                "cashier_id": b.cashier_id,
                "discount_percent": b.discount_percent,
                "subtotal": b.subtotal,
                "total": b.total,
                "status": b.status,
                "void_reason": b.void_reason,
                "voided_by": b.voided_by,
                "voided_at": b.voided_at,
                "created_at": b.created_at,
            }
            for b in Bill.query.order_by(Bill.id.asc()).all()
        ],
        "bill_items": [
            {
                "id": bi.id,
                "bill_id": bi.bill_id,
                "product_id": bi.product_id,
                "sku": bi.sku,
                "product_name": bi.product_name,
                "unit_price": bi.unit_price,
                "qty": bi.qty,
                "line_total": bi.line_total,
            }
            for bi in BillItem.query.order_by(BillItem.id.asc()).all()
        ],
        "suppliers": [
            {
                "id": s.id,
                "name": s.name,
                "public_key_pem": s.public_key_pem,
                "created_at": s.created_at,
            }
            for s in Supplier.query.order_by(Supplier.id.asc()).all()
        ],
        "purchase_orders": [
            {
                "id": po.id,
                "supplier_id": po.supplier_id,
                "created_by": po.created_by,
                "items_json": po.items_json,
                "payload_json": po.payload_json,
                "signature": po.signature,
                "created_at": po.created_at,
            }
            for po in PurchaseOrder.query.order_by(PurchaseOrder.id.asc()).all()
        ],
        "documents": [
            {
                "id": d.id,
                "filename": d.filename,
                "stored_name": d.stored_name,
                "level": d.level,
                "sha256": d.sha256,
                "size_bytes": d.size_bytes,
                "uploaded_by": d.uploaded_by,
                "created_at": d.created_at,
            }
            for d in Document.query.order_by(Document.id.asc()).all()
        ],
        "document_blobs": doc_blobs,
        "audit_logs": [e.to_dict() for e in AuditLog.query.order_by(AuditLog.id.asc()).all()],
        "security_alerts": [
            {
                "id": a.id,
                "time": a.time,
                "type": a.type,
                "severity": a.severity,
                "ip": a.ip,
                "username": a.username,
                "detail": a.detail,
                "resolved": a.resolved,
            }
            for a in SecurityAlert.query.order_by(SecurityAlert.id.asc()).all()
        ],
        "blocked_ips": [
            {
                "id": b.id,
                "ip": b.ip,
                "reason": b.reason,
                "created_by": b.created_by,
                "created_at": b.created_at,
            }
            for b in BlockedIP.query.order_by(BlockedIP.id.asc()).all()
        ],
    }

    compressed = zlib.compress(json.dumps(snapshot, separators=(",", ":")).encode("utf-8"), level=6)
    encrypted = encrypt_backup_blob(compressed, current_app.config["BACKUP_ENCRYPTION_KEY"])
    stamp = utcnow_naive().strftime("%Y%m%d-%H%M%S")
    return Response(
        encrypted,
        mimetype="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="homemart-backup-{stamp}.hmbak"',
        },
    )


@security_admin_bp.post("/backup/restore")
@require_auth(["it_admin"])
def restore_backup():
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify({"error": "Backup file is required"}), 400

    max_size = current_app.config["MAX_BACKUP_SIZE"]
    blob = upload.read(max_size + 1)
    if not blob:
        return jsonify({"error": "Backup file is empty"}), 400
    if len(blob) > max_size:
        return jsonify({"error": f"Backup file exceeds maximum size of {max_size} bytes"}), 400

    try:
        compressed = decrypt_backup_blob(blob, current_app.config["BACKUP_ENCRYPTION_KEY"])
        payload_bytes = zlib.decompress(compressed)
        snapshot = json.loads(payload_bytes.decode("utf-8"))
    except Exception as exc:
        return jsonify({"error": f"Invalid or tampered backup file: {exc}"}), 400

    if not isinstance(snapshot, dict) or snapshot.get("version") != 1:
        return jsonify({"error": "Unsupported backup format version"}), 400

    required_keys = {
        "users",
        "products",
        "customers",
        "bills",
        "bill_items",
        "suppliers",
        "purchase_orders",
        "documents",
        "document_blobs",
        "audit_logs",
        "security_alerts",
        "blocked_ips",
    }
    if not required_keys.issubset(snapshot.keys()):
        return jsonify({"error": "Incomplete backup payload"}), 400

    active_session = g.user_session
    active_user = g.current_user
    preserved_sid = active_session.sid if active_session else None
    preserved_user_id = active_user.id
    preserved_username = active_user.username

    upload_dir = Path(current_app.config["UPLOAD_DIR"]).resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)

    # Validate document blobs against their declared SHA-256 before mutating DB.
    decoded_blobs: dict[str, bytes] = {}
    for d in snapshot["documents"]:
        stored_name = Path(str(d["stored_name"])).name
        b64 = snapshot["document_blobs"].get(stored_name)
        if b64 is not None:
            raw_doc = base64.b64decode(b64.encode("ascii"), validate=True)
            if sha256_hex(raw_doc) != d["sha256"]:
                return jsonify({"error": f"Backup document integrity mismatch for {d['filename']}"}), 400
            decoded_blobs[stored_name] = raw_doc

    try:
        UserSession.query.delete()
        BillItem.query.delete()
        Bill.query.delete()
        PurchaseOrder.query.delete()
        Document.query.delete()
        Supplier.query.delete()
        Customer.query.delete()
        Product.query.delete()
        SecurityAlert.query.delete()
        BlockedIP.query.delete()
        AuditLog.query.delete()
        RateLimitEvent.query.delete()
        User.query.delete()
        db.session.flush()

        for u in snapshot["users"]:
            db.session.add(
                User(
                    id=u["id"],
                    username=u["username"],
                    password_hash=u["password_hash"],
                    role=u["role"],
                    clearance=u["clearance"],
                    totp_secret_enc=u.get("totp_secret_enc"),
                    totp_enabled=bool(u.get("totp_enabled", False)),
                    failed_login_attempts=int(u.get("failed_login_attempts", 0)),
                    locked=bool(u.get("locked", False)),
                    locked_until=_parse_iso_dt(u.get("locked_until")),
                    created_at=u["created_at"],
                )
            )
        db.session.flush()

        for p in snapshot["products"]:
            db.session.add(Product(id=p["id"], sku=p["sku"], name=p["name"], price=p["price"], stock=p["stock"]))
        for c in snapshot["customers"]:
            db.session.add(
                Customer(
                    id=c["id"],
                    name=c["name"],
                    phone_enc=c["phone_enc"],
                    address_enc=c["address_enc"],
                    created_at=c["created_at"],
                )
            )
        for s in snapshot["suppliers"]:
            db.session.add(
                Supplier(
                    id=s["id"],
                    name=s["name"],
                    public_key_pem=s["public_key_pem"],
                    created_at=s["created_at"],
                )
            )
        db.session.flush()

        for po in snapshot["purchase_orders"]:
            db.session.add(
                PurchaseOrder(
                    id=po["id"],
                    supplier_id=po["supplier_id"],
                    created_by=po["created_by"],
                    items_json=po["items_json"],
                    payload_json=po["payload_json"],
                    signature=po["signature"],
                    created_at=po["created_at"],
                )
            )
        for d in snapshot["documents"]:
            db.session.add(
                Document(
                    id=d["id"],
                    filename=d["filename"],
                    stored_name=Path(str(d["stored_name"])).name,
                    level=d["level"],
                    sha256=d["sha256"],
                    size_bytes=d["size_bytes"],
                    uploaded_by=d["uploaded_by"],
                    created_at=d["created_at"],
                )
            )
        for b in snapshot["bills"]:
            db.session.add(
                Bill(
                    id=b["id"],
                    customer_id=b["customer_id"],
                    cashier_id=b["cashier_id"],
                    discount_percent=b["discount_percent"],
                    subtotal=b["subtotal"],
                    total=b["total"],
                    status=b["status"],
                    void_reason=b.get("void_reason"),
                    voided_by=b.get("voided_by"),
                    voided_at=b.get("voided_at"),
                    created_at=b["created_at"],
                )
            )
        db.session.flush()

        for bi in snapshot["bill_items"]:
            db.session.add(
                BillItem(
                    id=bi["id"],
                    bill_id=bi["bill_id"],
                    product_id=bi["product_id"],
                    sku=bi["sku"],
                    product_name=bi["product_name"],
                    unit_price=bi["unit_price"],
                    qty=bi["qty"],
                    line_total=bi["line_total"],
                )
            )
        for a in snapshot["security_alerts"]:
            db.session.add(
                SecurityAlert(
                    id=a["id"],
                    time=a["time"],
                    type=a["type"],
                    severity=a["severity"],
                    ip=a["ip"],
                    username=a["username"],
                    detail=a["detail"],
                    resolved=bool(a.get("resolved", False)),
                )
            )
        for b in snapshot["blocked_ips"]:
            db.session.add(
                BlockedIP(
                    id=b["id"],
                    ip=b["ip"],
                    reason=b["reason"],
                    created_by=b["created_by"],
                    created_at=b["created_at"],
                )
            )
        for e in snapshot["audit_logs"]:
            db.session.add(
                AuditLog(
                    id=e["id"],
                    time=e["time"],
                    username=e["username"],
                    ip=e["ip"],
                    action=e["action"],
                    target=e["target"],
                    detail=e["detail"],
                    prev_hash=e["prev_hash"],
                    entry_hash=e["entry_hash"],
                )
            )
        db.session.flush()

        restored_admin = db.session.get(User, preserved_user_id)
        if (
            preserved_sid
            and restored_admin is not None
            and restored_admin.role == "it_admin"
            and not restored_admin.is_currently_locked()
        ):
            now = utcnow_naive()
            db.session.add(
                UserSession(
                    sid=preserved_sid,
                    user_id=restored_admin.id,
                    pending_mfa=False,
                    created_at=now,
                    last_active_at=now,
                    revoked=False,
                )
            )
        else:
            session.clear()

        append_audit(
            "backup_restored",
            target="system:backup",
            detail=f"Encrypted backup restored by {preserved_username}",
            username=preserved_username,
        )
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        return jsonify({"error": f"Failed to restore backup: {exc}"}), 400

    # Replace stored document files only after database commit succeeds.
    for existing in upload_dir.iterdir():
        if existing.is_file():
            existing.unlink()
    for stored_name, raw_doc in decoded_blobs.items():
        target = (upload_dir / stored_name).resolve()
        if target.parent == upload_dir:
            target.write_bytes(raw_doc)

    return jsonify({"ok": True})
