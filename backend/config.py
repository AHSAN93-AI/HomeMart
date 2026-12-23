"""Application configuration loaded exclusively from environment variables."""

from __future__ import annotations

import base64
import binascii
import os
from datetime import timedelta
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent


def _parse_bool(value: str | bool | None, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def parse_aes_key(raw: str | bytes | None, name: str) -> bytes:
    """Decode a 256-bit (32-byte) symmetric key from hex or base64."""
    if not raw:
        raise RuntimeError(f"Missing required environment variable: {name}")
    if isinstance(raw, bytes):
        key = raw
    else:
        text = raw.strip()
        # Try 64-char hex first, then standard/urlsafe base64.
        if len(text) == 64:
            try:
                key = bytes.fromhex(text)
            except ValueError as exc:
                raise RuntimeError(f"Invalid hex key in {name}") from exc
        else:
            try:
                key = base64.b64decode(text, validate=True)
            except (binascii.Error, ValueError):
                try:
                    padded = text + "=" * (-len(text) % 4)
                    key = base64.urlsafe_b64decode(padded)
                except (binascii.Error, ValueError) as exc:
                    raise RuntimeError(f"Invalid base64/hex key in {name}") from exc
    if len(key) != 32:
        raise RuntimeError(f"{name} must decode to exactly 32 bytes (256 bits), got {len(key)}")
    return key


def parse_rsa_private_key(raw: str | None, path_env: str | None = None) -> rsa.RSAPrivateKey:
    """Load an RSA private key (>= 2048 bits) from PEM text, base64 PEM, or a file path."""
    pem_text = (raw or "").strip()
    if not pem_text and path_env:
        key_path = Path(path_env)
        if not key_path.is_absolute():
            key_path = BASE_DIR / key_path
        if not key_path.is_file():
            raise RuntimeError(f"RSA key file not found at ORDER_SIGNING_PRIVATE_KEY_PATH: {key_path}")
        pem_text = key_path.read_text(encoding="utf-8").strip()

    if not pem_text:
        raise RuntimeError(
            "Missing required environment variable: ORDER_SIGNING_PRIVATE_KEY_PEM "
            "(or ORDER_SIGNING_PRIVATE_KEY_PATH)"
        )

    if "\\n" in pem_text and "-----BEGIN" in pem_text:
        pem_text = pem_text.replace("\\n", "\n")

    if "-----BEGIN" not in pem_text:
        try:
            pem_text = base64.b64decode(pem_text, validate=True).decode("utf-8")
        except Exception as exc:
            raise RuntimeError("Invalid ORDER_SIGNING_PRIVATE_KEY_PEM format") from exc

    try:
        key = load_pem_private_key(pem_text.encode("utf-8"), password=None)
    except Exception as exc:
        raise RuntimeError("Failed to parse RSA private key from environment") from exc

    if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 2048:
        raise RuntimeError("ORDER_SIGNING_PRIVATE_KEY_PEM must be an RSA key of at least 2048 bits")
    return key


def load_config(overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build Flask configuration dictionary from environment variables and optional test overrides."""
    overrides = dict(overrides or {})
    if not overrides.get("SKIP_DOTENV"):
        env_path = BASE_DIR / ".env"
        if env_path.is_file():
            load_dotenv(env_path, override=False)

    def get_val(key: str, default: Any = None) -> Any:
        if key in overrides:
            return overrides[key]
        return os.environ.get(key, default)

    app_env = str(get_val("APP_ENV", "production")).strip().lower()
    testing = _parse_bool(overrides.get("TESTING", False))
    local_http = _parse_bool(get_val("LOCAL_HTTP", "0"), default=False)
    requested_debug = _parse_bool(get_val("FLASK_DEBUG", "0"), default=False)
    # Never allow debug mode in production.
    debug = bool(requested_debug and app_env == "development" and not testing)

    secret_key = get_val("SECRET_KEY")
    if not secret_key or len(str(secret_key)) < 16:
        raise RuntimeError("Missing or weak SECRET_KEY environment variable (minimum 16 chars)")

    data_key = parse_aes_key(get_val("DATA_ENCRYPTION_KEY"), "DATA_ENCRYPTION_KEY")
    backup_key = parse_aes_key(get_val("BACKUP_ENCRYPTION_KEY"), "BACKUP_ENCRYPTION_KEY")
    order_private_key = (
        overrides["ORDER_PRIVATE_KEY_OBJ"]
        if "ORDER_PRIVATE_KEY_OBJ" in overrides
        else parse_rsa_private_key(
            get_val("ORDER_SIGNING_PRIVATE_KEY_PEM"),
            get_val("ORDER_SIGNING_PRIVATE_KEY_PATH"),
        )
    )

    is_vercel = _parse_bool(os.environ.get("VERCEL"), default=False)
    default_instance = "/tmp/homemart_instance" if is_vercel else str(BASE_DIR / "instance")
    default_upload = "/tmp/homemart_uploads" if is_vercel else str(BASE_DIR / "uploads")

    instance_dir = Path(get_val("INSTANCE_DIR", default_instance))
    upload_dir = Path(get_val("UPLOAD_DIR", default_upload))
    instance_dir.mkdir(parents=True, exist_ok=True)
    upload_dir.mkdir(parents=True, exist_ok=True)

    db_url = get_val("SQLALCHEMY_DATABASE_URI") or get_val("DATABASE_URL")
    if not db_url:
        db_url = f"sqlite:///{(instance_dir / 'homemart.db').as_posix()}"

    secure_cookie = not (local_http or testing)
    if "SESSION_COOKIE_SECURE" in overrides:
        secure_cookie = bool(overrides["SESSION_COOKIE_SECURE"])

    cfg: dict[str, Any] = {
        "APP_ENV": app_env,
        "TESTING": testing,
        "DEBUG": debug,
        "LOCAL_HTTP": local_http,
        "SECRET_KEY": secret_key,
        "DATA_ENCRYPTION_KEY": data_key,
        "BACKUP_ENCRYPTION_KEY": backup_key,
        "ORDER_PRIVATE_KEY": order_private_key,
        "ORDER_PUBLIC_KEY": order_private_key.public_key(),
        "INSTANCE_DIR": str(instance_dir),
        "UPLOAD_DIR": str(upload_dir),
        "SQLALCHEMY_DATABASE_URI": db_url,
        "SQLALCHEMY_TRACK_MODIFICATIONS": False,
        "SQLALCHEMY_ENGINE_OPTIONS": {
            "connect_args": {"check_same_thread": False, "timeout": 15}
            if db_url.startswith("sqlite")
            else {}
        },
        "SESSION_COOKIE_NAME": "homemart_session",
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": secure_cookie,
        "PERMANENT_SESSION_LIFETIME": timedelta(minutes=30),
        "SESSION_REFRESH_EACH_REQUEST": True,
        "WTF_CSRF_ENABLED": True,
        "WTF_CSRF_HEADERS": ["X-CSRF-Token", "X-CSRFToken"],
        "WTF_CSRF_TIME_LIMIT": None,
        "WTF_CSRF_SSL_STRICT": False,
        "MAX_DOCUMENT_SIZE": int(get_val("MAX_DOCUMENT_SIZE", str(5 * 1024 * 1024))),
        "MAX_CSV_SIZE": int(get_val("MAX_CSV_SIZE", str(2 * 1024 * 1024))),
        "MAX_BACKUP_SIZE": int(get_val("MAX_BACKUP_SIZE", str(20 * 1024 * 1024))),
        "MAX_CONTENT_LENGTH": int(get_val("MAX_CONTENT_LENGTH", str(25 * 1024 * 1024))),
        "AUTH_RATE_LIMIT": int(get_val("AUTH_RATE_LIMIT", "15")),
        "API_RATE_LIMIT": int(get_val("API_RATE_LIMIT", "120")),
        "RATE_LIMIT_WINDOW_SECONDS": int(get_val("RATE_LIMIT_WINDOW_SECONDS", "60")),
        "LOGIN_MAX_FAILURES": int(get_val("LOGIN_MAX_FAILURES", "5")),
        "LOGIN_LOCK_MINUTES": int(get_val("LOGIN_LOCK_MINUTES", "15")),
        "IDLE_TIMEOUT_MINUTES": int(get_val("IDLE_TIMEOUT_MINUTES", "30")),
        "BEHIND_PROXY": _parse_bool(get_val("BEHIND_PROXY", "1" if is_vercel else "0"), default=is_vercel),
        "AUTO_SEED_DEMO": _parse_bool(get_val("AUTO_SEED_DEMO", "0"), default=False),
    }
    _handled_override_keys = {
        "SKIP_DOTENV",
        "ORDER_PRIVATE_KEY_OBJ",
        "ORDER_SIGNING_PRIVATE_KEY_PEM",
        "ORDER_SIGNING_PRIVATE_KEY_PATH",
        "DATA_ENCRYPTION_KEY",
        "BACKUP_ENCRYPTION_KEY",
        "LOCAL_HTTP",
        "FLASK_DEBUG",
        "BEHIND_PROXY",
    }
    for k, v in overrides.items():
        if k not in _handled_override_keys:
            cfg[k] = v
    return cfg
