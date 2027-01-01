# One image (backend/Dockerfile), three task definitions: the API behind the load balancer,
# the worker, and a one-off migration task the deploy workflow runs before each rollout.
#
# Deploys (.github/workflows/deploy.yml) register new revisions that differ only in the
# image, so the services ignore task_definition changes here. A settings change made in this
# file creates a new revision too; it goes live with the next deploy.

resource "aws_ecr_repository" "backend" {
  name                 = "${local.name}-backend"
  image_tag_mutability = "IMMUTABLE" # tags are commit SHAs
  image_scanning_configuration {
    scan_on_push = true
  }
  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = aws_kms_key.data.arn
  }
}

resource "aws_ecr_lifecycle_policy" "backend" {
  repository = aws_ecr_repository.backend.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last 30 images (rollback targets)"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 30 }
      action       = { type = "expire" }
    }]
  })
}

resource "aws_ecs_cluster" "main" {
  name = local.name
  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

resource "aws_cloudwatch_log_group" "service" {
  #checkov:skip=CKV_AWS_338:Kept 90 days on purpose (docs/infrastructure.md): logs hold IPs and email addresses.
  for_each          = toset(["app", "worker", "dbsetup", "migrate"])
  name              = "/tessera/${each.key}"
  retention_in_days = 90
  kms_key_id        = aws_kms_key.data.arn
}

locals {
  image = "${aws_ecr_repository.backend.repository_url}:initial" # replaced by every deploy

  environment = [for name, value in {
    TESSERA_ENVIRONMENT                    = "production"
    TESSERA_SECURE_COOKIES                 = "true"
    TESSERA_BASE_DOMAIN                    = var.domain
    TESSERA_PUBLIC_BASE_URL                = "https://${var.domain}"
    TESSERA_HOME_REGION                    = local.region
    AWS_REGION                             = local.region
    TESSERA_KMS_KEY_ID                     = aws_kms_alias.secrets.name
    TESSERA_STORAGE_BACKEND                = "s3"
    TESSERA_S3_BUCKET                      = aws_s3_bucket.files.id
    TESSERA_EMAIL_BACKEND                  = "smtp"
    TESSERA_SMTP_HOST                      = "email-smtp.${local.region}.amazonaws.com"
    TESSERA_SMTP_PORT                      = "587"
    TESSERA_SMTP_USE_TLS                   = "true"
    TESSERA_EMAIL_FROM                     = "Tesserari <no-reply@${var.domain}>"
    TESSERA_STRIPE_PRICE_ID                = var.stripe_price_id
    TESSERA_SALES_EMAIL                    = var.ops_email # pilot requests from /pilot
    TESSERA_STRIPE_API_KEY_PRICE_ID        = var.stripe_api_key_price_id
    TESSERA_STRIPE_PORTAL_CONFIGURATION_ID = var.stripe_portal_configuration_id
    # Who may vouch for the client IP in X-Forwarded-For (app/core/proxy.py): the load
    # balancer (its subnets) and CloudFront (its origin-facing ranges, which the balancer
    # appends). The rightmost address that is neither is the visitor's, so per-IP limits
    # count people, not edge servers. AWS updates the ranges; re-apply picks them up.
    TESSERA_TRUSTED_PROXIES = join(",", concat(
      aws_subnet.public[*].cidr_block,
      sort([for e in data.aws_ec2_managed_prefix_list.cloudfront.entries : e.cidr]),
    ))
  } : { name = name, value = value }]

  container_secrets = [for key, name in local.app_secrets : {
    name      = name
    valueFrom = aws_secretsmanager_secret.app[key].arn
  }]

  # Root filesystem is read-only; uploads are spooled to /tmp while they're received.
  container = {
    essential              = true
    image                  = local.image
    environment            = local.environment
    secrets                = local.container_secrets
    readonlyRootFilesystem = true
    mountPoints            = [{ sourceVolume = "tmp", containerPath = "/tmp" }]
    linuxParameters        = { initProcessEnabled = true } # ECS Exec (docs/pilot.md)
  }
}

resource "aws_ecs_task_definition" "app" {
  family                   = "${local.name}-app"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn
  skip_destroy             = true
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }
  volume {
    name = "tmp"
  }
  container_definitions = jsonencode([merge(local.container, {
    name         = "app"
    portMappings = [{ containerPort = 8000, protocol = "tcp" }]
    healthCheck = {
      command     = ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"]
      interval    = 30
      timeout     = 5
      retries     = 3
      startPeriod = 20
    }
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.service["app"].name
        awslogs-region        = local.region
        awslogs-stream-prefix = "app"
      }
    }
  })])
}

resource "aws_ecs_task_definition" "worker" {
  family                   = "${local.name}-worker"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn
  skip_destroy             = true
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }
  volume {
    name = "tmp"
  }
  container_definitions = jsonencode([merge(local.container, {
    name    = "worker"
    command = ["python", "-m", "app.worker"]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.service["worker"].name
        awslogs-region        = local.region
        awslogs-stream-prefix = "worker"
      }
    }
  })])
}

# Makes the app's database role match tessera/database-url (app/core/dbsetup.py), as the
# master. It gets only the two secrets it needs, has no task role (it calls no AWS API), and
# its execution role is the only one that can read the master password (iam.tf).
resource "aws_ecs_task_definition" "dbsetup" {
  family                   = "${local.name}-dbsetup"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = aws_iam_role.dbsetup_execution.arn
  skip_destroy             = true
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }
  container_definitions = jsonencode([{
    name                   = "dbsetup"
    essential              = true
    image                  = local.image
    command                = ["python", "-m", "app.core.dbsetup"]
    readonlyRootFilesystem = true
    environment            = [{ name = "TESSERA_DB_MASTER_USER", value = aws_db_instance.main.username }]
    secrets = [
      { name = "TESSERA_DATABASE_URL", valueFrom = aws_secretsmanager_secret.app["database-url"].arn },
      { name = "TESSERA_DB_MASTER_PASSWORD", valueFrom = "${local.master_secret_arn}:password::" },
    ]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.service["dbsetup"].name
        awslogs-region        = local.region
        awslogs-stream-prefix = "dbsetup"
      }
    }
  }])
}

resource "aws_ecs_task_definition" "migrate" {
  family                   = "${local.name}-migrate"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn
  skip_destroy             = true
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }
  volume {
    name = "tmp"
  }
  container_definitions = jsonencode([merge(local.container, {
    name    = "migrate"
    command = ["python", "-m", "app.core.migrations"]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.service["migrate"].name
        awslogs-region        = local.region
        awslogs-stream-prefix = "migrate"
      }
    }
  })])
}

resource "aws_ecs_service" "app" {
  name                   = "${local.name}-app"
  cluster                = aws_ecs_cluster.main.id
  task_definition        = aws_ecs_task_definition.app.arn
  desired_count          = var.app_count
  launch_type            = "FARGATE"
  enable_execute_command = true
  propagate_tags         = "SERVICE"

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.tasks.id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.app.arn
    container_name   = "app"
    container_port   = 8000
  }

  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  health_check_grace_period_seconds = 30

  lifecycle {
    ignore_changes = [task_definition] # deploys own the running revision
  }
  depends_on = [aws_lb_listener.https]
}

resource "aws_ecs_service" "worker" {
  name                   = "${local.name}-worker"
  cluster                = aws_ecs_cluster.main.id
  task_definition        = aws_ecs_task_definition.worker.arn
  desired_count          = 1 # safe to raise: emails and jobs are claimed with row locks
  launch_type            = "FARGATE"
  enable_execute_command = true
  propagate_tags         = "SERVICE"

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.tasks.id]
    assign_public_ip = false
  }

  # Replace the worker before stopping the old one; it stops cleanly on SIGTERM.
  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  lifecycle {
    ignore_changes = [task_definition]
  }
}
