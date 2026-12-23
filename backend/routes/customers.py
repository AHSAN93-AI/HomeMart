"""Customer management routes with AES-256-GCM encryption and masked phone output."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.crypto_utils import encrypt_field
from backend.extensions import db
from backend.models import Customer
from backend.security import append_audit, require_auth
from backend.validators import require_non_empty_str

customers_bp = Blueprint("customers", __name__, url_prefix="/api")


def _validate_phone(value: object) -> str:
    phone = require_non_empty_str(value, "phone", max_len=32)
    if "*" in phone:
        raise ValueError("Enter a full unmasked phone number")
    digits = [ch for ch in phone if ch.isdigit()]
    if len(digits) < 6:
        raise ValueError("Phone number must contain at least 6 digits")
    return phone


@customers_bp.get("/customers")
@require_auth(["cashier", "manager"])
def list_customers():
    data_key = current_app.config["DATA_ENCRYPTION_KEY"]
    customers = Customer.query.order_by(Customer.id.asc()).all()
    return jsonify({"customers": [c.to_dict(data_key) for c in customers]})


@customers_bp.post("/customers")
@require_auth(["cashier", "manager"])
def create_customer():
    data = request.get_json(silent=True) or {}
    try:
        name = require_non_empty_str(data.get("name"), "name", max_len=120)
        phone = _validate_phone(data.get("phone"))
        address = require_non_empty_str(data.get("address"), "address", max_len=300)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    data_key = current_app.config["DATA_ENCRYPTION_KEY"]
    customer = Customer(
        name=name,
        phone_enc=encrypt_field(phone, data_key),
        address_enc=encrypt_field(address, data_key),
    )
    db.session.add(customer)
    db.session.flush()
    append_audit(
        "customer_created",
        target=f"customer:{customer.id}",
        detail=f"name={customer.name}",
    )
    db.session.commit()
    return jsonify({"customer": customer.to_dict(data_key)}), 201


@customers_bp.put("/customers/<int:customer_id>")
@require_auth(["manager"])
def update_customer(customer_id: int):
    customer = db.session.get(Customer, customer_id)
    if customer is None:
        return jsonify({"error": "Customer not found"}), 404

    data = request.get_json(silent=True) or {}
    data_key = current_app.config["DATA_ENCRYPTION_KEY"]
    try:
        name = require_non_empty_str(data.get("name"), "name", max_len=120)
        address = require_non_empty_str(data.get("address"), "address", max_len=300)
        if "phone" in data and data.get("phone") is not None:
            phone = _validate_phone(data.get("phone"))
            customer.phone_enc = encrypt_field(phone, data_key)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    customer.name = name
    customer.address_enc = encrypt_field(address, data_key)
    append_audit(
        "customer_updated",
        target=f"customer:{customer.id}",
        detail=f"name={customer.name}",
    )
    db.session.commit()
    return jsonify({"customer": customer.to_dict(data_key)})
