# Configure provider credentials via environment variables (e.g. YC_TOKEN or YC_SERVICE_ACCOUNT_KEY_FILE),
# never hardcode tokens or keys in Terraform files.
provider "yandex" {
  cloud_id  = var.cloud_id
  folder_id = var.folder_id
  zone      = var.zone
}
