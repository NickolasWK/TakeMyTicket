variable "project_name" {
  type = string
}

variable "env" {
  type = string
}

variable "zones" {
  type = list(string)
}

variable "backend_subnet_ids" {
  type = list(string)
}

variable "backend_sg_id" {
  type = string
}

variable "backend_sa_id" {
  type = string
}

variable "ssh_public_key" {
  type = string
}

variable "cloud_init_template_path" {
  type = string
}

variable "bastion_init_template_path" {
  type = string
}

variable "use_private_backend_subnet" {
  type = bool
}

variable "enable_bastion" {
  type = bool
}

variable "public_subnet_a_id" {
  type = string
}

variable "bastion_sg_id" {
  type = string
}

data "yandex_compute_image" "ubuntu" {
  family    = "ubuntu-2404-lts"
  folder_id = "standard-images"
}

resource "yandex_vpc_address" "app_public" {
  count = var.use_private_backend_subnet ? 0 : length(var.backend_subnet_ids)
  name  = "${var.project_name}-${var.env}-app-${count.index + 1}-ip"

  external_ipv4_address {
    zone_id = var.zones[count.index]
  }
}

resource "yandex_compute_instance" "app" {
  count              = length(var.backend_subnet_ids)
  name               = "${var.project_name}-${var.env}-app-${count.index + 1}"
  zone               = var.zones[count.index]
  platform_id        = "standard-v3"
  service_account_id = var.backend_sa_id

  resources {
    cores         = 2
    memory        = 4
    core_fraction = 100
  }

  boot_disk {
    initialize_params {
      image_id = data.yandex_compute_image.ubuntu.id
      size     = 20
      type     = "network-ssd"
    }
  }

  network_interface {
    subnet_id          = var.backend_subnet_ids[count.index]
    security_group_ids = [var.backend_sg_id]
    nat                = !var.use_private_backend_subnet
    nat_ip_address     = var.use_private_backend_subnet ? null : yandex_vpc_address.app_public[count.index].external_ipv4_address[0].address
  }

  metadata = {
    user-data = templatefile(var.cloud_init_template_path, {
      ssh_public_key = var.ssh_public_key
    })
  }
}

resource "yandex_vpc_address" "bastion_public" {
  count = var.use_private_backend_subnet && var.enable_bastion ? 1 : 0
  name  = "${var.project_name}-${var.env}-bastion-ip"

  external_ipv4_address {
    zone_id = var.zones[0]
  }
}

resource "yandex_compute_instance" "bastion" {
  count       = var.use_private_backend_subnet && var.enable_bastion ? 1 : 0
  name        = "${var.project_name}-${var.env}-bastion"
  zone        = var.zones[0]
  platform_id = "standard-v3"

  resources {
    cores         = 2
    memory        = 1
    core_fraction = 20 # Low-cost jump host for SSH administration
  }

  boot_disk {
    initialize_params {
      image_id = data.yandex_compute_image.ubuntu.id
      size     = 10
      type     = "network-hdd"
    }
  }

  network_interface {
    subnet_id          = var.public_subnet_a_id
    security_group_ids = [var.bastion_sg_id]
    nat                = true
    nat_ip_address     = yandex_vpc_address.bastion_public[0].external_ipv4_address[0].address
  }

  metadata = {
    user-data = templatefile(var.bastion_init_template_path, {
      ssh_public_key = var.ssh_public_key
    })
  }
}

output "backend_targets" {
  value = [
    for idx, inst in yandex_compute_instance.app : {
      subnet_id  = var.backend_subnet_ids[idx]
      ip_address = inst.network_interface[0].ip_address
    }
  ]
}

output "app_private_ips" {
  value = [for inst in yandex_compute_instance.app : inst.network_interface[0].ip_address]
}

output "app_public_ips" {
  value = [
    for inst in yandex_compute_instance.app : inst.network_interface[0].nat_ip_address
    if coalesce(inst.network_interface[0].nat_ip_address, "") != ""
  ]
}

output "bastion_public_ip" {
  value = length(yandex_compute_instance.bastion) > 0 ? yandex_compute_instance.bastion[0].network_interface[0].nat_ip_address : ""
}
