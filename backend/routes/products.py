"""Products, stock, and validated CSV import routes."""

from __future__ import annotations

from pathlib import Path

from flask import Blueprint, current_app, jsonify, request

from backend.extensions import db
from backend.models import Product
from backend.security import append_audit, require_auth
from backend.validators import (
    SKU_RE,
    neutralize_csv_formula,
    parse_and_validate_product_csv,
    require_non_empty_str,
    validate_non_negative_int,
    validate_positive_price,
)

products_bp = Blueprint("products", __name__, url_prefix="/api")


@products_bp.get("/products")
@require_auth(["cashier", "manager"])
def list_products():
    products = Product.query.order_by(Product.id.asc()).all()
    return jsonify({"products": [p.to_dict() for p in products]})


@products_bp.post("/products")
@require_auth(["manager"])
def create_product():
    data = request.get_json(silent=True) or {}
    try:
        sku = require_non_empty_str(data.get("sku"), "sku", max_len=64)
        if not SKU_RE.match(sku):
            raise ValueError("SKU may only contain letters, digits, _, ., and -")
        name = neutralize_csv_formula(require_non_empty_str(data.get("name"), "name", max_len=200))
        price = validate_positive_price(data.get("price"), "price")
        stock = validate_non_negative_int(data.get("stock"), "stock")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    if Product.query.filter_by(sku=sku).first() is not None:
        return jsonify({"error": "SKU already exists"}), 400

    product = Product(sku=sku, name=name, price=price, stock=stock)
    db.session.add(product)
    db.session.flush()
    append_audit(
        "product_created",
        target=f"product:{product.sku}",
        detail=f"name={product.name}, price={product.price}, stock={product.stock}",
    )
    db.session.commit()
    return jsonify({"product": product.to_dict()}), 201


@products_bp.put("/products/<int:product_id>")
@require_auth(["manager"])
def update_product(product_id: int):
    product = db.session.get(Product, product_id)
    if product is None:
        return jsonify({"error": "Product not found"}), 404

    data = request.get_json(silent=True) or {}
    try:
        name = neutralize_csv_formula(require_non_empty_str(data.get("name"), "name", max_len=200))
        price = validate_positive_price(data.get("price"), "price")
        stock = validate_non_negative_int(data.get("stock"), "stock")
        reason = require_non_empty_str(data.get("reason"), "reason", max_len=300)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    old_summary = f"price={product.price}, stock={product.stock}"
    product.name = name
    product.price = price
    product.stock = stock
    append_audit(
        "product_updated",
        target=f"product:{product.sku}",
        detail=f"{old_summary} -> price={price}, stock={stock}; reason={reason}",
    )
    db.session.commit()
    return jsonify({"product": product.to_dict()})


@products_bp.post("/products/import")
@require_auth(["manager"])
def import_products():
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify({"error": "CSV file is required"}), 400

    if Path(upload.filename).suffix.lower() != ".csv":
        return jsonify({"error": "Only .csv files are accepted for product import"}), 400

    raw_bytes = upload.read(current_app.config["MAX_CSV_SIZE"] + 1)
    try:
        valid_rows, rejected_rows = parse_and_validate_product_csv(
            raw_bytes,
            max_size=current_app.config["MAX_CSV_SIZE"],
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    added = 0
    updated = 0
    seen_by_sku: dict[str, Product] = {}

    for row in valid_rows:
        sku = row["sku"]
        product = seen_by_sku.get(sku) or Product.query.filter_by(sku=sku).first()
        if product is None:
            product = Product(
                sku=sku,
                name=row["name"],
                price=row["price"],
                stock=row["stock"],
            )
            db.session.add(product)
            seen_by_sku[sku] = product
            added += 1
        else:
            product.name = row["name"]
            product.price = row["price"]
            product.stock = row["stock"]
            seen_by_sku[sku] = product
            updated += 1

    append_audit(
        "products_imported",
        target="products:csv",
        detail=f"added={added}, updated={updated}, rejected={len(rejected_rows)}",
    )
    db.session.commit()
    return jsonify({"added": added, "updated": updated, "rejected": rejected_rows})
