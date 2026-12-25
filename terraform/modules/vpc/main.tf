variable "project_name" {
  type = string
}

variable "env" {
  type = string
}

variable "zone" {
  type = string
}

variable "secondary_zone" {
  type = string
}

variable "admin_cidr" {
  type = string
}

variable "use_private_backend_subnet" {
  type = bool
}

variable "enable_bastion" {
  type = bool
}

variable "enable_ha" {
  type = bool
}

resource "yandex_vpc_network" "main" {
  name        = "${var.project_name}-${var.env}-vpc"
  description = "VPC for TakeMyTicket (${var.env})"
}

resource "yandex_vpc_subnet" "public_a" {
  name           = "${var.project_name}-${var.env}-public-a"
  zone           = var.zone
  network_id     = yandex_vpc_network.main.id
  v4_cidr_blocks = ["10.10.1.0/24"]
}

resource "yandex_vpc_subnet" "public_b" {
  count          = var.enable_ha ? 1 : 0
  name           = "${var.project_name}-${var.env}-public-b"
  zone           = var.secondary_zone
  network_id     = yandex_vpc_network.main.id
  v4_cidr_blocks = ["10.10.2.0/24"]
}

resource "yandex_vpc_gateway" "nat" {
  count = var.use_private_backend_subnet ? 1 : 0
  name  = "${var.project_name}-${var.env}-nat-gw"

  shared_egress_gateway {}
}

resource "yandex_vpc_route_table" "private" {
  count      = var.use_private_backend_subnet ? 1 : 0
  name       = "${var.project_name}-${var.env}-private-rt"
  network_id = yandex_vpc_network.main.id

  static_route {
    destination_prefix = "0.0.0.0/0"
    gateway_id         = yandex_vpc_gateway.nat[0].id
  }
}

resource "yandex_vpc_subnet" "private_app_a" {
  count          = var.use_private_backend_subnet ? 1 : 0
  name           = "${var.project_name}-${var.env}-private-app-a"
  zone           = var.zone
  network_id     = yandex_vpc_network.main.id
  v4_cidr_blocks = ["10.10.11.0/24"]
  route_table_id = yandex_vpc_route_table.private[0].id
}

resource "yandex_vpc_subnet" "private_app_b" {
  count          = var.use_private_backend_subnet && var.enable_ha ? 1 : 0
  name           = "${var.project_name}-${var.env}-private-app-b"
  zone           = var.secondary_zone
  network_id     = yandex_vpc_network.main.id
  v4_cidr_blocks = ["10.10.12.0/24"]
  route_table_id = yandex_vpc_route_table.private[0].id
}

resource "yandex_vpc_security_group" "alb" {
  name        = "${var.project_name}-${var.env}-sg-alb"
  description = "ALB security group: public HTTP/HTTPS and YC healthchecks"
  network_id  = yandex_vpc_network.main.id

  ingress {
    protocol       = "TCP"
    description    = "Public HTTP"
    v4_cidr_blocks = ["0.0.0.0/0"]
    port           = 80
  }

  ingress {
    protocol       = "TCP"
    description    = "Public HTTPS"
    v4_cidr_blocks = ["0.0.0.0/0"]
    port           = 443
  }

  ingress {
    protocol          = "TCP"
    description       = "Yandex Cloud ALB health checks"
    predefined_target = "loadbalancer_healthchecks"
    from_port         = 0
    to_port           = 65535
  }

  egress {
    protocol       = "ANY"
    description    = "Outbound traffic to backend targets and Object Storage"
    v4_cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "yandex_vpc_security_group" "bastion" {
  count       = var.use_private_backend_subnet && var.enable_bastion ? 1 : 0
  name        = "${var.project_name}-${var.env}-sg-bastion"
  description = "Bastion SSH jump host restricted to admin_cidr"
  network_id  = yandex_vpc_network.main.id

  ingress {
    protocol       = "TCP"
    description    = "SSH from trusted admin CIDR"
    v4_cidr_blocks = [var.admin_cidr]
    port           = 22
  }

  egress {
    protocol       = "TCP"
    description    = "SSH to private backend subnets"
    v4_cidr_blocks = ["10.10.11.0/24", "10.10.12.0/24"]
    port           = 22
  }
}

resource "yandex_vpc_security_group" "backend" {
  name        = "${var.project_name}-${var.env}-sg-backend"
  description = "Backend VM security group: HTTP only from ALB, SSH only from bastion/admin"
  network_id  = yandex_vpc_network.main.id

  ingress {
    protocol          = "TCP"
    description       = "HTTP from ALB"
    security_group_id = yandex_vpc_security_group.alb.id
    port              = 80
  }

  ingress {
    protocol          = "TCP"
    description       = "ALB target health checks"
    predefined_target = "loadbalancer_healthchecks"
    port              = 80
  }

  dynamic "ingress" {
    for_each = var.use_private_backend_subnet && var.enable_bastion ? [1] : []
    content {
      protocol          = "TCP"
      description       = "SSH from bastion"
      security_group_id = yandex_vpc_security_group.bastion[0].id
      port              = 22
    }
  }

  dynamic "ingress" {
    for_each = var.use_private_backend_subnet && var.enable_bastion ? [] : [1]
    content {
      protocol       = "TCP"
      description    = "SSH from trusted admin CIDR"
      v4_cidr_blocks = [var.admin_cidr]
      port           = 22
    }
  }

  egress {
    protocol       = "ANY"
    description    = "DNS"
    v4_cidr_blocks = ["0.0.0.0/0"]
    port           = 53
  }
  egress {
    protocol       = "ANY"
    description    = "Serverless YDB grpcs"
    v4_cidr_blocks = ["0.0.0.0/0"]
    port           = 2135
  }

  egress {
    protocol       = "TCP"
    description    = "HTTPS to Object Storage, Cloud Functions, APT"
    v4_cidr_blocks = ["0.0.0.0/0"]
    port           = 443
  }

  egress {
    protocol       = "TCP"
    description    = "HTTP to Ubuntu APT mirrors"
    v4_cidr_blocks = ["0.0.0.0/0"]
    port           = 80
  }
}

output "network_id" {
  value = yandex_vpc_network.main.id
}

output "public_subnet_ids" {
  value = concat(
    [yandex_vpc_subnet.public_a.id],
    yandex_vpc_subnet.public_b[*].id
  )
}

output "public_subnet_a_id" {
  value = yandex_vpc_subnet.public_a.id
}

output "backend_subnet_ids" {
  value = var.use_private_backend_subnet ? concat(
    yandex_vpc_subnet.private_app_a[*].id,
    yandex_vpc_subnet.private_app_b[*].id
  ) : concat(
    [yandex_vpc_subnet.public_a.id],
    yandex_vpc_subnet.public_b[*].id
  )
}

output "alb_sg_id" {
  value = yandex_vpc_security_group.alb.id
}

output "backend_sg_id" {
  value = yandex_vpc_security_group.backend.id
}

output "bastion_sg_id" {
  value = length(yandex_vpc_security_group.bastion) > 0 ? yandex_vpc_security_group.bastion[0].id : ""
}
