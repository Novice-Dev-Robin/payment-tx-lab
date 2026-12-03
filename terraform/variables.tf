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
variable "ssh_public_key" {
  description = "ubuntu 초기 로그인용 Ed25519 공개키. 개인키는 Terraform에 전달하지 않는다."
  type        = string
  sensitive   = true
  validation {
    condition     = can(regex("^ssh-ed25519 [A-Za-z0-9+/]+={0,3}( .*)?$", trimspace(var.ssh_public_key)))
    error_message = "유효한 ssh-ed25519 공개키 한 줄이 필요하다. 개인키를 입력하지 않는다."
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
variable "instance_generations" {
  description = "역할별 교체 세대 접미사. Destroyed VM의 기존 호스트 이름과 충돌하지 않게 한다."
  type        = map(string)
  default = {
    web-01 = "rebuild1"
    app-01 = "rebuild1"
    app-02 = "rebuild1"
    db-01  = "rebuild1"
  }
  validation {
    condition = alltrue([
      for role, generation in var.instance_generations :
      contains(["web-01", "app-01", "app-02", "db-01"], role) && can(regex("^[a-z0-9]{1,12}$", generation))
    ])
    error_message = "알려진 VM 역할과 1~12자의 영문 소문자·숫자 세대 접미사만 허용한다."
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
variable "app_service_offering_name" {
  description = "S2에서 검증한 앱 VM 사양 선택. Small을 유지하며 Medium 확대는 새 plan·할당량·삭제 보호 검토 후 별도 승인한다."
  type        = string
  default     = "Small"
  validation {
    condition     = contains(["Small", "Medium"], var.app_service_offering_name)
    error_message = "실제 조회하고 data source로 정의한 Small 또는 Medium만 선택한다."
  }
}

