"""Billing and bill voiding routes with server-side price calculation."""

from __future__ import annotations

import math
from decimal import Decimal, ROUND_HALF_UP

from flask import Blueprint, g, jsonify, request

from backend.extensions import db
from backend.models import Bill, BillItem, Customer, Product, utc_iso
from backend.security import append_audit, create_alert, require_auth
from backend.validators import require_non_empty_str, validate_positive_int

bills_bp = Blueprint("bills", __name__, url_prefix="/api")


def _money(val: Decimal) -> float:
    return float(val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


@bills_bp.get("/bills")
@require_auth(["cashier", "manager"])
def list_bills():
    bills = Bill.query.order_by(Bill.id.desc()).all()
    return jsonify({"bills": [b.to_dict() for b in bills]})


@bills_bp.post("/bills")
@require_auth(["cashier"])
def create_bill():
    data = request.get_json(silent=True) or {}
    customer_id = data.get("customer_id")
    if isinstance(customer_id, bool) or not isinstance(customer_id, int):
        return jsonify({"error": "Valid customer_id is required"}), 400

    customer = db.session.get(Customer, customer_id)
    if customer is None:
        return jsonify({"error": "Customer not found"}), 404

    items_raw = data.get("items")
    if not isinstance(items_raw, list) or not items_raw:
        return jsonify({"error": "At least one bill item is required"}), 400

    raw_discount = data.get("discount_percent", 0)
    if isinstance(raw_discount, bool):
        return jsonify({"error": "discount_percent must be a number"}), 400
    try:
        discount_float = float(raw_discount)
    except (TypeError, ValueError):
        return jsonify({"error": "discount_percent must be a number"}), 400
    if not math.isfinite(discount_float) or discount_float < 0 or discount_float > 100:
        return jsonify({"error": "discount_percent must be between 0 and 100"}), 400

    # Aggregate requested quantities per product to enforce stock accurately.
    requested_qty: dict[int, int] = {}
    for entry in items_raw:
        if not isinstance(entry, dict):
            return jsonify({"error": "Each item must be an object with product_id and qty"}), 400
        pid = entry.get("product_id")
        if isinstance(pid, bool) or not isinstance(pid, int):
            return jsonify({"error": "Each item requires integer product_id"}), 400
        try:
            qty = validate_positive_int(entry.get("qty"), "qty")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        requested_qty[pid] = requested_qty.get(pid, 0) + qty

    subtotal_dec = Decimal("0.00")
    bill_items: list[BillItem] = []

    # Never read prices from client input; always calculate from server product records.
    for pid, qty in requested_qty.items():
        product = db.session.get(Product, pid)
        if product is None:
            return jsonify({"error": f"Product {pid} not found"}), 404
        if product.stock < qty:
            return jsonify({"error": f"Insufficient stock for {product.name} (available: {product.stock})"}), 400

        unit_price_dec = Decimal(str(round(float(product.price), 2)))
        line_total_dec = unit_price_dec * Decimal(qty)
        subtotal_dec += line_total_dec
        product.stock -= qty

        bill_items.append(
            BillItem(
                product_id=product.id,
                sku=product.sku,
                product_name=product.name,
                unit_price=_money(unit_price_dec),
                qty=qty,
                line_total=_money(line_total_dec),
            )
        )

    discount_dec = Decimal(str(round(discount_float, 2)))
    total_dec = subtotal_dec * (Decimal("100") - discount_dec) / Decimal("100")

    bill = Bill(
        customer_id=customer.id,
        cashier_id=g.current_user.id,
        discount_percent=float(discount_dec),
        subtotal=_money(subtotal_dec),
        total=_money(total_dec),
        status="paid",
        items=bill_items,
    )
    db.session.add(bill)
    db.session.flush()

    if float(discount_dec) > 20.0:
        create_alert(
            "large_discount",
            "medium",
            f"Bill #{bill.id} created with {bill.discount_percent}% discount (> 20%) for customer #{customer.id}",
        )

    append_audit(
        "bill_created",
        target=f"bill:{bill.id}",
        detail=f"customer_id={customer.id}, subtotal={bill.subtotal}, discount={bill.discount_percent}%, total={bill.total}",
    )
    db.session.commit()
    return jsonify({"bill": bill.to_dict()}), 201


@bills_bp.post("/bills/<int:bill_id>/void")
@require_auth(["manager"])
def void_bill(bill_id: int):
    bill = db.session.get(Bill, bill_id)
    if bill is None:
        return jsonify({"error": "Bill not found"}), 404
    if bill.status == "void":
        return jsonify({"error": "Bill is already voided"}), 400

    data = request.get_json(silent=True) or {}
    try:
        reason = require_non_empty_str(data.get("reason"), "reason", max_len=300)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    bill.status = "void"
    bill.void_reason = reason
    bill.voided_by = g.current_user.id
    bill.voided_at = utc_iso()

    for item in bill.items:
        product = db.session.get(Product, item.product_id)
        if product is not None:
            product.stock += item.qty

    create_alert(
        "bill_voided",
        "high",
        f"Bill #{bill.id} (total {bill.total}) voided by {g.current_user.username}: {reason}",
    )
    append_audit(
        "bill_voided",
        target=f"bill:{bill.id}",
        detail=f"reason={reason}",
    )
    db.session.commit()
    return jsonify({"bill": bill.to_dict()})
