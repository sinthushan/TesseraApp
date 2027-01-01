# How requests arrive: Cloudflare DNS → CloudFront (with WAF) → either the frontend bucket or, for
# /api/*, the load balancer in ca-central-1. CloudFront never caches /api/* and forwards every
# header, Host included, so the app still sees which company's subdomain was asked for. The
# load balancer only answers CloudFront: its security group admits only CloudFront's
# addresses, and it serves only requests carrying the secret origin header.

# --- load balancer (ca-central-1) ---

resource "random_password" "origin_header" {
  length  = 48
  special = false
}

resource "aws_lb" "main" {
  #checkov:skip=CKV2_AWS_28:WAF is on CloudFront, the only client the load balancer accepts.
  name                       = local.name
  load_balancer_type         = "application"
  subnets                    = aws_subnet.public[*].id
  security_groups            = [aws_security_group.alb.id]
  drop_invalid_header_fields = true
  enable_deletion_protection = true
  access_logs {
    bucket  = aws_s3_bucket.logs.id
    prefix  = "alb"
    enabled = true
  }
  depends_on = [aws_s3_bucket_policy.logs]
}

resource "aws_lb_target_group" "app" {
  #checkov:skip=CKV_AWS_378:TLS ends at the ALB; the hop to the tasks stays in private subnets, and only the ALB may reach them.
  name                 = "${local.name}-app"
  port                 = 8000
  protocol             = "HTTP"
  target_type          = "ip"
  vpc_id               = aws_vpc.main.id
  deregistration_delay = 30
  health_check {
    path                = "/healthz"
    matcher             = "200"
    interval            = 15
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.main.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = aws_acm_certificate_validation.alb.certificate_arn
  default_action {
    type = "fixed-response"
    fixed_response {
      content_type = "text/plain"
      message_body = "Forbidden"
      status_code  = "403"
    }
  }
}

resource "aws_lb_listener_rule" "from_cloudfront" {
  listener_arn = aws_lb_listener.https.arn
  priority     = 1
  condition {
    http_header {
      http_header_name = "X-Origin-Verify"
      values           = [random_password.origin_header.result]
    }
  }
  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.app.arn
  }
}

# --- frontend bucket (static build; no customer data) ---

resource "aws_s3_bucket" "frontend" {
  #checkov:skip=CKV_AWS_144:Static build output; rebuilt by every deploy.
  #checkov:skip=CKV_AWS_145:Public website assets; CloudFront OAC reads them with SSE-S3.
  #checkov:skip=CKV2_AWS_62:Nothing consumes events from the frontend bucket.
  bucket = "${local.name}-frontend-${local.account_id}"
}

resource "aws_s3_bucket_versioning" "frontend" {
  bucket = aws_s3_bucket.frontend.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "frontend" {
  bucket = aws_s3_bucket.frontend.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "frontend" {
  bucket                  = aws_s3_bucket.frontend.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "frontend" {
  bucket = aws_s3_bucket.frontend.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "frontend" {
  bucket = aws_s3_bucket.frontend.id
  rule {
    id     = "old-builds"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 30
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

resource "aws_s3_bucket_logging" "frontend" {
  bucket        = aws_s3_bucket.frontend.id
  target_bucket = aws_s3_bucket.logs.id
  target_prefix = "s3/frontend/"
}

resource "aws_s3_bucket_policy" "frontend" {
  bucket = aws_s3_bucket.frontend.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "CloudFrontReads"
        Effect    = "Allow"
        Principal = { Service = "cloudfront.amazonaws.com" }
        Action    = "s3:GetObject"
        Resource  = "${aws_s3_bucket.frontend.arn}/*"
        Condition = { StringEquals = { "AWS:SourceArn" = aws_cloudfront_distribution.main.arn } }
      },
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [aws_s3_bucket.frontend.arn, "${aws_s3_bucket.frontend.arn}/*"]
        Condition = { Bool = { "aws:SecureTransport" = "false" } }
      },
    ]
  })
}

# --- CloudFront ---

resource "aws_cloudfront_origin_access_control" "frontend" {
  name                              = "${local.name}-frontend"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

# The app is a single-page app: any path that isn't a file is index.html. Done here rather
# than with custom error responses, which would also turn the API's own 403s and 404s into
# index.html.
# The public pages prerendered by the frontend build. One list, shared with the build and the app.
locals {
  public_pages = [for p in jsondecode(file("${path.module}/../../frontend/src/lib/seoPages.json")) : p.path]
}

# Runs on every request for the frontend, before the cache:
# - www.<domain> moves permanently to <domain> (one address for search engines);
# - on the public site, a prerendered page gets its finished HTML from /prerendered/;
# - company sites get their own robots.txt and no sitemap (the public site's are files in S3);
# - every other path without a file extension gets the app shell, /index.html.
resource "aws_cloudfront_function" "spa" {
  name    = "${local.name}-spa"
  runtime = "cloudfront-js-2.0"
  publish = true
  code    = <<-JS
    var DOMAIN = '${var.domain}';
    var PAGES = ${jsonencode(local.public_pages)};

    function query(qs) {
      var parts = [];
      for (var key in qs) {
        var v = qs[key];
        if (v.multiValue) { for (var i = 0; i < v.multiValue.length; i++) parts.push(key + '=' + v.multiValue[i].value); }
        else parts.push(key + '=' + v.value);
      }
      return parts.length ? '?' + parts.join('&') : '';
    }

    function handler(event) {
      var request = event.request;
      var host = request.headers.host ? request.headers.host.value.toLowerCase() : '';
      var uri = request.uri;
      if (host === 'www.' + DOMAIN) {
        return { statusCode: 301, statusDescription: 'Moved Permanently',
          headers: { location: { value: 'https://' + DOMAIN + uri + query(request.querystring) } } };
      }
      if (host === DOMAIN) {
        var path = uri.length > 1 && uri.charAt(uri.length - 1) === '/' ? uri.slice(0, -1) : uri;
        if (PAGES.indexOf(path) !== -1) {
          request.uri = '/prerendered' + (path === '/' ? '' : path) + '/index.html';
          return request;
        }
      } else if (uri === '/robots.txt') {
        return { statusCode: 200, statusDescription: 'OK',
          headers: { 'content-type': { value: 'text/plain; charset=utf-8' }, 'cache-control': { value: 'max-age=3600' } },
          body: { encoding: 'text', data: 'User-agent: *\nDisallow: /api/\n' } };
      } else if (uri === '/sitemap.xml') {
        return { statusCode: 404, statusDescription: 'Not Found' };
      }
      if (uri.indexOf('.') === -1) {
        request.uri = '/index.html';
      }
      return request;
    }
  JS
}

# Runs on every frontend response: company sites (and any other address but the public site)
# tell search engines not to index them, so customers' names never appear in search results.
# A header rather than a robots.txt block: a crawler has to fetch a page to see "noindex".
resource "aws_cloudfront_function" "noindex" {
  name    = "${local.name}-noindex"
  runtime = "cloudfront-js-2.0"
  publish = true
  code    = <<-JS
    var DOMAIN = '${var.domain}';

    function handler(event) {
      var host = event.request.headers.host ? event.request.headers.host.value.toLowerCase() : '';
      if (host !== DOMAIN) {
        event.response.headers['x-robots-tag'] = { value: 'noindex, nofollow' };
      }
      return event.response;
    }
  JS
}

data "aws_cloudfront_cache_policy" "optimized" {
  name = "Managed-CachingOptimized"
}

data "aws_cloudfront_cache_policy" "disabled" {
  name = "Managed-CachingDisabled"
}

data "aws_cloudfront_origin_request_policy" "all_viewer" {
  name = "Managed-AllViewer" # every header (Host, cookies), query string
}

resource "aws_cloudfront_response_headers_policy" "security" {
  #checkov:skip=CKV_AWS_259:HSTS without preload: joining browsers' preload lists is hard to undo before launch.
  name = "${local.name}-security"
  security_headers_config {
    strict_transport_security {
      access_control_max_age_sec = 63072000
      include_subdomains         = true
      override                   = true
    }
    content_type_options {
      override = false # the app's own headers win (downloads set nosniff and a sandbox CSP)
    }
    frame_options {
      frame_option = "DENY"
      override     = false
    }
    referrer_policy {
      referrer_policy = "strict-origin-when-cross-origin"
      override        = false
    }
    # Everything the app loads is its own: scripts, fonts (self-hosted), API calls, downloads.
    # Inline styles are allowed because Mantine sets style attributes and injects <style>
    # tags; inline scripts are not. Redirects (Stripe, SSO) are navigations, which CSP doesn't
    # limit. override = false: attachment downloads keep their stricter sandbox policy.
    # Changing this? Check the production build with frontend/scripts/csp-preview.mjs first.
    content_security_policy {
      content_security_policy = local.content_security_policy
      override                = false
    }
  }
}

locals {
  content_security_policy = join("; ", [
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ])
}

resource "aws_cloudfront_distribution" "main" {
  #checkov:skip=CKV_AWS_86:Standard logs would hold request URLs and IPs outside Canada; ALB access logs (in Canada) cover /api.
  #checkov:skip=CKV_AWS_310:One origin per behavior; a failover origin wouldn't help a single-region app.
  #checkov:skip=CKV_AWS_374:Not geo-restricted: customers' staff travel.
  #checkov:skip=CKV2_AWS_47:The web ACL's rules are chosen in waf below; Log4j is covered by KnownBadInputs.
  enabled             = true
  is_ipv6_enabled     = true
  http_version        = "http2and3"
  price_class         = "PriceClass_100" # North America and Europe edges
  aliases             = [var.domain, "*.${var.domain}"]
  default_root_object = "index.html"
  web_acl_id          = aws_wafv2_web_acl.edge.arn
  comment             = "Tessera"

  origin {
    origin_id                = "frontend"
    domain_name              = aws_s3_bucket.frontend.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.frontend.id
  }

  origin {
    origin_id   = "api"
    domain_name = aws_lb.main.dns_name
    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "https-only"
      origin_ssl_protocols   = ["TLSv1.2"]
      origin_read_timeout    = 60
    }
    custom_header {
      name  = "X-Origin-Verify"
      value = random_password.origin_header.result
    }
  }

  default_cache_behavior {
    target_origin_id           = "frontend"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = data.aws_cloudfront_cache_policy.optimized.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.security.id
    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.spa.arn
    }
    function_association {
      event_type   = "viewer-response"
      function_arn = aws_cloudfront_function.noindex.arn
    }
  }

  ordered_cache_behavior {
    path_pattern               = "/api/*"
    target_origin_id           = "api"
    viewer_protocol_policy     = "https-only"
    allowed_methods            = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = data.aws_cloudfront_cache_policy.disabled.id
    origin_request_policy_id   = data.aws_cloudfront_origin_request_policy.all_viewer.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.security.id
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    acm_certificate_arn      = aws_acm_certificate_validation.cdn.certificate_arn
    ssl_support_method       = "sni-only"
    minimum_protocol_version = "TLSv1.2_2021"
  }
}

# --- WAF (CloudFront's web ACLs live in us-east-1; rules only, no request data kept) ---

resource "aws_wafv2_web_acl" "edge" {
  #checkov:skip=CKV2_AWS_31:WAF logs would hold request headers (cookies) outside Canada; metrics only.
  provider = aws.us_east_1
  name     = local.name
  scope    = "CLOUDFRONT"

  default_action {
    allow {}
  }

  # The app refuses bodies over 26 MB (app/core/body_limit.py); this stops a declared
  # oversized upload at the edge, before it crosses to Canada. WAF compares headers as text,
  # so the size is a pattern: 28,000,000 bytes or more.
  rule {
    name     = "oversized-request"
    priority = 0
    action {
      block {
        custom_response {
          response_code = 413
        }
      }
    }
    statement {
      regex_match_statement {
        regex_string = "^([0-9]{9,}|2[89][0-9]{6}|[3-9][0-9]{7})$"
        field_to_match {
          single_header {
            name = "content-length"
          }
        }
        text_transformation {
          priority = 0
          type     = "NONE"
        }
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "oversized-request"
      sampled_requests_enabled   = false
    }
  }

  rule {
    name     = "rate-per-ip"
    priority = 1
    action {
      block {
        custom_response {
          response_code = 429
        }
      }
    }
    statement {
      rate_based_statement {
        limit              = var.rate_limit_per_5_minutes
        aggregate_key_type = "IP"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "rate-per-ip"
      sampled_requests_enabled   = false
    }
  }

  rule {
    name     = "aws-ip-reputation"
    priority = 2
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        vendor_name = "AWS"
        name        = "AWSManagedRulesAmazonIpReputationList"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "aws-ip-reputation"
      sampled_requests_enabled   = false
    }
  }

  # Known exploit payloads (Log4j and similar). The broader common rule set is left out: it
  # blocks request bodies over 8 KB and flags ticket text that looks like HTML.
  rule {
    name     = "aws-known-bad-inputs"
    priority = 3
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        vendor_name = "AWS"
        name        = "AWSManagedRulesKnownBadInputsRuleSet"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "aws-known-bad-inputs"
      sampled_requests_enabled   = false
    }
  }

  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = local.name
    sampled_requests_enabled   = false
  }
}

# --- certificates: CloudFront's must be in us-east-1; the load balancer's in ca-central-1 ---

resource "aws_acm_certificate" "cdn" {
  provider                  = aws.us_east_1
  domain_name               = var.domain
  subject_alternative_names = ["*.${var.domain}"]
  validation_method         = "DNS"
  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_acm_certificate" "alb" {
  domain_name               = var.domain
  subject_alternative_names = ["*.${var.domain}"]
  validation_method         = "DNS"
  lifecycle {
    create_before_destroy = true
  }
}

# DNS for the domain is at Cloudflare (its registrar requires Cloudflare DNS). Terraform only
# adds Tessera's records and never touches others (Google Workspace's MX, SPF and DKIM).
# Every record is DNS-only: with Cloudflare's proxy on, requests (ticket content included)
# would pass through Cloudflare before reaching CloudFront and Canada.
data "cloudflare_zone" "main" {
  filter = {
    name = var.domain
  }
}

locals {
  zone_id = data.cloudflare_zone.main.zone_id
  # ACM uses one validation record per domain within an account: the apex and the wildcard
  # share it, in both Regions. It's created once, from CloudFront's certificate.
  validation = one([for dvo in aws_acm_certificate.cdn.domain_validation_options : dvo if dvo.domain_name == var.domain])
}

resource "cloudflare_dns_record" "validation" {
  zone_id = local.zone_id
  name    = trimsuffix(local.validation.resource_record_name, ".")
  type    = local.validation.resource_record_type
  content = trimsuffix(local.validation.resource_record_value, ".")
  ttl     = 1 # automatic
  proxied = false
  comment = "Tessera: ACM certificate validation"
}

resource "aws_acm_certificate_validation" "cdn" {
  provider                = aws.us_east_1
  certificate_arn         = aws_acm_certificate.cdn.arn
  validation_record_fqdns = [cloudflare_dns_record.validation.name]
}

resource "aws_acm_certificate_validation" "alb" {
  certificate_arn         = aws_acm_certificate.alb.arn
  validation_record_fqdns = [cloudflare_dns_record.validation.name]
  lifecycle {
    precondition {
      condition = alltrue([for dvo in aws_acm_certificate.alb.domain_validation_options :
      trimsuffix(dvo.resource_record_name, ".") == cloudflare_dns_record.validation.name])
      error_message = "The load balancer's certificate asks for a different validation record than CloudFront's; add a record for it in edge.tf."
    }
  }
}

# --- the site and each company's subdomain → CloudFront ---

resource "cloudflare_dns_record" "site" {
  for_each = toset([var.domain, "*.${var.domain}"]) # Cloudflare flattens the apex CNAME
  zone_id  = local.zone_id
  name     = each.key
  type     = "CNAME"
  content  = aws_cloudfront_distribution.main.domain_name
  ttl      = 1
  proxied  = false
  comment  = "Tessera: CloudFront"
}

# --- email: SES in ca-central-1, DKIM-signed, MAIL FROM on a subdomain, DMARC ---

resource "aws_sesv2_email_identity" "domain" {
  email_identity = var.domain
}

resource "cloudflare_dns_record" "dkim" {
  count   = 3
  zone_id = local.zone_id
  name    = "${aws_sesv2_email_identity.domain.dkim_signing_attributes[0].tokens[count.index]}._domainkey.${var.domain}"
  type    = "CNAME"
  content = "${aws_sesv2_email_identity.domain.dkim_signing_attributes[0].tokens[count.index]}.dkim.amazonses.com"
  ttl     = 1
  proxied = false
  comment = "Tessera: SES DKIM"
}

# MAIL FROM is a subdomain, so the main domain's MX and SPF stay Google Workspace's.
resource "aws_sesv2_email_identity_mail_from_attributes" "domain" {
  email_identity         = aws_sesv2_email_identity.domain.email_identity
  mail_from_domain       = "mail.${var.domain}"
  behavior_on_mx_failure = "USE_DEFAULT_VALUE"
}

resource "cloudflare_dns_record" "mail_from_mx" {
  zone_id  = local.zone_id
  name     = "mail.${var.domain}"
  type     = "MX"
  content  = "feedback-smtp.${local.region}.amazonses.com"
  priority = 10
  ttl      = 1
  comment  = "Tessera: SES MAIL FROM"
}

resource "cloudflare_dns_record" "mail_from_spf" {
  zone_id = local.zone_id
  name    = "mail.${var.domain}"
  type    = "TXT"
  content = "\"v=spf1 include:amazonses.com ~all\""
  ttl     = 1
  comment = "Tessera: SES MAIL FROM SPF"
}

# One DMARC record governs the whole domain, Google Workspace mail included. It starts at
# p=none (report only); raise it to quarantine once Workspace DKIM and SES DKIM both pass.
resource "cloudflare_dns_record" "dmarc" {
  zone_id = local.zone_id
  name    = "_dmarc.${var.domain}"
  type    = "TXT"
  content = "\"v=DMARC1; p=${var.dmarc_policy}; rua=mailto:${var.ops_email}\""
  ttl     = 1
  comment = "Tessera: DMARC (also covers Google Workspace mail)"
}

# Proves to Google Search Console that we own the domain (a "Domain" property). Public by
# design; created only once var.google_site_verification is set.
resource "cloudflare_dns_record" "google_site_verification" {
  count   = var.google_site_verification == "" ? 0 : 1
  zone_id = local.zone_id
  name    = var.domain
  type    = "TXT"
  content = "\"${var.google_site_verification}\""
  ttl     = 1
  comment = "Tessera: Google Search Console verification"
}
