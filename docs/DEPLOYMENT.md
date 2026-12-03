# 배포 준비와 검증 상태

최신 운영 추가: DB VM의 [2분 정기 백업](./SCHEDULED-BACKUP.md)을 설치하고 실제 예약2회·Mac 사본·격리 복원/결제·원본 불변을 확인하였다. timer는 Mac/VPN과 독립적으로 VM에서 실행한다. Mac 사본은 이번 검증 시점의 외부 보관본이며 자동 갱신되지 않는다. 아래 정기 백업 미구성 표기는 이전 상태다.

최신 전체 재생성 결과: 실제 Terraform VM 4대 삭제·ROOT 디스크 회수·동일 사양 4대 재생성·새 DB 복원·동일 최신 앱/웹 배포·정상/재요청/롤백을 완료하였다. 원래 VM 5대·다른 디스크·Shared Network를 보존하였다. 복원 당시 결제5,234·거래5,211·시도5,257의 전체 해시·스키마·권한이 일치하였다. 시험 후 결제5,236·거래5,212·시도5,260, 총잔액100,000원이다. [재생성 기록](./INFRA-REBUILD.md)과 [증빙](../evidence/terraform/rebuild-complete-20261203T075350Z.json)을 우선한다. 아래 준비/이전 시험의 미실행 표기와 작은 snapshot은 당시 상태다.

최신 준비: [전체 재생성 절차](./INFRA-REBUILD.md)의 신규 백업·격리 복원·빈 DB 복원·검토용 destroy/create plan을 완료하였다. 현재 VM은 유지하며 실제 destroy/apply는 미실행이다.

갱신: 2026-12-03 KST. VM4대·SSH·Docker·UFW·DB·앱2대·웹 배포, 브라우저 기능·S1·격리 논리 복구·[k6/S2](../scenarios/S2-traffic-growth/README.md)를 완료하였다. S2 조회 집계 공통 이미지를 두 앱에 순차 적용하고 8회 완료 측정 39,607건·결제3,967건을 대조하였다. 경로 단절 중단 회차와 계측 오류는 별도 보존한다. 최종 DB는 payments5234·transfers5211·attempts5257, 총잔액100000원이다. 아래 초기 기록은 당시 스냅샷이며 최신 명령은 [서버 구축 기록](./SERVER-SETUP-LOG.md) 12절을 따른다. 전체 destroy/apply·정기 백업·실제 DB VM 장애 RTO·비용/최종 제출은 남아 있다. 비밀번호·토큰·실제 주소는 비공개 설정에만 둔다.

## 1. 현재 확인과 기준안

VPN 연결 상태에서 HTTPS API 도달과 서명 인증을 확인하였다. 생성 전 API 조회 잔여량은 VM 11대·CPU 8코어·메모리 16GiB·기본 스토리지 120GiB·볼륨 10개였으며, 생성 후 VM 7대·CPU 3코어·메모리 6GiB·기본 스토리지 40GiB·볼륨 6개를 확인하였다. 기존 실행 VM 5대는 이번 Terraform 관리 대상에 포함하지 않았다. 실제 조회한 사양은 Small 1코어/2GiB, Medium 2코어/4GiB다. Ubuntu_24.04가 준비되어 있고 KVM 이미지다. 이미지 API는 arch/bits를 제공하지 않아 아키텍처를 증명하지 못했으며, 사용자가 확인한 기존 VM의 x86_64를 빌드 기준으로 사용한다. 새 VM에서도 uname -m을 재확인한다.

| 역할 | 개수 | 사양 | 루트 디스크 |
| --- | --- | --- | --- |
| web-01 | 1 | Small | 20GiB |
| app-01/app-02 | 2 | 각각 Small | 각각 20GiB |
| db-01 | 1 | Medium | 20GiB |
| 합계 | 4 | CPU 5코어·메모리 10GiB | 80GiB |

기존 Shared Network는 참조만 한다. 조회 가능한 Isolated Network는 이번 구성에서 변경하지 않는다. Zone의 보안 그룹 기능은 비활성이다. Shared Network에서 클라우드 방화벽이 존재한다고 가정하지 않는다. VM 내부 접근 제어는 배포 스크립트가 관리한다.

## 2. 산출물과 로컬 재현

- [백엔드 Dockerfile](../app/back/Dockerfile)은 Java21로 JAR를 만들고 비 root 실행 이미지를 생성한다. 두 앱에 같은 이미지 아카이브를 배포한다.
- [웹 Dockerfile](../app/front/Dockerfile)은 기존 npm 잠금 파일로 정적 파일을 빌드하여 Nginx에 넣는다. 테스트 동작 활성화는 VPN 전용 실험 이미지에만 적용한다.
- [Nginx 템플릿](../config/nginx/default.conf.template)은 두 앱으로 기본 round-robin 분산하며 /api 접두사를 보존한다. 전송된 POST의 자동 재시도 허용 옵션을 추가하지 않는다. 연결 수립 전 실패와 이미 전송한 요청의 결과 미확정을 구분한다. API 캐시는 비활성이다.
- [로컬 Compose](../config/compose.local.yml)는 별도 PostgreSQL·마이그레이션·권한 부여·앱 2개·웹을 실행한다. DB 관리자·DDL 계정·런타임 계정을 구분한다. DB와 앱 포트는 호스트에 공개하지 않고 웹만 127.0.0.1에 공개한다.

저장소 루트에서 다음을 실행한다.

```sh
bash scripts/build.sh
python3 scripts/compose-smoke.py
```

빌드 산출물은 Git 제외 경로인 .tools/images에 둔다. 이미지 tag는 전달용 이름이며 두 앱의 이미지 ID와 아카이브 SHA-256을 비교한다. base 이미지는 Dockerfile의 digest로 고정한다. Compose 검증은 새 프로젝트·임의 로컬 포트·새 DB 볼륨을 만들며 기존 개발 DB를 사용하지 않는다. 시험 종료 시 자신이 만든 컨테이너·네트워크만 정리하고 DB 볼륨은 보존한다. 보존된 시험 볼륨 삭제는 별도로 대상·보존 여부를 확인한 뒤 수행한다. 로컬 고정 edge subnet이 기존 Docker/VPN 대역과 겹치면 실행을 중단하고 대역을 재설정한다.

로컬 컨테이너 중단 시험은 VM 장애 또는 CloudStack 페일오버 측정이 아니다. 화면 반응형과 기존 기능 회귀는 [이전 UI 검증](./UI-VERIFICATION.md)의 결과와 이번 배포 시험을 구분한다.

### 이번에 실행한 Docker 검증

실행 프로젝트는 paymentlab-smoke-20261202074555이며 결과 원본은 [실행 증빙](../evidence/functional/docker-smoke-20261202.json)에 보존한다. linux/amd64 이미지 빌드에서 백엔드 bootJar와 프런트 TypeScript 검사·Vite 빌드가 성공하였다. 실제 Java 런타임은 Temurin 21.0.13.1+2, Nginx는 1.30.8, PostgreSQL은 18.4다.

| 검증 | 실제 결과 |
| --- | --- |
| 두 앱 산출물 | 실행 컨테이너 이미지 ID 동일 |
| Nginx 경유 정상 결제 20건·동시 5 | app-01 10건, app-02 10건, 모두 성공 |
| 같은 키 20회·동시 5 | 고유 결제 1건, 성공 결제 증가 1건 |
| 차감 직후 오류 | ROLLED_BACK 확인 |
| app-01 컨테이너 중단 | app-01에서 실행한 키를 app-02로 재요청, replayed=true·같은 결제·추가 차감 없음 |
| 직접 SQL | transfer 수와 SUCCEEDED 수 일치, runtime 계정의 Flyway 이력 UPDATE·public CREATE 권한 모두 false |
| 전체 잔액·검증 | 100000원 유지, validation.valid=true |

초기 DB 기동에서는 bind mount의 초기화 훅을 직접 실행하다 `/bin/sh: bad interpreter: Permission denied`로 종료 코드 126이 발생하였다. 호스트 파일 chmod만으로 해결되지 않았다. [DB entrypoint](../config/postgres/entrypoint.sh)가 훅을 컨테이너 내부로 복사하고 0644로 지정한 뒤 공식 entrypoint가 소싱하도록 수정하여 위 전체 검증을 통과하였다. 실패 시험의 전용 볼륨도 보존하였으며 자동 삭제하지 않았다. Docker Desktop의 mount 실행 특성에 대한 원인 추정과 실제 확인한 에러·수정 효과를 구분한다.

## 3. Terraform 검사와 plan

[Terraform 구성](../terraform/)은 cloudstack/cloudstack 0.5.0과 네 역할의 VM만 관리한다. 실제 인증은 사용자 홈의 제한 권한 파일에서 읽고 프로세스 환경변수로만 전달한다. API 키를 Terraform 변수·tfvars·user_data에 넣지 않는다.

```sh
python3 scripts/terraform-readonly.py init
python3 scripts/terraform-readonly.py fmt
python3 scripts/terraform-readonly.py validate
python3 scripts/terraform-readonly.py plan
```

[래퍼](../scripts/terraform-readonly.py)는 apply/destroy를 지원하지 않는다. plan은 유일하게 준비된 DKU Shared Network를 읽기 전용으로 선택하고 애매하면 중단한다. 실제 UUID/IP와 키는 출력에서 제거한다. plan 바이너리와 실제 state는 Git 및 제출 제외 대상이다. Provider lock 파일은 제출 대상이다.

확인 결과: Terraform 1.16.1, Provider 0.5.0 init 성공, fmt·validate 성공, TFLint 0.66.0/기본 Terraform ruleset 0.17.0 검사 종료 코드 0이다. TFLint는 CloudStack의 VM 내부 방화벽·DB 권한·비밀 누출을 완전 검사하지 않으며 위반 0을 배포 보안 증명으로 간주하지 않는다. 실제 계정 data source를 조회한 plan은 **4 add / 0 change / 0 destroy**다. 사람의 검토·승인 전 apply하지 않는다.

### 승인 후 최초 VM 생성 결과

2026-12-02 사용자가 [최신 plan](../evidence/terraform/plan-20261202T110112Z.txt)을 검토하고 실행을 승인하였다. 저장 plan의 SHA-256은 `23b2fd2e407fffe04d213ec46c300c524d55220df1beef2fce49b059247410fa`다. 실행 직전 해시·생성 4건만 포함 여부·할당량·VM 이름 충돌을 재확인한 뒤, 인증 정보를 프로세스 환경으로 전달하여 `terraform -chdir=terraform apply -input=false -no-color ../.tools/terraform/deploy.tfplan`을 실행하였다. 읽기 전용 래퍼의 허용 동작은 변경하지 않았다.

[apply 증빙](../evidence/terraform/apply-20261202T111132Z.txt)은 종료 코드 0, 4 added / 0 changed / 0 destroyed를 기록한다. [API·접근 확인](../evidence/terraform/vm-verification-20261202T111329Z.json)에서 네 VM 모두 Running, 계획된 CPU·메모리·20GiB ROOT 볼륨, API와 Terraform의 IP 일치, TCP 22와 SSH 배너 응답을 확인하였다. SSH 인증·명령 실행·애플리케이션 정상 동작을 검증한 것은 아니다. [생성 후 plan](../evidence/terraform/post-apply-plan-20261202T111329Z.txt)은 `-detailed-exitcode` 결과 0이며 변경이 없다.

실제 IP·ID 인벤토리는 Git 제외 경로 `.tools/terraform/instances.private.json`에 권한 600으로 보관한다. 실제 Terraform state도 권한 600이며 Git 및 제출에서 제외한다. state를 삭제하면 기존 생성 자원과의 관리 연결을 잃을 수 있으므로 보존한다. 공개 증빙에는 실제 IP·자원 ID·자격증명을 포함하지 않는다.

### 최초 SSH 로그인 실패 기록

사용자의 web-01 접속에서 `Permission denied (publickey)`가 발생하였다. [인증 방식 확인 기록](../evidence/security/ssh-auth-20261202.json)에서 Mac은 비밀번호 인증이 활성화되어 있지만 서버가 ubuntu에 대해 publickey만 제시함을 재현하였다. Ubuntu_24.04의 API 속성은 passwordenabled=false, sshkeyenabled=false다. 이 속성은 CloudStack의 비밀번호·키 기능 지원 표시이며, 게스트 SSH 설정은 별도 실제 접속 결과로 판단한다. 최초 Terraform user_data에는 hostname만 있고 SSH 공개키 주입이 없었다. 따라서 VM 생성·SSH 포트 응답을 로그인 준비 완료로 해석하지 않는다. 초기 조사에서는 웹 콘솔 로그인을 확인한 뒤 기존 VM 내 수정 또는 재생성 방식을 선택하기로 하였다. 이 단계에서는 VM 재생성·인증 설정 변경을 수행하지 않았다.

### 콘솔 로그인 실패 후 준비한 최초 복구 계획

사용자는 웹 콘솔에서도 ubuntu 로그인에 실패하였다고 확인하였다. 사용 가능한 초기 비밀번호의 존재는 확인하지 못했다. 비밀번호 관리 API 지원도 false이므로 이를 통한 재설정을 복구 수단으로 가정하지 않는다.

Mac의 저장소 밖 `~/.ssh/payment-lab_ed25519`에 배포 전용 Ed25519 키를 생성하였다. 자동 배포용 무암호 개인키이며 권한은 600이다. 대응 공개키 파일만 읽어 `TF_VAR_ssh_public_key`로 Terraform에 전달한다. 개인키는 Terraform·user_data·state·증빙에 전달하지 않는다. [VM 초기 설정](../terraform/instances.tf)은 cloud-config로 ubuntu 계정·공개키·관리용 sudo 권한을 설정하고 SSH 비밀번호 인증과 root 원격 접속을 비활성화하도록 보완하였다. 새 VM의 cloud-init이 이 설정을 적용하는지는 교체 후 실제 로그인으로 검증해야 하며 아직 성공을 주장하지 않는다.

공식 근거는 [cloud-init 사용자·공개키 설정](https://docs.cloud-init.io/en/latest/reference/modules.html#users-and-groups), [CloudStack cloud-init 통합](https://docs.cloudstack.apache.org/en/latest/adminguide/templates/_cloud_init.html), [Provider 0.5.0 실제 소스](https://github.com/apache/cloudstack-terraform-provider/blob/v0.5.0/cloudstack/resource_cloudstack_instance.go)다. Provider 소스에서 user_data 수정이 자동 재생성을 강제하지 않으며, 삭제 시 expunge=true일 때만 영구 제거 요청을 명시함을 확인하였다. 기존 VM의 cloud-init 최초 실행을 단순 user_data 수정으로 반복할 수 있다고 가정하지 않고 명시적 교체를 계획한다.

저장소 루트에서 `python3 scripts/terraform-readonly.py plan-web-ssh-recovery`를 실행하였다. [복구 plan](../evidence/terraform/plan-web-ssh-recovery-20261202T113719Z.txt)은 **web-01 1대 삭제 후 동일 사양 1대 생성, 다른 자원 변경 0건**이다. 저장 plan SHA-256은 `f8c00086865310c04db6d4126e8a5aff3e0de89a90a1ca8f695ba07d1e2f6602`다. app-01·app-02·db-01과 과제 이전 VM 5대는 이 복구 plan 대상이 아니다. `-target`은 로그인 초기 설정 오류의 단일 VM 복구를 위해서만 사용하며, 이후 전체 plan을 다시 확인한다. 나머지 3대의 공개키 설정은 구성에 준비되어 있지만 아직 적용하지 않았다.

교체 시 기존 web-01의 루트 디스크 내용이 새 VM으로 이전되지 않고 IP도 바뀔 수 있다. 현재까지 이 VM에 앱·DB를 배포하지 않았으며 별도 루트 디스크 백업은 수행하지 않았다. expunge=false는 영구 제거를 즉시 요청하지 않는 설정이며 장기 보존·백업을 보장하지 않는다. 기존 Destroyed VM·루트 디스크가 남을 수 있으므로 이후 실제 상태와 자동 회수 정책을 확인한다. 생성 후 확인한 잔여 40GiB 중 새 루트 디스크 20GiB를 추가 사용해도 한 대를 검증할 여유가 있으나, 남은 세 대까지 같은 방식으로 일괄 교체할 여유가 있다고 가정하지 않는다. 기존 VM의 영구 정리는 별도 대상 확인 후 수행한다.

이 계획 작성 시점에는 fmt·validate·Python 문법 검사까지 마쳤고 복구 apply는 수행하지 않았다. 이후 사용자 승인과 실제 결과는 아래 기록과 같다.

### web-01 복구 실행·검증 결과

사용자가 web-01 한 대의 교체를 승인하였다. [첫 복구 apply](../evidence/terraform/apply-web-ssh-recovery-20261202T114303Z.txt)에서 기존 web 삭제는 완료됐지만, Destroyed VM이 같은 Shared Network의 호스트 이름을 점유하여 새 VM 생성이 HTTP 431 `hostName already exists`로 실패하였다. 실제 API·state 재조회에서 기존 web은 Destroyed, 다른 세 VM의 ID는 변경 없음, state의 관리 대상은 앱·DB 세 대임을 확인하였다. 재시도를 반복하거나 기존 VM을 임의 expunge하지 않았다.

[역할별 세대 접미사](../terraform/variables.tf)를 추가하여 실제 이름을 `payment-lab-web-01-ssh1`, 표시명과 논리 역할은 `payment-lab-web-01`·web-01로 유지하였다. [후속 plan](../evidence/terraform/plan-web-ssh-recovery-20261202T114502Z.txt)은 추가 삭제 없이 **1 add / 0 change / 0 destroy**다. 승인한 web 복구 범위에서 [생성 apply](../evidence/terraform/apply-web-ssh-create-20261202T114624Z.txt)를 이어 실행하여 성공하였다. 계획 SHA-256은 `b80f0d78d3dd83a30354272188c9d74bcb14de9fcbb34b2386fbbe8973e428bc`다. 접미사는 VM 역할을 바꾸지 않으며, 후속 plan에서도 같은 이름을 유지한다.

[실제 SSH 검증](../evidence/security/web-ssh-recovery-20261202T114914Z.json)은 전용 키를 명시한 ubuntu 로그인 성공, x86_64, hostname web-01, `sudo -n id -u` 결과 0, cloud-init exit 0·status done·DataSourceCloudStack·errors 없음이다. 호스트 키 정책은 accept-new이며 바뀐 기존 호스트 키는 계속 거부한다. 최초 접속의 호스트 키를 별도 신뢰 경로로 대조했다고 주장하지 않는다. 서버가 관측한 SSH 출발지와 새 IP는 Git 제외·권한 600의 비공개 인벤토리·검증 파일에 보관한다.

[복구 후 API 상태](../evidence/terraform/web-recovery-status-20261202T115055Z.json)에서 새 web Running·루트 20GiB, 기존 web Destroyed·기존 ROOT 볼륨 1개 잔존, 다른 세 VM ID 유지와 잔여 VM 7대·CPU 3코어·메모리 6GiB·스토리지 20GiB·볼륨 5개를 확인하였다. 기존 VM과 디스크의 영구 정리는 실행하지 않았다. 다른 세 대를 복구하려면 이 잔여량과 디스크 회수 범위를 먼저 검토한다.

web만 복구한 시점의 [전체 plan](../evidence/terraform/plan-20261202T115052Z.txt)은 **0 add / 3 change / 0 destroy**였다. web에는 추가 변경이 없고 앱·DB 세 대의 user_data만 미적용 상태였으며, 이 plan 자체는 적용하지 않았다. 기존 VM의 user_data 수정만으로 최초 cloud-init 작업이 반복된다고 가정하지 않고, 이후 아래와 같이 별도 순차 교체를 수행하였다. 로그인 초기 설정 복구는 전체 인프라 destroy/apply·데이터 복구·서비스 재개 시험을 대체하지 않는다.

### 앱·DB 순차 교체와 이전 자원 정리 완료

사용자는 이전 web 및 교체 전 앱·DB VM·루트 디스크의 영구 정리를 포함한 범위를 확인하고 실행을 승인하였다. 작업 시작 시 [이전 web 조회](../evidence/terraform/cleanup-retired-web-01-20261202T120654Z.json)에서 기존 VM·디스크가 이미 없고 스토리지 잔여량이 40GiB임을 확인하였다. 플랫폼 자동 회수 시각·정책은 측정하지 않았고, 이 조회에서 삭제 API는 호출하지 않았다.

| 역할 | Terraform plan / apply | 실제 SSH 검증 | 이전 VM·ROOT 정리 |
| --- | --- | --- | --- |
| app-01 | [plan](../evidence/terraform/plan-ssh-recovery-app-01-20261202T120921Z.txt) / [apply](../evidence/terraform/apply-ssh-recovery-app-01-20261202T120938Z.txt) | [로그인·sudo·cloud-init](../evidence/security/ssh-recovery-app-01-20261202T120938Z.json) | [회수 확인](../evidence/terraform/cleanup-retired-app-01-20261202T121147Z.json) |
| app-02 | [plan](../evidence/terraform/plan-ssh-recovery-app-02-20261202T121244Z.txt) / [apply](../evidence/terraform/apply-ssh-recovery-app-02-20261202T121303Z.txt) | [로그인·sudo·cloud-init](../evidence/security/ssh-recovery-app-02-20261202T121303Z.json) | [회수 확인](../evidence/terraform/cleanup-retired-app-02-20261202T121425Z.json) |
| db-01 | [plan](../evidence/terraform/plan-ssh-recovery-db-01-20261202T121516Z.txt) / [apply](../evidence/terraform/apply-ssh-recovery-db-01-20261202T121529Z.txt) | [로그인·sudo·cloud-init](../evidence/security/ssh-recovery-db-01-20261202T121529Z.json) | [회수 확인](../evidence/terraform/cleanup-retired-db-01-20261202T121700Z.json) |

각 plan은 대상 역할 한 대의 **1 add / 0 change / 1 destroy**만 포함하였다. 같은 이미지·사양·네트워크·20GiB 디스크를 유지하고 실제 VM 이름만 ssh1 세대 접미사를 사용하였다. 다른 세 역할의 ID 유지와 과제 이전 VM 5대의 ID·실행 상태를 대조하였다. 부팅 직후 SSH 포트의 connection refused/timeout은 재시도로 준비 여부를 확인하였으며, 키 로그인 성공·sudo·cloud-init 완료 이후에만 이전 자원을 정리하였다. 이를 서비스 장애·복구 시간 측정으로 사용하지 않는다.

VM 생성과 교체 삭제는 Terraform이 수행하였다. Terraform state에서 제거된 기존 Destroyed VM의 최종 회수는 [정리 스크립트](../scripts/cleanup-retired-vm.py)로 [expungeVirtualMachine 공식 API](https://cloudstack.apache.org/api/apidocs-4.20/apis/expungeVirtualMachine.html)를 사용하였다. 실제 계정의 listApis로 API·필수 id 인자를 확인하였다. 스크립트는 원래 비공개 인벤토리의 ID만 허용하고, 현재 Terraform state에 없는지·상태가 Destroyed인지·디스크가 20GiB ROOT만인지·교체 VM이 키 로그인과 sudo/cloud-init을 통과했는지 확인한다. 기본 동작은 조회이며 `--execute`가 있어야 최종 회수를 요청한다. 새 VM·현재 state의 관리 대상·임의 볼륨은 정리하지 않으며 중복 관리하지 않는다. 예측하지 못한 응답에는 삭제를 반복하지 않고 중단한다. 최초 원본 인벤토리를 사용하는 이번 복구 전용 절차이므로 향후 다른 자원에 그대로 재사용하지 않는다.

[최종 검증](../evidence/terraform/all-vms-ssh-recovery-20261202T121849Z.json)에서 네 VM 모두 Running·x86_64·sudo·cloud-init 완료·할당 사양 일치, 원래 VM·연결 볼륨 잔존 0개, 과제 이전 VM 5대의 ID·실행 상태 유지, 전체 5 vCPU·10GiB RAM·80GiB 루트 디스크를 확인하였다. 네 서버에서 관측한 SSH 관리 출발지도 동일하였으며 실제 주소는 비공개로 보관한다. 최종 API 잔여량은 VM 7대·CPU 3코어·메모리 6GiB·스토리지 40GiB·볼륨 6개다. [최종 전체 plan](../evidence/terraform/plan-20261202T121801Z.txt)은 변경 없음이다. 게스트 네 대 모두 Docker는 아직 설치되지 않았다.

원치 않는 삭제를 막는 [안전 검사](../tests/test_retired_vm_cleanup.py) 5개도 통과하였다. 실제 API·SSH는 모의 처리하여 현재 state의 원래 VM 삭제 거부, 조회 모드의 무변경, 예상 외 데이터 디스크 거부, 새 VM의 로그인/준비 실패 시 거부, 정상 조건에서 원래 ID만 정리하는지 검증하였다. 이는 실제 자원 정리 증빙과 별도 검사다.

검사 재현 명령은 `python3 -m unittest discover -s tests -p test_retired_vm_cleanup.py -v`다. 수정된 Terraform의 fmt·validate도 통과하였고, 고정된 TFLint 이미지로 수행한 [최종 정적 분석](../evidence/security/tflint-ssh-recovery-20261202T122530Z.json)은 종료 코드 0·issues 0·errors 0이다. 이 정적 분석은 Mac의 ARM64 컨테이너에서 실행하였으며, 실제 배포 VM의 아키텍처는 SSH로 확인한 x86_64다. VM 내부 방화벽·DB 보안 검증을 대신하지 않는다.

VPN 연결 후 Mac 저장소 루트에서 다음처럼 접속한다. 역할만 web-01·app-01·app-02·db-01 중 바꾼다.

```sh
python3 scripts/ssh-vm.py app-01
```

[접속 도우미](../scripts/ssh-vm.py)는 비공개 최신 IP·전용 개인키를 사용하고 StrictHostKeyChecking=yes를 유지한다. 앱·DB는 역할·세대별 HostKeyAlias를 사용하여 IP가 재사용되어도 VM 신원을 구분한다. 최초 검증에서 저장한 호스트 키를 재사용하며, 별도 신뢰 경로로 최초 지문을 검증했다고 주장하지 않는다.

## 4. 웹·앱·DB·S1 완료·S2 시험 대기

인프라·로그인·Docker·UFW·DB·앱 2대에 이어 웹 배포와 [실제 브라우저 실험](../evidence/functional/cloud-browser-20261202T152716Z.json), [Nginx·SQL 교차 대조](../evidence/functional/cloud-web-verification-20261202T152915Z.json)도 완료하였다. 아래 1~7과 8의 기능·UI·정합성을 완료했고, 이후 [격리 논리 백업·복구](./DB-BACKUP-RESTORE.md)와 [S1 실제 앱 VM 중단](../scenarios/S1-app-failure/README.md)을 검증하였다. k6·S2·실제 DB VM 장애 복구·전체 재생성과 정기 백업은 남아 있다. 기존 증빙의 미설치·빈 데이터·미배포 표기는 각 단계 당시의 상태다.

1. 초기 로그인 복구 후 새 VM의 CPU 아키텍처·ubuntu 공개키 접속·sudo·cloud-init 상태를 확인한다. 기존 과제 외 VM을 import하거나 삭제하지 않는다.
2. 관리 PC가 VM에서 실제로 보이는 출발지 IPv4 /32를 확인한다. 확인 전 방화벽을 활성화하지 않는다. [준비 스크립트](../scripts/prepare-vm.sh)를 새 VM에서만 실행하여 Docker와 UFW를 설치한다. web은 관리/시험 /32의 80, app은 web IP의 8080, DB는 두 app IP의 5432를 허용한다. SSH 22는 확인된 관리 /32에만 허용한다. 기존 방화벽·컨테이너·준비 표식이 있으면 자동 덮어쓰기를 거부한다. SSH 키를 명시하고 호스트 키 확인은 유지한다. 방화벽 적용 전 3분 복구 타이머를 두고 새 SSH 연결 검증 후 취소한다. 이미 준비한 현재 VM에 이 초기 설치 스크립트를 반복 실행하지 않는다.
3. VM 컨테이너는 Linux host network로 실행하여 Docker published-port의 UFW 우회를 피한다. bind 주소와 허용/차단을 실제 다른 출발지에서 시험한다. UFW 설치만으로 안전하다고 판정하지 않는다. TLS는 아직 미구성이고 VPN 내부 시험 범위로 제한한다. VPN이 모든 VM 간 통신을 암호화한다고 주장하지 않는다.
4. 빌드한 같은 백엔드 아카이브를 두 앱으로 scp하고 SHA-256 비교 후 docker load한다. 웹 아카이브는 web VM으로 전송한다. 호스트 키 확인을 끄거나 비밀번호를 명령에 넣지 않는다. PostgreSQL 고정 이미지는 DB VM에서 받거나 같은 플랫폼으로 저장·전송한다.
5. 비밀값 없는 [DB 예시](../config/db.env.example), [마이그레이션 예시](../config/migration.env.example), [앱 예시](../config/app.env.example), [웹 예시](../config/web.env.example)를 참고하여 VM의 저장소 밖에 권한 600으로 실제 설정을 만든다. 앱 두 개는 같은 DB를 사용하며 논리명만 다르게 주입한다.
6. DB VM에서 [setup-db.sh](../scripts/setup-db.sh)에 DB env 경로·DB IP·app-01 IP·app-02 IP를 순서대로 전달하여 새 전용 DB 볼륨과 [계정별 HBA](../config/postgres/pg_hba.conf.template)를 만든다. 기존 볼륨이 있으면 초기화하지 않는다. app-01에서 같은 백엔드 이미지에 migration 설정을 전달하여 `--spring.main.web-application-type=none`으로 Flyway를 한 번 실행한다. 이어 PostgreSQL 클라이언트 이미지에 같은 migration 설정과 [grant-runtime.sh](../config/postgres/grant-runtime.sh)를 전달하여 업무 테이블에만 권한을 부여한다. 실제 비밀값은 명령 인자가 아닌 env-file로 전달한다. 현재는 이 단계가 완료되었으므로 새 DB 생성 스크립트를 재실행하지 않는다.
7. [deploy-app.sh](../scripts/deploy-app.sh)를 각 앱에서 실행하고 [deploy-web.sh](../scripts/deploy-web.sh)를 웹에서 실행한다. 앱 이미지 ID 일치·준비 상태·초기 빈 데이터 여부를 확인한 뒤 별도 승인된 테스트 데이터 생성 절차를 수행한다. 재배포 시 기존 컨테이너를 자동 제거하지 않으며 교체 계획을 별도로 검토한다.
8. 실제 브라우저 흐름도·두 앱의 응답/시도 연결·같은 키 중복 방지·DB 불변 조건을 확인한다. 그 뒤 목표를 확정한 k6, S1/S2, 백업 복구와 RPO/RTO, destroy/apply 재생성 시험을 별도로 수행한다.

web과 DB는 단일 장애점이다. 캐시는 아직 적용하지 않았으며 정합성 검증을 캐시로 대체하지 않는다. VM 패키지 실제 버전·특정 IPv4 TCP 경로·실제 SQL 인증·역할 권한·클라우드 HTTP 결제 서비스·격리 논리 백업 복구는 확인하였다. IPv6 통신·실제 DB VM 장애/재생성 복구·정기 백업 보장·SSH 키 회전 절차는 아직 미검증이다.
