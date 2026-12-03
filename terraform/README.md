# Solid Cloud Terraform 준비

최신 전체 재생성: destroy 4대 → 승인한 네 ROOT 80GiB 영구 회수 → apply 4대 → 새 VM 설치/DB 복원/서비스 재검증을 완료하였다. 현재 세대는 rebuild1이며 삭제 방지를 복구하였다. 전체 plan No changes·fmt·validate·TFLint를 통과하였다. [실행 기록](../docs/INFRA-REBUILD.md)·[증빙](../evidence/terraform/rebuild-complete-20261203T075350Z.json)을 우선한다. 아래 SSH 교체 및 이전 미실행 표기는 당시 기록이다.

구성은 VM 네 대만 생성하며 기존 Shared Network는 참조한다. Provider는 수업 기준 cloudstack/cloudstack 0.5.0이다. 실제 사양은 Small 1코어/2GiB, Medium 2코어/4GiB이며 Ubuntu_24.04를 사용한다.

[배포 준비 문서](../docs/DEPLOYMENT.md)의 검증 결과·접근 제어·VPN·SSH·데이터 보존 경계를 먼저 확인한다. 비밀값 없는 [변수 예시](./terraform.tfvars.example)를 실제 값으로 오인하지 않는다. 실제 키·tfvars·state·plan과 .terraform 디렉터리는 Git 및 제출에서 제외한다.

저장소 루트에서 [읽기 전용 래퍼](../scripts/terraform-readonly.py)의 init → fmt → validate → plan을 실행한다. 이 래퍼는 apply/destroy를 허용하지 않는다. plan 결과의 네 자원·사양·네트워크·디스크·출력을 사람이 검토한 뒤 실제 생성은 별도 진행한다.

현재 expunge=false로 삭제 시 영구 제거를 자동 요청하지 않는다. destroy 시 VM 루트 볼륨과 DB 데이터가 보존된다고 가정해서는 안 된다. 실제 보존 범위·백업·대상 네 VM을 먼저 제시하고 삭제·재생성 시험을 수행한다. 남은 Destroyed VM과 스토리지의 실제 회수 동작도 확인한다.

2026-12-02 최초 생성 시점: 사람이 plan을 검토하고 실행을 승인한 뒤 저장 plan을 적용하였다. 4 added / 0 changed / 0 destroyed, 네 VM Running 및 SSH 포트 응답을 확인하였고 생성 후 plan은 변경 없음이었다. 당시 SSH 인증과 서비스 배포는 미실행이었다. 증빙과 후속 단계는 [배포 기록](../docs/DEPLOYMENT.md)을 따른다. 실제 state는 Git 제외·권한 600으로 로컬에 보존한다.

최초 web-01의 SSH는 publickey만 허용하고 콘솔 로그인도 실패하였다. 구성에 ubuntu 공개키 초기 설정을 추가하였다. plan 실행 시 래퍼는 `~/.ssh/payment-lab_ed25519.pub`만 읽는다. 개인키는 Terraform에 전달하지 않는다. 최초 한 대 검증용 `python3 scripts/terraform-readonly.py plan-web-ssh-recovery`는 web-01만 명시적으로 교체하는 저장 plan을 만든다. 최초 plan의 결과는 1 add / 0 change / 1 destroy였으며, 실행 결과는 아래와 같다. 다른 세 대는 키 설정 미적용 상태다. 추가 교체 전 루트 디스크 내용·IP 변경·잔여 스토리지·expunge=false의 한계를 [복구 계획](../docs/DEPLOYMENT.md)에서 확인하고, 적용 후 전체 plan을 다시 검토한다.

후속 승인으로 web 교체를 실행하였다. 기존 Destroyed VM의 호스트 이름 충돌로 최초 생성이 실패하여 실제 이름에 세대 접미사 ssh1을 붙이고 1대 생성 후속 plan을 적용하였다. web만 복구한 당시에는 이전 ROOT 볼륨이 남아 스토리지 잔여량이 20GiB였으며, 전체 plan에 다른 세 대의 초기 설정이 미적용으로 남아 있었다.

현재는 별도 승인으로 앱·DB 세 대도 순차 교체하여 **네 VM 모두 공개키 로그인·sudo·cloud-init 완료**를 확인하였다. 원래 web은 플랫폼에 의해 회수되어 별도 삭제가 불필요했고, 나머지 원래 VM·ROOT 볼륨은 새 VM 검증 후 정리하였다. 현재 잔여량은 CPU 3코어·메모리 6GiB·스토리지 40GiB이며, [최종 전체 plan](../evidence/terraform/plan-20261202T121801Z.txt)은 변경 없음이다. [VM 검증](../evidence/terraform/all-vms-ssh-recovery-20261202T121849Z.json)에 사양·접속·이전 자원 부재·과제 이전 5대 유지 확인을 보존한다. 이후 Terraform 변경 없이 네 VM의 Docker·UFW·실제 IPv4 경로 검증도 완료하였다. [서버 구축 명령·결과](../docs/SERVER-SETUP-LOG.md)를 참고한다. 서비스 배포는 아직 미실행이다.

후속 VM 내부 작업으로 PostgreSQL·영속 볼륨·HBA·스키마·권한, 앱 두 대의 동일 이미지·웹 배포와 실제 클라우드 브라우저 결제 검증까지 완료하였다. Terraform 자원 구성을 바꾸거나 provider로 컨테이너를 중복 관리하지 않았다. 위의 미실행 표기는 당시 단계의 상태이며 최신 명령·결과는 서버 구축 기록 6~8절을 따른다. Docker volume은 DB VM 내부 디스크에 있으므로 VM 파괴 시 보존을 보장하지 않는다. S1/S2·백업 복구·전체 재생성은 아직 미실행이다.

이번과 같은 단일 역할 초기 설정 복구 plan은 저장소 루트에서 다음처럼 생성한다. 대상 삭제·보존 범위와 plan을 사람이 확인한 뒤 별도 적용한다. `-target`은 예외적 복구 용도로만 사용하고 이후 전체 plan을 확인한다.

```sh
python3 scripts/terraform-readonly.py plan-ssh-recovery --role app-01
```

위 명령은 계획만 작성한다. [정리 스크립트](../scripts/cleanup-retired-vm.py)도 기본값은 조회이며, 이번 복구의 원래 ID·Destroyed 상태·관리 state 부재·새 VM 정상 접속을 모두 대조한다. 영구 회수는 승인된 범위에서만 `--execute`로 요청한다. 새 VM을 재차 교체하거나 과거 삭제를 다시 수행하는 절차로 오인하지 않는다.

S1 준비에서 `cloudstack_instance.lab`에 `lifecycle.prevent_destroy=true`를 추가하였다. 전원 stop/start 실험에 VM 삭제·교체는 필요하지 않다. 이 보호는 Terraform의 삭제·교체 계획을 거부하며 CloudStack 콘솔/API 자체의 삭제를 막는 기능은 아니다. `python3 scripts/terraform-readonly.py plan-destroy-guard`는 파괴를 실행하지 않는 부정 계획 검사이며 prevent_destroy 오류로 종료 코드 1이 나와야 한다. 원격 자원 변경이나 apply는 수행하지 않는다. 전체 destroy/apply 재현 시험과 향후 의도적인 교체 전에는 백업·대상·보존 방법을 제시하고 이 보호 규칙을 명시적으로 조정한 뒤 사람이 새 plan을 검토해야 한다. 보호 규칙을 우회하거나 state에서 자원을 제거하지 않는다.

후속으로 격리 논리 백업·복구와 [S1 실제 앱 VM stop/start 4회](../scenarios/S1-app-failure/README.md)를 완료하였다. 보호 추가 후 fmt·validate·TFLint, 네 VM 파괴 계획 거부, 일반 plan No changes를 실제로 확인하였다. 운영 전원 조작은 현재 Terraform ID의 app-01에만 제한하였고 VM 생성·삭제·교체를 다른 도구로 수행하지 않았다. 위 이전 단계의 미실행 표기는 당시 상태이며 최신 결과는 서버 구축 기록 10~11절을 따른다.

S2에서는 `app_service_offering_name` 입력을 Small/Medium으로 제한하고 두 앱에 연결하였다. 현재 기본값 Small은 실제 50 RPS 목표를 충족한 사양이며 [기본 plan](../evidence/terraform/plan-20261203T065009Z.txt)이 No changes였다. `python3 scripts/terraform-readonly.py plan-s2-app-scale`은 Medium 확대 대안만 계획하며 [결과](../evidence/terraform/plan-s2-app-scale-20261203T065009Z.txt)는 0 add / 2 change / 0 destroy의 앱 in-place update다. apply하지 않았고 삭제 보호·VM 자원량을 유지하였다. fmt·validate·TFLint가 통과했으며 [S2 계획 요약](../evidence/S2-traffic-growth/terraform-capacity-plans.json)을 따른다. 새 plan 검토·최신 쿼터·운영 영향 확인 없이 이 대안을 적용하지 않는다. 성능 개선 실측은 앱 조회 코드 조치의 전후 비교이며 확대 효과를 시험한 것이 아니다.
