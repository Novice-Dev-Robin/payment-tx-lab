resource "cloudstack_instance" "lab" {
  for_each         = local.instances
  name             = "${var.name_prefix}-${each.key}"
  display_name     = "${var.name_prefix}-${each.key}"
  service_offering = each.value
  template         = data.cloudstack_template.ubuntu.id
  zone             = data.cloudstack_zone.dku.id
  network_id       = var.network_id
  root_disk_size   = var.root_disk_gib
  # Keep recoverable destroyed VMs by default; expunge is a separate human decision.
  expunge   = false
  user_data = "#cloud-config\nhostname: ${each.key}\nmanage_etc_hosts: true\n"
}

