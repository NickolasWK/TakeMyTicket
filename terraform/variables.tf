variable "cloud_id" {
  type        = string
  description = "Yandex Cloud ID."
}

variable "folder_id" {
  type        = string
  description = "Yandex Cloud Folder ID for all project resources."
}

variable "zone" {
  type        = string
  default     = "ru-central1-a"
  description = "Primary availability zone."
}

variable "secondary_zone" {
  type        = string
  default     = "ru-central1-b"
  description = "Secondary availability zone (used only when enable_ha = true)."
}

variable "project_name" {
  type        = string
  default     = "takemyticket"
  description = "Resource name prefix."
}

variable "env" {
  type        = string
  default     = "prod"
  description = "Environment name: dev, staging, or prod."
  validation {
    condition     = contains(["dev", "staging", "prod"], var.env)
    error_message = "env must be one of: dev, staging, prod."
  }
}

variable "admin_cidr" {
  type        = string
  description = "Trusted IPv4 CIDR allowed for SSH (port 22), e.g. YOUR_PUBLIC_IP/32."
  validation {
    condition     = can(cidrhost(var.admin_cidr, 0))
    error_message = "admin_cidr must be a valid IPv4 CIDR (for example, 203.0.113.10/32)."
  }
}

variable "ssh_public_key_path" {
  type        = string
  description = "Local path to one OpenSSH public key (.pub), never the private key."
  validation {
    condition = can(regex(
      "^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521))[ \t]+[A-Za-z0-9+/]+=*([ \t]+[^\r\n]*)?$",
      trimspace(file(pathexpand(var.ssh_public_key_path)))
    ))
    error_message = "Provide a file containing one Ed25519, RSA, or ECDSA OpenSSH public key."
  }
}

variable "bucket_suffix" {
  type        = string
  default     = ""
  description = "Optional globally unique suffix for Object Storage buckets (auto-generated if empty)."
}

variable "use_private_backend_subnet" {
  type        = bool
  default     = true
  description = "Place backend VM in a private subnet behind NAT Gateway (recommended for VPC isolation)."
}

variable "enable_bastion" {
  type        = bool
  default     = true
  description = "Provision a minimal bastion VM in public subnet for SSH access to private backend VM."
}

variable "enable_ha" {
  type        = bool
  default     = false
  description = "Deploy second availability zone (public-b, private-b, second backend VM). Keep false to save grant credits."
}

variable "enable_qr_function" {
  type        = bool
  default     = true
  description = "Deploy optional HTTP Cloud Function for QR PNG generation."
}

variable "domain_name" {
  type        = string
  default     = ""
  description = "Optional domain name for ALB virtual host authority (empty matches all hosts)."
}
