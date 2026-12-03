data "cloudstack_zone" "dku" {
  filter {
    name  = "name"
    value = "^${var.zone_name}$"
  }
}
data "cloudstack_template" "ubuntu" {
  template_filter = "executable"
  filter {
    name  = "name"
    value = "^${replace(var.template_name, ".", "\\.")}$"
  }
  filter {
    name  = "hypervisor"
    value = "^KVM$"
  }
}
data "cloudstack_service_offering" "small" {
  filter {
    name  = "name"
    value = "^Small$"
  }
}
data "cloudstack_service_offering" "medium" {
  filter {
    name  = "name"
    value = "^Medium$"
  }
}
locals {
  # S2: keep measured Small by default; model a reviewed vertical-scale alternative.
  app_service_offering_id = var.app_service_offering_name == "Small" ? data.cloudstack_service_offering.small.id : data.cloudstack_service_offering.medium.id
  instances = {
    web-01 = data.cloudstack_service_offering.small.id
    app-01 = local.app_service_offering_id
    app-02 = local.app_service_offering_id
    db-01  = data.cloudstack_service_offering.medium.id
  }
}

