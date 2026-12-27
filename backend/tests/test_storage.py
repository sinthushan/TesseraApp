"""Attachment byte storage: local directory and S3 (calls checked against AWS's API model)."""

import io

import pytest

from app.core.storage import LocalStorage, S3Storage


def test_local_round_trip(tmp_path):
    store = LocalStorage(tmp_path)
    data = b"x" * (3 * 1024 * 1024 + 5)  # several chunks

    store.put("tenant_acme/abc", io.BytesIO(data), "application/pdf")

    assert b"".join(store.open("tenant_acme/abc")) == data
    store.delete("tenant_acme/abc")
    store.delete("tenant_acme/abc")  # deleting twice is fine
    assert not (tmp_path / "tenant_acme" / "abc").exists()


@pytest.mark.parametrize("key", ["", "../etc/passwd", "a/../../b", "/abs", "a//b", "a\\b"])
def test_keys_cannot_escape_the_storage_root(tmp_path, key):
    with pytest.raises(ValueError, match="bad storage key"):
        LocalStorage(tmp_path).put(key, io.BytesIO(b"x"), "text/plain")


def test_s3_puts_encrypted_with_the_company_key_and_reads_back():
    import boto3
    from botocore.response import StreamingBody
    from botocore.stub import Stubber

    client = boto3.client(
        "s3", region_name="ca-central-1", aws_access_key_id="x", aws_secret_access_key="x"
    )
    store = S3Storage("tessera-files-ca", "ca-central-1", "alias/tessera", client=client)
    body = io.BytesIO(b"hello")
    with Stubber(client) as stub:
        stub.add_response("put_object", {}, {
            "Bucket": "tessera-files-ca", "Key": "tenant_acme/abc", "Body": body,
            "ContentType": "text/plain", "ServerSideEncryption": "aws:kms",
            "SSEKMSKeyId": "alias/tessera",
        })
        stub.add_response("get_object", {"Body": StreamingBody(io.BytesIO(b"hello"), 5)},
                          {"Bucket": "tessera-files-ca", "Key": "tenant_acme/abc"})
        stub.add_response("delete_object", {},
                          {"Bucket": "tessera-files-ca", "Key": "tenant_acme/abc"})

        store.put("tenant_acme/abc", body, "text/plain")
        assert b"".join(store.open("tenant_acme/abc")) == b"hello"
        store.delete("tenant_acme/abc")
        stub.assert_no_pending_responses()
