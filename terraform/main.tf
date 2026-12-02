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
  instances = {
    web-01 = data.cloudstack_service_offering.small.id
    app-01 = data.cloudstack_service_offering.small.id
    app-02 = data.cloudstack_service_offering.small.id
    db-01  = data.cloudstack_service_offering.medium.id
  }
}

