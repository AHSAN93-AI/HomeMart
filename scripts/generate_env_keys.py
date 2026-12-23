"""Generate fresh cryptographic keys for .env configuration."""

from __future__ import annotations

import base64
import secrets

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


def main() -> None:
    secret_key = secrets.token_urlsafe(48)
    data_key = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    backup_key = base64.b64encode(secrets.token_bytes(32)).decode("ascii")

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    pem_b64 = base64.b64encode(pem_bytes).decode("ascii")

    print("# Paste these freshly generated values into your .env file:")
    print(f"SECRET_KEY={secret_key}")
    print(f"DATA_ENCRYPTION_KEY={data_key}")
    print(f"BACKUP_ENCRYPTION_KEY={backup_key}")
    print(f"ORDER_SIGNING_PRIVATE_KEY_PEM={pem_b64}")


if __name__ == "__main__":
    main()
