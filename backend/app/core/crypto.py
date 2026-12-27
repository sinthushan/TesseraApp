"""Encrypting secrets at rest (each company's OIDC client secret).

Production: envelope encryption with AWS KMS in ca-central-1. Each value gets its own
AES-256 data key from KMS; the value is sealed locally with AES-GCM and stored next to the
KMS-wrapped data key. KMS never sees the secret, the master key never leaves KMS, and
rotating TESSERA_SECRET_KEY can't make stored secrets unreadable.

Every value is bound to a context (the company's id): KMS refuses to unwrap the data key
with any other context, so a secret copied into another company's row is useless there.

Local dev (no TESSERA_KMS_KEY_ID): Fernet with a key derived from the app secret. Those
values have no prefix, and still decrypt after KMS is turned on.
"""

import base64
import hashlib
import os
from functools import lru_cache
from typing import Any

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings

KMS_PREFIX = "kms1:"
_NONCE_BYTES = 12


def _fernet() -> Fernet:
    digest = hashlib.sha256(b"tessera-fernet:" + get_settings().secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


@lru_cache
def _kms() -> Any:
    import boto3  # only needed where KMS is configured

    return boto3.client("kms", region_name=get_settings().home_region)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode()


def encrypt(plaintext: str, *, context: str) -> str:
    key_id = get_settings().kms_key_id
    if not key_id:
        return _fernet().encrypt(plaintext.encode()).decode()

    data_key = _kms().generate_data_key(
        KeyId=key_id, KeySpec="AES_256", EncryptionContext={"tessera": context}
    )
    nonce = os.urandom(_NONCE_BYTES)
    sealed = AESGCM(data_key["Plaintext"]).encrypt(nonce, plaintext.encode(), context.encode())
    return f"{KMS_PREFIX}{_b64(data_key['CiphertextBlob'])}:{_b64(nonce + sealed)}"


def decrypt(token: str, *, context: str) -> str:
    if not token.startswith(KMS_PREFIX):
        return _fernet().decrypt(token.encode()).decode()  # local-dev value

    wrapped, sealed = (base64.urlsafe_b64decode(p) for p in token[len(KMS_PREFIX) :].split(":"))
    data_key = _kms().decrypt(CiphertextBlob=wrapped, EncryptionContext={"tessera": context})
    nonce, body = sealed[:_NONCE_BYTES], sealed[_NONCE_BYTES:]
    return AESGCM(data_key["Plaintext"]).decrypt(nonce, body, context.encode()).decode()
