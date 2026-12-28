# The app's secrets are created empty: their values are set by hand (docs/pilot.md, "First
# deploy"), so they never pass through Terraform or its state. ECS injects each into the
# tasks as the TESSERA_* variable on the right (ecs.tf).

locals {
  app_secrets = {
    "secret-key"            = "TESSERA_SECRET_KEY"            # python -c "import secrets; print(secrets.token_urlsafe(48))"
    "database-url"          = "TESSERA_DATABASE_URL"          # postgresql+psycopg://tessera_app:...@<rds endpoint>/tessera?sslmode=require
    "stripe-secret-key"     = "TESSERA_STRIPE_SECRET_KEY"     # live secret or restricted key
    "stripe-webhook-secret" = "TESSERA_STRIPE_WEBHOOK_SECRET" # from the live webhook endpoint
    "smtp-username"         = "TESSERA_SMTP_USERNAME"         # SES SMTP credentials
    "smtp-password"         = "TESSERA_SMTP_PASSWORD"
  }
}

resource "aws_secretsmanager_secret" "app" {
  #checkov:skip=CKV2_AWS_57:App secrets and API keys are set by hand; RDS rotates the database master itself.
  for_each                = local.app_secrets
  name                    = "tessera/${each.key}"
  description             = "Injected into the Tessera tasks as ${each.value}"
  kms_key_id              = aws_kms_key.data.arn
  recovery_window_in_days = 7
}
