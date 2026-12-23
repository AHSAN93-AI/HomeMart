"""Synthetic demo data seeder for local, PythonAnywhere, and Vercel deployments."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from flask import Flask

from backend.crypto_utils import (
    canonical_json_bytes,
    encrypt_field,
    hash_password,
    sha256_hex,
    sign_rsa_pss,
)
from backend.extensions import db
from backend.models import (
    Bill,
    BillItem,
    BlockedIP,
    Customer,
    Document,
    Product,
    PurchaseOrder,
    SecurityAlert,
    Supplier,
    User,
    utc_iso,
)
from backend.security import append_audit
from backend.validators import parse_and_validate_product_csv, validate_password_strength

BASE_DIR = Path(__file__).resolve().parent.parent

SEED_USERS = [
    ("cashier", "SEED_CASHIER_PASSWORD", "cashier", "Public"),
    ("manager", "SEED_MANAGER_PASSWORD", "manager", "Secret"),
    ("admin", "SEED_ADMIN_PASSWORD", "it_admin", "Confidential"),
]


def _get_seed_passwords() -> dict[str, str]:
    passwords: dict[str, str] = {}
    for username, env_var, _role, _clearance in SEED_USERS:
        raw_pw = os.environ.get(env_var, "")
        if not raw_pw:
            raise RuntimeError(
                f"Missing required seed password environment variable: {env_var} (for demo user '{username}')"
            )
        validate_password_strength(raw_pw)
        passwords[username] = raw_pw
    return passwords


def seed_into_app(app: Flask, with_demo_data: bool = False, quiet: bool = False) -> int:
    """Seed one demo user per role (from env vars) and optional synthetic demo records.

    Safe to call multiple times (idempotent). Must be called inside app.app_context()
    or creates its own app context. Returns number of newly created users.
    """
    passwords = _get_seed_passwords()
    created_users = 0

    def log(msg: str) -> None:
        if not quiet:
            print(msg)

    with app.app_context():
        users_by_name: dict[str, User] = {}
        for username, _env_var, role, clearance in SEED_USERS:
            existing = User.query.filter_by(username=username).first()
            if existing is not None:
                users_by_name[username] = existing
                log(f"User '{username}' already exists; skipping.")
                continue
            user = User(
                username=username,
                password_hash=hash_password(passwords[username]),
                role=role,
                clearance=clearance,
            )
            db.session.add(user)
            db.session.flush()
            users_by_name[username] = user
            append_audit(
                "user_seeded",
                target=f"user:{username}",
                detail=f"Seeded demo user role={role}, clearance={clearance}",
                username="seed_script",
                ip="127.0.0.1",
            )
            created_users += 1
            log(f"Created user '{username}' (role={role}, clearance={clearance}).")

        if with_demo_data:
            # 1. 100 demo products from data/demo_products.csv
            csv_path = BASE_DIR / "data" / "demo_products.csv"
            if Product.query.count() == 0 and csv_path.is_file():
                valid_rows, _ = parse_and_validate_product_csv(
                    csv_path.read_bytes(),
                    max_size=app.config["MAX_CSV_SIZE"],
                )
                for row in valid_rows:
                    db.session.add(
                        Product(
                            sku=row["sku"],
                            name=row["name"],
                            price=row["price"],
                            stock=row["stock"],
                        )
                    )
                db.session.flush()
                append_audit(
                    "demo_products_seeded",
                    target="products:demo",
                    detail=f"Seeded {len(valid_rows)} demo products",
                    username="seed_script",
                    ip="127.0.0.1",
                )
                log(f"Seeded {len(valid_rows)} demo products.")

            # 2. Encrypted demo customers (AES-256-GCM)
            if Customer.query.count() == 0:
                data_key = app.config["DATA_ENCRYPTION_KEY"]
                demo_customers = [
                    ("Sana Tariq", "03001234567", "People's Colony, Faisalabad"),
                    ("Bilal Ahmed", "03219876543", "Model Town Block C, Lahore"),
                    ("Ayesha Siddiqui", "03335554411", "Sector F-10/3, Islamabad"),
                    ("Usman Raza", "03457778899", "Clifton Block 5, Karachi"),
                    ("Hina Farooq", "03126665544", "University Town, Peshawar"),
                ]
                for name, phone, address in demo_customers:
                    db.session.add(
                        Customer(
                            name=name,
                            phone_enc=encrypt_field(phone, data_key),
                            address_enc=encrypt_field(address, data_key),
                        )
                    )
                db.session.flush()
                append_audit(
                    "demo_customers_seeded",
                    target="customers:demo",
                    detail=f"Seeded {len(demo_customers)} encrypted demo customers",
                    username="seed_script",
                    ip="127.0.0.1",
                )
                log(f"Seeded {len(demo_customers)} synthetic customers.")

            # 3. Synthetic suppliers with RSA-2048 public keys
            if Supplier.query.count() == 0:
                demo_pub_path = BASE_DIR / "data" / "demo_supplier_public.pem"
                if demo_pub_path.is_file():
                    chenab_pem = demo_pub_path.read_text(encoding="utf-8")
                else:
                    chenab_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
                    chenab_pem = chenab_key.public_key().public_bytes(
                        encoding=serialization.Encoding.PEM,
                        format=serialization.PublicFormat.SubjectPublicKeyInfo,
                    ).decode("ascii")

                indus_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
                indus_pem = indus_key.public_key().public_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PublicFormat.SubjectPublicKeyInfo,
                ).decode("ascii")

                db.session.add_all(
                    [
                        Supplier(name="Chenab Traders", public_key_pem=chenab_pem),
                        Supplier(name="Indus Wholesale Mart", public_key_pem=indus_pem),
                    ]
                )
                db.session.flush()
                append_audit(
                    "demo_suppliers_seeded",
                    target="suppliers:demo",
                    detail="Seeded 2 demo suppliers with RSA-2048 public keys",
                    username="seed_script",
                    ip="127.0.0.1",
                )
                log("Seeded 2 synthetic suppliers.")

            # 4. Synthetic bills (normal, >20% discount alert, and voided bill alert)
            cashier = users_by_name["cashier"]
            manager = users_by_name["manager"]
            if Bill.query.count() == 0 and Product.query.count() >= 3 and Customer.query.count() >= 2:
                p1 = Product.query.filter_by(sku="HM-001").first() or Product.query.first()
                p2 = Product.query.filter_by(sku="HM-002").first() or Product.query.offset(1).first()
                p3 = Product.query.filter_by(sku="HM-005").first() or Product.query.offset(2).first()
                customers = Customer.query.order_by(Customer.id.asc()).all()

                # Bill 1: paid, 5% discount
                b1_sub = round(p1.price * 2 + p2.price * 3, 2)
                b1_tot = round(b1_sub * 0.95, 2)
                p1.stock = max(0, p1.stock - 2)
                p2.stock = max(0, p2.stock - 3)
                b1 = Bill(
                    customer_id=customers[0].id,
                    cashier_id=cashier.id,
                    discount_percent=5.0,
                    subtotal=b1_sub,
                    total=b1_tot,
                    status="paid",
                    items=[
                        BillItem(
                            product_id=p1.id,
                            sku=p1.sku,
                            product_name=p1.name,
                            unit_price=p1.price,
                            qty=2,
                            line_total=round(p1.price * 2, 2),
                        ),
                        BillItem(
                            product_id=p2.id,
                            sku=p2.sku,
                            product_name=p2.name,
                            unit_price=p2.price,
                            qty=3,
                            line_total=round(p2.price * 3, 2),
                        ),
                    ],
                )
                db.session.add(b1)
                db.session.flush()
                append_audit(
                    "bill_created",
                    target=f"bill:{b1.id}",
                    detail=f"Seeded demo bill total={b1.total}",
                    username=cashier.username,
                    ip="127.0.0.1",
                )

                # Bill 2: paid, 25% discount (>20% alert)
                b2_sub = round(p3.price * 2, 2)
                b2_tot = round(b2_sub * 0.75, 2)
                p3.stock = max(0, p3.stock - 2)
                b2 = Bill(
                    customer_id=customers[1].id,
                    cashier_id=cashier.id,
                    discount_percent=25.0,
                    subtotal=b2_sub,
                    total=b2_tot,
                    status="paid",
                    items=[
                        BillItem(
                            product_id=p3.id,
                            sku=p3.sku,
                            product_name=p3.name,
                            unit_price=p3.price,
                            qty=2,
                            line_total=b2_sub,
                        )
                    ],
                )
                db.session.add(b2)
                db.session.flush()
                db.session.add(
                    SecurityAlert(
                        time=utc_iso(),
                        type="large_discount",
                        severity="medium",
                        ip="127.0.0.1",
                        username=cashier.username,
                        detail=f"Bill #{b2.id} created with 25.0% discount (> 20%)",
                    )
                )
                append_audit(
                    "bill_created",
                    target=f"bill:{b2.id}",
                    detail=f"Seeded high-discount demo bill total={b2.total}",
                    username=cashier.username,
                    ip="127.0.0.1",
                )

                # Bill 3: voided bill with reason + alert
                b3_sub = round(p2.price * 1, 2)
                b3 = Bill(
                    customer_id=customers[0].id,
                    cashier_id=cashier.id,
                    discount_percent=0.0,
                    subtotal=b3_sub,
                    total=b3_sub,
                    status="void",
                    void_reason="Customer returned damaged seal",
                    voided_by=manager.id,
                    voided_at=utc_iso(),
                    items=[
                        BillItem(
                            product_id=p2.id,
                            sku=p2.sku,
                            product_name=p2.name,
                            unit_price=p2.price,
                            qty=1,
                            line_total=b3_sub,
                        )
                    ],
                )
                db.session.add(b3)
                db.session.flush()
                db.session.add(
                    SecurityAlert(
                        time=utc_iso(),
                        type="bill_voided",
                        severity="high",
                        ip="127.0.0.1",
                        username=manager.username,
                        detail=f"Bill #{b3.id} voided by {manager.username}: Customer returned damaged seal",
                    )
                )
                append_audit(
                    "bill_voided",
                    target=f"bill:{b3.id}",
                    detail="reason=Customer returned damaged seal",
                    username=manager.username,
                    ip="127.0.0.1",
                )
                log("Seeded 3 synthetic bills.")

            # 5. Synthetic signed purchase orders (RSA-PSS SHA-256)
            if PurchaseOrder.query.count() == 0 and Supplier.query.count() >= 1 and Product.query.count() >= 2:
                suppliers = Supplier.query.order_by(Supplier.id.asc()).all()
                products = Product.query.order_by(Product.id.asc()).limit(2).all()
                for sup, prod, qty in zip(suppliers, products, (25, 15)):
                    created_at = utc_iso()
                    items = [{"product_id": prod.id, "sku": prod.sku, "name": prod.name, "qty": qty}]
                    po = PurchaseOrder(
                        supplier_id=sup.id,
                        created_by=manager.id,
                        items_json=json.dumps(items),
                        payload_json="{}",
                        signature="pending",
                        created_at=created_at,
                    )
                    db.session.add(po)
                    db.session.flush()
                    payload = {
                        "order_id": po.id,
                        "supplier_id": sup.id,
                        "created_at": created_at,
                        "items": items,
                    }
                    po.payload_json = json.dumps(payload, sort_keys=True)
                    po.signature = sign_rsa_pss(canonical_json_bytes(payload), app.config["ORDER_PRIVATE_KEY"])
                    append_audit(
                        "order_created",
                        target=f"order:{po.id}",
                        detail=f"Seeded signed purchase order for supplier_id={sup.id}",
                        username=manager.username,
                        ip="127.0.0.1",
                    )
                log("Seeded signed synthetic purchase orders.")

            # 6. Synthetic documents across all 3 clearance levels
            if Document.query.count() == 0:
                upload_dir = Path(app.config["UPLOAD_DIR"]).resolve()
                upload_dir.mkdir(parents=True, exist_ok=True)
                sample_docs = [
                    (
                        "invoice-104.txt",
                        "Public",
                        b"HomeMart Receipt Summary\nInvoice #104\nStatus: Paid\n",
                    ),
                    (
                        "supplier-cost-sheet.csv",
                        "Confidential",
                        b"sku,wholesale_cost,margin_pct\nHM-001,1520.00,17.8\nHM-002,495.00,16.1\n",
                    ),
                    (
                        "staff-payroll-summary.txt",
                        "Secret",
                        b"CONFIDENTIAL PAYROLL DEMO\nStore Manager: Demo Tier A\nCashier Shift Lead: Demo Tier B\n",
                    ),
                ]
                for fname, level, raw in sample_docs:
                    ext = Path(fname).suffix
                    stored_name = f"{uuid.uuid4().hex}{ext}"
                    (upload_dir / stored_name).write_bytes(raw)
                    doc = Document(
                        filename=fname,
                        stored_name=stored_name,
                        level=level,
                        sha256=sha256_hex(raw),
                        size_bytes=len(raw),
                        uploaded_by=manager.id,
                    )
                    db.session.add(doc)
                    db.session.flush()
                    append_audit(
                        "document_uploaded",
                        target=f"document:{doc.id}",
                        detail=f"Seeded demo document {fname} (level={level})",
                        username=manager.username,
                        ip="127.0.0.1",
                    )
                log("Seeded 3 clearance-tiered synthetic documents.")

            # 7. Synthetic blocked IPs & security alerts (RFC-5737 documentation IPs)
            if BlockedIP.query.count() == 0:
                blocked_samples = [
                    ("203.0.113.9", "Repeated failed login attempts (demo)"),
                    ("198.51.100.24", "Automated SQL injection probe (demo)"),
                ]
                for ip_addr, reason in blocked_samples:
                    db.session.add(
                        BlockedIP(
                            ip=ip_addr,
                            reason=reason,
                            created_by=users_by_name["admin"].username,
                        )
                    )
                    append_audit(
                        "ip_blocked",
                        target=f"ip:{ip_addr}",
                        detail=f"reason={reason}",
                        username=users_by_name["admin"].username,
                        ip="127.0.0.1",
                    )
                log("Seeded synthetic blocked IPs.")

            if SecurityAlert.query.filter_by(type="failed_login").count() == 0:
                demo_alerts = [
                    (
                        "failed_login",
                        "high",
                        "203.0.113.9",
                        "admin",
                        "5 failed login attempts detected from demo threat IP",
                    ),
                    (
                        "filtered_request",
                        "high",
                        "198.51.100.24",
                        "anonymous",
                        "Blocked SQL injection payload on /api/auth/login",
                    ),
                    (
                        "forbidden_access",
                        "medium",
                        "192.0.2.15",
                        "cashier",
                        "Role 'cashier' attempted unauthorized access to /api/audit",
                    ),
                    (
                        "rate_limit",
                        "medium",
                        "198.51.100.77",
                        "anonymous",
                        "Authentication rate limit exceeded (demo event)",
                    ),
                ]
                for a_type, sev, a_ip, a_user, a_detail in demo_alerts:
                    db.session.add(
                        SecurityAlert(
                            time=utc_iso(),
                            type=a_type,
                            severity=sev,
                            ip=a_ip,
                            username=a_user,
                            detail=a_detail,
                        )
                    )
                log("Seeded synthetic security alerts.")

        db.session.commit()
    return created_users
