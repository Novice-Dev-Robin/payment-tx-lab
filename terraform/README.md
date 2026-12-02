# Solid Cloud Terraform 준비

구성은 VM 네 대만 생성하며 기존 Shared Network는 참조한다. Provider는 수업 기준 cloudstack/cloudstack 0.5.0이다. 실제 사양은 Small 1코어/2GiB, Medium 2코어/4GiB이며 Ubuntu_24.04를 사용한다.

[배포 준비 문서](../docs/DEPLOYMENT.md)의 검증 결과·접근 제어·VPN·SSH·데이터 보존 경계를 먼저 확인한다. 비밀값 없는 [변수 예시](./terraform.tfvars.example)를 실제 값으로 오인하지 않는다. 실제 키·tfvars·state·plan과 .terraform 디렉터리는 Git 및 제출에서 제외한다.

저장소 루트에서 [읽기 전용 래퍼](../scripts/terraform-readonly.py)의 init → fmt → validate → plan을 실행한다. 이 래퍼는 apply/destroy를 허용하지 않는다. plan 결과의 네 자원·사양·네트워크·디스크·출력을 사람이 검토한 뒤 실제 생성은 별도 진행한다.

현재 expunge=false로 삭제 시 영구 제거를 자동 요청하지 않는다. destroy 시 VM 루트 볼륨과 DB 데이터가 보존된다고 가정해서는 안 된다. 실제 보존 범위·백업·대상 네 VM을 먼저 제시하고 삭제·재생성 시험을 수행한다. 남은 Destroyed VM과 스토리지의 실제 회수 동작도 확인한다.
