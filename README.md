# Payment-tx-lab · 가상 결제 트랜잭션 검증 대시보드

인프라 설계 및 구축 · 2026학년도 2학기 기말과제 · 32222615 양준호

[GitHub 저장소](https://github.com/Novice-Dev-Robin/payment-tx-lab) · [보고서 원본](./docs/REPORT.md) · [보고서 PDF](./docs/REPORT.pdf)

## 1. 소개

결제 처리와 DB 트랜잭션을 학습·검증하는 개발자를 위한 테스트 대시보드다. API 응답만으로 구별하기 어려운 SQL 실행, 커밋·롤백, 중복 요청에 따른 추가 차감 여부를 실제 DB 기록과 함께 확인하고자 구현하였다. 실제 돈과 개인정보는 사용하지 않는다.

- **결제 실험:** 정상 결제, 구매자 차감 직후 오류 주입, 같은 요청 키의 중복·동시 요청, 잔액 부족을 재현한다.
- **처리 흐름 확인:** 웹 요청부터 진입 프록시·응답 앱 서버·DB 적용까지의 관측 기록과 커밋·롤백 결과를 시각화한다.
- **정합성 검증:** 구매자·가맹점 잔액, 결제 상태, 금액 이동, 처리 시도를 조회하고 전체 잔액 보존과 중복 반영 여부를 확인한다.

서비스 우선순위는 **가용성 → 성능·확장**이다. 앱 서버 한 대 장애와 요청량 10배 증가를 직접 재현하고, 설정·조회 방식 변경 전후를 비교하였다.

## 2. 구성도

![Solid Cloud 배포 구성과 요청 경로](./docs/diagrams/architecture.svg)

web-01의 Nginx가 빌드된 React 정적 파일을 제공하고, React는 브라우저에서 실행된다. 브라우저의 `/api` 요청은 Nginx를 거쳐 기본적으로 라운드로빈 방식으로 두 앱에 분산된다. 앱 두 대는 동일한 백엔드 이미지를 실행하며 공통 PostgreSQL에 연결한다.

| VM | 역할 | 사양 | ROOT 디스크 |
| --- | --- | --- | --- |
| web-01 | 정적 파일 제공·Nginx API 프록시·부하 분산 | 1 vCPU / 2 GiB | 20 GiB |
| app-01 | Spring Boot 결제·조회 API | 1 vCPU / 2 GiB | 20 GiB |
| app-02 | app-01과 동일한 백엔드 이미지 | 1 vCPU / 2 GiB | 20 GiB |
| db-01 | 공통 PostgreSQL·영속 데이터·예약 백업 | 2 vCPU / 4 GiB | 20 GiB |

총 **VM 4대·5 vCPU·10 GiB 메모리·80 GiB ROOT 디스크**를 사용하였다. 같은 계정의 다른 수업 자원과 개인 과제의 범위를 고려하여 이 구성을 선택하였다.

프론트는 React·Vite·TypeScript strict, 백엔드는 Java 21·Spring Boot 3.5.16·JdbcTemplate·TransactionTemplate, DB는 PostgreSQL 18.4다. Solid Cloud VM은 Terraform의 CloudStack Provider로 생성하며, VM 내부 설치·Docker 배포·UFW 접근 통제는 별도 스크립트로 관리한다. 부하 테스트에는 k6를 사용하였다.

**웹과 DB는 단일 장애점(SPOF)이다.** 앱 이중화의 검증 범위는 앱 한 대 장애 대응이며, 캐시·자동 확장·웹/DB 이중화는 구현하지 않았다.

## 3. 주요 수치

2026-12-02~03에 수행한 테스트 결과다. S2는 조회 90%·새 요청 키의 가상 1원 결제 10%, 5/50 RPS를 개선 전후 각 2회 측정하였다. RPS는 초당 요청 수이며 사용자 수나 결제 건수와는 다르다. p95는 요청의 95%가 해당 시간 이내에 응답했음을 뜻한다.

| 검증 항목 | 결과 | 조건·해석 |
| --- | --- | --- |
| 기능 테스트 | PostgreSQL 통합 테스트 22개·프론트 테스트 38개 통과 | 정상·롤백·중복·동시 요청 등, 서로 다른 검증 범위 |
| S1 앱 VM 장애 | 일반 요청 3,000 / 3,000건·결제 300 / 300건 성공 | app-01 정상 종료·재시작을 조치 전후 각 2회 수행 |
| S1 전환·재편입 | 전환 9.926~10.949초·재편입 49.909~55.937초 | 전환은 정상 앱의 상태 확인 10회 연속 성공 기준이며 실제 장애 시간과 구분 |
| S2 요청량 10배 | 요청 39,607 / 39,607건·결제 3,967 / 3,967건 성공 | 완료된 8회차의 측정 구간 합계 |
| S2 조회 개선 | 50 RPS에서 조회 p95 135 → 110 ms | 11회 SQL·전체 이력 객체 매핑을 단일 DB 집계로 변경 |
| 논리 백업·복구 | RPO 약 4.481~4.949초·RTO 549.471초 | 원본 DB를 유지한 격리 복구, 최초 실패·수정 시간 포함 |
| 전체 VM 삭제·재생성 | 서비스 복구·검증 1469.826초(약 24분 30초) | 쓰기 차단부터 VM 재생성·DB 복원·기능 확인·차단 해제까지 |

S2 완료 회차는 사전 목표인 정상 HTTP 성공률 99% 이상, 조회 p95 500 ms 이하, 결제 POST p95 1,000 ms 이하를 충족하였다. 경로 단절로 중단한 별도 회차는 목표 미달로 보존했으며 위 성공 건수에 포함하지 않는다. 조회 개선 후 앱 CPU는 감소했지만 DB CPU는 증가하였다. 짧은 완료 테스트의 성공률을 월간 가용성이나 장기 최대 처리량으로 해석하지 않는다.

전체 재생성 후에는 기존 데이터의 해시·스키마·권한 일치와 정상 결제·재요청·롤백·두 앱의 응답을 확인하였다. 새 VM에서 S1/S2 전체를 다시 실행한 것은 아니다. Terraform fmt·validate·TFLint도 통과하였다.

측정 조건·실패 기록·원본 증빙은 [S1 장애 대응](./scenarios/S1-app-failure/README.md), [S2 부하 증가](./scenarios/S2-traffic-growth/README.md), [논리 백업·복구](./docs/DB-BACKUP-RESTORE.md), [전체 재생성](./docs/INFRA-REBUILD.md)을 따른다.

## 4. 실행 방법

### 로컬에서 전체 구성 실행

macOS 기준 Docker Desktop(Docker Compose 포함)과 Python 3가 필요하다. 모든 명령은 저장소 루트에서 실행한다. 로컬 Compose는 웹·앱 2개·DB와 최초 마이그레이션·권한 설정을 구성하며, 실제 Solid Cloud VM을 생성하지 않는다.

먼저 최초 실행용 비밀 설정을 생성한다. 이미 생성한 설정은 재사용하며 아래 생성 명령을 반복하지 않는다.

```bash
python3 - <<'PY'
import os
from pathlib import Path
import secrets

Path('.tools').mkdir(exist_ok=True)
keys = ['POSTGRES_PASSWORD', 'MIGRATOR_DB_PASSWORD', 'APP_DB_PASSWORD', 'LAB_ADMIN_TOKEN']
fd = os.open('.tools/local.env', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, 'w') as output:
    for key in keys:
        output.write(f'{key}={secrets.token_hex(24)}\n')
    output.write('LAB_WEB_PORT=18080\n')
PY
```

이미지를 빌드하고 컨테이너를 실행한다. Apple Silicon Mac과 배포 VM의 아키텍처 차이를 고려하여 빌드는 `linux/amd64`로 고정하였다.

```bash
bash scripts/build.sh

docker compose --env-file .tools/local.env -p paymentlab-local \
  -f config/compose.local.yml up -d --no-build
```

브라우저에서 **http://127.0.0.1:18080**에 접속한다. 첫 기동에서는 관리자 모드를 켜고 테스트 데이터 초기화를 선택하여 구매자 100,000원·가맹점 0원을 생성한 뒤 정상 결제·중복 요청·롤백을 실험한다. 초기화는 이 로컬 프로젝트의 기존 결제·시도·금액 이동 기록도 삭제하므로 데이터 보존 여부를 먼저 확인한다.

앱 준비 상태는 다음 명령으로 확인한다. 준비가 끝나면 HTTP 200이 반환된다.

```bash
curl -fsS http://127.0.0.1:18080/api/health/ready
```

중지는 아래 명령을 사용한다. DB 볼륨은 유지하므로 같은 설정으로 재실행하면 데이터를 이어서 사용한다.

```bash
docker compose --env-file .tools/local.env -p paymentlab-local \
  -f config/compose.local.yml down
```

프론트·백엔드를 각각 개발 서버로 실행하는 절차는 [프론트 안내](./app/front/README.md)와 [백엔드 안내](./app/back/README.md)에 있다. 구성 파일은 [로컬 Compose](./config/compose.local.yml), 설정 항목 예시는 [로컬 환경변수 예시](./config/local.env.example)를 참고한다.

### 테스트 실행

프론트는 Node 24·npm, 백엔드 통합 테스트는 JDK 21·Python 3·PostgreSQL 18 서버 도구가 필요하다. 아래 명령은 각각 저장소 루트에서 시작한다.

```bash
# 프론트 테스트·타입 검사·빌드
cd app/front
npm ci
npm test
npm run build
```

```bash
# 실제 PostgreSQL 기반 백엔드 통합 테스트
cd app/back
bash scripts/test-postgres.sh --rerun-tasks
```

백엔드 테스트는 임시 PostgreSQL 클러스터와 임의 로컬 포트를 사용한다. 기존 개발 DB나 클라우드 DB에 접속하지 않는다. 로컬 Docker 자동 검증과 S1/S2 부하·장애 테스트는 [테스트 안내](./tests/README.md)와 [격리 Compose 검증 도구](./scripts/compose-smoke.py)를 참고한다.

### Solid Cloud 배포·접속

학교 VPN 연결, 사용 가능한 Solid Cloud 계정·할당량, API Key·Secret Key, 전용 SSH 키와 실제 환경 설정이 필요하다. 비밀값은 저장소 밖에서 준비하며 API 키·실제 환경 파일·tfvars·tfstate는 저장소와 제출물에서 제외한다.

```bash
python3 scripts/terraform-readonly.py init
python3 scripts/terraform-readonly.py fmt
python3 scripts/terraform-readonly.py validate
python3 scripts/terraform-readonly.py plan
```

이 래퍼는 계획 작성까지 수행한다. 사람이 대상·사양·네트워크·디스크를 확인한 뒤 별도로 apply하고, VM 내부 설치 → DB 설정 → 동일 앱 이미지 2대 배포 → 웹 배포 순서로 진행한다. **Terraform init·apply만으로 앱 설치와 데이터 복원이 모두 완료되는 구조는 아니다.**

신규 배포의 실제 설정·스크립트 사용법은 [Terraform 안내](./terraform/README.md), [배포 절차](./docs/DEPLOYMENT.md), [서버별 명령 기록](./docs/SERVER-SETUP-LOG.md)에 있다. 삭제·재생성은 백업과 대상 확인이 필요한 별도 절차이며 [재생성 기록](./docs/INFRA-REBUILD.md)을 따른다.

기존 작업 환경에서 최신 비공개 인벤토리와 키가 준비되어 있으면 다음 명령으로 접속한다. 다른 역할은 web-01·app-02·db-01 중 선택한다.

```bash
python3 scripts/ssh-vm.py app-01
```

DB VM에는 2분 주기 예약 백업을 구성했으며 [예약 백업 기록](./docs/SCHEDULED-BACKUP.md)에 검증 범위를 남겼다. 외부 사본 자동 갱신은 미구현이다. AI 활용과 실제 오류 확인 과정은 [AI 기록](./ai-log.md), 의존성 버전·라이선스·출처는 [라이선스 기록](./THIRD_PARTY.md), 제출물 검사 방법은 [제출 점검](./docs/SUBMISSION.md)에 정리하였다.

## 5. 저장소 구조

제출 대상 소스·문서·증빙의 폴더 구조와 핵심 파일은 다음과 같다. 반복되는 테스트 파일과 실행별 증빙 파일은 폴더 단위로 묶어 표시하였다.

```text
32222615_양준호_최종과제/
├─ README.md                         # 소개·구성도·주요 수치·실행 방법
├─ AGENTS.md                         # 프로젝트 범위·작업 규칙
├─ THIRD_PARTY.md                    # 의존성 버전·라이선스·출처
├─ ai-log.md                         # AI 활용·실제 오류·검증 기록
├─ .gitignore                        # 시크릿·상태·빌드 결과 제외
├─ .gitattributes                    # PDF·원본 증빙의 Git 처리 규칙
├─ app/
│  ├─ front/                         # React·Vite·TypeScript
│  │  ├─ src/
│  │  │  ├─ api/                     # API 호출·응답 계약 검증
│  │  │  ├─ components/              # 결제 실험·목록·상세·흐름도
│  │  │  ├─ data/                    # 명시적으로 선택하는 샘플 데이터
│  │  │  ├─ lib/                     # 일괄 요청·관측·요청 키 등 공통 로직
│  │  │  ├─ styles/                  # 화면 스타일
│  │  │  ├─ types/                   # API·결제 상태 타입
│  │  │  ├─ App.tsx                  # 대시보드 구성
│  │  │  └─ main.tsx                 # 프론트 진입점
│  │  ├─ public/                     # 정적 자산 경로
│  │  ├─ tests/                      # 프론트 회귀 테스트
│  │  ├─ Dockerfile                  # 프론트 빌드·Nginx 이미지
│  │  └─ package.json                # 의존성·실행 명령
│  └─ back/                          # Java·Spring Boot
│     ├─ src/main/java/com/example/paymentlab/
│     │                              # API·결제·트랜잭션·DB 조회 로직
│     ├─ src/main/resources/
│     │  └─ db/migration/            # Flyway 스키마 변경 SQL
│     ├─ src/test/                   # 실제 PostgreSQL 통합 테스트
│     ├─ scripts/                    # 로컬 DB 준비·실행·격리 테스트
│     ├─ gradle/wrapper/             # Gradle 실행 버전 고정
│     ├─ gradlew                     # macOS·Linux용 Gradle 실행 파일
│     ├─ build.gradle                # 백엔드 빌드·의존성 설정
│     └─ Dockerfile                  # 두 앱 서버의 공통 이미지
├─ terraform/
│  ├─ versions.tf                    # Terraform·Provider 버전
│  ├─ providers.tf                   # CloudStack Provider 설정
│  ├─ main.tf                        # 공통 값·자원 조회
│  ├─ instances.tf                   # 웹·앱 2대·DB VM 정의
│  ├─ variables.tf                   # 입력 변수
│  ├─ outputs.tf                     # 생성 결과 출력
│  └─ terraform.tfvars.example       # 비밀값 없는 입력 예시
├─ config/
│  ├─ nginx/                         # 정적 파일·프록시·부하 분산
│  ├─ postgres/                      # DB 역할·권한·접속 제어
│  ├─ systemd/                       # 예약 백업 서비스·타이머
│  ├─ compose.local.yml              # 로컬 웹·앱 2개·DB 구성
│  └─ *.env.example                  # 역할별 환경변수 예시
├─ scripts/                          # 빌드·배포·백업·복원·PDF·제출 검증
├─ tests/
│  └─ k6/                            # 부하 스크립트, 상위 폴더에는 외부 검증 도구
├─ docs/
│  ├─ REPORT.md                      # 최종 보고서 원본
│  ├─ REPORT.pdf                     # 원본과 내용이 같은 제출용 PDF
│  ├─ SPEC.md                        # 범위·요구사항·통과 조건
│  ├─ DESIGN.md                      # 데이터·트랜잭션·API·배포 설계
│  ├─ PLAN.md                        # 과제 요구사항 대응·검증 계획
│  ├─ SERVER-SETUP-LOG.md             # 서버에 실행한 명령·검증 기록
│  ├─ SUBMISSION.md                  # 제출 범위·제외 항목·검사 방법
│  └─ diagrams/                      # 구성도·흐름도의 JSON 원본과 SVG
├─ scenarios/
│  ├─ S1-app-failure/                # 앱 VM 장애 대응·전후 비교·포스트모템
│  └─ S2-traffic-growth/             # 요청량 10배·병목 개선·실패 회차
└─ evidence/
   ├─ functional/                    # 실제 기능 검증·화면 캡처
   ├─ terraform/                     # 계획·생성·삭제·재생성 기록
   ├─ security/                      # 정적 분석·접근 통제 검사
   ├─ S1-app-failure/                # 장애 전후 요청·상태 확인·자원 기록
   ├─ S2-traffic-growth/             # k6·응답 시간·자원·DB 관측 결과
   ├─ backup-restore/                # 백업·복원·RPO/RTO 검증
   ├─ report/                        # PDF 내용·배치·제출물 검사 결과
   └─ cost/                          # 과거 검토 자료, 최종 보고서에서는 제외
```
