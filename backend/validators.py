"""Input validation, CSV parsing with formula-injection neutralization, and upload safety."""

from __future__ import annotations

import csv
import io
import math
import os
import re
from pathlib import Path
from typing import Any

from werkzeug.utils import secure_filename

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")
SKU_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
ALLOWED_DOCUMENT_EXTENSIONS = {
    ".pdf",
    ".txt",
    ".csv",
    ".json",
    ".png",
    ".jpg",
    ".jpeg",
    ".xlsx",
    ".docx",
}
EXPECTED_CSV_HEADERS = ["sku", "name", "price", "stock"]


def require_non_empty_str(value: Any, field_name: str, max_len: int = 500) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} is required")
    if len(cleaned) > max_len:
        raise ValueError(f"{field_name} exceeds maximum length of {max_len}")
    return cleaned


def validate_username(username: Any) -> str:
    if not isinstance(username, str) or not USERNAME_RE.match(username.strip()):
        raise ValueError("Username must be 3-64 characters (letters, digits, _, ., -)")
    return username.strip()


def validate_password_strength(password: Any) -> str:
    if not isinstance(password, str) or len(password) < 8 or len(password) > 128:
        raise ValueError("Password must be between 8 and 128 characters")
    has_letter = any(c.isalpha() for c in password)
    has_digit_or_sym = any(c.isdigit() or not c.isalnum() for c in password)
    if not (has_letter and has_digit_or_sym):
        raise ValueError("Password must include letters and at least one number or symbol")
    return password


def validate_positive_price(value: Any, field_name: str = "price") -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a number")
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} is not a valid number") from exc
    if not math.isfinite(num) or num <= 0 or num > 10_000_000:
        raise ValueError(f"{field_name} must be between 0.01 and 10,000,000")
    return round(num, 2)


def validate_non_negative_int(value: Any, field_name: str = "stock", max_val: int = 1_000_000) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be an integer")
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError(f"{field_name} must be a whole number")
        num = int(value)
    elif isinstance(value, int):
        num = value
    elif isinstance(value, str):
        raw = value.strip()
        if not re.fullmatch(r"[+-]?\d+", raw):
            raise ValueError(f"{field_name} must be a whole number")
        num = int(raw)
    else:
        raise ValueError(f"{field_name} must be an integer")

    if num < 0 or num > max_val:
        raise ValueError(f"{field_name} must be between 0 and {max_val}")
    return num


def validate_positive_int(value: Any, field_name: str = "qty", max_val: int = 1_000_000) -> int:
    num = validate_non_negative_int(value, field_name=field_name, max_val=max_val)
    if num < 1:
        raise ValueError(f"{field_name} must be at least 1")
    return num


def neutralize_csv_formula(value: str) -> str:
    """Neutralize spreadsheet formula injection by prefixing dangerous leading characters."""
    if not value:
        return value
    stripped = value.lstrip(" ")
    if value.startswith(CSV_FORMULA_PREFIXES) or stripped.startswith(("=", "+", "-", "@")):
        return f"'{value}"
    return value


def parse_and_validate_product_csv(raw_bytes: bytes, max_size: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate CSV headers, types, and ranges, and neutralize formula injection.

    Raises ValueError if file-level checks (size, encoding, headers) fail.
    Returns (valid_rows, rejected_rows).
    """
    if not raw_bytes:
        raise ValueError("CSV file is empty")
    if len(raw_bytes) > max_size:
        raise ValueError(f"CSV file exceeds maximum size of {max_size} bytes")

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("CSV file must be valid UTF-8") from exc

    reader = csv.reader(io.StringIO(text))
    try:
        raw_headers = next(reader)
    except StopIteration as exc:
        raise ValueError("CSV file is missing header row") from exc

    headers = [h.strip().lower() for h in raw_headers]
    if headers != EXPECTED_CSV_HEADERS:
        raise ValueError("Invalid CSV headers. Expected: sku,name,price,stock")

    valid_rows: list[dict[str, Any]] = []
    rejected_rows: list[dict[str, Any]] = []
    max_rows = 5000

    for row_num, row in enumerate(reader, start=2):
        if row_num - 1 > max_rows:
            raise ValueError(f"CSV exceeds maximum of {max_rows} rows")
        if not row or all(not cell.strip() for cell in row):
            continue
        if len(row) != 4:
            rejected_rows.append({"row": row_num, "reason": "Expected exactly 4 columns"})
            continue

        raw_sku, raw_name, raw_price, raw_stock = [c.strip() for c in row]

        if not raw_sku or len(raw_sku) > 64:
            rejected_rows.append({"row": row_num, "reason": "Invalid SKU length"})
            continue
        safe_sku = neutralize_csv_formula(raw_sku)
        if safe_sku == raw_sku and not SKU_RE.match(raw_sku):
            rejected_rows.append({"row": row_num, "reason": "SKU contains unsupported characters"})
            continue

        if not raw_name or len(raw_name) > 200:
            rejected_rows.append({"row": row_num, "reason": "Invalid product name"})
            continue
        safe_name = neutralize_csv_formula(raw_name)

        try:
            price = validate_positive_price(raw_price, "Price")
        except ValueError as exc:
            rejected_rows.append({"row": row_num, "reason": str(exc)})
            continue

        try:
            stock = validate_non_negative_int(raw_stock, "Stock")
        except ValueError as exc:
            rejected_rows.append({"row": row_num, "reason": str(exc)})
            continue

        valid_rows.append(
            {
                "row": row_num,
                "sku": safe_sku,
                "name": safe_name,
                "price": price,
                "stock": stock,
            }
        )

    return valid_rows, rejected_rows


def validate_safe_document_filename(raw_filename: str | None) -> str:
    """Validate and sanitize uploaded document filename and check allowlisted extensions."""
    if not raw_filename or not isinstance(raw_filename, str):
        raise ValueError("Filename is required")
    if "\x00" in raw_filename or ".." in raw_filename or "/" in raw_filename or "\\" in raw_filename:
        raise ValueError("Unsafe filename detected")

    ext_before = Path(raw_filename.strip()).suffix.lower()
    if ext_before not in ALLOWED_DOCUMENT_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_DOCUMENT_EXTENSIONS))
        raise ValueError(f"Unsupported file type. Allowed extensions: {allowed}")

    safe_name = secure_filename(os.path.basename(raw_filename.strip()))
    if not safe_name:
        raise ValueError("Invalid filename")

    ext_after = Path(safe_name).suffix.lower()
    if ext_after != ext_before or ext_after not in ALLOWED_DOCUMENT_EXTENSIONS:
        raise ValueError("Filename failed sanitization")

    return safe_name[:200]
