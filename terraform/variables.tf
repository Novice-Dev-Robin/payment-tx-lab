variable "zone_name" {
  description = "API에서 조회한 Zone 이름"
  type        = string
  default     = "DKU"
}
variable "template_name" {
  description = "사용 가능한 Ubuntu 이미지 이름"
  type        = string
  default     = "Ubuntu_24.04"
}
variable "network_id" {
  description = "API에서 조회한 기존 Shared Network ID. 생성·삭제하지 않는다."
  type        = string
  sensitive   = true
  validation {
    condition     = can(regex("^[0-9a-fA-F-]{36}$", var.network_id))
    error_message = "실제 조회한 Shared Network UUID가 필요하다."
  }
}
variable "name_prefix" {
  description = "기존 VM과 구분되는 과제 전용 이름 접두사"
  type        = string
  default     = "payment-lab"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,30}$", var.name_prefix))
    error_message = "3~31자의 영문 소문자·숫자·하이픈을 사용한다."
  }
}
variable "root_disk_gib" {
  description = "각 VM 루트 디스크 크기. 데이터 보존은 별도 백업으로 관리한다."
  type        = number
  default     = 20
  validation {
    condition     = var.root_disk_gib >= 20 && var.root_disk_gib <= 30 && floor(var.root_disk_gib) == var.root_disk_gib
    error_message = "현재 잔여량 기준 VM당 20~30GiB의 정수로 제한한다."
  }
}

