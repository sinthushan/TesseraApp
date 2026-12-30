"""SSO client secrets: KMS envelope encryption in production, Fernet locally."""

import os

import pytest
from cryptography.exceptions import InvalidTag

from app.core import crypto
from app.core.config import Settings, get_settings


class InvalidCiphertextError(Exception):
    """What AWS KMS raises when the encryption context doesn't match."""


class FakeKMS:
    """Behaves like KMS where it matters: a data key only unwraps with the exact context
    it was created under, and the master key never leaves the service."""

    def __init__(self):
        self._wrapped: dict[bytes, tuple[bytes, dict]] = {}
        self.calls: list[str] = []

    def generate_data_key(self, *, KeyId, KeySpec, EncryptionContext):  # noqa: N803
        assert KeySpec == "AES_256" and KeyId == "alias/tessera-secrets"
        self.calls.append("generate")
        key, blob = os.urandom(32), os.urandom(48)
        self._wrapped[blob] = (key, dict(EncryptionContext))
        return {"Plaintext": key, "CiphertextBlob": blob}

    def decrypt(self, *, CiphertextBlob, EncryptionContext):  # noqa: N803
        self.calls.append("decrypt")
        key, context = self._wrapped[CiphertextBlob]
        if context != EncryptionContext:
            raise InvalidCiphertextError()
        return {"Plaintext": key}


@pytest.fixture
def kms(monkeypatch):
    fake = FakeKMS()
    monkeypatch.setenv("TESSERA_KMS_KEY_ID", "alias/tessera-secrets")
    monkeypatch.setattr(crypto, "_kms", lambda: fake)
    get_settings.cache_clear()
    yield fake
    monkeypatch.delenv("TESSERA_KMS_KEY_ID")
    get_settings.cache_clear()


COMPANY_A, COMPANY_B = "3f0c-company-a", "9a1d-company-b"


def test_kms_round_trip_never_stores_the_secret(kms):
    token = crypto.encrypt("s3cret-value", context=COMPANY_A)

    assert token.startswith(crypto.KMS_PREFIX)
    assert "s3cret" not in token
    assert crypto.decrypt(token, context=COMPANY_A) == "s3cret-value"
    assert kms.calls == ["generate", "decrypt"]


def test_each_value_gets_its_own_data_key(kms):
    first = crypto.encrypt("same", context=COMPANY_A)
    second = crypto.encrypt("same", context=COMPANY_A)
    assert first.split(":")[1] != second.split(":")[1]


def test_secret_copied_to_another_company_cannot_be_decrypted(kms):
    token = crypto.encrypt("s3cret-value", context=COMPANY_A)
    with pytest.raises(InvalidCiphertextError):
        crypto.decrypt(token, context=COMPANY_B)


def test_tampered_value_is_rejected(kms):
    token = crypto.encrypt("s3cret-value", context=COMPANY_A)
    prefix, wrapped, sealed = token.split(":")
    flipped = sealed[:-4] + ("AAAA" if sealed[-4:] != "AAAA" else "BBBB")
    with pytest.raises(InvalidTag):
        crypto.decrypt(f"{prefix}:{wrapped}:{flipped}", context=COMPANY_A)


def test_rotating_the_app_secret_keeps_kms_secrets_readable(kms, monkeypatch):
    token = crypto.encrypt("s3cret-value", context=COMPANY_A)

    monkeypatch.setenv("TESSERA_SECRET_KEY", "a-brand-new-app-secret")
    get_settings.cache_clear()

    assert crypto.decrypt(token, context=COMPANY_A) == "s3cret-value"


def test_values_saved_before_kms_still_decrypt(monkeypatch):
    local_token = crypto.encrypt("old-secret", context=COMPANY_A)  # no KMS configured
    assert not local_token.startswith(crypto.KMS_PREFIX)

    fake = FakeKMS()
    monkeypatch.setenv("TESSERA_KMS_KEY_ID", "alias/tessera-secrets")
    monkeypatch.setattr(crypto, "_kms", lambda: fake)
    get_settings.cache_clear()
    try:
        assert crypto.decrypt(local_token, context=COMPANY_A) == "old-secret"
        assert fake.calls == []  # local values never touch KMS
    finally:
        monkeypatch.delenv("TESSERA_KMS_KEY_ID")
        get_settings.cache_clear()


def test_production_refuses_to_start_without_kms():
    def production(kms_key_id: str) -> Settings:
        return Settings(
            environment="production",
            secret_key="x" * 40,
            secure_cookies=True,
            kms_key_id=kms_key_id,
            storage_backend="s3",
            s3_bucket="tessera-files-ca",
        )

    with pytest.raises(ValueError, match="TESSERA_KMS_KEY_ID"):
        production("")
    assert production("alias/tessera-secrets").kms_key_id


def test_production_refuses_local_file_storage():
    with pytest.raises(ValueError, match="TESSERA_STORAGE_BACKEND"):
        Settings(environment="production", secret_key="x" * 40, secure_cookies=True,
                 kms_key_id="alias/k", storage_backend="local")


@pytest.mark.parametrize("placeholder", ["unset", " UNSET "])
def test_a_placeholder_secret_reads_as_not_configured(placeholder):
    """Secrets Manager can't store "", so secrets not set up yet hold "unset" (docs/pilot.md)."""
    s = Settings(
        stripe_secret_key=placeholder,
        stripe_webhook_secret=placeholder,
        smtp_username=placeholder,
        smtp_password=placeholder,
    )
    assert (s.stripe_secret_key, s.stripe_webhook_secret) == ("", "")
    assert not s.smtp_username and not s.smtp_password  # so email.py won't try to log in
    assert Settings(stripe_secret_key="sk_live_real").stripe_secret_key == "sk_live_real"


def test_calls_match_the_real_kms_api(monkeypatch):
    """botocore's Stubber validates every call against AWS's KMS API model (no network)."""
    import boto3
    from botocore.stub import Stubber

    client = boto3.client(
        "kms", region_name="ca-central-1", aws_access_key_id="x", aws_secret_access_key="x"
    )
    key, blob = os.urandom(32), os.urandom(48)
    context = {"tessera": COMPANY_A}
    with Stubber(client) as stub:
        stub.add_response(
            "generate_data_key",
            {"Plaintext": key, "CiphertextBlob": blob, "KeyId": "k"},
            {"KeyId": "alias/tessera-secrets", "KeySpec": "AES_256", "EncryptionContext": context},
        )
        stub.add_response(
            "decrypt",
            {"Plaintext": key, "KeyId": "k"},
            {"CiphertextBlob": blob, "EncryptionContext": context},
        )
        monkeypatch.setenv("TESSERA_KMS_KEY_ID", "alias/tessera-secrets")
        monkeypatch.setattr(crypto, "_kms", lambda: client)
        get_settings.cache_clear()
        try:
            token = crypto.encrypt("s3cret-value", context=COMPANY_A)
            assert crypto.decrypt(token, context=COMPANY_A) == "s3cret-value"
        finally:
            monkeypatch.delenv("TESSERA_KMS_KEY_ID")
            get_settings.cache_clear()
        stub.assert_no_pending_responses()
