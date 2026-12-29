# Running the Tessera pilot (Milestone 7)

The pilot's goal (PRD, Milestone 7): **at least two teams at one company route requests
between them through Tessera, and baseline metrics are captured.** This runbook covers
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
   Terraform adds Tessera's DNS records at Cloudflare itself (DNS-only, never proxied) and
   waits a few minutes for the certificates to validate.
4. **DNS check.** In Cloudflare's DNS page, Tessera's records are marked "Tessera: …" and
   show a grey cloud (DNS only). Leave Google Workspace's MX, SPF and DKIM records alone;
   DMARC is Terraform's (`p=none` until Workspace DKIM and SES DKIM both pass).
5. **Confirm the alarm email** SNS sends to the ops address.
6. **The app's database role.** The app doesn't use the RDS master. Start a shell in a task
   (the services are running but failing until step 8; use the migration task):
   ```bash
   aws ecs run-task --cluster tessera --task-definition tessera-migrate --enable-execute-command \
     --launch-type FARGATE --overrides '{"containerOverrides":[{"name":"migrate","command":["sleep","900"]}]}' \
     --network-configuration "awsvpcConfiguration={subnets=[<private subnets>],securityGroups=[<task sg>]}"
   aws ecs execute-command --cluster tessera --task <task id> --container migrate --interactive --command "python"
   ```
   Then, with the master password from the secret `terraform output database_master_secret_arn`
   names:
   ```python
   import psycopg
   with psycopg.connect(host="<database_endpoint>", dbname="tessera", user="tessera_admin",
                        password="<master password>", sslmode="require", autocommit=True) as c:
       c.execute("CREATE ROLE tessera_app LOGIN PASSWORD '<new password>'")
       c.execute("GRANT ALL ON DATABASE tessera TO tessera_app")
       c.execute("ALTER SCHEMA public OWNER TO tessera_app")
   ```
   Stop the task when done.
7. **Secrets.** Set each `tessera/*` secret in Secrets Manager (the list and formats are in
   `infra/prod/secrets.tf`):
   - `database-url`: `postgresql+psycopg://tessera_app:<password>@<database_endpoint>/tessera?sslmode=require`
   - `secret-key`: `python -c "import secrets; print(secrets.token_urlsafe(48))"`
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
   and set the repository variables from `terraform output github_variables`. Then run
   **Actions → Deploy → Run workflow** on `main`. It builds the image, migrates, rolls out the
   app and worker, and publishes the frontend.
9. **Check.** `https://tesserari.com/signup` loads; `https://tesserari.com/api/...` reaches the
   app; the `tessera-worker-silent` alarm goes to OK within 15 minutes.

After that, every release is **Actions → Deploy** on a commit on `main`. A Terraform
change to the task settings (`infra/prod/ecs.tf`) goes live with the next deploy.

## Running a pilot company

All commands run in a task (`aws ecs execute-command … --command "python -m app.pilot …"`)
or anywhere with production's `TESSERA_*` settings.

| Step | Command |
|---|---|
| Create the company, free until a day (inclusive, Toronto time). Its admin gets the "company is ready" email. | `python -m app.pilot create --name "Acme" --slug acme --admin-email ada@acme.com --admin-name "Ada" --until 2027-04-30` |
| See every pilot and its state | `python -m app.pilot list` |
| Give it more time | `python -m app.pilot extend acme --until 2027-05-31` |
| End it now | `python -m app.pilot end acme` |
| The baseline write-up (Markdown) | `python -m app.pilot report acme [--from 2027-02-01] [--to 2027-04-30]` |

While the pilot runs:
- Admins are emailed 14 and 3 days before the end, and on the day it ends.
- The home page says the company is on a free pilot until the end date. No Stripe, no
  card; API keys are free too.
- After the last day, every page and API call answers 402 "Your company's Tessera pilot
  ended on …". The company admin's **Admin → Billing → Subscribe** opens Stripe Checkout
  for the company's current users and API keys. Once paid, the company is active again
  with nothing lost; seats and keys keep syncing as usual.

### Getting the two teams live

1. The company admin signs in with the emailed code, then connects SSO (**Admin → SSO**).
2. Each pilot team asks for a team space; the admin approves both (**Admin → Team spaces**).
3. Each team builds the ticket types it receives, with an intake form that asks for what it
   usually chases by email.
4. The teams agree a start date to stop taking these requests by email.

## The baseline metrics

`python -m app.pilot report <slug>` prints, for the period:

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
