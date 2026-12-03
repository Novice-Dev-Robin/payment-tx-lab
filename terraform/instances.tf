resource "cloudstack_instance" "lab" {
  # S1 uses power stop/start only. Any replacement/deletion needs explicit review.
  lifecycle {
    prevent_destroy = true
  }

  for_each         = local.instances
  name             = "${var.name_prefix}-${each.key}${contains(keys(var.instance_generations), each.key) ? "-${var.instance_generations[each.key]}" : ""}"
  display_name     = "${var.name_prefix}-${each.key}"
  service_offering = each.value
  template         = data.cloudstack_template.ubuntu.id
  zone             = data.cloudstack_zone.dku.id
  network_id       = var.network_id
  root_disk_size   = var.root_disk_gib
  # Keep recoverable destroyed VMs by default; expunge is a separate human decision.
  expunge = false
  user_data = "#cloud-config\n${yamlencode({
    hostname         = each.key
    manage_etc_hosts = true
    disable_root     = true
    ssh_pwauth       = false
    users = [{
      name                = "ubuntu"
      shell               = "/bin/bash"
      groups              = ["adm", "sudo"]
      sudo                = ["ALL=(ALL) NOPASSWD:ALL"]
      lock_passwd         = true
      ssh_authorized_keys = [trimspace(var.ssh_public_key)]
    }]
  })}"
}

