variable "project_name" {
  type = string
}

variable "env" {
  type = string
}

variable "network_id" {
  type = string
}

variable "alb_sg_id" {
  type = string
}

variable "alb_locations" {
  type = list(object({
    zone_id   = string
    subnet_id = string
  }))
}

variable "backend_targets" {
  type = list(object({
    subnet_id  = string
    ip_address = string
  }))
}

variable "public_bucket_name" {
  type = string
}

variable "domain_name" {
  type    = string
  default = ""
}

resource "yandex_vpc_address" "alb_ip" {
  name = "${var.project_name}-${var.env}-alb-ip"

  external_ipv4_address {
    zone_id = var.alb_locations[0].zone_id
  }
}

resource "yandex_alb_target_group" "backend" {
  name = "${var.project_name}-${var.env}-tg-backend"

  dynamic "target" {
    for_each = var.backend_targets
    content {
      subnet_id  = target.value.subnet_id
      ip_address = target.value.ip_address
    }
  }
}

resource "yandex_alb_backend_group" "backend" {
  name = "${var.project_name}-${var.env}-bg-backend"

  http_backend {
    name             = "django-ssr"
    weight           = 1
    port             = 80
    target_group_ids = [yandex_alb_target_group.backend.id]

    load_balancing_config {
      panic_threshold = 50
    }

    healthcheck {
      timeout  = "2s"
      interval = "5s"
      http_healthcheck {
        path = "/health"
      }
    }
  }
}

resource "yandex_alb_backend_group" "static_bucket" {
  name = "${var.project_name}-${var.env}-bg-static"

  http_backend {
    name           = "object-storage-static"
    weight         = 1
    storage_bucket = var.public_bucket_name
  }
}

resource "yandex_alb_http_router" "main" {
  name = "${var.project_name}-${var.env}-router"
}

resource "yandex_alb_virtual_host" "main" {
  name           = "${var.project_name}-${var.env}-vhost"
  http_router_id = yandex_alb_http_router.main.id
  authority      = var.domain_name != "" ? [var.domain_name] : null

  route {
    name = "static-assets"
    http_route {
      http_match {
        path {
          prefix = "/static/"
        }
      }
      http_route_action {
        backend_group_id = yandex_alb_backend_group.static_bucket.id
        timeout          = "10s"
      }
    }
  }

  route {
    name = "event-covers"
    http_route {
      http_match {
        path {
          prefix = "/covers/"
        }
      }
      http_route_action {
        backend_group_id = yandex_alb_backend_group.static_bucket.id
        timeout          = "10s"
      }
    }
  }

  route {
    name = "healthcheck"
    http_route {
      http_match {
        path {
          exact = "/health"
        }
      }
      http_route_action {
        backend_group_id = yandex_alb_backend_group.backend.id
        timeout          = "5s"
      }
    }
  }

  route {
    name = "django-app"
    http_route {
      http_match {
        path {
          prefix = "/"
        }
      }
      http_route_action {
        backend_group_id = yandex_alb_backend_group.backend.id
        timeout          = "30s"
      }
    }
  }
}

resource "yandex_alb_load_balancer" "main" {
  name               = "${var.project_name}-${var.env}-alb"
  network_id         = var.network_id
  security_group_ids = [var.alb_sg_id]

  allocation_policy {
    dynamic "location" {
      for_each = var.alb_locations
      content {
        zone_id   = location.value.zone_id
        subnet_id = location.value.subnet_id
      }
    }
  }

  listener {
    name = "http-listener"
    endpoint {
      address {
        external_ipv4_address {
          address = yandex_vpc_address.alb_ip.external_ipv4_address[0].address
        }
      }
      ports = [80]
    }
    http {
      handler {
        http_router_id = yandex_alb_http_router.main.id
      }
    }
  }
}

output "alb_public_ip" {
  value = yandex_vpc_address.alb_ip.external_ipv4_address[0].address
}

output "alb_url" {
  value = "http://${yandex_vpc_address.alb_ip.external_ipv4_address[0].address}"
}

output "alb_id" {
  value = yandex_alb_load_balancer.main.id
}
