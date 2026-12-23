variable "folder_id" {
  type = string
}

variable "project_name" {
  type = string
}

variable "env" {
  type = string
}

resource "yandex_monitoring_dashboard" "main" {
  name        = "${var.project_name}-${var.env}-dashboard"
  title       = "TakeMyTicket (${var.env}) — Operations"
  description = "Golden Signals dashboard for ALB, Compute VM, Serverless YDB, and Cloud Functions"
  folder_id   = var.folder_id

  labels = {
    project = var.project_name
    env     = var.env
  }

  widgets {
    text {
      text = "# TakeMyTicket (${var.env})\nМониторинг балансировщика ALB, бэкенд-ВМ, Serverless YDB и Cloud Functions."
    }
    position {
      x = 0
      y = 0
      w = 24
      h = 2
    }
  }

  widgets {
    chart {
      title          = "ALB: Запросы и ответы (2xx / 4xx / 5xx)"
      chart_id       = "alb-requests"
      display_legend = true
      queries {
        target {
          query     = "series_sum({folderId=\"${var.folder_id}\", service=\"application-load-balancer\", name=\"http_requests_total\"}) by status"
          text_mode = true
        }
      }
    }
    position {
      x = 0
      y = 2
      w = 12
      h = 6
    }
  }

  widgets {
    chart {
      title          = "ALB: Время ответа (ms)"
      chart_id       = "alb-latency"
      display_legend = true
      queries {
        target {
          query     = "series_avg({folderId=\"${var.folder_id}\", service=\"application-load-balancer\", name=\"http_request_duration_milliseconds\"})"
          text_mode = true
        }
      }
    }
    position {
      x = 12
      y = 2
      w = 12
      h = 6
    }
  }

  widgets {
    chart {
      title          = "Compute VM: Загрузка CPU (%)"
      chart_id       = "vm-cpu"
      display_legend = true
      queries {
        target {
          query     = "{folderId=\"${var.folder_id}\", service=\"compute\", name=\"cpu_utilization\"}"
          text_mode = true
        }
      }
    }
    position {
      x = 0
      y = 8
      w = 12
      h = 6
    }
  }

  widgets {
    chart {
      title          = "Serverless YDB: Request Units (RU)"
      chart_id       = "ydb-ru"
      display_legend = true
      queries {
        target {
          query     = "{folderId=\"${var.folder_id}\", service=\"ydb\", name=\"serverless.consumed_ru\"}"
          text_mode = true
        }
      }
    }
    position {
      x = 12
      y = 8
      w = 12
      h = 6
    }
  }
}

output "dashboard_id" {
  value = yandex_monitoring_dashboard.main.id
}
