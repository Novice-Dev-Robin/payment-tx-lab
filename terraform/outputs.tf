output "instances" {
  description = "생성된 과제 VM만의 ID·IP. 실제 값은 제출물에서 마스킹한다."
  sensitive   = true
  value = {
    for role, instance in cloudstack_instance.lab : role => {
      id = instance.id
      ip = instance.ip_address
    }
  }
}

