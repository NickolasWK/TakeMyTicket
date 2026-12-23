output "alb_url" {
  description = "Public URL of the Application Load Balancer."
  value       = module.alb.alb_url
}

output "alb_public_ip" {
  description = "Static public IPv4 of the Application Load Balancer."
  value       = module.alb.alb_public_ip
}

output "public_bucket_name" {
  description = "Public Object Storage bucket for static assets and event covers."
  value       = module.storage.public_bucket_name
}

output "public_bucket_base_url" {
  description = "Public HTTPS base URL of the static bucket."
  value       = module.storage.public_bucket_base_url
}

output "private_bucket_name" {
  description = "Private Object Storage bucket for QR ticket PNGs."
  value       = module.storage.private_bucket_name
}

output "ydb_api_endpoint" {
  description = "Serverless YDB gRPC endpoint."
  value       = module.ydb.ydb_api_endpoint
}

output "ydb_database_path" {
  description = "Serverless YDB database path."
  value       = module.ydb.database_path
}

output "qr_function_url" {
  description = "HTTP invocation URL for optional QR generator Cloud Function."
  value       = length(module.function_qr) > 0 ? module.function_qr[0].function_invoke_url : ""
}

output "app_private_ips" {
  description = "Private IPv4 addresses of backend VMs."
  value       = module.compute.app_private_ips
}

output "app_public_ips" {
  description = "Public IPv4 addresses of backend VMs (empty when placed in private subnet)."
  value       = module.compute.app_public_ips
}

output "bastion_public_ip" {
  description = "Public IPv4 address of bastion host (if enabled)."
  value       = module.compute.bastion_public_ip
}

output "monitoring_dashboard_id" {
  description = "Yandex Monium / Monitoring dashboard ID."
  value       = module.monitoring.dashboard_id
}

output "backend_s3_access_key" {
  description = "Static S3 access key for backend VM."
  value       = yandex_iam_service_account_static_access_key.backend_s3.access_key
}

output "backend_s3_secret_key" {
  description = "Static S3 secret key for backend VM (sensitive)."
  value       = yandex_iam_service_account_static_access_key.backend_s3.secret_key
  sensitive   = true
}
