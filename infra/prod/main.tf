# Tessera production (docs/infrastructure.md). Everything that stores customer data is in
# ca-central-1; us-east-1 holds only CloudFront's certificate and web ACL, which CloudFront
# requires there and which hold no customer data. DNS is at Cloudflare (edge.tf).
#
#   terraform init -backend-config=backend.hcl
#   terraform plan -var-file=prod.tfvars

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 5.30"
    }
  }
  # bucket, key, region, kms_key_id and use_lockfile come from backend.hcl (see
  # backend.hcl.example); infra/bootstrap creates the bucket.
  backend "s3" {}
}

provider "aws" {
  region = "ca-central-1"
  default_tags {
    tags = { Project = "tessera", ManagedBy = "terraform", Stack = "prod" }
  }
}

# Only for what CloudFront requires in us-east-1: its certificate and its web ACL.
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"
  default_tags {
    tags = { Project = "tessera", ManagedBy = "terraform", Stack = "prod" }
  }
}

# DNS records at Cloudflare. The token comes from CLOUDFLARE_API_TOKEN (scoped to DNS edit on
# this one zone; docs/pilot.md), never from a file in the repo.
provider "cloudflare" {}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  name       = "tessera"
  account_id = data.aws_caller_identity.current.account_id
  region     = data.aws_region.current.region
  azs        = ["ca-central-1a", "ca-central-1b"]
}
