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

variable "ops_email" {
  description = "Where alarms are emailed (confirm the SNS subscription email after apply)."
  type        = string
}

variable "github_repository" {
  description = "owner/name of the repository whose 'production' environment may deploy."
  type        = string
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
