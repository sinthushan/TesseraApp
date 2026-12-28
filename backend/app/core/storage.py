"""Where attachment bytes live. The database holds the metadata (app.tenant.models.Attachment);
this module only puts, reads and deletes bytes by key.

Keys are "{tenant schema}/{attachment id}", so one company's files never share a prefix with
another's. Locally (dev, tests, CI) files go to a directory; in production to a private S3
bucket in the home region, encrypted with the company-wide KMS key.
"""

from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any, BinaryIO, Protocol

from app.core.config import get_settings

CHUNK = 1024 * 1024


class Storage(Protocol):
    def put(self, key: str, data: BinaryIO, content_type: str) -> None: ...
    def open(self, key: str) -> Iterator[bytes]: ...
    def delete(self, key: str) -> None: ...
    def scan_result(self, key: str) -> str | None: ...  # see SCAN_RESULTS; None = not yet


# What a malware scan concluded about a file.
CLEAN, INFECTED, UNSCANNABLE = "clean", "infected", "unscannable"
# GuardDuty Malware Protection for S3 tags each scanned object with its result.
GUARDDUTY_TAG = "GuardDutyMalwareScanResult"
GUARDDUTY_RESULTS = {"NO_THREATS_FOUND": CLEAN, "THREATS_FOUND": INFECTED,
                     "UNSUPPORTED": UNSCANNABLE, "ACCESS_DENIED": UNSCANNABLE,
                     "FAILED": UNSCANNABLE}
# Locally there's no scanner: files containing the standard antivirus test string count as
# infected, so the whole flow can be tried (and tested) without real malware.
EICAR_MARKER = b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE"


def _safe_key(key: str) -> str:
    parts = key.split("/")
    if not key or any(p in ("", ".", "..") for p in parts) or "\\" in key:
        raise ValueError(f"bad storage key: {key!r}")
    return key


class LocalStorage:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    def _path(self, key: str) -> Path:
        return self.root / _safe_key(key)

    def put(self, key: str, data: BinaryIO, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as out:
            while chunk := data.read(CHUNK):
                out.write(chunk)

    def open(self, key: str) -> Iterator[bytes]:
        with self._path(key).open("rb") as f:
            while chunk := f.read(CHUNK):
                yield chunk

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def scan_result(self, key: str) -> str | None:
        found = any(EICAR_MARKER in chunk for chunk in self.open(key))
        return INFECTED if found else CLEAN


class S3Storage:
    def __init__(self, bucket: str, region: str, kms_key_id: str, client: Any = None) -> None:
        if client is None:
            import boto3  # only needed where S3 is configured

            client = boto3.client("s3", region_name=region)
        self.client, self.bucket, self.kms_key_id = client, bucket, kms_key_id

    def put(self, key: str, data: BinaryIO, content_type: str) -> None:
        self.client.put_object(
            Bucket=self.bucket,
            Key=_safe_key(key),
            Body=data,
            ContentType=content_type,
            ServerSideEncryption="aws:kms",
            SSEKMSKeyId=self.kms_key_id,
        )

    def open(self, key: str) -> Iterator[bytes]:
        body = self.client.get_object(Bucket=self.bucket, Key=_safe_key(key))["Body"]
        try:
            while chunk := body.read(CHUNK):
                yield chunk
        finally:
            body.close()

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=_safe_key(key))

    def scan_result(self, key: str) -> str | None:
        tags = self.client.get_object_tagging(Bucket=self.bucket, Key=_safe_key(key))["TagSet"]
        value = next((t["Value"] for t in tags if t["Key"] == GUARDDUTY_TAG), None)
        return GUARDDUTY_RESULTS.get(value, UNSCANNABLE) if value else None


@lru_cache
def get_storage() -> Storage:
    s = get_settings()
    if s.storage_backend == "s3":
        return S3Storage(s.s3_bucket, s.home_region, s.kms_key_id)
    return LocalStorage(s.local_storage_dir)
