# PostgreSQL 16, Multi-AZ, encrypted, never publicly reachable. RDS keeps the master password
# in Secrets Manager itself (it never enters Terraform state) and rotates it. The app connects
# as its own role, tessera_app, whose URL is in the tessera/database-url secret; each deploy's
# tessera-dbsetup task (ecs.tf) creates the role or resets its password to match. Master
# rotation never interrupts the app.

locals {
  master_secret_arn = aws_db_instance.main.master_user_secret[0].secret_arn
}

resource "aws_db_subnet_group" "main" {
  name       = local.name
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_db_parameter_group" "main" {
  name   = "${local.name}-pg16"
  family = "postgres16"
  parameter {
    name         = "rds.force_ssl"
    value        = "1"
    apply_method = "pending-reboot" # how RDS stores it; "immediate" would show as a change on every plan
  }
}

resource "aws_db_instance" "main" {
  #checkov:skip=CKV_AWS_161:The app uses a password role (tessera_app); IAM auth would need token refresh in the pool.
  #checkov:skip=CKV2_AWS_30:Query logging is off on purpose: statements contain ticket content.
  identifier     = local.name
  engine         = "postgres"
  engine_version = "16"
  instance_class = var.db_instance_class
  db_name        = "tessera"
  username       = "tessera_admin"

  manage_master_user_password   = true
  master_user_secret_kms_key_id = aws_kms_key.data.arn

  allocated_storage     = 50
  max_allocated_storage = 500
  storage_type          = "gp3"
  storage_encrypted     = true
  kms_key_id            = aws_kms_key.data.arn

  multi_az               = true
  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [aws_security_group.db.id]
  publicly_accessible    = false
  parameter_group_name   = aws_db_parameter_group.main.name

  backup_retention_period    = 14
  backup_window              = "07:00-08:00" # 02:00–03:00 Toronto
  maintenance_window         = "sun:08:00-sun:09:00"
  copy_tags_to_snapshot      = true
  deletion_protection        = true
  skip_final_snapshot        = false
  final_snapshot_identifier  = "${local.name}-final"
  auto_minor_version_upgrade = true

  performance_insights_enabled    = true
  performance_insights_kms_key_id = aws_kms_key.data.arn
  monitoring_interval             = 60
  monitoring_role_arn             = aws_iam_role.rds_monitoring.arn
  enabled_cloudwatch_logs_exports = ["postgresql", "upgrade"]

  lifecycle {
    prevent_destroy = true
  }
  depends_on = [aws_cloudwatch_log_group.rds] # so RDS doesn't create them unencrypted
}

resource "aws_iam_role" "rds_monitoring" {
  name = "${local.name}-rds-monitoring"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "monitoring.rds.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "rds_monitoring" {
  role       = aws_iam_role.rds_monitoring.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonRDSEnhancedMonitoringRole"
}
