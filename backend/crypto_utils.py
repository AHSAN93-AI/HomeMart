"""Cryptographic primitives: Argon2id, AES-256-GCM, RSA-PSS (SHA-256), and SHA-256."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
from typing import Any

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.serialization import load_pem_public_key

# Argon2id configuration following OWASP guidance.
_password_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)

# Pre-computed dummy Argon2id hash to equalize timing when a username does not exist.
_DUMMY_ARGON2_HASH = _password_hasher.hash("dummy-timing-equalizer-secret")

_FIELD_AAD = b"homemart:aes256gcm:field:v1"
_BACKUP_MAGIC = b"HMBAK1"
_BACKUP_AAD = b"homemart:aes256gcm:backup:v1"


def hash_password(password: str) -> str:
    """Hash a password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(password_hash: str | None, candidate: str) -> tuple[bool, bool]:
    """Verify candidate password against an Argon2id hash.

    Returns (is_valid, needs_rehash). Always executes Argon2id even for missing hashes.
    """
    target_hash = password_hash or _DUMMY_ARGON2_HASH
    try:
        valid = _password_hasher.verify(target_hash, candidate)
        if not password_hash:
            return False, False
        return valid, _password_hasher.check_needs_rehash(password_hash)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False, False


def encrypt_field(plaintext: str, key: bytes) -> str:
    """Encrypt a UTF-8 text field with AES-256-GCM and a fresh 96-bit nonce."""
    nonce = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), _FIELD_AAD)
    token = base64.b64encode(nonce + ciphertext).decode("ascii")
    return f"v1:{token}"


def decrypt_field(token: str, key: bytes) -> str:
    """Decrypt an AES-256-GCM encoded field token."""
    if not token or not token.startswith("v1:"):
        raise ValueError("Unsupported encrypted field format")
    raw = base64.b64decode(token[3:].encode("ascii"), validate=True)
    if len(raw) < 12 + 16:
        raise ValueError("Corrupted encrypted field payload")
    nonce, ciphertext = raw[:12], raw[12:]
    plaintext = AESGCM(key).decrypt(nonce, ciphertext, _FIELD_AAD)
    return plaintext.decode("utf-8")


def mask_phone(phone: str) -> str:
    """Mask phone number for API display while keeping prefix/suffix context."""
    cleaned = phone.strip()
    if len(cleaned) >= 7:
        return f"{cleaned[:4]}{'*' * (len(cleaned) - 7)}{cleaned[-3:]}"
    if len(cleaned) >= 4:
        return f"{'*' * (len(cleaned) - 2)}{cleaned[-2:]}"
    return "*" * len(cleaned)


def encrypt_backup_blob(payload: bytes, key: bytes) -> bytes:
    """Encrypt serialized backup bytes with AES-256-GCM."""
    nonce = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(nonce, payload, _BACKUP_AAD)
    return _BACKUP_MAGIC + nonce + ciphertext


def decrypt_backup_blob(blob: bytes, key: bytes) -> bytes:
    """Decrypt and authenticate an AES-256-GCM backup blob."""
    min_len = len(_BACKUP_MAGIC) + 12 + 16
    if not blob or len(blob) < min_len or not blob.startswith(_BACKUP_MAGIC):
        raise ValueError("Invalid backup file header")
    offset = len(_BACKUP_MAGIC)
    nonce = blob[offset : offset + 12]
    ciphertext = blob[offset + 12 :]
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, _BACKUP_AAD)
    except InvalidTag as exc:
        raise ValueError("Backup decryption failed: wrong key or tampered file") from exc


def canonical_json_bytes(obj: Any) -> bytes:
    """Serialize JSON deterministically for digital signatures and hash chains."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sign_rsa_pss(data: bytes, private_key: rsa.RSAPrivateKey) -> str:
    """Sign bytes with RSA-PSS + SHA-256 and return base64 signature."""
    sig = private_key.sign(
        data,
        padding.PSS(
            mgf=padding.MGF1(hashes.SHA256()),
            salt_length=padding.PSS.MAX_LENGTH,
        ),
        hashes.SHA256(),
    )
    return base64.b64encode(sig).decode("ascii")


def verify_rsa_pss(data: bytes, signature_b64: str, public_key: rsa.RSAPublicKey) -> bool:
    """Verify a base64 RSA-PSS + SHA-256 signature against data bytes."""
    if not signature_b64 or not isinstance(signature_b64, str):
        return False
    try:
        sig_bytes = base64.b64decode(signature_b64.strip().encode("ascii"), validate=True)
    except (binascii.Error, ValueError, UnicodeEncodeError):
        return False
    try:
        public_key.verify(
            sig_bytes,
            data,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.AUTO,
            ),
            hashes.SHA256(),
        )
        return True
    except InvalidSignature:
        return False


def load_rsa_public_key_pem(pem_text: str) -> rsa.RSAPublicKey:
    """Parse and validate an RSA public key PEM (>= 2048 bits)."""
    if not pem_text or not isinstance(pem_text, str):
        raise ValueError("Public key PEM is required")
    normalized = pem_text.strip()
    if "-----BEGIN PUBLIC KEY-----" not in normalized and "-----BEGIN RSA PUBLIC KEY-----" not in normalized:
        raise ValueError("Invalid PEM public key header")
    try:
        key = load_pem_public_key(normalized.encode("utf-8"))
    except Exception as exc:
        raise ValueError("Invalid PEM public key") from exc
    if not isinstance(key, rsa.RSAPublicKey):
        raise ValueError("Public key must be an RSA key")
    if key.key_size < 2048:
        raise ValueError("RSA public key must be at least 2048 bits")
    return key


def sha256_hex(data: bytes) -> str:
    """Compute lowercase hexadecimal SHA-256 digest."""
    return hashlib.sha256(data).hexdigest()
