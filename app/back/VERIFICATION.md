# 백엔드 구현 검증 기록

## S2 대시보드 집계 검증

2026-12-03 대시보드의 11회 SQL·전체 이력 Java 객체 매핑을 단일 PostgreSQL 스냅샷 집계로 변경하였다. 결제 실행·신규 결제의 불변 조건 검사·잠금·트랜잭션 경계·API 필드는 유지하고 기존 `/api/validation`은 독립 대조 경로로 남겼다. 통계·검증 캐시는 사용하지 않는다.

- `bash scripts/test-postgres.sh`를 백엔드 경로에서 실행하여 별도 임시 PostgreSQL 18.4에서 **22 tests, failures 0, errors 0, skipped 0**을 확인하였다. 정상·롤백·거부·재요청·결과 확인·처리 중과 원장/결제 금액 변조·결과 기록 누락·역할 변경에서 새 집계와 기존 검증을 대조하는 3개 통합 테스트를 추가하였다.
- [검증 증빙](../../evidence/S2-traffic-growth/backend-verification.json)에 JUnit XML SHA-256과 실행 환경을 보존하였다. 후속 [S2](../../scenarios/S2-traffic-growth/README.md)에서 Linux amd64 공통 이미지를 앱 두 대에 순차 배포하고 실제 DB의 독립 검증과 전후 행 해시 동일성을 확인하였다.
- 아래 과거 테스트 보고서 경로는 이번 실행 결과로 교체될 수 있다. 각 과거 해시는 당시 실행 결과이며 최신 배포/성능 결과는 S2 기록으로 구분한다. 원본 개발 DB와 클라우드 DB는 초기화하지 않았다.

## 테스트 데이터 초기화 403 수정

2026-12-02 실행 중인 로컬 서버의 초기화 실패를 확인하였다. 프런트는 토큰 없이 요청하지만 초기화 컨트롤러가 관리 토큰을 요구하여 403 TEST_OPERATION_DISABLED를 반환하였다. 현재 PROCESSING 결제와 미완료 시도는 각각 0건이었다. 원인 확인 요청에는 잘못된 확인 문자열을 사용하여 현재 개발 데이터를 삭제하지 않았다.

- 초기화 컨트롤러를 테스트 환경 검사만 수행하도록 수정하였다. local/test 프로필·기능 플래그·허용 직접 IP·정확한 RESET_TEST_DATA 확인 문자열·대상 DB 이름 일치·미완료 기록 거부·DB advisory lock은 유지하였다. 결과 확정의 토큰 검사는 유지한다. [API 계약](../../docs/API.md)은 v1.2다.
- 명령: `bash scripts/test-postgres.sh`. 별도 임시 PostgreSQL18.4에서 01:06 KST 종료하였다. **18 tests, failures 0, errors 0, skipped 0**, BUILD SUCCESSFUL이며 bootJar 빌드도 성공하였다.
- 토큰 없는 초기화가 200을 반환하고 결제·금액 이동·시도 기록을 제거하며 새 UUID의 구매자100000원·가맹점0원 지갑을 생성하는 것을 컨트롤러 통합 테스트와 실제 DB 조회로 확인하였다. 이전 결제 상세는 404이며 잔액 검증도 통과하였다.
- 잘못된 확인 문자열은 400으로 거부하고 기존 결제·시도·잔액을 보존하였다. 미완료 결제가 있으면 토큰 없이도 409 RESET_BLOCKED를 반환하고 데이터를 보존하였다. 허용되지 않은 직접 IP와 비활성 기능 플래그의 초기화는 403이었다. 기존 결제·롤백·중복·동시 요청 시험도 모두 통과하였다.
- [JUnit XML](./build/test-results/test/TEST-com.example.paymentlab.PaymentIntegrationTest.xml) SHA-256: `5d00fc8bb99028952385cf93e77a529a439cc50deabf0e32f06a7b1b6f00c548`.
- 실행 JAR SHA-256: `a7259d7fc395e7d4829435500c8c40a1cf596219439e5e107530e23d258b322f`.

현재 개발 DB는 초기화하지 않았으며 사용자가 실행 중인 서버도 중지하지 않았다. 변경 적용에는 서버 재시작이 필요하다. 아래 과거 시험의 보고서 경로는 이번 18개 시험 결과로 교체되었으며 과거 해시는 당시 기록이다.

## 오류 주입 토큰 검사 제거

2026-12-02 사용자 요청에 따라 AFTER_BUYER_DEBIT 오류 주입에서 X-Lab-Admin-Token 검사를 제거하였다. local/test 프로필·LAB_TEST_OPERATIONS_ENABLED·허용 직접 IP 검사는 유지하였다. 초기화·결과 확정의 관리 토큰 검사는 유지한다. API 계약은 v1.1로 갱신하였다.

- 명령: `bash scripts/test-postgres.sh`. 기존 개발 DB와 분리된 임시 PostgreSQL18.4에서 실행하였다.
- 00:58 KST 최종 결과: **16 tests, failures 0, errors 0, skipped 0**, BUILD SUCCESSFUL. 테스트 서버와 두 자식 JVM은 종료하였다.
- 토큰 헤더 없는 실제 HTTP 오류 주입이 409 INJECTED_ROLLBACK·ROLLED_BACK·CONFIRMED를 반환하였다. BUYER_DEBIT_EXECUTED·EXECUTION_ROLLBACK_CONFIRMED 관측, 잔액100000/0원·transfer0건을 직접 대조하였다.
- 같은 요청 키를 토큰 없이 다시 보내면 200·replayed=true이며 추가 금액 이동이 없다. 기능 플래그가 꺼진 별도 JVM, 허용되지 않은 IP와 전달 헤더 위장, 토큰 없는 초기화·결과 확정의 거부도 통과하였다.
- 당시 [JUnit XML](./build/test-results/test/TEST-com.example.paymentlab.PaymentIntegrationTest.xml) SHA-256: `4db15c98319581b3a7330aa7166598b41f48f0365deef70650fca3996e7dc2fc`.
- 당시 실행 JAR SHA-256: `b89bd7fd5f748a82e27edd4a69fcdcb6b5c7829447db284d404a43562ad346b8`.

아래 과거 15개 시험의 보고서 경로는 이번 실행의 16개 시험 결과로 교체되었다. 과거 해시는 당시 산출물의 기록이다. 실행 중인 개발 서버에는 백엔드 재시작 후 변경이 반영된다.

## 직접 bootRun 실행 오류 수정

2026-12-02, 별도 환경변수·시작 스크립트 없이 백엔드 디렉터리에서 `./gradlew bootRun`을 직접 재현하였다. 시스템 Java25.0.2가 Gradle8.14.3 Daemon에도 선택되어 `Unsupported class file major version 69`로 빌드 스크립트 평가가 실패하였다. 기존 Java21 toolchain은 컴파일·앱 실행을 선택하는 설정이며 Gradle 빌드 JVM을 고정하지 않았다. 또한 로컬 `.env`는 별도 스크립트에서만 로딩되어 직접 명령에서는 접속 설정을 받지 못하는 구성이었다.

- [Gradle Daemon JVM 설정](./gradle/gradle-daemon-jvm.properties)에 toolchainVersion=21을 지정하였다. 시스템 JAVA_HOME과 wrapper 파일은 변경하지 않았다. [Gradle8.14.3 공식 기준](https://docs.gradle.org/8.14.3/userguide/gradle_daemon.html#sec:daemon_jvm_criteria)에 따라 설치된 Java21을 선택한다.
- [build.gradle](./build.gradle)의 bootRun 실행 단계에 로컬 `.env` 로딩을 추가하였다. 값은 출력하지 않고 셸 실행·변수 치환도 하지 않는다. 명시적 DB_URL이 있으면 파일 전체를 건너뛰어 서로 다른 DB의 접속·마이그레이션 설정이 섞이지 않도록 하였다. 다른 명시적 환경변수도 파일 값보다 우선한다. `.env`는 계속 Git 제외이며 JAR에 포함되지 않는다.
- 같은 호스트 기본 Java25 환경에서 `./gradlew --version`의 Launcher JVM=25.0.2, Daemon JVM=Java21 기준을 확인하였다. 이어서 원래 명령 `./gradlew bootRun`으로 Java21.0.11·local 프로필·Flyway V1 검증·8080 기동 성공을 확인하였다.
- 실제 HTTP GET `/api/health/ready`는 200/UP, `/api/dashboard`는 200·지갑2개·validation.valid=true·총액100000원을 반환하였다. 기존 잔액·결제 데이터는 변경하지 않았다.
- 사용자가 직접 실행할 수 있도록 확인용 bootRun 프로세스는 검증 후 종료한다. 아래 기존 15개 기능 테스트는 이번에 재실행한 결과가 아니다.

## 로컬 개발 DB 연결 구성

2026-12-01 23:58~23:59 KST에 기존 로컬 PostgreSQL18.4 서버 안에 새 전용 DB `payment_lab_local`을 생성하였다. 기존 DB·테이블·계정의 데이터나 비밀번호는 변경하지 않았다.

- 실행 계정 `payment_lab_app`, DB·스키마 소유 마이그레이션 계정 `payment_lab_migrator`를 새로 생성하였다. 무작위 비밀번호와 관리 토큰은 Git 제외·파일 권한600인 `.env`에만 기록하고 출력하지 않았다.
- Java21 비웹 모드에서 Flyway V1 마이그레이션 성공을 확인하였다. 이후 실행 계정에 네 업무 테이블의 SELECT/INSERT/UPDATE/DELETE를 부여하였다. 스키마 CREATE 권한 없음, Flyway 이력 UPDATE 권한 없음을 실제 조회로 확인하였다.
- 백엔드를 `127.0.0.1:8080`에 시작하고 `/api/health/ready`의 UP을 확인하였다. 비어 있는 새 데이터셋에 관리 API로 초기 지갑을 생성하였다.
- `/api/dashboard`에서 validation.valid=true, 총액100000원, 구매자100000원·가맹점0원을 확인하였다. 실행 계정으로 TCP 접속해 `current_user=payment_lab_app`, `current_database=payment_lab_local`, 지갑2개·잔액합100000원을 직접 대조하였다. 설정 검증용 결제는 생성하지 않았다.
- 재시작은 `bash scripts/run-local.sh`를 사용한다. Java21과 `.env`를 함께 적용한다. 같은 이름의 자원이나 기존 `.env`가 있으면 최초 구성 스크립트는 덮어쓰지 않고 중단한다.

아래 15개 통합 테스트 결과는 별도 임시 PostgreSQL에서 수행한 기존 기능 검증 기록이다. 로컬 개발 DB 설정 작업에서 해당 테스트를 재실행한 것으로 기재하지 않는다.

실행일: 2026-12-01. 최종 실행 종료: 21:51 KST. 최소 백엔드 구현과 아래 기능 검증을 완료하였다. 부하·장애 VM·클라우드 배포 시험 결과가 아니다.

## 환경·명령·결과

- macOS arm64, Oracle JDK 21.0.11, Gradle wrapper 8.14.3, Spring Boot 3.5.16, Spring Framework 6.2.19.
- 실제 PostgreSQL 18.4(Homebrew), PostgreSQL JDBC 42.7.11, Flyway 11.20.2, JUnit Jupiter 5.12.2. H2와 DB 모의 객체를 사용하지 않았다.
- 명령: 백엔드 디렉터리에서 `bash scripts/test-postgres.sh`.
- 최종 결과: **15 tests, failures 0, errors 0, skipped 0**, `BUILD SUCCESSFUL`. 테스트와 bootJar 빌드 성공을 확인하였다.
- 기존 DB를 사용하지 않고 새 임시 PostgreSQL 클러스터·DB를 생성하였다. 두 자식 JVM과 시험용 PostgreSQL은 시험 종료 시 정지하였다. DB 데이터 폴더는 무시 대상 `.tools/`에 보존하고 임의 삭제하지 않았다.

| 검증 | 실제 확인 결과 |
| --- | --- |
| 정상 10000원 결제 | 구매자 90000원·가맹점 10000원, SUCCEEDED·transfer 1건·성공 시도 일치 |
| 잔액 부족 | 100001원 요청 REJECTED/INSUFFICIENT_BALANCE, 잔액 불변·transfer 0건·거부 시도 보존 |
| 차감 SQL 직후 주입 | BUYER_DEBIT_EXECUTED 관측 보존, 가맹점 증가 미관측, ROLLED_BACK, 잔액 100000/0·transfer 0 |
| 확인된 기타 SQL 실패 | 전용 시험 DB에 한시 CHECK 제약을 걸어 양 지갑·transfer·성공 상태 SQL 이후 성공 시도 UPDATE를 실패시킴. 전체 롤백, FAILED/EXECUTION_FAILED·CONFIRMED, 실패 시도 보존. 성공 커밋 단계는 실패 기록에 남지 않음. 제약은 시험 후 제거 |
| 동일 키 재전송 | 기존 결제 ID·결과, replayed=true, transfer 재생성 없음. 거부된 키도 재실행 없음 |
| 동일 키 변경 | 금액·양 지갑·오류 주입 모드 변경 각각 409 KEY_CONFLICT·충돌 시도 보존. 같은 지갑·없는 지갑을 가리키는 변경도 원본 내용 비교가 우선 |
| 동일 키 동시 20건 | 독립 커넥션에서 결제 1건·transfer 1건·요청 시도 20건 |
| 다른 키 동시 20건 | 각 8000원, 성공 12·거부 8, 잔액 4000/96000·transfer 12, 음수·합계·ledger 불일치 없음 |
| 별도 JVM 두 개 | 같은 JAR의 cross-01·cross-02에 동일 키 20건 HTTP 요청, 결제·transfer 각각 1건, 시도 20건·instance_id 2종 확인 |
| 응답 미수신 | 첫 JVM에 요청 전체 바이트를 보낸 뒤 응답을 읽지 않고 TCP 종료. DB 성공 확인 후 두 번째 JVM의 같은 키 재전송이 200/replayed=true. 추가 차감 없음 |
| 명시적 결과 확인 | T1 후 실행 전 중단 상태를 FAILED/EXECUTION_INTERRUPTED로 확정. 늦은 원 실행자가 상태·토큰 검사에서 종료하여 차감하지 않음 |
| 실행 잠금 중 확인 | 실제 NOWAIT 잠금 충돌을 202로 처리하고 RECONCILE/IN_PROGRESS 기록 보존. 원 실행은 이후 정상 성공 |
| 초기화 충돌 | shared/exclusive advisory lock으로 등록과 초기화 직렬화. PROCESSING이 있으면 RESET_BLOCKED, 삭제하지 않음 |
| 입력·관리 제한 | 0·소수·문자열·초과·null 금액, 잘못된 모드·키·추가 필드 거부. 토큰 없는 reset/주입·허용되지 않은 IP 거부, X-Forwarded-For 위장 무시 |
| 관리 기능 비활성 | 독립 JVM에서 테스트 플래그가 false이면 오류 주입 HTTP 403 |
| 조회·페이지·검증 | 상세·대시보드·cursor 페이지와 잘못된 limit/status/cursor, no-store·requestId 응답 확인 |
| 독립 불일치 검사 | DB 잔액을 직접 +1한 후 validation이 ledger·총액 위반 검출. 새 결제는 INVARIANT_VIOLATION으로 거부 |

시험은 서비스의 결제 결과 외에 실제 DB의 balances·transfer 수·성공 결제 수·시도·SQL 합계를 직접 대조한다. 동시 요청 시험은 인메모리 락으로 직렬화하지 않는다. 두 JVM 시험도 같은 PostgreSQL과 독립 연결 풀을 사용한다.

## 증빙 위치와 산출물

- [통합 테스트 원본](./src/test/java/com/example/paymentlab/PaymentIntegrationTest.java)
- [HTML 시험 보고서](./build/reports/tests/test/index.html)
- [JUnit XML](./build/test-results/test/TEST-com.example.paymentlab.PaymentIntegrationTest.xml)
- [첫 JVM 로그](./build/test-processes/cross-01.log), [두 번째 JVM 로그](./build/test-processes/cross-02.log)
- [실행 JAR](./build/libs/payment-tx-lab-0.1.0.jar)

원본 보고서·JAR·도구·임시 DB는 빌드 결과이므로 Git 제외 대상이다. 이후 재실행하면 보고서가 교체될 수 있다. 제출 증빙이 필요하면 공통 evidence 경로에 마스킹한 사본을 보존하도록 제안한다.

2026-12-01 기능 구현 검증 당시 JAR SHA-256:

```text
782942aa8329d6ea78d9a94abdf47630084d66eb572c293f92d8621d34faa763
```

2026-12-01 기능 구현 검증 당시 JUnit XML SHA-256:

```text
e9838a42f433e3a78202a5335f37c1c2b3f1bd58de23188da2721d41797f9372
```

Gradle 배포물은 공식 SHA-256을 wrapper 속성에 고정하였다. Spring Boot의 [공식 3.5 시스템 요구사항](https://docs.spring.io/spring-boot/3.5/system-requirements.html)과 실제 Java21/Gradle8.14.3 빌드를 함께 확인하였다. Flyway 기본 11.7.2의 PostgreSQL18 지원 경고를 확인한 후 11.20.2로 고정했고 최종 마이그레이션에서 해당 경고 없이 성공하였다.

## 미실행·한계

- DB commit 응답 도중의 실제 네트워크 단절·DB 프로세스 강제 종료·rollback 자체 실패·T3만의 통신 실패는 물리적으로 주입하지 않았다. 해당 예외는 코드에서 RESULT_UNCONFIRMED/REQUIRED로 처리하며 STARTED가 남을 수 있다. HTTP 응답 미수신 시험을 DB commit 통신 실패 시험으로 간주하지 않는다.
- T1 후 중단은 트랜잭션 경계에서 실행을 호출하지 않는 방식으로 재현하였다. OS 강제 종료 시험이나 VM 장애 시험을 수행했다고 주장하지 않는다.
- 프런트 DTO와 API 호출 코드를 읽기 전용으로 대조했으며 현재 v1 필드·경로가 대응한다. 실제 브라우저에서 프런트와 백엔드를 함께 실행하는 E2E 시험은 수행하지 않았다.
- Docker 이미지 빌드·컨테이너 실행, Solid Cloud, Nginx, 부하, S1/S2, 백업 복구, 최소 DB 권한·네트워크 배포 검증은 이번 범위에서 미실행이다. Docker 데몬은 준비되지 않은 상태였으며 클라우드 배포는 요청 범위에서 제외되었다.
- 대시보드 검증과 신규 결제의 사전 불변 조건 검사는 이력 크기에 비례하는 비용이 있다. 대용량·성능 목표 달성을 주장하지 않는다.
- 런타임 DB 계정과 DDL 계정을 분리하는 접속 설정을 제공하지만 실제 배포용 DB 역할 생성·권한 부여는 공통 인프라 담당 작업으로 남는다.
