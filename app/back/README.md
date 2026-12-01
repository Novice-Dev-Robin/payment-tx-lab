# 결제 트랜잭션 실험 백엔드

Java 21·Spring Boot 3.5.16·Gradle 8.14.3·JdbcTemplate·TransactionTemplate·PostgreSQL 백엔드다. Flyway 11.20.2로 PostgreSQL 18을 지원한다. 정확한 전이 의존성은 [gradle.lockfile](./gradle.lockfile), 공개 HTTP 계약은 [API.md](../../docs/API.md)에 있다. 기준 설계는 main에 없던 `origin/frontend`의 4cc1c8e에서 읽었으며 기존 파일을 복사·수정하거나 체크아웃하지 않았다.

## 로컬 실행

이 작업 환경에 로컬 전용 DB `payment_lab_local`과 실행 계정 `payment_lab_app`, 마이그레이션 계정 `payment_lab_migrator`를 구성하였다. 비밀번호와 관리 토큰은 Git 제외·권한 600의 `.env`에만 보관한다. 다음 명령으로 직접 실행한다.

```bash
cd app/back
./gradlew bootRun
```

중지는 실행 터미널의 Ctrl+C다. [빌드 JVM 설정](./gradle/gradle-daemon-jvm.properties)이 시스템 JAVA_HOME과 별개로 Gradle Daemon에 설치된 Java21을 선택한다. [bootRun 설정](./build.gradle)은 외부 DB_URL을 지정하지 않은 경우 `.env`를 읽어 실행 환경에 적용한다. 같은 이름의 명시적 환경변수는 우선한다. 외부 DB_URL을 지정하면 파일 전체를 읽지 않으므로 마이그레이션·관리 설정도 외부 환경에서 함께 지정한다. `.env`는 단순 KEY=VALUE와 선택적 양쪽 따옴표를 지원하며 셸 명령·변수 치환은 실행하지 않는다. 이 파일은 JAR에 포함하지 않는다. 기존 `bash scripts/run-local.sh`도 계속 사용할 수 있다.

`.env`에 local 프로필·관리 기능 플래그·직접 loopback 출발지 제한·대상 DB 이름을 설정하였다. 오류 주입·초기화는 토큰 없이 사용할 수 있다. 초기화는 명시적 확인 문자열과 전용 DB 이름 일치를 요구한다. 결과 확정은 관리 토큰 헤더와 명시적 확인을 요구한다. 관리 토큰은 `.env`에서 로컬로 확인하고 채팅·Git·캡처에 붙이지 않는다.

다른 Mac에서 새로 구성할 때는 `python3 scripts/setup-local-db.py`로 최초 생성한다. 같은 이름의 DB·계정 또는 기존 `.env`가 있으면 덮어쓰지 않고 중단한다. 이후 `bash scripts/run-local.sh --args='--spring.main.web-application-type=none'`으로 마이그레이션만 실행하고, DB 생성 권한이 있는 기존 로컬 관리 계정으로 `psql -X -d payment_lab_local -v ON_ERROR_STOP=1 -f scripts/grant-local-db.sql`을 적용한 뒤 서버를 시작한다. 실행 계정에는 네 업무 테이블의 SELECT/INSERT/UPDATE/DELETE만 허용하고, DDL과 Flyway 이력 변경은 허용하지 않는다.

새 전용 PostgreSQL DB와 계정을 먼저 준비한다. 기존 5432 서버의 소유·용도가 불명확하면 사용하지 않는다. 이 앱은 DB 자체를 만들거나 기존 데이터를 자동 삭제하지 않는다. 스키마는 시작 시 Flyway가 생성하며, 초기 지갑은 관리 reset을 명시적으로 호출해 생성한다. 재시작 시 데이터가 유지된다.

[.env.example](./.env.example)은 필요한 환경변수 이름만 제공한다. bootRun의 로컬 `.env` 로딩 외에 실행 JAR·IDE에서 직접 시작할 때는 환경변수를 주입해야 한다. 비밀번호와 관리 토큰은 Git에 저장하지 않는다.

```bash
cd app/back
export JAVA_HOME=/Library/Java/JavaVirtualMachines/jdk-21.jdk/Contents/Home
export PATH="$JAVA_HOME/bin:$PATH"
export SPRING_PROFILES_ACTIVE=local
export DB_URL=jdbc:postgresql://127.0.0.1:5432/payment_lab_local
export DB_USER=payment_lab_app
# DB_PASSWORD는 로컬 실행 환경에서 지정한다.
./gradlew bootRun
```

기본 주소는 `http://127.0.0.1:8080`이다. Vite의 `/api` 프록시에서 이 주소로 전달한다. CORS·전달 출발지 헤더를 신뢰하는 설정은 추가하지 않았다. 관리 IP 판정은 실제 직접 접속 출발지만 사용한다.

| 환경변수 | 필수·기본값·용도 |
| --- | --- |
| DB_URL, DB_USER, DB_PASSWORD | 필수. 전용 PostgreSQL JDBC URL·계정·비밀번호 |
| DB_MIGRATION_ENABLED | 기본 true. false이면 별도 적용된 스키마 사용 |
| DB_MIGRATION_USER, DB_MIGRATION_PASSWORD | 선택. 미지정 시 런타임 계정 사용. 배포 전에는 DDL 계정과 런타임 계정을 분리한다. |
| DB_POOL_SIZE | 기본 10. 연결 획득 제한 5초 |
| SPRING_PROFILES_ACTIVE | 관리 기능은 local 또는 test 필요 |
| LAB_TEST_OPERATIONS_ENABLED | 기본 false. 오류 주입·결과 확정·초기화 허용 플래그 |
| LAB_ADMIN_TOKEN | 기본 빈 값(결과 확정 거부). 해당 요청 헤더 X-Lab-Admin-Token과 비교. 오류 주입·초기화에는 불필요 |
| LAB_ADMIN_ADDRESSES | 기본 IPv4/IPv6 loopback 목록. 실제 직접 접속 IP만 허용 |
| LAB_TEST_DATABASE_NAME | 기본 빈 값(초기화 거부). 초기화 대상 DB의 정확한 이름 |
| SERVER_ADDRESS, SERVER_PORT | 기본 127.0.0.1, 8080 |
| APP_INSTANCE_ID | 기본 local-01. ASCII 영문·숫자·하이픈·밑줄 1..32자 |

초기 지갑 생성·재설정은 위 환경 조건과 DB 이름 일치를 만족한 뒤 토큰 없이 `POST /api/test-data/reset`, `{ "confirm":"RESET_TEST_DATA" }`로 수행한다. 대상은 연결된 전용 DB의 wallets/payments/transfers/payment_attempts 전체이며 증빙은 별도 보존해야 한다. 구매자 100000원·가맹점 0원, 새 UUID를 반환한다. API 계약의 관리 절차를 먼저 확인한다. 일반 NONE 결제·조회·AFTER_BUYER_DEBIT 오류 주입에는 관리 토큰이 필요 없다. 오류 주입·초기화에는 local/test 프로필·기능 활성화·허용 직접 IP 조건이 필요하다.

## 실제 PostgreSQL 통합 테스트

macOS에 PostgreSQL 18 서버 도구와 Python 3, JDK 21이 필요하다. Docker/H2/모의 DB를 사용하지 않는다.

```bash
cd app/back
bash scripts/test-postgres.sh
```

[test-postgres.sh](./scripts/test-postgres.sh)는 새 임시 클러스터와 임의 localhost TCP 포트를 사용한다. 기존 DB에 접속하지 않는다. 데이터 폴더는 무시 대상 `.tools/` 안에 두며 종료 시 서버를 정지한다. 데이터 파일은 임의 삭제하지 않는다. 임시 클러스터만 localhost trust 인증을 사용하고 일반 실행·배포 인증 설정으로 재사용하지 않는다. 한글 경로의 macOS socket 길이 제한을 피하기 위해 Unix socket은 만들지 않는다.

- 도구 위치가 다르면 `PG_BIN`(initdb·pg_ctl·createdb 디렉터리), `PAYMENT_LAB_JAVA_HOME`(JDK21), `GRADLE_USER_HOME`을 지정한다.
- 개별 시험 예: `bash scripts/test-postgres.sh --tests '*sameKeyTwenty*'`.
- 외부 전용 시험 DB를 사용하려면 `PAYMENT_TEST_DB_URL`, `PAYMENT_TEST_DB_USER`, `PAYMENT_TEST_DB_PASSWORD`, `PAYMENT_TEST_DB_NAME`을 지정하고 `./gradlew test`를 실행한다. 이름은 `payment_lab_test_`로 시작하는 영문 소문자·숫자·밑줄이어야 하며 URL 끝 DB 이름과 같아야 한다. 이 DB의 데이터는 시험마다 삭제한다. 검사는 Spring/Flyway 시작 전에 수행한다.
- 보고서는 `build/reports/tests/test/index.html`, 원본은 `build/test-results/test/`, 두 독립 JVM의 로그는 `build/test-processes/`에 생성한다. JAR 빌드는 시험 전에 수행하며 동일 JAR를 두 자식 JVM에 사용한다. 테스트 플래그를 끈 자식 JVM에서도 오류 주입 거부를 검사한다.

`./gradlew bootJar`는 실행 JAR `build/libs/payment-tx-lab-0.1.0.jar`를 만든다. 동일 산출물을 두 앱 프로세스에서 실행할 수 있다. Docker 이미지 작성·기동과 클라우드 배포는 이번에 검증하지 않았다.

## 트랜잭션과 한계

- 조정 메서드 전체에 @Transactional을 적용하지 않는다. T1 등록 후 커밋 → T2 실행 → 확인된 롤백일 때만 T3 기록을 순차 호출한다. 실패 기록은 T2 밖에서 보존한다.
- 데이터셋 shared advisory lock → 결제 FOR NO KEY UPDATE → 지갑 UUID의 PostgreSQL 정렬 순서로 잠근다. 초기화는 같은 advisory lock의 exclusive를 사용하고 미완료 기록이 있으면 거부한다.
- 요청 키와 transfer.payment_id UNIQUE는 DB에서 보장한다. 같은 키 재요청은 최초 결과를 다시 실행하지 않으며 충돌·재요청 각각 시도를 남긴다.
- SQL·커밋·롤백 연결 오류를 임의 실패로 확정하지 않는다. 확인 불가 시 503/REQUIRED이고 STARTED가 남을 수 있다. 명시적 reconcile만 NOWAIT 잠금·상태·금액 이동을 확인해 실행 소유권을 종료한다. 시간만으로 실패시키거나 자동 재실행하지 않는다.
- 관측 단계는 실행 중 메모리에 모은 뒤 T2 또는 T3에 저장한다. 강제 종료 때 마지막 관측이 유실될 수 있다. 결과 확인에서 그 단계를 추측하지 않는다.
- 대시보드·검증은 REPEATABLE READ 스냅샷이다. 검증 조회와 신규 결제의 사전 불변 조건 검사는 이력 증가에 따라 비용이 늘어나므로 S2에서 병목을 측정해야 한다. 캐시·성능 개선 효과는 아직 측정하지 않았다.

실행 결과와 남은 과제는 [VERIFICATION.md](./VERIFICATION.md), 공통 파일 반영 제안은 [SHARED_CHANGES.md](./SHARED_CHANGES.md)에 기록한다.
