# Alarms emailed to var.ops_email. The worker's health comes from its own log lines
# (app/worker.py): "worker_error ..." on any failure, and every 5 minutes
# "worker_heartbeat failed_emails=N overdue_scans=N".

resource "aws_sns_topic" "alarms" {
  name              = "${local.name}-alarms"
  kms_master_key_id = aws_kms_key.data.arn
}

resource "aws_sns_topic_subscription" "ops" {
  topic_arn = aws_sns_topic.alarms.arn
  protocol  = "email"
  endpoint  = var.ops_email
}

# RDS writes its logs here; created first so they're encrypted and expire like the rest.
resource "aws_cloudwatch_log_group" "rds" {
  #checkov:skip=CKV_AWS_338:Kept 90 days on purpose (docs/infrastructure.md): logs hold IPs and email addresses.
  for_each          = toset(["postgresql", "upgrade"])
  name              = "/aws/rds/instance/${local.name}/${each.key}"
  retention_in_days = 90
  kms_key_id        = aws_kms_key.data.arn
}

locals {
  worker_metrics = {
    WorkerErrors     = "\"worker_error\""
    WorkerHeartbeats = "\"worker_heartbeat\""
    # A heartbeat that doesn't say =0 reports some.
    FailedEmails = "\"worker_heartbeat\" -\"failed_emails=0\""
    OverdueScans = "\"worker_heartbeat\" -\"overdue_scans=0\""
  }
}

resource "aws_cloudwatch_log_metric_filter" "worker" {
  for_each       = local.worker_metrics
  name           = each.key
  log_group_name = aws_cloudwatch_log_group.service["worker"].name
  pattern        = each.value
  metric_transformation {
    name          = each.key
    namespace     = "Tessera"
    value         = "1"
    default_value = "0"
  }
}

locals {
  alarms = {
    "worker-errors" = {
      description = "The worker logged a failure (CloudWatch /tessera/worker, search worker_error)."
      metric      = "WorkerErrors"
      period      = 300
      comparison  = "GreaterThanOrEqualToThreshold"
      threshold   = 1
      missing     = "notBreaching"
    }
    "failed-emails" = {
      description = "Ticket emails have failed for good (notification_queue rows marked failed)."
      metric      = "FailedEmails"
      period      = 600
      comparison  = "GreaterThanOrEqualToThreshold"
      threshold   = 1
      missing     = "notBreaching"
    }
    "overdue-scans" = {
      description = "Uploads have waited over 30 minutes for a virus scan result; nobody can download them."
      metric      = "OverdueScans"
      period      = 600
      comparison  = "GreaterThanOrEqualToThreshold"
      threshold   = 1
      missing     = "notBreaching"
    }
    "worker-silent" = {
      description = "No worker heartbeat for 15 minutes: emails, SLA warnings and scans have stopped."
      metric      = "WorkerHeartbeats"
      period      = 900
      comparison  = "LessThanThreshold"
      threshold   = 1
      missing     = "breaching"
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "worker" {
  for_each            = local.alarms
  alarm_name          = "${local.name}-${each.key}"
  alarm_description   = each.value.description
  namespace           = "Tessera"
  metric_name         = each.value.metric
  statistic           = "Sum"
  period              = each.value.period
  evaluation_periods  = 1
  comparison_operator = each.value.comparison
  threshold           = each.value.threshold
  treat_missing_data  = each.value.missing
  alarm_actions       = [aws_sns_topic.alarms.arn]
  ok_actions          = [aws_sns_topic.alarms.arn]
}

resource "aws_cloudwatch_metric_alarm" "api_5xx" {
  alarm_name          = "${local.name}-api-5xx"
  alarm_description   = "The API answered 10 or more server errors in 5 minutes (CloudWatch /tessera/app)."
  namespace           = "AWS/ApplicationELB"
  metric_name         = "HTTPCode_Target_5XX_Count"
  dimensions          = { LoadBalancer = aws_lb.main.arn_suffix }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 10
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]
  ok_actions          = [aws_sns_topic.alarms.arn]
}

resource "aws_cloudwatch_metric_alarm" "api_unhealthy" {
  alarm_name          = "${local.name}-api-unhealthy"
  alarm_description   = "Fewer than one healthy API task for 5 minutes."
  namespace           = "AWS/ApplicationELB"
  metric_name         = "HealthyHostCount"
  dimensions          = { LoadBalancer = aws_lb.main.arn_suffix, TargetGroup = aws_lb_target_group.app.arn_suffix }
  statistic           = "Minimum"
  period              = 60
  evaluation_periods  = 5
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]
  ok_actions          = [aws_sns_topic.alarms.arn]
}

resource "aws_cloudwatch_metric_alarm" "db_storage" {
  alarm_name          = "${local.name}-db-storage"
  alarm_description   = "Under 10 GB of database storage free (autoscaling raises it up to 500 GB)."
  namespace           = "AWS/RDS"
  metric_name         = "FreeStorageSpace"
  dimensions          = { DBInstanceIdentifier = aws_db_instance.main.identifier }
  statistic           = "Minimum"
  period              = 300
  evaluation_periods  = 1
  comparison_operator = "LessThanThreshold"
  threshold           = 10 * 1024 * 1024 * 1024
  alarm_actions       = [aws_sns_topic.alarms.arn]
  ok_actions          = [aws_sns_topic.alarms.arn]
}

resource "aws_cloudwatch_metric_alarm" "db_cpu" {
  alarm_name          = "${local.name}-db-cpu"
  alarm_description   = "Database CPU over 80% for 15 minutes."
  namespace           = "AWS/RDS"
  metric_name         = "CPUUtilization"
  dimensions          = { DBInstanceIdentifier = aws_db_instance.main.identifier }
  statistic           = "Average"
  period              = 300
  evaluation_periods  = 3
  comparison_operator = "GreaterThanThreshold"
  threshold           = 80
  alarm_actions       = [aws_sns_topic.alarms.arn]
  ok_actions          = [aws_sns_topic.alarms.arn]
}
