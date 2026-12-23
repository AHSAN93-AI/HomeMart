"""Generate a demo supplier RSA-2048 key pair and sign a sample price list CSV (RSA-PSS SHA-256, base64)."""

from __future__ import annotations

import argparse
import base64
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

SAMPLE_PRICE_LIST = """sku,name,price,stock
HM-001,Basmati Rice 5kg,1920.00,55
HM-002,Cooking Oil 1L,610.00,80
HM-003,Whole Wheat Flour 10kg,1490.00,40
HM-004,Refined Sugar 2kg,335.00,90
HM-005,Black Tea Loose 450g,890.00,45
HM-011,Dishwashing Liquid 750ml,360.00,70
HM-012,Laundry Detergent 2kg,1150.00,60
HM-021,LED Bulb 12W Warm White,440.00,120
"""


def generate_keypair(priv_path: Path, pub_path: Path) -> rsa.RSAPrivateKey:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    pub_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    priv_path.write_bytes(priv_pem)
    pub_path.write_bytes(pub_pem)
    return private_key


def sign_csv(csv_path: Path, private_key: rsa.RSAPrivateKey, sig_path: Path) -> None:
    csv_bytes = csv_path.read_bytes()
    signature = private_key.sign(
        csv_bytes,
        padding.PSS(
            mgf=padding.MGF1(hashes.SHA256()),
            salt_length=padding.PSS.MAX_LENGTH,
        ),
        hashes.SHA256(),
    )
    sig_path.write_text(base64.b64encode(signature).decode("ascii") + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create demo supplier RSA key pair and sign price list CSV.")
    parser.add_argument("--csv", type=Path, default=DATA_DIR / "demo_supplier_price_list.csv")
    parser.add_argument("--priv", type=Path, default=DATA_DIR / "demo_supplier_private.pem")
    parser.add_argument("--pub", type=Path, default=DATA_DIR / "demo_supplier_public.pem")
    parser.add_argument("--sig", type=Path, default=DATA_DIR / "demo_supplier_price_list.sig")
    args = parser.parse_args()

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not args.csv.exists():
        args.csv.write_text(SAMPLE_PRICE_LIST, encoding="utf-8", newline="\n")

    priv_key = generate_keypair(args.priv, args.pub)
    sign_csv(args.csv, priv_key, args.sig)
    print(f"Generated supplier public key:  {args.pub}")
    print(f"Generated supplier private key: {args.priv} (demo only, gitignored)")
    print(f"Signed price list CSV:          {args.csv}")
    print(f"Wrote base64 RSA-PSS signature: {args.sig}")


if __name__ == "__main__":
    main()
