# Tesserari infrastructure (Milestones 1–7)

Everything that stores customer data runs in **AWS `ca-central-1` (Montréal)**. The public
data-locations page (`/data-locations` on the public site) must stay in sync with this file.
New to the project? Start with [architecture.md](architecture.md): the request flow, the path to
production, the stack and the monthly cost on one page.

It's all Terraform: `infra/bootstrap` (the state bucket, applied once) and `infra/prod`, one
file per concern (`network`, `database`, `ecs`, `edge`, `files`, `kms`, `secrets`, `iam`,
`monitoring`). CI checks it with `terraform fmt`/`validate`, tflint and checkov; every
skipped checkov rule has its reason beside the resource. Standing it up, deploying and
running a pilot: [pilot.md](pilot.md). Releases: **Actions → Deploy** (`.github/workflows/deploy.yml`),
which builds `backend/Dockerfile` (one image for the app, the worker and migrations), sets up the
app's database role and runs migrations as one-off tasks, rolls out both services and publishes the frontend.

**One thing outside Canada, by necessity:** CloudFront requires its TLS certificate (ACM) and
its web ACL (WAF) in `us-east-1`. Neither holds customer data. WAF keeps metrics only (no
request logs or samples), and CloudFront serves `/api/*` uncached, so requests pass through
the edge to Canada without being stored.

## Services

| Concern | Service | Notes |
|---|---|---|
| Database | RDS for PostgreSQL 16, Multi-AZ | One `public` schema plus one `t_<12 hex>` schema per company. Automated backups kept in-region. |
| App | ECS Fargate (FastAPI under uvicorn, 2 tasks), behind an ALB | The ALB only accepts CloudFront (its origin-facing prefix list, plus a secret `X-Origin-Verify` header). Before each rollout two one-off tasks run: `tessera-dbsetup` (`python -m app.core.dbsetup`, the app's database role) and migrations (`python -m app.core.migrations`). Read-only root filesystem; uploads spool to a `/tmp` volume. |
| Worker | ECS Fargate, a second service (1 task) from the same image | `python -m app.worker`: sends ticket emails (batched, retried) and reads virus-scan results on every pass, checks SLAs every minute and records at-risk and breach warnings (which are emailed like other ticket changes), deletes uploads never attached to a ticket after a day (hourly), and re-syncs each company's Stripe seat count (daily). Same environment and task role as the app. Safe to run more than one: emails and jobs are claimed with row locks. Stops cleanly on SIGTERM. |
| Frontend | S3 + CloudFront | Static Vite build (private bucket, read through OAC). CloudFront serves `/api/*` from the ALB, uncached, forwarding every header including Host (the company's subdomain), so cookies stay same-origin. WAF (on CloudFront): blocks a declared `Content-Length` of 28 MB or more, more than 10,000 requests per IP per 5 minutes, AWS's IP reputation list and known bad inputs. |
| Email | SES (SMTP interface) in ca-central-1 | `TESSERA_EMAIL_BACKEND=smtp`, SMTP credentials from Secrets Manager. Verify the sending domain with DKIM. |
| Files | S3, SSE-KMS, private bucket (`tessera-files-<account>`), scanned by GuardDuty Malware Protection | Ticket attachments (`app/core/storage.py`), keyed `{company schema}/{attachment id}`. Block all public access; enable versioning and default SSE-KMS with the same key. Downloads go through the API (permission-checked, served as attachments with `nosniff` and a sandboxed CSP), never by public or presigned URL. |
| Secrets | Secrets Manager + KMS | `tessera/*`: `TESSERA_SECRET_KEY`, the database URL (the app's own `tessera_app` role, which each deploy's `tessera-dbsetup` task creates or resets to match; RDS manages and rotates the master separately, and only that task can read it), Stripe keys, SMTP credentials. Created empty by Terraform and set by hand, so values never reach Terraform state. A customer-managed KMS key (`alias/tessera-secrets`) encrypts each company's SSO client secret (envelope encryption, `app/core/crypto.py`). |
| DNS / TLS | Cloudflare DNS, ACM wildcard certs | `tesserari.com` (public site) and `*.tesserari.com` (one subdomain per company), registered at Cloudflare, whose registrar requires its DNS. Terraform adds only Tesserari's records (`edge.tf`), all DNS-only: Cloudflare's proxy would put requests, ticket content included, through Cloudflare's network. DNS holds no customer data. CloudFront's certificate is in us-east-1 (required), the ALB's in ca-central-1. SES: DKIM, MAIL FROM `mail.tesserari.com`; one DMARC record for the domain, shared with Google Workspace mail, starting at `p=none`. |
| Monitoring | CloudWatch (logs kept 90 days, KMS-encrypted) + SNS email | Alarms: `worker_error` lines, failed ticket emails, overdue scans, no worker heartbeat for 15 minutes, API 5xx and health, database storage and CPU ([pilot.md](pilot.md#alarms)). |

## Production settings

| Variable | Value |
|---|---|
| `TESSERA_ENVIRONMENT` | `production`. The app refuses to start if the secret key is the dev default, `secure_cookies` is off, no KMS key is set, or file storage isn't S3. |
| `TESSERA_SECURE_COOKIES` | `true` |
| `TESSERA_BASE_DOMAIN` | `tesserari.com` |
| `TESSERA_PUBLIC_BASE_URL` | `https://tesserari.com` |
| `TESSERA_DATABASE_URL` | RDS endpoint, `sslmode=require` |
| `TESSERA_STRIPE_*` | Live keys, the per-seat price ID (CA$29 monthly per person in a team space), the API key price ID (`TESSERA_STRIPE_API_KEY_PRICE_ID`, CA$50 monthly, licensed, tax exclusive, on the same product as seats) and the portal configuration ID |
| `TESSERA_API_CALLS_PER_MINUTE` | `600` (default). Automation API calls allowed per company per minute, across all its keys and app servers. |
| `TESSERA_KMS_KEY_ID` | `alias/tessera-secrets` (in ca-central-1). The task role needs `kms:GenerateDataKey` and `kms:Decrypt` on that key only, with the condition `kms:EncryptionContextKeys = tessera`. |
| `TESSERA_STORAGE_BACKEND` | `s3` (`local`, the default, writes to `TESSERA_LOCAL_STORAGE_DIR` for dev, tests and CI). |
| `TESSERA_S3_BUCKET` | The attachments bucket in ca-central-1. The task role needs `s3:PutObject`, `s3:GetObject` and `s3:DeleteObject` on that bucket only, and `kms:GenerateDataKey` / `kms:Decrypt` on the key for S3's use. |
| `TESSERA_NOTIFY_BATCH_SECONDS` | `120` (default). A person's changes to one ticket within this window arrive as one email. |
| `TESSERA_WORKER_POLL_SECONDS` | `15` (default). How often the worker looks for due emails and jobs. |
| `TESSERA_TRUSTED_PROXIES` | The ALB's subnet CIDRs and CloudFront's origin-facing ranges (Terraform sets both). Only these may set the client IP through `X-Forwarded-For`; per-IP rate limits depend on it. Without CloudFront's ranges every visitor would look like an edge server. |

## Before launch (known gaps)

- **Stripe is outside Canada.** It holds billing details only (company name, admin email,
  card) and never ticket content. This is disclosed on the data-locations page.
- **One-click unsubscribe.** Ticket emails link to the recipient's settings page but don't
  send `List-Unsubscribe` headers. They're transactional, so the bulk-sender rules don't
  require them; add them if a mailbox provider starts filtering.
- **Legal pages in Stripe.** `/privacy` and `/terms` are final (December 31, 2026: Ontario
  law, privacy contact admin@tesserari.com, data deleted within 30 days of a company
  leaving). Set both URLs in the Stripe Dashboard before self-serve sign-up opens.
- **DNSSEC** at Cloudflare: Dashboard → tesserari.com → DNS → Settings → DNSSEC → Enable.
  The domain is registered with Cloudflare, so it publishes the DS record itself; check with
  `dig +short DS tesserari.com` after an hour or so. (Not in Terraform: the Cloudflare token is
  scoped to DNS records only.)
- **DMARC** is `quarantine` (`dmarc_policy`) since December 31, 2026: SES and Google
  Workspace both sign with DKIM. Aggregate reports go to the ops address; move to `reject`
  once a few weeks of them show only Tesserari and Workspace sending.
- **Content-Security-Policy** comes from CloudFront (`edge.tf`, `content_security_policy`).
  Check a change against the production build with `frontend/scripts/csp-preview.mjs`.
- **One NAT gateway.** If its zone fails, tasks lose outbound access (Stripe, SES, identity
  providers) until it's back; add a second for production beyond the pilot.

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

## Done in Milestone 4

- **Seat reconciliation.** The worker re-syncs every company's seat count daily, repairing any
  drift a missed sync left behind.
- **Unused uploads.** The worker deletes uploads that never joined a ticket after a day
  (database row first, then the bytes).

## Done in Milestone 5

- **SLA warnings.** The worker's `sla_alerts` job (every minute) measures every open ticket
  with an SLA against the company calendar and records one at-risk and one breach warning per
  ticket. Its first run after deploying also freezes the SLA result of tickets completed
  before Milestone 5.
- **Scaling note.** Queue filtering by SLA state and the reports measure tickets in the app,
  not in SQL: fine for team queues and a pilot's volumes; revisit (stored due times) if a
  team keeps thousands of open tickets.

## Done in Milestone 6

- **Automation API** at `/api/v1` ([docs/api.md](api.md); reference at `/api/v1/docs`).
  Keys are stored as SHA-256 hashes in each company's schema; calls never read cookies and
  UI routes never accept keys, so the API needs no CSRF token.
- **Rate limit table.** `public.api_rate_windows (tenant_id, window_start, count)` counts each
  company's calls per minute with one upsert per call, so the limit holds across app servers.
  Windows older than 5 minutes are deleted as calls come in. Only calls with a valid key are
  counted, so strangers can't use up a company's limit.
- **API key billing.** Approving or revoking a key sets the quantity of the API key item on
  the company's subscription (created at the first key, deleted at 0, prorated). It's also
  re-synced on every subscription event and by the daily `reconcile_seats` job. Stripe
  sandbox price: `price_1UrgIMDZcgAN0ruMCTTYkAem` (lookup key `tessera_api_key_monthly`);
  create the live price the same way before launch.
- **Before launch:** FastAPI's default `/docs` and `/openapi.json` describe every route,
  including the UI's; consider turning them off in production (`docs_url=None`).

## Done in Milestone 7

- **Pilot companies.** `python -m app.pilot create|extend|end|list|report` ([pilot.md](pilot.md)).
  A pilot is free until its last day (Toronto time), with reminder emails at 14, 3 and 0
  days; then the app answers 402 until a company admin subscribes through Checkout.
- **Virus scanning.** Each attachment is `pending` until scanned (tenant migration t0009;
  earlier files count as clean). GuardDuty Malware Protection tags each new object; the
  worker reads the tag on every pass. Clean files become downloadable; infected or
  unscannable ones are deleted, audited and their uploader emailed. Downloads answer 409
  while pending and 410 once removed. Locally a fake scanner flags the EICAR test string.
- **Request size.** `BodyLimitMiddleware` (`app/core/body_limit.py`) refuses bodies over
  26 MB on uploads and 2 MB elsewhere, from `Content-Length` or as soon as a streamed body
  crosses the limit, before it's buffered; WAF stops declared oversized uploads at the edge.
- **Worker health.** `worker_error` on every failure and a `worker_heartbeat` every 5 minutes
  (`failed_emails=N overdue_scans=N`), for the CloudWatch alarms.
- **Baseline metrics.** Back-and-forth before work starts, setup time and continuity, in the
  reports and `python -m app.pilot report`.

## Search engines

- **Publishing an article.** Write its body in `frontend/src/pages/public/articles/`, list it in
  `registry.ts`, and add its entry (with `heading` and a `published` date) to `seoPages.json`;
  the build fails if the two lists differ. It gets a page under `/articles/`, a place on
  `/articles`, article structured data and a sitemap date. Roll out with a deploy, then a
  `terraform apply` of `infra/prod` so CloudFront serves its prerendered copy (until then the app
  renders it in the browser, which people see the same but search engines read less reliably).
- **Public pages are prerendered.** `npm run build` renders every page in
  `frontend/src/lib/seoPages.json` (landing, pilot, sign-up, data locations, privacy, terms, articles) to finished
  HTML in `dist/prerendered/`, with its own title, description, canonical address and share image
  (`public/og-image.png`); the home page also carries schema.org data (the product and its
  CA$100/user/month price). The browser app then takes that HTML over (hydration). To add a
  public page, add it to `seoPages.json`: the build, the sitemap and CloudFront all read that list.
- **CloudFront decides by host** (`aws_cloudfront_function.spa` in `infra/prod/edge.tf`): the public
  site gets the prerendered copies, `robots.txt` and `sitemap.xml` from S3; `www.` redirects to the
  bare domain; company sites get the app shell, a robots.txt that only keeps crawlers off `/api/`,
  and no sitemap.
- **Company sites are never indexed:** `aws_cloudfront_function.noindex` adds
  `X-Robots-Tag: noindex, nofollow` to every frontend response not on the public site, so
  customers' names don't appear in search results. It's a header rather than a robots.txt block
  because a crawler has to fetch a page to see "noindex".
- **Google Search Console** has a Domain property for tesserari.com, verified by the
  `google-site-verification=...` TXT record on the bare domain. That record was added by hand in
  Cloudflare when Google Workspace was set up and isn't in Terraform; Workspace and Search Console
  both rely on it, so don't delete it. The sitemap to submit there is
  `https://tesserari.com/sitemap.xml`.
- Check locally: `npm run build && node scripts/csp-preview.mjs`, then
  `http://tessera.localhost:4173/privacy` (prerendered, production CSP).

## Local development

```bash
docker compose up -d                      # Postgres 16, Mailpit (:8025), mock OIDC (:8080)
cd backend && .venv/bin/uvicorn app.main:app --reload
cd backend && .venv/bin/python -m app.worker   # ticket emails (to Mailpit) and scheduled jobs
cd frontend && npm run dev                # http://tessera.localhost:5173 (public site)
                                          # http://<slug>.tessera.localhost:5173 (a company)
stripe listen --forward-to localhost:8000/api/billing/webhook
```
