################################################################################
# outputs.tf
################################################################################
output "alb_dns_name" {
  description = "Public URL of the load balancer"
  value       = "http://${aws_lb.main.dns_name}"
}

output "ec2_public_ip" {
  description = "EC2 instance public IP (for SSH)"
  value       = aws_instance.app.public_ip
}

output "s3_bucket_name" {
  description = "Name of the S3 uploads bucket"
  value       = aws_s3_bucket.uploads.id
}

output "rds_endpoint" {
  description = "RDS PostgreSQL endpoint"
  value       = aws_db_instance.postgres.address
}
