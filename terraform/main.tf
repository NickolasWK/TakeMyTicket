locals {
  ssh_public_key = trimspace(file(pathexpand(var.ssh_public_key_path)))
  zones          = var.enable_ha ? [var.zone, var.secondary_zone] : [var.zone]
}

resource "random_string" "bucket_suffix" {
  count   = var.bucket_suffix == "" ? 1 : 0
  length  = 6
  upper   = false
  special = false
}

locals {
  effective_suffix = var.bucket_suffix != "" ? var.bucket_suffix : random_string.bucket_suffix[0].result
}

# Service Account attached to backend VM (YDB + Object Storage + Function Invoker)
resource "yandex_iam_service_account" "backend" {
  name        = "${var.project_name}-${var.env}-sa-backend"
  folder_id   = var.folder_id
  description = "Service account for TakeMyTicket backend VM"
}

resource "yandex_resourcemanager_folder_iam_member" "backend_ydb" {
  folder_id = var.folder_id
  role      = "ydb.editor"
  member    = "serviceAccount:${yandex_iam_service_account.backend.id}"
}

resource "yandex_resourcemanager_folder_iam_member" "backend_storage" {
  folder_id = var.folder_id
  role      = "storage.editor"
  member    = "serviceAccount:${yandex_iam_service_account.backend.id}"
}

resource "yandex_iam_service_account_static_access_key" "backend_s3" {
  service_account_id = yandex_iam_service_account.backend.id
  description        = "Static S3 access key for TakeMyTicket backend Object Storage client"
}

module "vpc" {
  source                     = "./modules/vpc"
  project_name               = var.project_name
  env                        = var.env
  zone                       = var.zone
  secondary_zone             = var.secondary_zone
  admin_cidr                 = var.admin_cidr
  use_private_backend_subnet = var.use_private_backend_subnet
  enable_bastion             = var.enable_bastion
  enable_ha                  = var.enable_ha
}

module "storage" {
  source       = "./modules/storage"
  folder_id    = var.folder_id
  project_name = var.project_name
  env          = var.env
  suffix       = local.effective_suffix
}

module "ydb" {
  source       = "./modules/ydb"
  folder_id    = var.folder_id
  project_name = var.project_name
  env          = var.env
}

module "compute" {
  source                     = "./modules/compute"
  project_name               = var.project_name
  env                        = var.env
  zones                      = local.zones
  backend_subnet_ids         = module.vpc.backend_subnet_ids
  backend_sg_id              = module.vpc.backend_sg_id
  backend_sa_id              = yandex_iam_service_account.backend.id
  ssh_public_key             = local.ssh_public_key
  cloud_init_template_path   = "${path.module}/templates/cloud-init.yaml.tftpl"
  bastion_init_template_path = "${path.module}/templates/bastion-init.yaml.tftpl"
  use_private_backend_subnet = var.use_private_backend_subnet
  enable_bastion             = var.enable_bastion
  public_subnet_a_id         = module.vpc.public_subnet_a_id
  bastion_sg_id              = module.vpc.bastion_sg_id
}

module "alb" {
  source = "./modules/alb"

  project_name       = var.project_name
  env                = var.env
  network_id         = module.vpc.network_id
  alb_sg_id          = module.vpc.alb_sg_id
  public_bucket_name = module.storage.public_bucket_name
  domain_name        = var.domain_name
  backend_targets    = module.compute.backend_targets

  alb_locations = [
    for idx, subnet_id in module.vpc.public_subnet_ids : {
      zone_id   = local.zones[idx]
      subnet_id = subnet_id
    }
  ]
}

module "function_qr" {
  count               = var.enable_qr_function ? 1 : 0
  source              = "./modules/function_qr"
  folder_id           = var.folder_id
  project_name        = var.project_name
  env                 = var.env
  source_dir          = "${path.module}/../functions/qr_generator"
  private_bucket_name = module.storage.private_bucket_name
  backend_sa_id       = yandex_iam_service_account.backend.id
}

module "monitoring" {
  source       = "./modules/monitoring"
  folder_id    = var.folder_id
  project_name = var.project_name
  env          = var.env
}
