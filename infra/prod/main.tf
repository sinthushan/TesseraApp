# Tessera production (docs/infrastructure.md). Everything that stores customer data is in
# ca-central-1; us-east-1 holds only CloudFront's certificate and web ACL, which CloudFront
# requires there and which hold no customer data.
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

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  name       = "tessera"
  account_id = data.aws_caller_identity.current.account_id
  region     = data.aws_region.current.region
  azs        = ["ca-central-1a", "ca-central-1b"]
}
