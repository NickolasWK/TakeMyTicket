variable "folder_id" {
  type = string
}

variable "project_name" {
  type = string
}

variable "env" {
  type = string
}

variable "suffix" {
  type = string
}

resource "yandex_storage_bucket" "public" {
  bucket        = "${var.project_name}-public-${var.env}-${var.suffix}"
  folder_id     = var.folder_id
  max_size      = 1073741824 # 1 GiB cap for educational stand safety
  force_destroy = true       # Allows clean terraform destroy on academic stand

  anonymous_access_flags {
    read        = true
    list        = false
    config_read = false
  }

  cors_rule {
    allowed_headers = ["*"]
    allowed_methods = ["GET", "HEAD"]
    allowed_origins = ["*"]
    max_age_seconds = 3600
  }
}

resource "yandex_storage_bucket" "private" {
  bucket        = "${var.project_name}-private-${var.env}-${var.suffix}"
  folder_id     = var.folder_id
  max_size      = 2147483648 # 2 GiB cap
  force_destroy = true

  anonymous_access_flags {
    read        = false
    list        = false
    config_read = false
  }

  cors_rule {
    allowed_headers = ["*"]
    allowed_methods = ["GET", "HEAD"]
    allowed_origins = ["*"]
    max_age_seconds = 900
  }
}

output "public_bucket_name" {
  value = yandex_storage_bucket.public.bucket
}

output "private_bucket_name" {
  value = yandex_storage_bucket.private.bucket
}

output "public_bucket_base_url" {
  value = "https://${yandex_storage_bucket.public.bucket}.storage.yandexcloud.net"
}
