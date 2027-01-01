# How Tesserari works

An overview for a developer joining the project: what Tesserari is built with, how a request
moves through it, how code reaches production, and what it costs to run. The details live in
[infrastructure.md](infrastructure.md) (every AWS piece and why) and [pilot.md](pilot.md)
(first deploy, staff commands, alarms, restore test).

The product was renamed from Tessera to Tesserari (to match tesserari.com) on 2027-01-01. Only
what people see changed: the code, the repository, AWS resources, `TESSERA_*` settings, the
database and the API's `Tessera-Act-As` header keep the old name, and renaming them would
buy nothing.

Customer data stays in Canada (AWS `ca-central-1`) throughout.

## A request goes edge → Canada → that company's schema

Every company gets its own address, like `iniyaoli.tesserari.com`. The same React app is
served on every address; the API works out which company you are from the address and only
ever opens that company's Postgres schema.

```mermaid
flowchart LR
    browser[Browser<br/>company address]
    dns[Cloudflare DNS<br/>DNS only, not proxied]
    cf[CloudFront + WAF<br/>TLS, headers, filtering]
    stripe[Stripe<br/>checkout, portal]

    subgraph canada [AWS ca-central-1: all customer data]
        web[Frontend bucket<br/>React build, S3]
        alb[Load balancer<br/>CloudFront only]
        api[[API, FastAPI<br/>Fargate, 2 tasks<br/>picks the company's schema]]
        db[(PostgreSQL 16<br/>schema per company)]
        files[(Files, S3<br/>virus-scanned)]
        worker[Worker<br/>Fargate, 1 task]
        ses[SES<br/>email out]
    end

    browser -. DNS lookup .-> dns
    browser -- HTTPS --> cf
    cf -- pages, scripts --> web
    cf -- "/api/*" --> alb
    stripe -- webhooks --> cf
    alb --> api
    api --> db
    api -- uploads --> files
    worker -- polls jobs --> db
    worker --> ses
```

Step by step:

1. The browser looks up `<slug>.tesserari.com` at Cloudflare. Records are DNS-only, so traffic
   never passes through Cloudflare.
2. CloudFront terminates HTTPS. The WAF drops oversized bodies, floods and known-bad inputs,
   and every response gets security headers (CSP, HSTS).
3. Pages, scripts and fonts come from the frontend bucket. On the public site, the landing,
   sign-up and legal pages arrive as prerendered HTML for search engines; company sites get
   the app shell and a `noindex` header (see infrastructure.md, "Search engines"). `/api/*`
   goes uncached to the load balancer, which only accepts CloudFront.
4. FastAPI reads the Host header, finds the active company with that slug, and opens a
   database session that can only see that company's schema (`tenant_session` in
   `app/core/db.py`).
5. Writes need the CSRF token from `/api/auth/me`. Uploads go to S3 under `<schema>/` and stay
   locked until GuardDuty marks them clean.

### What the worker does

`python -m app.worker`, one task:

- Every 15 seconds: sends due ticket emails and reads virus-scan results.
- Every minute: SLA warnings. Every 5 minutes: a heartbeat that CloudWatch alarms watch.
- Hourly: deletes uploads never attached to a ticket, sends pilot reminders.
- Daily: re-syncs each company's Stripe seat and API-key counts.

### Signing in and paying

People sign in with an emailed code or their company's SSO (OIDC). Sign-up pays through Stripe
Checkout; Stripe's `checkout.session.completed` webhook creates the company (a new schema,
migrated) and emails the admin. Seats equal the active users in at least one team space (the
people who work requests, CA$29 each); requesters are free, and a company always pays for at
least one. Tesserari, not Stripe, is the
seller (Managed Payments is off in code).

## Code reaches production through a reviewed pull request and an approved deploy

Nobody deploys from a laptop. Every change is a pull request that must pass four checks;
production only changes when the owner approves the Deploy workflow in GitHub.

```mermaid
flowchart LR
    branch[Feature branch] --> pr[Pull request] --> ci[CI: backend, frontend,<br/>e2e, infra] --> main[Squash-merge<br/>to main] --> approve{{Deploy workflow<br/>owner approves}}
    approve --> build[Build image<br/>push to ECR by commit]
    build --> taskdef[Register task definitions<br/>new image, same settings]
    taskdef --> migrate[App database role,<br/>then migrations]
    migrate --> roll[Roll out app<br/>and worker]
    roll --> front[Frontend to S3,<br/>CloudFront refreshed]
```

The Deploy workflow runs in GitHub Actions and reaches AWS through a short-lived OIDC role. If
migrations fail, the rollout never starts.

What CI (`.github/workflows/ci.yml`) checks:

- **backend**: ruff, then pytest against a real Postgres (testcontainers).
- **frontend**: oxlint, TypeScript, production build.
- **e2e**: Playwright drives the real app through sign-up, tickets, SLAs, API keys and pilots.
- **infra**: `terraform fmt`, `validate`, tflint and checkov.

Changes that aren't code:

- **Infrastructure** (`infra/prod`): `terraform plan`, reviewed, then `apply` from a staff
  machine with the `tessera-prod` profile. Settings in task definitions go live with the next
  deploy.
- **Secrets** live in Secrets Manager (`tessera/*`); people paste values in, Terraform never
  sees them.
- **Staff commands** (create, end or delete a company, pilot report) run in production as
  one-off tasks: `python -m app.pilot.remote …` (see [pilot.md](pilot.md)).

## The stack is mainstream on purpose

| Layer | What | Where to look |
|---|---|---|
| Front end | React 19, TypeScript, Mantine 9 (UI kit), React Router 7, Vite 8; Schibsted Grotesk, self-hosted | `frontend/src`, theme in `theme.ts` |
| API | Python 3.12, FastAPI, Pydantic settings, uvicorn | `backend/app/*/routes.py` |
| Database | PostgreSQL 16 on RDS (two zones). SQLAlchemy 2 and Alembic; a `public` schema for companies and sign-ups, one `t_…` schema per company | `app/public/models.py`, `app/tenant/models.py` |
| Sign-in | Emailed one-time codes; per-company SSO over OIDC; HttpOnly session cookie plus CSRF token | `app/auth` |
| Files | S3, encrypted with KMS; GuardDuty malware scan before anyone can download | `app/core/storage.py` |
| Email | Amazon SES (Mailpit locally), sent by the worker | `app/worker.py` |
| Billing | Stripe Checkout, customer portal and webhooks; per-seat price plus an API-key add-on | `app/billing` |
| Hosting | ECS Fargate, load balancer, CloudFront with WAF, Cloudflare DNS, Secrets Manager, KMS, CloudWatch alarms to email | `infra/prod/*.tf` |
| Delivery | GitHub Actions: `ci.yml` on every push, `deploy.yml` on demand with approval | `.github/workflows` |

## Monthly cost: about US$258 on AWS, and the database is almost half

Estimated on December 31, 2026 from what is running, at AWS's ca-central-1 list prices (730
hours a month). AWS bills in US dollars; that is roughly CA$355. Cost Explorer shows actual
figures once the account has a month of history.

| Item | US$/month |
|---|---:|
| Database: RDS PostgreSQL, two zones, 50 GB | 115.63 |
| Containers: Fargate, 2 API tasks + 1 worker | 49.60 |
| NAT gateway | 36.50 |
| Load balancer, hourly plus capacity units | ≈ 21 |
| 3 public IP addresses (load balancer, NAT) | 10.95 |
| WAF on CloudFront, 4 rules | ≈ 9 |
| CloudWatch logs, 8 alarms, Container Insights | ≈ 7 |
| 3 KMS keys, 7 secrets | 5.80 |
| S3, ECR, SES, malware scans; CloudFront within free tier | ≈ 2 |
| **Total** | **≈ 258** |

Database, containers, NAT and load balancer are fixed hourly charges; the rest moves with
traffic.

Outside AWS: Google Workspace for tesserari.com (per user), Cloudflare (about US$10 a year for
the domain; DNS is free), Stripe (no monthly fee, a cut of each card payment), GitHub (free
plan: 2,000 Actions minutes a month for private repositories).

If spending needs to come down (not done):

- **Database in one zone** during the pilot saves about US$58; a zone outage would then mean
  downtime until it recovers.
- **One API task instead of two** saves about US$20; a crashed task would mean a short outage
  while ECS replaces it.

## Start here: run it locally

Docker runs Postgres (port 55432), Mailpit (catches every email, http://localhost:8025) and a
mock SSO provider. Company addresses work locally as `<slug>.tessera.localhost`, no DNS set-up
needed.

```sh
docker compose up -d
cd backend
python3.12 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/python -m app.core.migrations
.venv/bin/uvicorn app.main:app --port 8000      # API
.venv/bin/python -m app.worker                  # worker (second terminal)
cd ../frontend && npm install && npm run dev    # http://tessera.localhost:5173
```

Check it as CI does:

```sh
cd backend && .venv/bin/ruff check . && .venv/bin/pytest     # needs Docker running
cd ../frontend && npm run lint && npm run build && npx playwright test
```

Read next: `CLAUDE.md` (the project's hard rules), [infrastructure.md](infrastructure.md),
[pilot.md](pilot.md), and `.claude/prds/tessera-ticketing.prd.md` (what Tesserari is for and the
milestones so far).

## Five rules a new developer must not break

1. **Customer data stays in Canada.** Everything regional is in `ca-central-1`. Only
   CloudFront's certificate and WAF live in `us-east-1`, and they hold no customer data.
2. **Production is the `tessera-prod` account.** The `tessera` CLI profile is a different,
   us-east-2-only project: never deploy or run Terraform against it.
3. **Secrets never go in code, Terraform, chat or tickets.** They go straight into Secrets
   Manager.
4. **Every query goes through the company's own session.** Use `tenant_session(schema)`; never
   search across schemas from a request.
5. **Production changes need the owner's approval:** deploys in GitHub, and every
   `terraform apply`.
