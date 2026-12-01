# 공유 파일 변경 제안

## 2026-12-02 API v1.2 변경

현재 프런트의 토큰 없는 초기화 요청이 백엔드에서 403으로 거부되는 불일치를 수정하였다. 오류 주입과 초기화는 토큰이 필요 없으며 결과 확정만 토큰을 요구한다. 초기화의 확인 문자열·전용 DB 이름·테스트 환경·미완료 기록 차단과 잠금은 유지한다. [API v1.2](../../docs/API.md)를 기준으로 사용하며 프런트 수정은 필요하지 않다. 기존 설계 문서의 초기화 토큰 요구는 담당자가 이 변경 기록에 맞춰 갱신하도록 제안한다. 실제 PostgreSQL 18개 통합 테스트를 통과하였다.

## 2026-12-02 API v1.1 변경

사용자 요청으로 오류 주입의 토큰 검사만 제거하였다. 기존 설계의 오류 주입 관리 토큰 요구는 [API v1.1](../../docs/API.md)의 변경 기록으로 대체한다. 원본 설계 문서는 이번 범위에서 직접 수정하지 않았다. 오류 주입을 보내는 프런트 요청에는 X-Lab-Admin-Token을 추가할 필요가 없다. 초기화·결과 확정 API의 토큰 요구는 유지되므로 해당 호출부는 별도로 구분해야 한다.

아래 내용은 **제안이며 미반영**이다. 이번 작업은 app/back과 docs/API.md만 작성했다. 다른 에이전트의 프런트 파일·기존 설계 문서·공통 설정은 수정하지 않았으며 Git checkout/reset/clean/commit/push를 실행하지 않았다.

## 공통 문서·설정

| 대상 | 제안 |
| --- | --- |
| docs/SPEC.md, docs/DESIGN.md, docs/PLAN.md | 기준 문서는 기존 origin/frontend의 4cc1c8e에서 읽었다. 현재 main에는 없으므로 담당자가 병렬 작업 종료 후 원본 문서를 보존해 반영한다. API v1을 참조하고 구현·검증된 범위와 미실행 범위를 구분한다. |
| 루트 README | 백엔드 실행 문서·API 계약·실제 15개 통합 테스트 결과 링크를 추가한다. Java21을 명시하고 원본 build 결과는 실행 시 생성된다고 안내한다. |
| 루트 .gitignore | 모든 모듈의 빌드·IDE·임시 도구, .env·실제 tfvars·state·키 제외를 일괄 점검한다. 이번 백엔드는 자체 .gitignore로 .tools/.gradle/build/bin/.env를 제외한다. |
| 공통 환경변수 예시 | 백엔드 .env.example의 이름을 합친다. DB_URL/USER/PASSWORD, 별도 migration 계정, 관리 플래그·토큰·허용 직접 IP, 초기화 대상 DB 이름을 제공한다. 실제 값은 넣지 않는다. |
| evidence/functional | 최종 JUnit XML·로그·JAR 해시를 증빙 보존 정책에 따라 마스킹해 복사한다. 현재 build 경로는 재실행 시 교체될 수 있다. |
| Nginx·DB 설정 | /api 접두사 유지, no-store, 결제 POST 자동 재전송 금지, 관리 경로의 네트워크 접근 제한, 실행/DDL 계정 분리·필요 권한을 구성하고 실제 차단 시험을 수행한다. 초기화 DELETE 권한은 전용 테스트 DB에서만 허용한다. |

프런트에서는 `/api/dashboard`의 wallets로 초기 지갑을 얻고, 빈 배열이면 전용 DB·관리 조건을 갖춘 reset을 명시적으로 실행한다. 이 API는 4개 테이블의 기존 데이터를 삭제한다. reset 성공 뒤 기존 선택 ID를 폐기한다. 결과 확인 버튼은 아직 실행 전인 요청도 FAILED/EXECUTION_INTERRUPTED로 종료할 수 있음을 설명하고 `{confirm:"RECONCILE_PAYMENT"}`를 보내야 한다. 관리 토큰은 메모리에만 둔다. 프런트 담당자가 작업 중이므로 해당 파일은 직접 변경하지 않는다.

## THIRD_PARTY 반영용 정보

정확한 전이 의존성 버전·구성은 백엔드 gradle.lockfile을 따른다. 다음은 주요 채택 버전이며 전체 전이 의존성의 라이선스 조사가 완료되었다는 뜻은 아니다.

| 구성 | 버전 | 라이선스·출처 |
| --- | --- | --- |
| Spring Boot web/jdbc/validation/test | 3.5.16 | Apache-2.0, [공식 프로젝트](https://github.com/spring-projects/spring-boot). 다운로드한 POM의 license 확인 |
| Spring Framework | 6.2.19 | Apache-2.0, [공식 프로젝트](https://github.com/spring-projects/spring-framework) |
| Flyway core/PostgreSQL module | 11.20.2 | Apache-2.0, [공식 프로젝트](https://github.com/flyway/flyway). flyway-parent POM의 license 확인 |
| PostgreSQL JDBC | 42.7.11 | BSD-2-Clause, [공식 라이선스](https://jdbc.postgresql.org/about/license.html). 다운로드한 POM과 확인 |
| HikariCP | 6.3.3 | Apache-2.0, [공식 프로젝트](https://github.com/brettwooldridge/HikariCP) |
| Jackson databind | 2.21.4 | Apache-2.0, [공식 프로젝트](https://github.com/FasterXML/jackson-databind) |
| JUnit Jupiter | 5.12.2 | EPL-2.0, [공식 프로젝트](https://github.com/junit-team/junit5) |
| Gradle wrapper | 8.14.3 | Apache-2.0, [공식 배포](https://services.gradle.org/distributions/gradle-8.14.3-bin.zip). 공식 SHA-256 고정 |
| Spring dependency-management Gradle plugin | 1.1.7 | Apache-2.0, [공식 프로젝트](https://github.com/spring-gradle-plugins/dependency-management-plugin) |
| PostgreSQL 서버 도구(시험 환경) | Homebrew 18.4 | [PostgreSQL License](https://www.postgresql.org/about/licence/). 앱에 서버 바이너리를 포함하지 않음 |

로컬 검증에는 기존 Oracle JDK21.0.11을 사용했고 JDK를 저장소·실행 JAR에 포함하거나 재배포하지 않았다. 배포용 JRE 이미지·digest·해당 라이선스는 컨테이너 단계에서 별도로 확정한다. 미검증 이미지 태그·digest를 문서에 만들어 넣지 않는다.

## ai-log 반영용 실제 오류 사례

| 실제 오류 | 원인·수정 | 실제 재검증 |
| --- | --- | --- |
| Spring 컨텍스트 시작 실패 | 생성한 RequestContextFilter의 기본 빈 이름이 Spring 기본 requestContextFilter와 충돌했다. labRequestContextFilter로 명시했다. | 이후 전체 컨텍스트·HTTP·별도 JVM 시작 성공 |
| Repository 필드 접근 NPE | @Repository CGLIB 프록시의 repo.jdbc 필드를 외부에서 직접 읽었다. jdbc() 접근 메서드로 바꾸었다. | 모든 PostgreSQL CRUD·통합 테스트 통과 |
| 잠금 중 확인이 503 반환 | NOWAIT 예외를 CannotAcquireLockException으로만 예상했지만 실제는 UncategorizedSQLException이었다. 원인 SQLException의 PostgreSQL SQLSTATE 55P03을 판별한다. | 실제 행 잠금을 잡은 시험에서 202와 IN_PROGRESS 기록 확인 |
| 임시 PostgreSQL 시작 실패 | 한글 저장소 경로의 Unix socket이 macOS 103바이트 제한을 넘었다. 테스트 클러스터를 localhost TCP 전용으로 바꾸었다. | PostgreSQL 18.4 클러스터 생성·마이그레이션·전체 시험 성공 |
| Gradle 빌드 스크립트 오류 | 테스트 스크립트가 기존 JAVA_HOME의 Java25를 우선했다. 별도 PAYMENT_LAB_JAVA_HOME 또는 명시적 JDK21 경로를 사용한다. | Java21의 최종 Gradle test/bootJar 성공 |

샌드박스에서만 도구가 보이지 않은 현상을 설치 부재로 확정하지 않는다. 승인된 호스트 조회로 기존 JDK21·PostgreSQL 도구를 확인했다. 최종 결과·미실행 한계는 VERIFICATION 문서를 함께 반영한다.
