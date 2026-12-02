# 배포 준비와 검증 상태

기준일: 2026-12-02. 실제 VM 생성·변경·삭제는 수행하지 않았다. 사용자 확인 환경은 Mac의 Docker Server 정상, 기존 Ubuntu VM x86_64, 초기 SSH 계정 ubuntu와 비밀번호 인증이다. 비밀번호는 수집하거나 파일에 기록하지 않는다.

## 1. 현재 확인과 기준안

VPN 연결 상태에서 HTTPS API 도달과 서명 인증을 확인하였다. API 조회 잔여량은 VM 11대·CPU 8코어·메모리 16GiB·기본 스토리지 120GiB·볼륨 10개다. 기존 실행 VM 5대는 변경하지 않는다. 실제 조회한 사양은 Small 1코어/2GiB, Medium 2코어/4GiB다. Ubuntu_24.04가 준비되어 있고 KVM 이미지다. 이미지 API는 arch/bits를 제공하지 않아 아키텍처를 증명하지 못했으며, 사용자가 확인한 기존 VM의 x86_64를 빌드 기준으로 사용한다. 새 VM에서도 uname -m을 재확인한다.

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

## 4. 실제 VM 배포 절차 — 미실행

아래 단계는 새 과제 VM에만 적용하는 준비 절차이며 이번에 실행하지 않았다.

1. 사람의 plan 검토 후 별도 apply를 수행한다. 새 VM의 CPU 아키텍처·초기 ubuntu 비밀번호 접속·sudo·cloud-init 상태를 확인한다. 기존 VM을 import하거나 삭제하지 않는다.
2. 관리 PC가 VM에서 실제로 보이는 출발지 CIDR을 확인한다. 확인 전 방화벽을 활성화하지 않는다. [준비 스크립트](../scripts/prepare-vm.sh)를 새 VM에서만 실행하여 Docker와 UFW를 설치한다. web은 관리/시험 CIDR의 80, app은 web IP의 8080, DB는 두 app IP의 5432를 허용한다. SSH 22는 확인된 관리 CIDR에만 허용한다. 기존 방화벽·컨테이너·준비 표식이 있으면 자동 덮어쓰기를 거부한다. SSH 비밀번호는 기존 대화형 입력을 사용한다.
3. VM 컨테이너는 Linux host network로 실행하여 Docker published-port의 UFW 우회를 피한다. bind 주소와 허용/차단을 실제 다른 출발지에서 시험한다. UFW 설치만으로 안전하다고 판정하지 않는다. TLS는 아직 미구성이고 VPN 내부 시험 범위로 제한한다. VPN이 모든 VM 간 통신을 암호화한다고 주장하지 않는다.
4. 빌드한 같은 백엔드 아카이브를 두 앱으로 scp하고 SHA-256 비교 후 docker load한다. 웹 아카이브는 web VM으로 전송한다. 호스트 키 확인을 끄거나 비밀번호를 명령에 넣지 않는다. PostgreSQL 고정 이미지는 DB VM에서 받거나 같은 플랫폼으로 저장·전송한다.
5. 비밀값 없는 [DB 예시](../config/db.env.example), [마이그레이션 예시](../config/migration.env.example), [앱 예시](../config/app.env.example), [웹 예시](../config/web.env.example)를 참고하여 VM의 저장소 밖에 권한 600으로 실제 설정을 만든다. 앱 두 개는 같은 DB를 사용하며 논리명만 다르게 주입한다.
6. DB VM에서 [setup-db.sh](../scripts/setup-db.sh)로 새 전용 DB 볼륨을 만든다. 기존 볼륨이 있으면 초기화하지 않는다. app-01에서 같은 백엔드 이미지에 migration 설정을 전달하여 `--spring.main.web-application-type=none`으로 Flyway를 한 번 실행한다. 이어 PostgreSQL 클라이언트 이미지에 같은 migration 설정과 [grant-runtime.sh](../config/postgres/grant-runtime.sh)를 전달하여 업무 테이블에만 권한을 부여한다. 실제 비밀값은 명령 인자가 아닌 env-file로 전달한다.
7. [deploy-app.sh](../scripts/deploy-app.sh)를 각 앱에서 실행하고 [deploy-web.sh](../scripts/deploy-web.sh)를 웹에서 실행한다. 앱 이미지 ID 일치·준비 상태·초기 빈 데이터 여부를 확인한 뒤 별도 승인된 테스트 데이터 생성 절차를 수행한다. 재배포 시 기존 컨테이너를 자동 제거하지 않으며 교체 계획을 별도로 검토한다.
8. 실제 브라우저 흐름도·두 앱의 응답/시도 연결·같은 키 중복 방지·DB 불변 조건을 확인한다. 그 뒤 목표를 확정한 k6, S1/S2, 백업 복구와 RPO/RTO, destroy/apply 재생성 시험을 별도로 수행한다.

web과 DB는 단일 장애점이다. 캐시는 아직 적용하지 않았으며 정합성 검증을 캐시로 대체하지 않는다. VM Docker 설치 패키지의 실제 버전·네트워크 차단·백업 복구·배포 후 초기 비밀번호 변경은 아직 미검증이다.
