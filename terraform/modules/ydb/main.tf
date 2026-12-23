variable "folder_id" {
  type = string
}

variable "project_name" {
  type = string
}

variable "env" {
  type = string
}

resource "yandex_ydb_database_serverless" "main" {
  name                = "${var.project_name}-${var.env}-ydb"
  folder_id           = var.folder_id
  deletion_protection = false
  description         = "Serverless YDB for TakeMyTicket"

  serverless_database {
    enable_throttling_rcu_limit = true
    throttling_rcu_limit        = 50
    provisioned_rcu_limit       = 0 # Pure pay-per-request, zero fixed hourly RCU billing
    storage_size_limit          = 5 # 5 GiB cap for educational grant safety
  }
}

output "id" {
  value = yandex_ydb_database_serverless.main.id
}

output "ydb_api_endpoint" {
  value = yandex_ydb_database_serverless.main.ydb_api_endpoint
}

output "ydb_full_endpoint" {
  value = yandex_ydb_database_serverless.main.ydb_full_endpoint
}

output "database_path" {
  value = yandex_ydb_database_serverless.main.database_path
}
