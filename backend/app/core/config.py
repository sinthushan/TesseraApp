from functools import lru_cache
from urllib.parse import urlsplit, urlunsplit

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET_KEY = "dev-only-insecure-secret-change-me"  # noqa: S105 (refused in production)
# AWS Secrets Manager can't hold an empty value, so a secret that isn't configured yet (Stripe
# during a pilot, SMTP before SES is set up) holds this instead; it reads as not set.
UNSET = "unset"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TESSERA_", env_file=".env", extra="ignore")

    environment: str = "development"  # "development" or "production"
    # Local http://*.localhost needs non-Secure cookies; production must use Secure cookies.
    secure_cookies: bool = False

    database_url: str = "postgresql+psycopg://tessera:tessera@localhost:55432/tessera"
    # Company subdomains live under this domain: {slug}.{base_domain}.
    # *.localhost resolves to 127.0.0.1 in browsers, so it works locally without DNS setup.
    base_domain: str = "tessera.localhost"
    home_region: str = "ca-central-1"
    # Used for signing sign-up tokens and hashing one-time codes. MUST be set in production.
    secret_key: str = _DEV_SECRET_KEY
    public_base_url: str = "http://tessera.localhost:5173"

    # Email. Locally this is Mailpit; in production, Amazon SES's SMTP endpoint in ca-central-1.
    email_backend: str = "smtp"  # "smtp" or "memory" (tests)
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_use_tls: bool = False
    email_from: str = "Tesserari <no-reply@tessera.localhost>"
    # Where pilot requests from the public site are emailed. Empty: they're only saved.
    sales_email: str = ""

    # Stripe (test-mode keys locally). Price = per billable user (active, in a team) per month.
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_price_id: str = ""
    # Per API key per month (CAD $50). Empty: approving keys doesn't touch billing.
    stripe_api_key_price_id: str = ""
    # API fair use: calls per company per minute, across all its keys.
    api_calls_per_minute: int = 600
    # Load balancer addresses (comma-separated IPs/CIDRs) whose X-Forwarded-For header is
    # trusted for the client IP. Empty = trust none (direct connections, local dev).
    trusted_proxies: str = ""

    # AWS KMS key (id, ARN or alias, in home_region) for encrypting SSO client secrets.
    # Required in production; empty locally (a key derived from secret_key is used).
    kms_key_id: str = ""

    # Where ticket attachments are stored. "local" (dev, tests, CI) writes under
    # local_storage_dir; "s3" (required in production) uses a private bucket in home_region,
    # encrypted with kms_key_id.
    storage_backend: str = "local"
    local_storage_dir: str = "var/uploads"
    s3_bucket: str = ""

    # Ticket emails: changes to one ticket for one person within this window become one
    # email. The background worker (python -m app.worker) checks for due work this often.
    notify_batch_seconds: int = 120
    worker_poll_seconds: int = 15

    # Customer Portal configuration with subscription updates disabled (seats are Tesserari's
    # to manage). Empty = the account's default configuration.
    stripe_portal_configuration_id: str = ""

    @field_validator(
        "smtp_username",
        "smtp_password",
        "stripe_secret_key",
        "stripe_webhook_secret",
        mode="before",
    )
    @classmethod
    def _unset_means_not_configured(cls, value: object) -> object:
        if isinstance(value, str) and value.strip().lower() == UNSET:
            return ""
        return value

    @model_validator(mode="after")
    def _refuse_unsafe_production_config(self) -> "Settings":
        if self.environment == "production":
            if self.secret_key == _DEV_SECRET_KEY:
                raise ValueError("TESSERA_SECRET_KEY must be set in production")
            if not self.secure_cookies:
                raise ValueError("TESSERA_SECURE_COOKIES must be true in production")
            if not self.kms_key_id:
                raise ValueError("TESSERA_KMS_KEY_ID must be set in production")
            if self.storage_backend != "s3" or not self.s3_bucket:
                raise ValueError(
                    "TESSERA_STORAGE_BACKEND=s3 and TESSERA_S3_BUCKET must be set in production"
                )
        return self

    def company_url(self, slug: str, path: str = "") -> str:
        """A company's own address, e.g. https://acme.tessera.app/admin/billing.
        Built from public_base_url so the scheme and any dev port (:5173) carry over."""
        parts = urlsplit(self.public_base_url)
        return urlunsplit((parts.scheme, f"{slug}.{parts.netloc}", path or "/", "", ""))


@lru_cache
def get_settings() -> Settings:
    return Settings()
