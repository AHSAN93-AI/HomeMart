"""Suppliers, RSA-PSS signed supplier price lists, and RSA-PSS signed purchase orders."""

from __future__ import annotations

import json
from pathlib import Path

from flask import Blueprint, Response, current_app, g, jsonify, request

from backend.crypto_utils import (
    canonical_json_bytes,
    load_rsa_public_key_pem,
    sign_rsa_pss,
    verify_rsa_pss,
)
from backend.extensions import db
from backend.models import Product, PurchaseOrder, Supplier, utc_iso
from backend.security import append_audit, create_alert, require_auth
from backend.validators import (
    parse_and_validate_product_csv,
    require_non_empty_str,
    validate_positive_int,
)

suppliers_orders_bp = Blueprint("suppliers_orders", __name__, url_prefix="/api")


@suppliers_orders_bp.get("/suppliers")
@require_auth(["manager"])
def list_suppliers():
    suppliers = Supplier.query.order_by(Supplier.id.asc()).all()
    return jsonify({"suppliers": [s.to_dict() for s in suppliers]})


@suppliers_orders_bp.post("/suppliers")
@require_auth(["manager"])
def create_supplier():
    data = request.get_json(silent=True) or {}
    try:
        name = require_non_empty_str(data.get("name"), "name", max_len=120)
        pem_text = require_non_empty_str(data.get("public_key_pem"), "public_key_pem", max_len=16384)
        load_rsa_public_key_pem(pem_text)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    supplier = Supplier(name=name, public_key_pem=pem_text)
    db.session.add(supplier)
    db.session.flush()
    append_audit(
        "supplier_created",
        target=f"supplier:{supplier.id}",
        detail=f"name={supplier.name}",
    )
    db.session.commit()
    return jsonify({"supplier": supplier.to_dict()}), 201


@suppliers_orders_bp.post("/suppliers/<int:supplier_id>/price-list")
@require_auth(["manager"])
def import_supplier_price_list(supplier_id: int):
    supplier = db.session.get(Supplier, supplier_id)
    if supplier is None:
        return jsonify({"error": "Supplier not found"}), 404

    csv_file = request.files.get("file")
    if csv_file is None or not csv_file.filename:
        return jsonify({"error": "Price list CSV file is required"}), 400
    if Path(csv_file.filename).suffix.lower() != ".csv":
        return jsonify({"error": "Price list must be a .csv file"}), 400

    sig_upload = request.files.get("signature")
    if sig_upload is not None:
        sig_raw = sig_upload.read(65536).decode("utf-8", errors="ignore").strip()
    else:
        sig_raw = (request.form.get("signature") or "").strip()

    if not sig_raw:
        return jsonify({"error": "Signature file is required"}), 400

    raw_csv_bytes = csv_file.read(current_app.config["MAX_CSV_SIZE"] + 1)
    if len(raw_csv_bytes) > current_app.config["MAX_CSV_SIZE"]:
        return jsonify({"error": "Price list CSV exceeds maximum allowed size"}), 400

    supplier_pub_key = load_rsa_public_key_pem(supplier.public_key_pem)
    if not verify_rsa_pss(raw_csv_bytes, sig_raw, supplier_pub_key):
        create_alert(
            "invalid_signature",
            "high",
            f"Supplier #{supplier.id} ({supplier.name}) price list failed RSA-PSS signature verification",
        )
        append_audit(
            "price_list_rejected",
            target=f"supplier:{supplier.id}",
            detail="RSA-PSS signature verification failed",
        )
        db.session.commit()
        return jsonify({"valid": False, "updated": 0, "rejected": []})

    try:
        valid_rows, rejected_rows = parse_and_validate_product_csv(
            raw_csv_bytes,
            max_size=current_app.config["MAX_CSV_SIZE"],
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    updated = 0
    for row in valid_rows:
        product = Product.query.filter_by(sku=row["sku"]).first()
        if product is None:
            rejected_rows.append({"row": row["row"], "reason": f"Unknown SKU '{row['sku']}'"})
            continue
        product.name = row["name"]
        product.price = row["price"]
        product.stock = row["stock"]
        updated += 1

    append_audit(
        "price_list_imported",
        target=f"supplier:{supplier.id}",
        detail=f"updated={updated}, rejected={len(rejected_rows)}",
    )
    db.session.commit()
    return jsonify({"valid": True, "updated": updated, "rejected": rejected_rows})


@suppliers_orders_bp.get("/orders")
@require_auth(["manager"])
def list_orders():
    orders = PurchaseOrder.query.order_by(PurchaseOrder.id.desc()).all()
    return jsonify({"orders": [o.to_dict() for o in orders]})


@suppliers_orders_bp.post("/orders")
@require_auth(["manager"])
def create_order():
    data = request.get_json(silent=True) or {}
    supplier_id = data.get("supplier_id")
    if isinstance(supplier_id, bool) or not isinstance(supplier_id, int):
        return jsonify({"error": "Valid supplier_id is required"}), 400

    supplier = db.session.get(Supplier, supplier_id)
    if supplier is None:
        return jsonify({"error": "Supplier not found"}), 404

    items_raw = data.get("items")
    if not isinstance(items_raw, list) or not items_raw:
        return jsonify({"error": "At least one order item is required"}), 400

    resolved_items: list[dict] = []
    for entry in items_raw:
        if not isinstance(entry, dict):
            return jsonify({"error": "Each item must contain product_id and qty"}), 400
        pid = entry.get("product_id")
        if isinstance(pid, bool) or not isinstance(pid, int):
            return jsonify({"error": "Each item requires integer product_id"}), 400
        try:
            qty = validate_positive_int(entry.get("qty"), "qty")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        product = db.session.get(Product, pid)
        if product is None:
            return jsonify({"error": f"Product {pid} not found"}), 404
        resolved_items.append(
            {
                "product_id": product.id,
                "sku": product.sku,
                "name": product.name,
                "qty": qty,
            }
        )

    created_at = utc_iso()
    order = PurchaseOrder(
        supplier_id=supplier.id,
        created_by=g.current_user.id,
        items_json=json.dumps(resolved_items),
        payload_json="{}",
        signature="pending",
        created_at=created_at,
    )
    db.session.add(order)
    db.session.flush()

    order_payload = {
        "order_id": order.id,
        "supplier_id": supplier.id,
        "created_at": created_at,
        "items": resolved_items,
    }
    canonical = canonical_json_bytes(order_payload)
    signature = sign_rsa_pss(canonical, current_app.config["ORDER_PRIVATE_KEY"])

    order.payload_json = json.dumps(order_payload, sort_keys=True)
    order.signature = signature

    append_audit(
        "order_created",
        target=f"order:{order.id}",
        detail=f"supplier_id={supplier.id}, items={len(resolved_items)}",
    )
    db.session.commit()
    return jsonify({"order": order.to_dict()}), 201


@suppliers_orders_bp.get("/orders/<int:order_id>/download")
@require_auth(["manager"])
def download_order(order_id: int):
    order = db.session.get(PurchaseOrder, order_id)
    if order is None:
        return jsonify({"error": "Purchase order not found"}), 404

    bundle = {
        "order": json.loads(order.payload_json),
        "signature": order.signature,
    }
    append_audit(
        "order_downloaded",
        target=f"order:{order.id}",
        detail=f"Downloaded signed purchase order #{order.id}",
    )
    db.session.commit()

    body = json.dumps(bundle, indent=2)
    return Response(
        body,
        mimetype="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="order-{order.id}.json"',
        },
    )


@suppliers_orders_bp.post("/orders/verify")
@require_auth(["manager", "it_admin"])
def verify_order():
    data = request.get_json(silent=True) or {}
    order_obj = data.get("order")
    signature = data.get("signature")
    if not isinstance(order_obj, dict) or not isinstance(signature, str) or not signature.strip():
        return jsonify({"error": "Both order object and signature string are required"}), 400

    has_required_fields = (
        order_obj.get("order_id") is not None and isinstance(order_obj.get("created_at"), str)
    )
    valid = False
    if has_required_fields:
        canonical = canonical_json_bytes(order_obj)
        valid = verify_rsa_pss(canonical, signature, current_app.config["ORDER_PUBLIC_KEY"])

    if not valid:
        create_alert(
            "invalid_signature",
            "medium",
            f"Purchase order signature verification failed (order_id={order_obj.get('order_id')})",
        )
    append_audit(
        "order_verified",
        target=f"order:{order_obj.get('order_id', 'unknown')}",
        detail=f"valid={valid}",
    )
    db.session.commit()
    return jsonify({"valid": valid})
