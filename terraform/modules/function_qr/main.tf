variable "folder_id" {
  type = string
}

variable "project_name" {
  type = string
}

variable "env" {
  type = string
}

variable "source_dir" {
  type = string
}

variable "private_bucket_name" {
  type = string
}

variable "backend_sa_id" {
  type = string
}

resource "yandex_iam_service_account" "qr_fn" {
  name        = "${var.project_name}-${var.env}-sa-qr-fn"
  folder_id   = var.folder_id
  description = "Service account for QR generator Cloud Function"
}

resource "yandex_resourcemanager_folder_iam_member" "qr_fn_storage" {
  folder_id = var.folder_id
  role      = "storage.uploader"
  member    = "serviceAccount:${yandex_iam_service_account.qr_fn.id}"
}

resource "yandex_iam_service_account_static_access_key" "qr_fn_s3" {
  service_account_id = yandex_iam_service_account.qr_fn.id
  description        = "Static S3 key for QR Cloud Function"
}

data "archive_file" "qr_zip" {
  type        = "zip"
  source_dir  = var.source_dir
  output_path = "${path.root}/.generated/qr_generator.zip"
}

resource "yandex_function" "qr_generator" {
  name               = "${var.project_name}-${var.env}-qr-generator"
  description        = "Generates QR PNG ticket and uploads it to private Object Storage bucket"
  folder_id          = var.folder_id
  runtime            = "python312"
  entrypoint         = "main.handler"
  memory             = 256
  execution_timeout  = 10
  service_account_id = yandex_iam_service_account.qr_fn.id
  user_hash          = data.archive_file.qr_zip.output_sha

  content {
    zip_filename = data.archive_file.qr_zip.output_path
  }

  environment = {
    S3_ENDPOINT_URL       = "https://storage.yandexcloud.net"
    S3_REGION             = "ru-central1"
    S3_PRIVATE_BUCKET     = var.private_bucket_name
    S3_ACCESS_KEY_ID      = yandex_iam_service_account_static_access_key.qr_fn_s3.access_key
    S3_SECRET_ACCESS_KEY  = yandex_iam_service_account_static_access_key.qr_fn_s3.secret_key
  }
}

# Only the backend VM service account may invoke this Cloud Function
resource "yandex_function_iam_binding" "invoker" {
  function_id = yandex_function.qr_generator.id
  role        = "serverless.functions.invoker"
  members     = ["serviceAccount:${var.backend_sa_id}"]
}

output "function_id" {
  value = yandex_function.qr_generator.id
}

output "function_invoke_url" {
  value = "https://functions.yandexcloud.net/${yandex_function.qr_generator.id}"
}
