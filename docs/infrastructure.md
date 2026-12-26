# Tessera infrastructure (Milestone 1)

Everything that stores customer data runs in **AWS `ca-central-1` (Montréal)**. The public
data-locations page (`/data-locations` on the public site) must stay in sync with this file.

## Services

| Concern | Service | Notes |
|---|---|---|
| Database | RDS for PostgreSQL 16, Multi-AZ | One `public` schema plus one `t_<12 hex>` schema per company. Automated backups kept in-region. |
| App | ECS Fargate (FastAPI under uvicorn), behind an ALB | Run `python -c "from app.core.migrations import migrate_all; migrate_all()"` as a one-off task before each deploy. |
| Frontend | S3 + CloudFront | Static Vite build. CloudFront serves `/api/*` from the ALB so cookies stay same-origin. |
| Email | SES (SMTP interface) in ca-central-1 | `TESSERA_EMAIL_BACKEND=smtp`, SMTP credentials from Secrets Manager. Verify the sending domain with DKIM. |
| Files (M3) | S3, SSE-KMS, private bucket | Attachments arrive in Milestone 3. |
| Secrets | Secrets Manager + KMS | `TESSERA_SECRET_KEY`, Stripe keys, SMTP credentials. |
| DNS / TLS | Route 53, ACM wildcard cert | `tessera.app` (public site) and `*.tessera.app` (one subdomain per company). |

## Production settings

| Variable | Value |
|---|---|
| `TESSERA_ENVIRONMENT` | `production`. The app refuses to start if the secret key is the dev default or `secure_cookies` is off. |
| `TESSERA_SECURE_COOKIES` | `true` |
| `TESSERA_BASE_DOMAIN` | `tessera.app` |
| `TESSERA_PUBLIC_BASE_URL` | `https://tessera.app` |
| `TESSERA_DATABASE_URL` | RDS endpoint, `sslmode=require` |
| `TESSERA_STRIPE_*` | Live keys and the per-seat price ID |

## Before launch (known gaps)

- **Proxy headers.** Rate limits on sign-up and login codes use `request.client.host`. Behind
  the ALB that is the load balancer's IP, so run uvicorn with `--proxy-headers
  --forwarded-allow-ips=<ALB subnets>`, or limits will apply to everyone at once.
- **KMS for SSO secrets.** OIDC client secrets are encrypted with Fernet, using a key derived
  from `TESSERA_SECRET_KEY` (`app/core/crypto.py`). Move this to KMS envelope encryption so that
  rotating the app secret doesn't make stored secrets unreadable.
- **Slug race.** A slug or email domain can be taken by someone else between Checkout and the
  webhook. Provisioning then fails, and the payment has to be refunded by hand. Add an alert
  on webhook errors.
- **Account enumeration.** `POST /api/auth/login/start` answers differently for unknown
  emails. Decide whether that matters for company subdomains, where staff already know who works there.
- **Stripe is outside Canada.** It holds billing details only (company name, admin email,
  card) and never ticket content. This is disclosed on the data-locations page.

## Local development

```bash
docker compose up -d                      # Postgres 16, Mailpit (:8025), mock OIDC (:8080)
cd backend && .venv/bin/uvicorn app.main:app --reload
cd frontend && npm run dev                # http://tessera.localhost:5173 (public site)
                                          # http://<slug>.tessera.localhost:5173 (a company)
stripe listen --forward-to localhost:8000/api/billing/webhook
```
