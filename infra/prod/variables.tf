variable "domain" {
  description = "The public site's domain; companies get <slug>.<domain>."
  type        = string
  default     = "tesserari.com"
}

variable "dmarc_policy" {
  description = "DMARC policy for the whole domain (Google Workspace mail too): none, quarantine or reject. Start with none."
  type        = string
  default     = "none"
  validation {
    condition     = contains(["none", "quarantine", "reject"], var.dmarc_policy)
    error_message = "dmarc_policy must be none, quarantine or reject."
  }
}

variable "google_site_verification" {
  description = "Google Search Console's TXT value for the domain (google-site-verification=...). Empty: no record."
  type        = string
  default     = ""
  validation {
    condition     = var.google_site_verification == "" || startswith(var.google_site_verification, "google-site-verification=")
    error_message = "google_site_verification must start with google-site-verification=."
  }
}

variable "ops_email" {
  description = "Where alarms are emailed (confirm the SNS subscription email after apply)."
  type        = string
}

variable "github_repository" {
  description = "owner/name of the repository whose 'production' environment may deploy."
  type        = string
}

variable "github_oidc_subject" {
  description = <<-EOT
    How GitHub names the repository in its OIDC tokens, before ":environment:...". Repositories
    using GitHub's immutable subjects add the numeric IDs: "repo:owner@<owner id>/name@<repo id>";
    see `gh api repos/<owner>/<name>/actions/oidc/customization/sub` (sub_claim_prefix). Null
    means the name-only form, "repo:<github_repository>".
  EOT
  type        = string
  default     = null
  validation {
    condition     = var.github_oidc_subject == null || can(regex("^repo:[^:]+$", var.github_oidc_subject))
    error_message = "github_oidc_subject must look like repo:owner@123/name@456 (no environment part)."
  }
}

variable "app_count" {
  description = "API tasks behind the load balancer (two, one per availability zone)."
  type        = number
  default     = 2
}

variable "db_instance_class" {
  description = "RDS instance class. A pilot's volumes fit comfortably on the smallest Graviton class."
  type        = string
  default     = "db.t4g.medium"
}

variable "stripe_price_id" {
  description = "Live per-seat price (CA$100/month)."
  type        = string
  default     = ""
}

variable "stripe_api_key_price_id" {
  description = "Live per-API-key price (CA$50/month)."
  type        = string
  default     = ""
}

variable "stripe_portal_configuration_id" {
  description = "Live Customer Portal configuration with subscription updates disabled."
  type        = string
  default     = ""
}

variable "rate_limit_per_5_minutes" {
  description = "Requests per client IP per 5 minutes before WAF blocks it. A whole office often shares one IP."
  type        = number
  default     = 10000
}
