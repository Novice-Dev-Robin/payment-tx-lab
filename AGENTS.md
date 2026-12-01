# 프로젝트 작업 지침

## 1. 프로젝트 목적

본 프로젝트는 「인프라 설계 및 구축」 기말과제다.

프로젝트 주제는 ‘가상 결제 트랜잭션 검증 대시보드’다.
정상 결제·롤백·중복 요청을 재현하고, 잔액과 거래 기록의 변화를
시각적으로 검증하는 것을 목적으로 한다.

대상 사용자는 결제 처리와 DB 트랜잭션을 학습·검증하는 개발자다.
기간이 짧은 개인 과제이므로 최소 기능과 재현 가능한 검증에 집중한다.

과제 안내서가 평가 요구사항의 기준이다.
구현 요구사항과 과제 안내서가 충돌하면 충돌 내용을 먼저 설명한다.

## 2. 저장소와 배포 구조

하나의 저장소에서 다음 경로를 사용한다.

- app/front/: React 프론트엔드
- app/back/: Spring Boot 백엔드
- terraform/: Solid Cloud 인프라 코드
- config/: Nginx 등 실행 설정
- tests/: 부하 시험 및 외부 검증 스크립트
- docs/: 요구사항·설계·계획·보고서
- scenarios/: 시나리오 대응 기록
- evidence/: 실제 실행 증빙
- ai-log.md: AI 활용 및 오류 검증 기록
- THIRD_PARTY.md: 의존성 버전·라이선스·출처

백엔드 내부의 단위·통합 테스트는 app/back/의 표준 테스트 경로에 배치한다.

소스 폴더와 서버 인스턴스를 구분한다.
app/front/와 app/back/의 개수는 인스턴스 개수를 의미하지 않는다.

배포 기준안:
- web-01: Nginx와 front 빌드 결과
- app-01: back 빌드 결과 실행
- app-02: app-01과 동일한 back 빌드 결과 실행
- db-01: 공통 PostgreSQL

백엔드는 한 번 빌드한 동일 산출물을 두 앱 서버에 배포한다.
app-01용 소스와 app-02용 소스를 따로 만들지 않는다.
인스턴스별 차이는 환경변수와 실행 설정으로 관리한다.

프론트엔드는 빌드된 정적 파일을 Nginx에서 제공한다.
React 코드는 사용자 브라우저에서 실행한다.
브라우저의 /api 요청은 Nginx를 통해 앱 서버로 전달한다.
두 앱 서버는 동일한 PostgreSQL에 연결한다.

## 3. 기술 구성

- 프론트엔드: React + Vite + TypeScript
- 백엔드: Java + Spring Boot
- DB 접근: Spring JDBC의 JdbcTemplate
- 트랜잭션: TransactionTemplate
- DB: PostgreSQL
- 프록시·부하 분산: Nginx
- 실행: Docker
- 인프라 생성: Solid Cloud용 Terraform Provider
- 부하 시험: k6

버전은 기존 설치 환경과 호환성을 확인한 뒤 고정한다.
TypeScript는 strict 모드를 적용한다.
API 요청·응답과 결제 상태의 타입을 명시한다.
타입 선언과 별개로 백엔드에서 입력값을 검증한다.

새로운 서비스·도구·의존성은 필요한 경우에만 추가한다.
회원가입, 실제 결제 API, 환불, 정산, 메시지 브로커,
쿠버네티스, 분산 추적 시스템은 초기 범위에서 제외한다.

## 4. 최소 기능

- 구매자·가맹점 지갑과 테스트 잔액 생성
- 가상 잔액 결제
- 정상 결제 실험
- 구매자 차감 SQL 실행 직후 오류를 발생시키는 롤백 실험
- 같은 요청 키를 사용하는 중복 요청 실험
- 결제 목록·상세·처리 시도 조회
- 잔액과 거래 기록의 일치 여부 검증
- 테스트 데이터 초기화

상세한 동시성 시각화는 후속 범위다.
기본적인 동시 요청 안전성은 최초 구현에 포함한다.

## 5. 데이터와 트랜잭션 규칙

초기 테이블은 다음 4개를 기준으로 한다.

- wallets: 지갑과 현재 잔액
- payments: 결제 요청 내용과 최종 상태
- transfers: 커밋된 금액 이동과 당시 잔액 전후 값
- payment_attempts: 처리 시도별 결과·오류·주요 실행 단계

필수 불변 조건:
- 결제 금액은 원 단위 양의 정수다.
- 지갑 잔액은 음수가 될 수 없다.
- 구매자와 가맹점은 서로 다른 지갑이다.
- 결제 전후 전체 잔액 합계가 유지된다.
- 테스트 잔액 지급·초기화는 합계 검증 구간에서 분리한다.
- 결제 한 건의 확정된 금액 이동은 최대 1건이다.
- 성공 상태와 금액 이동 기록은 일치해야 한다.

구매자 차감, 가맹점 증가, 금액 이동 기록,
결제 성공 상태 변경은 하나의 DB 트랜잭션으로 처리한다.

요청 등록·결제 실행·처리 결과 기록의 트랜잭션 경계를 구분한다.
실패 기록이 결제 롤백과 함께 사라지지 않도록 한다.
외부 트랜잭션을 불필요하게 유지한 채 독립 트랜잭션을 중첩하지 않는다.

요청 키와 결제별 금액 이동에 DB 고유 제약을 적용한다.
중복 방지를 인메모리 상태에만 의존하지 않는다.
결제 행과 지갑 행의 잠금 순서를 일관되게 유지한다.

같은 요청 키와 같은 내용은 기존 결과를 반환한다.
같은 요청 키의 금액·지갑 변경은 거부한다.
처리 중인 요청과 확정된 결과를 구분한다.

응답 유실·연결 단절을 결제 실패로 단정하지 않는다.
확인되지 않은 결과는 ‘결과 확인 필요’로 표시한다.
오래된 처리 중 기록을 시간 경과만으로 실패 처리하지 않는다.

## 6. 화면 규칙

단일 대시보드로 구성한다.

- 현재 잔액과 상태별 결제 건수
- 결제·오류 주입·재요청 실험 패널
- 결제 목록
- 선택한 결제의 상세 기록
- 잔액 전후 비교와 데이터 검증 결과

결제 건수와 처리 시도 횟수를 구분한다.
과거 결제 당시 잔액과 현재 잔액을 구분한다.
실행 시도 기록과 커밋된 결과를 구분한다.

화면은 실제 DB 결과와 관측 기록을 근거로 표시한다.
가상의 진행 상태나 애니메이션을 실제 실행 증거로 사용하지 않는다.
초기 갱신은 요청 완료 후 재조회와 수동 새로고침을 사용한다.

## 7. 개발·배포 환경

로컬 개발:
- macOS
- 프론트·백엔드 개발 서버
- 로컬 PostgreSQL 또는 Docker PostgreSQL

과제 배포:
- DKU Solid Cloud
- VM 4대 기준안
- 실제 VM 수와 사양은 계정의 할당량 확인 후 확정

Solid Cloud의 VM·네트워크·접근 규칙 등 지원되는 인프라 자원은
수업 실습에서 사용하는 Terraform Provider로 생성한다.
Provider, 자원 ID, 네트워크 기능, 사양을 추측하지 않는다.
Docker Provider만으로 Solid Cloud 인프라 생성을 대체하지 않는다.

Terraform 자원 생성과 VM 내부 앱 설치·배포를 구분한다.
앱 설치·배포도 스크립트 또는 설정 파일로 재현 가능하게 관리한다.
동일 자원을 여러 도구가 중복 관리하지 않는다.

Terraform 배포와 자원 접속은 과제 안내서의 VPN 조건을 따른다.
apply는 사람이 plan을 확인한 뒤 실행한다.
destroy와 데이터 삭제는 대상과 보존 여부를 먼저 제시한다.

단일 웹 서버와 DB 서버는 단일 장애점으로 명시한다.
앱 서버 이중화를 전체 시스템의 고가용성으로 설명하지 않는다.

## 8. 과제 검증

과제 안내서의 필수·권장 항목을 구분하여 대응표를 관리한다.

서비스 우선순위:
- 1순위: 가용성
- 2순위: 성능·확장

시나리오:
- S1: 앱 VM 한 대 중단 및 대응
- S2: 요청량 10배 증가와 병목 대응

필수 검증:
- 실제 PostgreSQL을 사용하는 핵심 통합 테스트
- 정상 결제·롤백·중복 요청·잔액 부족·기본 동시 요청
- Terraform fmt·validate·변수 및 출력값 분리
- Terraform 정적 분석 도구 1개 이상과 조치 기록
- 인프라 삭제 후 재생성
- 부하 시험과 병목 분석
- 장애 전후 응답·오류·복구 시간 측정
- DB 백업·복구 및 실제 RPO·RTO 측정
- SLI·SLO 정의와 달성 여부
- 비용 산정과 확장 시 위험 요소

요약 조회 캐시는 인프라 단계에서 검토한다.
결제 판단·잔액 검증·중복 방지는 캐시를 기준으로 처리하지 않는다.
통계에 캐시를 적용하면 기준 시각과 지연 가능성을 표시한다.

측정 목표는 시험 전에 정의한다.
정상 요청, 의도적인 거부, 오류 주입, 시스템 오류를 분리 집계한다.
측정값·캡처·실행 성공·개선 효과를 만들어내지 않는다.

## 9. 보안·문서·작업 규칙

관련 없는 파일과 다른 탭의 내용을 변경하지 않는다.
변경 전 기존 코드와 사용자 변경 사항을 확인한다.

실제 개인정보와 실제 결제 정보를 사용하지 않는다.
시크릿을 코드·로그·문서·캡처에 노출하지 않는다.
.env, 실제 tfvars, tfstate, 키 파일을 저장소·제출물에서 제외한다.
예시 설정은 비밀값이 없는 example 파일로 제공한다.

기존 데이터 삭제나 자원 파괴는 범위를 확인한 뒤 수행한다.
테스트 초기화와 오류 주입 기능은 테스트 환경으로 제한한다.

문서와 구현을 함께 갱신한다.
미실행·미확인·목표·예상을 실제 결과와 구분한다.
AI 오류 사례는 실제 발생한 내용과 검증 방법만 기록한다.
의존성의 버전·라이선스·출처를 THIRD_PARTY.md에 기록한다.

설계서·보고서는 ‘~다’ 또는 명사형 종결을 사용한다.
일반 대화는 자연스러운 설명체를 사용한다.

작업 완료 시 변경 내용, 실제 검증 결과,
남은 문제와 다음 작업을 간결하게 보고한다.

## 10. 저장소 구조 예시

32222615_양준호_최종과제/
│
├─ README.md                         # 소개, 구성도, 주요 수치, 실행·재현 방법
├─ AGENTS.md                         # Codex 작업 규칙과 프로젝트 범위
├─ THIRD_PARTY.md                    # 의존성 버전·라이선스·출처
├─ ai-log.md                         # AI 활용, 실제 오류 사례, 검증 방법
├─ .gitignore                        # 시크릿·빌드 결과·state 등 제외
├─ .env.example                      # 비밀값 없는 환경변수 예시
│
├─ app/
│  ├─ front/                         # React + Vite + TypeScript
│  │  ├─ src/
│  │  │  ├─ api/
│  │  │  │  ├─ client.ts             # 공통 HTTP 요청 처리
│  │  │  │  └─ payments.ts           # 결제·조회·실험 API 호출
│  │  │  ├─ components/
│  │  │  │  ├─ WalletSummary.tsx     # 현재 잔액
│  │  │  │  ├─ ExperimentPanel.tsx   # 정상·롤백·재요청 실험
│  │  │  │  ├─ PaymentTable.tsx      # 결제 목록
│  │  │  │  ├─ PaymentDetail.tsx     # 선택한 결제 상세
│  │  │  │  └─ AttemptTimeline.tsx   # 처리 시도와 단계별 기록
│  │  │  ├─ types/
│  │  │  │  └─ payment.ts            # API 응답·결제 상태 타입
│  │  │  ├─ styles/
│  │  │  │  └─ global.css            # 공통 스타일
│  │  │  ├─ App.tsx                  # 단일 대시보드 구성
│  │  │  └─ main.tsx                 # 프론트 진입점
│  │  ├─ public/                     # 정적 이미지 등
│  │  ├─ index.html
│  │  ├─ package.json
│  │  ├─ package-lock.json
│  │  ├─ tsconfig.json
│  │  ├─ vite.config.ts
│  │  └─ Dockerfile                  # 프론트 빌드 및 웹 이미지 생성
│  │
│  └─ back/                          # Java + Spring Boot
│     ├─ src/
│     │  ├─ main/
│     │  │  ├─ java/com/example/paymentlab/
│     │  │  │  ├─ PaymentLabApplication.java
│     │  │  │  ├─ controller/        # 결제·조회·테스트 API
│     │  │  │  ├─ service/           # 결제 로직과 트랜잭션 경계
│     │  │  │  ├─ repository/        # JdbcTemplate SQL과 행 잠금
│     │  │  │  ├─ domain/            # 지갑·결제·금액 이동·처리 시도
│     │  │  │  ├─ dto/               # API 요청·응답
│     │  │  │  ├─ exception/         # 오류 코드와 공통 오류 응답
│     │  │  │  └─ config/            # 트랜잭션·접근 제어 등
│     │  │  └─ resources/
│     │  │     ├─ application.yml
│     │  │     ├─ application-local.yml
│     │  │     ├─ application-solid.yml
│     │  │     └─ db/migration/      # 순서대로 적용하는 DB 변경 SQL
│     │  │        └─ V1__init_schema.sql
│     │  └─ test/
│     │     ├─ java/com/example/paymentlab/
│     │     │  └─ PaymentIntegrationTest.java
│     │     └─ resources/
│     │        └─ application-test.yml
│     ├─ build.gradle
│     ├─ settings.gradle
│     ├─ gradlew
│     ├─ gradlew.bat
│     ├─ gradle/wrapper/             # Gradle 실행 버전 고정
│     └─ Dockerfile                 # 두 앱 서버가 공통으로 사용할 이미지
│
├─ terraform/
│  ├─ versions.tf                   # Terraform·Provider 버전
│  ├─ providers.tf                  # Solid Cloud Provider 설정
│  ├─ main.tf                       # 자원 연결과 공통 구성
│  ├─ network.tf                    # 네트워크·접근 규칙
│  ├─ instances.tf                  # web·app 2대·db 인스턴스
│  ├─ variables.tf                  # 입력 변수
│  ├─ outputs.tf                    # 배포 결과 출력
│  ├─ terraform.tfvars.example      # 비밀값 없는 변수 예시
│  └─ README.md                     # VPN·plan·apply·재생성 절차
│
├─ config/
│  ├─ nginx/
│  │  └─ nginx.conf                 # 정적 파일·API 프록시·부하 분산·캐시
│  ├─ postgres/
│  │  └─ README.md                  # 접속 제한·영속 저장·백업 설정
│  └─ compose.local.yml             # 로컬 개발용 DB 등
│
├─ scripts/
│  ├─ build.sh                      # 프론트·백엔드 빌드
│  ├─ deploy-web.sh                 # web-01 배포
│  ├─ deploy-app.sh                 # 지정 앱 서버에 동일 이미지 배포
│  ├─ setup-db.sh                   # DB 실행 환경 준비
│  ├─ backup-db.sh                  # DB 백업
│  ├─ restore-db.sh                 # 백업 복원
│  └─ check-consistency.sh          # 잔액·거래 기록 일치 여부 확인
│
├─ tests/
│  ├─ README.md                     # 시험 조건·실행 방법·지표 정의
│  └─ k6/
│     ├─ baseline.js                # 기본 부하
│     ├─ growth.js                  # 요청량 10배 증가
│     ├─ idempotency.js             # 같은 요청 키 반복·동시 요청
│     └─ availability.js            # 장애 중 요청과 응답 측정
│
├─ docs/
│  ├─ SPEC.md                       # 범위·요구사항·통과 조건
│  ├─ DESIGN.md                     # 데이터·트랜잭션·API·배포 설계
│  ├─ PLAN.md                       # 구현 순서·과제 요구사항 대응표
│  ├─ REPORT.md                     # 최종 보고서 원본
│  ├─ REPORT.pdf                    # Markdown과 내용이 같은 제출용 PDF
│  └─ diagrams/                     # 구성도·워크플로우 원본과 출력물
│
├─ scenarios/
│  ├─ S1-app-failure/
│  │  └─ README.md                  # 상황·목표·타임라인·조치·포스트모템
│  └─ S2-traffic-growth/
│     └─ README.md                  # 요청 증가·병목·개선·전후 비교
│
└─ evidence/
   ├─ functional/                   # 정상 결제·롤백·중복 요청 증빙
   ├─ terraform/                    # plan·생성·삭제·재생성 증빙
   ├─ security/                     # 정적 분석·조치·시크릿 검사
   ├─ performance/                  # 부하 시험 결과
   ├─ S1-app-failure/               # 장애 로그·수치·캡처
   ├─ S2-traffic-growth/            # 개선 전후 결과
   └─ backup-restore/               # 복구 결과·RPO·RTO