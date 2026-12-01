"""Cryptography helpers: canonical JSON, at-rest encryption, Ed25519 notary signatures."""
import base64
import hashlib
import json

from cryptography.exceptions import InvalidSignature
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from django.conf import settings


def canonical(obj):
    """Deterministic JSON bytes (sorted keys, no whitespace, UTF-8) — the thing that gets hashed/signed."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode()


def _fernet():
    key = settings.DOCLINGO.get("ENCRYPTION_KEY")
    if not key:
        # derive a stable key from SECRET_KEY (set DOCLINGO_ENCRYPTION_KEY explicitly in production)
        key = base64.urlsafe_b64encode(hashlib.sha256(("doclingo-at-rest:" + settings.SECRET_KEY).encode()).digest())
    return Fernet(key)


MAGIC = b"DLENC1:"


def encrypt_bytes(data):
    return MAGIC + _fernet().encrypt(data)


def decrypt_bytes(data):
    if data.startswith(MAGIC):
        return _fernet().decrypt(data[len(MAGIC):])
    return data  # legacy / unencrypted


# ------------------------------------------------------------------ signatures
def generate_keypair():
    priv = Ed25519PrivateKey.generate()
    raw_pub = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    raw_priv = priv.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                  serialization.NoEncryption())
    return raw_priv, raw_pub


def fingerprint(raw_pub):
    return hashlib.sha256(raw_pub).hexdigest()[:32]


def ensure_notary_key(user):
    from ..models import NotaryKey
    existing = NotaryKey.objects.filter(user=user).first()
    if existing:
        return existing
    raw_priv, raw_pub = generate_keypair()
    return NotaryKey.objects.create(
        user=user, public_key=base64.b64encode(raw_pub).decode(),
        encrypted_private_key=encrypt_bytes(raw_priv).decode(), fingerprint=fingerprint(raw_pub),
    )


def sign(notary_key, message: bytes) -> str:
    raw_priv = decrypt_bytes(notary_key.encrypted_private_key.encode())
    return base64.b64encode(Ed25519PrivateKey.from_private_bytes(raw_priv).sign(message)).decode()


def verify(public_key_b64: str, message: bytes, signature_b64: str) -> bool:
    try:
        pub = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64))
        pub.verify(base64.b64decode(signature_b64), message)
        return True
    except (InvalidSignature, ValueError):
        return False
