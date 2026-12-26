"""Encrypting secrets at rest (e.g. each company's OIDC client secret).

Fernet (AES-128-CBC + HMAC) with a key derived from the server secret. In production this
should become envelope encryption with AWS KMS in ca-central-1 (see infra notes); keeping
encrypt/decrypt behind these two functions means only this file changes when it does.
"""

import base64
import hashlib

from cryptography.fernet import Fernet

from app.core.config import get_settings


def _fernet() -> Fernet:
    digest = hashlib.sha256(b"tessera-fernet:" + get_settings().secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt(token: str) -> str:
    return _fernet().decrypt(token.encode()).decode()
