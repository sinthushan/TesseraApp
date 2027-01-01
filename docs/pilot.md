# Running the Tesserari pilot (Milestone 7)

The pilot's goal (PRD, Milestone 7): **at least two teams at one company route requests
between them through Tesserari, and baseline metrics are captured.** This runbook covers
standing up production once, running a pilot company, and writing up its numbers.

Infrastructure details and settings: [infrastructure.md](infrastructure.md).

## First deploy (once)

You need an AWS account that can use ca-central-1 (CLI profile `tessera-prod`; never the
us-east-2-only `tessera` project), the domain (`tesserari.com`, registered and DNS-hosted at
Cloudflare), and a Cloudflare API token. Nothing below runs automatically.

1. **State bucket.** `terraform -chdir=infra/bootstrap init && terraform -chdir=infra/bootstrap apply -var state_bucket_name=tessera-tfstate-<account id>`.
   Copy `infra/prod/backend.hcl.example` to `infra/prod/backend.hcl` and fill in its outputs.
2. **Settings.** Copy `infra/prod/prod.tfvars.example` to `infra/prod/prod.tfvars`: the
   ops email for alarms, this repository (`owner/name`), and the live Stripe price IDs.
   **Cloudflare token:** in Cloudflare, My Profile → API Tokens → Create token → "Edit zone
   DNS" template, limited to the zone `tesserari.com`. Keep it in the macOS Keychain, not a
   file: `security add-generic-password -a "$USER" -s tessera-cloudflare-api-token -w` (it
   prompts for the token). Terraform reads it from `CLOUDFLARE_API_TOKEN`:
   `export CLOUDFLARE_API_TOKEN=$(security find-generic-password -s tessera-cloudflare-api-token -w)`.
3. **Plan, review, apply.**
   ```bash
   terraform -chdir=infra/prod init -backend-config=backend.hcl
   terraform -chdir=infra/prod plan -var-file=prod.tfvars -out=prod.tfplan
   terraform -chdir=infra/prod apply prod.tfplan
   ```
   Terraform adds Tesserari's DNS records at Cloudflare itself (DNS-only, never proxied) and
   waits a few minutes for the certificates to validate.
4. **DNS check.** In Cloudflare's DNS page, Tesserari's records are marked "Tesserari: …" and
   show a grey cloud (DNS only). Leave Google Workspace's MX, SPF and DKIM records alone;
   DMARC is Terraform's (`p=none` until Workspace DKIM and SES DKIM both pass).
5. **Confirm the alarm email** SNS sends to the ops address.
6. **The app's database role is automatic.** The app never uses the RDS master. Each deploy
   first runs the one-off `tessera-dbsetup` task (`app/core/dbsetup.py`): as the master, it
   creates the role named in `tessera/database-url` or resets its password to the one there,
   and gives it the database. Only that task's execution role can read the master password.
   To change the app's password later, change the secret and deploy.
7. **Secrets.** Set each `tessera/*` secret in Secrets Manager (the list and formats are in
   `infra/prod/secrets.tf`):
   Every secret needs a value before any task can start, and Secrets Manager can't store an
   empty one: put `unset` in any not set up yet (Stripe during the pilot, SMTP until SES is
   ready). The app reads `unset` as not configured: sign-up says it isn't open yet, and
   email fails (and alarms) until SMTP is set.
   - `database-url` and `secret-key`: generate them straight into Secrets Manager, so no one
     sees either value (a random 32-byte password, and a 48-byte key):
     ```bash
     cd infra/prod && export AWS_PROFILE=tessera-prod
     endpoint=$(terraform output -raw database_endpoint)
     aws secretsmanager put-secret-value --secret-id tessera/database-url --secret-string \
       "postgresql+psycopg://tessera_app:$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')@$endpoint/tessera?sslmode=require" >/dev/null
     aws secretsmanager put-secret-value --secret-id tessera/secret-key --secret-string \
       "$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')" >/dev/null
     ```
   - `smtp-username`, `smtp-password`: create SES SMTP credentials (SES console → SMTP
     settings). Also **request SES production access** for ca-central-1; until then SES
     only sends to verified addresses.
   - `stripe-secret-key`, `stripe-webhook-secret`: a live webhook endpoint at
     `https://tesserari.com/api/billing/webhook` sending `checkout.session.completed`,
     `customer.subscription.updated`, `customer.subscription.deleted`, `invoice.paid` and
     `invoice.payment_failed`. In the Stripe Dashboard, set the privacy
     policy and terms URLs to `https://tesserari.com/privacy` and `https://tesserari.com/terms`.
     The pilot itself never calls Stripe; these matter when a company subscribes.
8. **GitHub.** Create the `production` environment (add yourself as a required reviewer),
   and set the repository variables from `terraform output github_variables`. If the
   Deploy fails to assume its role, compare `github_oidc_subject` in `prod.tfvars` with
   `gh api repos/<owner>/<repo>/actions/oidc/customization/sub` (`sub_claim_prefix`). Then run
   **Actions → Deploy → Run workflow** on `main`. It builds the image, sets up the database role,
   migrates, rolls out the app and worker, and publishes the frontend.
9. **Check.** `https://tesserari.com/signup` loads; `https://tesserari.com/api/...` reaches the
   app; the `tessera-worker-silent` alarm goes to OK within 15 minutes.

After that, every release is **Actions → Deploy** on a commit on `main`. A Terraform
change to the task settings (`infra/prod/ecs.tf`) goes live with the next deploy.

## Running a pilot company

### Pilot requests from the public site

The home page's main button leads to `/pilot`, a short form (name, work email, company, size,
optional note). Each request is saved in `public.pilot_requests` and emailed to
`TESSERA_SALES_EMAIL` (production: the `ops_email` Terraform variable) with the `create`
command to run. Nothing is sent to the person who filled in the form: reply to them yourself,
then create the pilot below (30 days, as the page promises). Personal email domains are
refused, and repeat requests are limited to 5 an hour per IP address and 3 a day per email.

Run them from your machine, in `backend/` with its dev environment (`pip install -e
".[dev]"`) and signed in (`aws login --profile tessera-prod`). `python -m app.pilot.remote`
checks the arguments, then runs `python -m app.pilot …` as a one-off task from the live
`tessera-migrate` task definition in production's private network, waits, and prints its
output (also kept in CloudWatch `/tessera/migrate`). It refuses any profile outside
ca-central-1, and asks before `create`, `extend` and `end` (skip with `--yes`). Company
names and emails go only from your machine to AWS in Canada.

```bash
cd backend && export AWS_PROFILE=tessera-prod
```

| Step | Command |
|---|---|
| Create the company, free until a day (inclusive, Toronto time). Its admin gets the "company is ready" email. | `python -m app.pilot.remote create --name "Acme" --slug acme --admin-email ada@acme.com --admin-name "Ada" --until 2027-04-30` |
| See every pilot and its state | `python -m app.pilot.remote list` |
| Give it more time | `python -m app.pilot.remote extend acme --until 2027-05-31` |
| End it now | `python -m app.pilot.remote end acme` |
| The baseline write-up (Markdown) | `python -m app.pilot.remote report acme [--from 2027-02-01] [--to 2027-04-30] > baseline.md` |

Until SES production access is approved, SES only delivers to verified addresses, so the
admin's email must be one (SES → Identities).

While the pilot runs:
- Admins are emailed 14 and 3 days before the end, and on the day it ends.
- The home page says the company is on a free pilot until the end date. No Stripe, no
  card; API keys are free too.
- After the last day, every page and API call answers 402 "Your company's Tesserari pilot
  ended on …". The company admin's **Admin → Billing → Subscribe** opens Stripe Checkout
  for the company's current users and API keys. Once paid, the company is active again
  with nothing lost; seats and keys keep syncing as usual.

### Getting the two teams live

1. The company admin signs in with the emailed code. People join one of two ways:
   - **Invite by email** (**Admin → Users → Invite someone**): they're active straight away and
     emailed how to sign in, with a code until SSO is set up and with SSO afterwards. No SSO
     needed to start.
   - **SSO** (**Admin → SSO**): once it's connected, a new person's first SSO sign-in files an
     access request for the admin to approve (**Admin → Access requests**).
2. One lead from each pilot team asks for a team space (**Request a team space** on the home
   page); the admin approves both (**Admin → Team spaces**). Whoever requested a space becomes
   its **team admin**, and can add people already in the company as members and promote other
   team admins (the team's **Members** page).
3. Each team builds the ticket types it receives, with an intake form that asks for what it
   usually chases by email.
4. The teams agree a start date to stop taking these requests by email.

## Deleting a company

When a company leaves (or for a test company), delete it within 30 days, as the privacy
policy promises:

```sh
cd backend && AWS_PROFILE=tessera-prod .venv/bin/python -m app.pilot.remote delete acme --confirm acme
```

It deletes the company's schema (users, teams, tickets, audit log), its files and its
public records, so its email domain and address can sign up again; the address answers 404
straight away. It refuses while Stripe still bills the company: cancel the subscription in
Stripe first. Earlier file versions (30 days) and database backups (14 days) expire on their
own. There's no undo short of restoring a backup (see "Testing a restore").

## The baseline metrics

`python -m app.pilot.remote report <slug>` prints, for the period:

| Metric | What it measures | Where else |
|---|---|---|
| SLA met | Completed tickets with an SLA that met it | Team and company Reports |
| Arrived complete | Share of tickets whose work started without the team sending it back to the requester | Team Reports → Back-and-forth; company Reports |
| Median rounds | Times a ticket went back to its requester before work started | Team Reports; team CSV per ticket |
| Setup | Days from sign-up to SSO, the first team space, the first ticket, the first ticket between two teams | Company Reports → Getting set up |
| Continuity | Open tickets returned to the basket when people left a team or the company, and any stranded with someone who can't work them (should be 0) | Company Reports → When people leave |

Run it in the first two weeks (the baseline) and again at the end. "Moved off email" isn't
measured in the app: ask each pilot team at the end.

## Alarms

Emailed to the ops address. Logs are in CloudWatch, `/tessera/app` and `/tessera/worker`.

| Alarm | Meaning | First look |
|---|---|---|
| `tessera-worker-errors` | The worker logged a failure | Search `/tessera/worker` for `worker_error` |
| `tessera-failed-emails` | Ticket emails failed for good | SES sending status and the SMTP secret |
| `tessera-overdue-scans` | Uploads waited 30+ minutes for a virus scan; nobody can download them | GuardDuty → Malware Protection for S3 |
| `tessera-worker-silent` | No heartbeat for 15 minutes: emails, SLA warnings and scans stopped | ECS service `tessera-worker` events |
| `tessera-api-5xx`, `tessera-api-unhealthy` | The API is failing or down | ECS service `tessera-app` events and `/tessera/app` |
| `tessera-db-storage`, `tessera-db-cpu` | The database is filling or busy | RDS Performance Insights |

## Testing a restore (twice a year)

Backups only count once a restore has worked. This restores the latest point in time to a
**separate, temporary** database, checks the data from inside AWS, and deletes it. The live
database isn't touched. It costs a few cents an hour while it runs; delete it the same day.

Run from your machine after `aws login --profile tessera-prod`. Everything stays in ca-central-1.

```sh
export AWS_PROFILE=tessera-prod AWS_REGION=ca-central-1

# 1. Restore to a new instance in the same private subnets, firewall and encryption key.
SG=$(aws rds describe-db-instances --db-instance-identifier tessera \
  --query 'DBInstances[0].VpcSecurityGroups[0].VpcSecurityGroupId' --output text)
aws rds restore-db-instance-to-point-in-time \
  --source-db-instance-identifier tessera --target-db-instance-identifier tessera-restore-test \
  --use-latest-restorable-time --db-subnet-group-name tessera --vpc-security-group-ids "$SG" \
  --db-parameter-group-name tessera-pg16 --no-multi-az --no-publicly-accessible --no-deletion-protection
date; aws rds wait db-instance-available --db-instance-identifier tessera-restore-test; date
HOST=$(aws rds describe-db-instances --db-instance-identifier tessera-restore-test \
  --query 'DBInstances[0].Endpoint.Address' --output text)

# 2. List every company and its ticket count, read from the restored copy. It runs as a
#    one-off worker task, so the database password never leaves AWS: the script only swaps
#    the host in the app's own connection setting.
cat > /tmp/restore-check.json <<EOF
{"containerOverrides": [{"name": "worker",
  "environment": [{"name": "RESTORE_HOST", "value": "$HOST"}],
  "command": ["python", "-c", "import os, sqlalchemy as s\nu = s.engine.make_url(os.environ['TESSERA_DATABASE_URL']).set(host=os.environ['RESTORE_HOST'])\nwith s.create_engine(u).connect() as c:\n    for slug, schema in c.execute(s.text('select slug, schema_name from tenants order by created_at')):\n        print('restore-check', slug, c.execute(s.text(f'select count(*) from {schema}.tickets')).scalar(), 'tickets')"]}]}
EOF
NET=$(aws ecs describe-services --cluster tessera --services tessera-worker \
  --query 'services[0].networkConfiguration' --output json)
aws ecs run-task --cluster tessera --launch-type FARGATE --task-definition tessera-worker \
  --network-configuration "$NET" --overrides file:///tmp/restore-check.json --query 'tasks[0].taskArn'
sleep 90; aws logs tail /tessera/worker --since 5m --filter-pattern restore-check

# 3. Delete the copy (no final snapshot: it's a copy of data the live database still has).
aws rds delete-db-instance --db-instance-identifier tessera-restore-test \
  --skip-final-snapshot --delete-automated-backups
rm /tmp/restore-check.json
```

**Passed** when every company is listed with a ticket count close to what it has now (tickets
filed in the last few minutes may be missing). Note the date and how long step 1's wait took:
that's how long a real restore would leave Tesserari down.

**A real restore** (data lost or damaged) is the same step 1 with the time before the damage
(`--restore-time 2027-01-15T09:30:00Z` instead of `--use-latest-restorable-time`). Then put the
new host in the `tessera/database-url` secret and redeploy, so the app and worker reconnect.

