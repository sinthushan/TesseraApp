# Tessera infrastructure (Milestones 1–3)

Everything that stores customer data runs in **AWS `ca-central-1` (Montréal)**. The public
data-locations page (`/data-locations` on the public site) must stay in sync with this file.

## Services

| Concern | Service | Notes |
|---|---|---|
| Database | RDS for PostgreSQL 16, Multi-AZ | One `public` schema plus one `t_<12 hex>` schema per company. Automated backups kept in-region. |
| App | ECS Fargate (FastAPI under uvicorn), behind an ALB | Run `python -c "from app.core.migrations import migrate_all; migrate_all()"` as a one-off task before each deploy. |
| Frontend | S3 + CloudFront | Static Vite build. CloudFront serves `/api/*` from the ALB so cookies stay same-origin. |
| Email | SES (SMTP interface) in ca-central-1 | `TESSERA_EMAIL_BACKEND=smtp`, SMTP credentials from Secrets Manager. Verify the sending domain with DKIM. |
| Files | S3, SSE-KMS, private bucket (e.g. `tessera-files-ca`) | Ticket attachments (`app/core/storage.py`), keyed `{company schema}/{attachment id}`. Block all public access; enable versioning and default SSE-KMS with the same key. Downloads go through the API (permission-checked, served as attachments with `nosniff` and a sandboxed CSP), never by public or presigned URL. |
| Secrets | Secrets Manager + KMS | `TESSERA_SECRET_KEY`, Stripe keys, SMTP credentials. A customer-managed KMS key (`alias/tessera-secrets`) encrypts each company's SSO client secret (envelope encryption, `app/core/crypto.py`). |
| DNS / TLS | Route 53, ACM wildcard cert | `tessera.app` (public site) and `*.tessera.app` (one subdomain per company). |

## Production settings

| Variable | Value |
|---|---|
| `TESSERA_ENVIRONMENT` | `production`. The app refuses to start if the secret key is the dev default, `secure_cookies` is off, no KMS key is set, or file storage isn't S3. |
| `TESSERA_SECURE_COOKIES` | `true` |
| `TESSERA_BASE_DOMAIN` | `tessera.app` |
| `TESSERA_PUBLIC_BASE_URL` | `https://tessera.app` |
| `TESSERA_DATABASE_URL` | RDS endpoint, `sslmode=require` |
| `TESSERA_STRIPE_*` | Live keys, the per-seat price ID and the portal configuration ID |
| `TESSERA_KMS_KEY_ID` | `alias/tessera-secrets` (in ca-central-1). The task role needs `kms:GenerateDataKey` and `kms:Decrypt` on that key only, with the condition `kms:EncryptionContextKeys = tessera`. |
| `TESSERA_STORAGE_BACKEND` | `s3` (`local`, the default, writes to `TESSERA_LOCAL_STORAGE_DIR` for dev, tests and CI). |
| `TESSERA_S3_BUCKET` | The attachments bucket in ca-central-1. The task role needs `s3:PutObject`, `s3:GetObject` and `s3:DeleteObject` on that bucket only, and `kms:GenerateDataKey` / `kms:Decrypt` on the key for S3's use. |
| `TESSERA_TRUSTED_PROXIES` | The ALB's subnet CIDRs, comma-separated (e.g. `10.0.0.0/20,10.0.16.0/20`). Only these may set the client IP through `X-Forwarded-For`; per-IP rate limits depend on it. |

## Before launch (known gaps)

- **Stripe is outside Canada.** It holds billing details only (company name, admin email,
  card) and never ticket content. This is disclosed on the data-locations page.
- **Seat reconciliation.** Seat counts sync to Stripe on approve and deactivate, and any
  subscription event repairs drift, but there is no nightly check yet. Add one when a
  scheduler exists (Milestone 4).
- **Virus scanning of attachments.** Uploads are stored as sent. Add scanning (for example
  GuardDuty Malware Protection for S3, which runs in ca-central-1) before external pilots,
  and hold files as pending until a scan is clean.
- **Upload size at the edge.** The API rejects files over 25 MB after receiving them; also cap
  request bodies at the ALB/CloudFront so oversized uploads stop earlier.
- **Unused uploads.** Files uploaded but never attached to a ticket stay pending. Delete them
  after a day with a scheduled job (Milestone 4's scheduler).
- **Legal pages.** Stripe's hosted pages (failed-payment and expiring-card emails) link to a
  privacy policy and terms of service set in the Stripe Dashboard. Publish both first.

## Launch hardening done (Milestone 1)

- **Client IP behind the ALB.** `TrustedProxyMiddleware` (`app/core/proxy.py`) takes the
  client IP from `X-Forwarded-For` only when the request comes from `TESSERA_TRUSTED_PROXIES`,
  using the rightmost untrusted address so clients can't forge it.
- **SSO secrets in KMS.** Envelope encryption: a fresh data key per value, AES-GCM, bound to
  the company's id, so a secret copied into another company's row can't be decrypted.
  Rotating `TESSERA_SECRET_KEY` no longer affects stored secrets.
- **No double-paid addresses.** Checkout reserves the company address and email domain
  (`public.signup_reservations`) until the Checkout Session expires (60–70 minutes). An
  expired hold is only reclaimed after Stripe confirms the session didn't complete.
- **No account enumeration.** `POST /api/auth/login/start` answers the same for every email;
  codes are only emailed to people who may use them. Company admins reach the emergency
  code path with the "SSO isn't working?" link on the login page.

## Local development

```bash
docker compose up -d                      # Postgres 16, Mailpit (:8025), mock OIDC (:8080)
cd backend && .venv/bin/uvicorn app.main:app --reload
cd frontend && npm run dev                # http://tessera.localhost:5173 (public site)
                                          # http://<slug>.tessera.localhost:5173 (a company)
stripe listen --forward-to localhost:8000/api/billing/webhook
```
