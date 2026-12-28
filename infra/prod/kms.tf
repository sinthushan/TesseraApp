# Two customer-managed keys in ca-central-1:
#  - tessera-data encrypts data at rest: the database, logs, secrets, alarms.
#  - tessera-secrets is the app's own key (TESSERA_KMS_KEY_ID). It encrypts each company's
#    SSO client secret (envelope encryption in app/core/crypto.py: only with the app's
#    encryption context, so the database's ciphertext is useless anywhere else) and, through
#    S3, ticket attachments (app/core/storage.py names this key on every upload).

data "aws_iam_policy_document" "data_key" {
  #checkov:skip=CKV_AWS_111:Standard key policy: the account root delegates access to IAM (iam.tf).
  #checkov:skip=CKV_AWS_356:In a key policy, "*" means this key.
  #checkov:skip=CKV_AWS_109:Standard key policy: the account root delegates access to IAM (iam.tf).
  statement {
    sid       = "AccountAdministers"
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${local.account_id}:root"]
    }
  }
  statement {
    sid       = "CloudWatchLogs"
    actions   = ["kms:Encrypt", "kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*", "kms:DescribeKey"]
    resources = ["*"]
    principals {
      type        = "Service"
      identifiers = ["logs.${local.region}.amazonaws.com"]
    }
    condition {
      test     = "ArnLike"
      variable = "kms:EncryptionContext:aws:logs:arn"
      values   = ["arn:aws:logs:${local.region}:${local.account_id}:log-group:*"]
    }
  }
  statement {
    sid       = "AlarmsPublishToEncryptedTopic"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey*"]
    resources = ["*"]
    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_kms_key" "data" {
  description         = "Tessera data at rest (RDS, S3 attachments, logs, secrets)"
  enable_key_rotation = true
  policy              = data.aws_iam_policy_document.data_key.json
}

resource "aws_kms_alias" "data" {
  name          = "alias/tessera-data"
  target_key_id = aws_kms_key.data.key_id
}

data "aws_iam_policy_document" "secrets_key" {
  #checkov:skip=CKV_AWS_111:Standard key policy: the account root delegates access to IAM (iam.tf).
  #checkov:skip=CKV_AWS_356:In a key policy, "*" means this key.
  #checkov:skip=CKV_AWS_109:Standard key policy: the account root delegates access to IAM (iam.tf).
  statement {
    sid       = "AccountAdministers"
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${local.account_id}:root"]
    }
  }
}

resource "aws_kms_key" "secrets" {
  description         = "Tessera app key: SSO client secrets and attachments"
  enable_key_rotation = true
  policy              = data.aws_iam_policy_document.secrets_key.json
}

resource "aws_kms_alias" "secrets" {
  name          = "alias/tessera-secrets" # TESSERA_KMS_KEY_ID
  target_key_id = aws_kms_key.secrets.key_id
}
