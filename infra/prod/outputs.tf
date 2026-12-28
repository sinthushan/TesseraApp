# After apply: set the registrar's name servers, then copy the rest into the repository's
# Actions variables (Settings → Secrets and variables → Actions → Variables) for deploy.yml.

output "name_servers" {
  description = "Set these at the domain's registrar."
  value       = aws_route53_zone.main.name_servers
}

output "github_variables" {
  description = "Repository variables read by .github/workflows/deploy.yml."
  value = {
    AWS_DEPLOY_ROLE_ARN        = aws_iam_role.deploy.arn
    ECR_REPOSITORY             = aws_ecr_repository.backend.name
    ECS_CLUSTER                = aws_ecs_cluster.main.name
    PRIVATE_SUBNET_IDS         = join(",", aws_subnet.private[*].id)
    TASK_SECURITY_GROUP_ID     = aws_security_group.tasks.id
    FRONTEND_BUCKET            = aws_s3_bucket.frontend.id
    CLOUDFRONT_DISTRIBUTION_ID = aws_cloudfront_distribution.main.id
    BASE_DOMAIN                = var.domain
  }
}

output "database_endpoint" {
  description = "For the tessera/database-url secret."
  value       = aws_db_instance.main.address
}

output "database_master_secret_arn" {
  description = "RDS-managed master credentials (for creating the tessera_app role once)."
  value       = aws_db_instance.main.master_user_secret[0].secret_arn
}
