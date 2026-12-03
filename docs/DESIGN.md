# 가상 결제 트랜잭션 검증 대시보드 설계

최초 설계: 2026-12-01. 갱신: 2026-12-02. 아래에는 최초 설계와 근거를 보존한다. 실제 API 계약은 [API.md](./API.md), 구현 검증은 [UI-VERIFICATION.md](./UI-VERIFICATION.md), 현재 Docker·Terraform 배포 준비는 [DEPLOYMENT.md](./DEPLOYMENT.md)를 우선한다. 요구사항은 [SPEC.md](./SPEC.md), 평가·실행 계획은 [PLAN.md](./PLAN.md)를 따른다.

## 1. 구성과 책임

```mermaid
flowchart LR
    U[브라우저: React 실행] -->|정적 파일 및 /api| W[web-01: Nginx와 front dist]
    W -->|/api 부하 분산| A1[app-01: 공통 백엔드 이미지]
    W -->|/api 부하 분산| A2[app-02: 같은 이미지 digest]
    A1 -->|JDBC| D[(db-01: PostgreSQL)]
    A2 -->|JDBC| D
    P[관리 PC: VPN] -. Terraform API .-> C[Solid Cloud 인프라]
    P -. 설정 및 동일 이미지 배포 .-> W
    P -. 배포 .-> A1
    P -. 배포 .-> A2
```

VM 4대는 할당량 확인 전 기준안이다. 하나의 저장소의 `app/front/`는 React 소스이고 `app/back/`는 Spring Boot 소스다. 폴더 2개는 VM 2대를 의미하지 않는다. 웹 빌드 산출물은 `dist/`의 HTML·JS·CSS이며 브라우저에서 JS를 실행한다. 백엔드 산출물은 실행 JAR와 이를 담은 Docker 이미지다.

빌드 PC에서 백엔드를 한 번 빌드하고 이미지 아카이브를 만든다. 동일 아카이브를 SSH로 두 앱 VM에 전달해 `docker load`한 뒤 같은 이미지 ID로 실행하는 방식을 기본으로 둔다. 별도 레지스트리 서비스는 추가하지 않는다. 배포 시 소스 커밋·JAR SHA-256·이미지 ID/digest를 기록하고 두 서버가 같은 산출물인지 비교한다. VM CPU 아키텍처를 조회한 뒤 대상 플랫폼으로 빌드하며, Mac ARM 이미지를 다른 아키텍처 VM에 그대로 배포하지 않는다.

프런트도 한 번 빌드해 정적 파일과 Nginx 설정을 웹 이미지에 넣는다. `/api`는 상대 경로를 사용한다. Nginx가 접두사를 유지해 앱의 `/api` 경로로 전달한다. 브라우저가 앱·DB 주소를 직접 호출하지 않는다.

| 구분 | 로컬 개발 | Solid Cloud 배포 |
| --- | --- | --- |
| front | Vite 개발 서버, `/api` 개발 프록시 | Nginx의 정적 파일 제공 |
| back | Java 21을 명시한 단일 프로세스, 필요 시 같은 산출물로 2개 실행 | app-01·app-02의 동일 이미지 |
| DB | 새 전용 개발·테스트 DB 또는 Docker PostgreSQL | db-01의 PostgreSQL Docker + 영속 볼륨 |
| 네트워크 | localhost 기준, 개발 포트는 로컬에 제한 | 수업 Shared Network + VPN, 실제 접근 제어 확인 |
| 설정 | local/test 프로필, 비밀값 없는 example | solid 프로필 + 저장소 밖 제한 권한의 환경 파일 |

공통 설정은 DB 스키마, API·상태 계약, 포트, 트랜잭션·풀 제한, 이미지 버전이다. 서버별 설정은 `APP_INSTANCE_ID`, DB 주소, 허용 출발지, 볼륨 위치, Nginx upstream IP다. 비밀번호와 키는 코드·이미지·Terraform user_data에 넣지 않는다. 예시 파일에는 자리표시자만 둔다.

## 2. Solid Cloud 설계 근거와 한계

W9 실습 9~13쪽과 수업 저장소에서 다음을 확인했다. 이는 자료와 예제를 읽은 결과이며 현재 계정에 API 조회·배포한 결과가 아니다.

| 항목 | 확인한 수업 기준 | 이 프로젝트의 적용 |
| --- | --- | --- |
| Provider | `cloudstack/cloudstack`, `~> 0.5.0`, Terraform `>= 1.0` | Provider 0.5.x 범위 유지, 이후 실제 lock 파일로 정확한 버전 고정 |
| API | `https://dku.kloud.zone/client/api` | 안내서 3쪽을 우선하여 Terraform 작업도 VPN 연결 상태에서 수행 |
| 조회 | `cloudstack_zone`, `cloudstack_template`, `cloudstack_service_offering` | DKU, `^Ubuntu_24.04$`, Small·Medium을 계정에서 재조회 |
| VM | `cloudstack_instance`, network_id·template·service_offering·zone·root_disk_size·user_data | 지원이 확인된 속성만 시작점으로 사용 |
| 네트워크 | 기존 Shared Network ID를 입력받아 사용, 이름 조회 data source 없음 | 기존 공유망은 조회·참조만 하며 생성·삭제 대상으로 잡지 않음 |
| 자료상 사양 | Small 1 vCPU/2 GiB, Medium 2 vCPU/4 GiB, 학생 한도 6 vCPU/12 GB | 현재 계정의 한도·잔여량은 미확정 |

기준 사이징은 web Small 1대 + app Small 2대 + DB Medium 1대다. 자료상 합계는 5 vCPU·10 GiB이고 루트 디스크 20 GiB씩이면 80 GiB다. 이 값은 성능 적합성과 스토리지 할당량이 검증된 배치가 아니다. 기존 VM·볼륨의 사용량과 이미지 크기·로그·백업 용량을 함께 확인한다.

수업 예제의 web·cache·database 역할은 본 프로젝트의 web·app·DB로 재구성한다. 예제의 Redis·MariaDB·Apache나 기본 로그인 설정을 그대로 가져오지 않는다. W9의 모듈·변수·출력·재생성 절차를 참고하되, 고정된 네 역할을 `for_each`의 논리명으로 관리하는 작은 구성을 우선한다. 네트워크·보안·볼륨 자원은 Provider 지원을 확인한 뒤 Terraform에 정의한다. 미지원은 자원명·확인 근거·대체 스크립트를 기록하며 콘솔 수동 생성을 기본 대안으로 삼지 않는다.

### 접근 경로

Shared Network는 물리적 계층 분리를 제공했다고 주장할 수 없다. W9는 실습 접속에 포트포워딩·경계 방화벽 규칙이 필요 없다고 설명하지만, 본 서비스의 최소 권한 요구를 충족하려면 호스트·Docker·PostgreSQL 접근 통제가 추가로 필요하다. W3의 VIP·Isolated Network 구성을 Shared Network에 그대로 적용하지 않는다.

| 출발지 | 목적지 | 허용 목적 |
| --- | --- | --- |
| 승인된 VPN 사용자/시험 PC | web: 웹 포트 | 대시보드·부하 시험 |
| 승인된 관리 PC의 관측된 출발지 | 각 VM: SSH | 설정·배포·복구, 개인 키 사용 |
| web-01의 IP | app-01·app-02:8080 | API·헬스 요청 |
| app-01·app-02의 IP | db-01:5432 | 전용 앱 DB 계정 연결 |
| 그 외 경로 | app·DB 서비스 포트 | 기본 거부, 실제 차단 검증 |

실제 IP·CIDR·인터페이스는 조회 후 설정하며 문서·캡처에는 마스킹한다. 공유망에서 보안 그룹·ACL을 쓸 수 있는지는 미확정이다. 지원되는 인프라 규칙은 Terraform이 관리한다. VM 내부 규칙은 배포 설정이 관리하며 동일 규칙을 중복 관리하지 않는다. Docker의 공개 포트는 UFW만으로 차단되었다고 간주하지 않는다. bind 주소, Docker forwarding 필터 경로와 DB `listen_addresses`·`pg_hba.conf`를 함께 검토하고, web·다른 앱·관리 PC에서 허용/거부를 확인한다. 공용 인터넷 공개와 인증 서비스 추가는 범위 밖이다. TLS 적용 방식은 접속 이름·인증서 조건 확인 후 결정하며 VPN을 전 구간 암호화와 동일시하지 않는다.

DB 런타임 계정은 전용 DB/스키마에 필요한 SELECT·INSERT·UPDATE만 부여하고 superuser·DB 생성·스키마 변경 권한을 주지 않는다. 마이그레이션·백업 복구 계정과 분리한다. 테스트 초기화에 필요한 DELETE 권한은 전용 테스트 환경에서만 허용한다. PostgreSQL 접속은 두 앱의 출발지와 전용 계정에 한정한다.

현재 오류 주입·초기화는 local/test 프로필·기능 플래그·허용 직접 출발지로 제한하며 토큰을 요구하지 않는다. 운영 결과 확정은 별도로 관리 토큰을 요구한다. 초기화 확인 문자열·전용 DB 이름·미완료 기록 거부는 유지한다. 앱의 전달 헤더 해석은 비활성화되어 있으므로 Nginx가 덮어쓴 X-Forwarded-For를 관리 권한 판단에 사용하지 않는다. VM에서는 host-network 컨테이너의 실제 web VM 출발지를 허용하고 방화벽으로 다른 접근을 막는다. 토큰은 서버 환경 파일에만 두고 로그·브라우저 영구 저장소·캡처에 남기지 않는다. 이 구성은 VPN 내부 전용 실험 환경이며 일반 공개 서비스용 인증 설계가 아니다.

### 장애와 트레이드오프

- 앱 2대는 한 앱 VM/프로세스 중단을 완화한다. 세션·중복 판단을 인메모리에 두지 않으므로 다른 앱이 같은 DB 결과를 읽을 수 있다.
- web-01, db-01, 공유 네트워크·VPN·기반 호스트는 잔여 장애점이다. DB 중단은 양 앱에 영향을 주며 백업 복구로 대응한다. 백업은 자동 페일오버가 아니다.
- 앱 1대보다 자원은 더 쓰지만 S1을 검증할 수 있다. 웹·DB까지 이중화하면 할당량과 운영 복잡도가 늘어나므로 이번 기준안에서 제외한다. 한 VM에 전부 올리는 대안은 장애 격리·계층 관측이 약해 제외한다.
- Nginx 오픈소스 upstream의 수동적 장애 감지와 재편입을 사용한다. `max_fails`·`fail_timeout`·연결/응답 timeout을 시험 전에 정하고 측정한다. 요청 전송 뒤 결제 POST를 프록시가 다른 앱에 자동 재전송하지 않도록 설계한다. 사용자 재시도는 같은 키로 수행한다.

## 3. 데이터 모델

스키마는 4개 테이블로 시작한다. ID는 애플리케이션에서 생성한 UUID, 시각은 PostgreSQL `timestamptz`/UTC, 금액은 `bigint`다. JSON에서는 금액 상한을 지켜 안전한 정수 number로 전달한다. UUID는 string이다. 아래 필드는 별도 언급이 없으면 NOT NULL이다. 삭제는 RESTRICT이며 일반 결제 경로에서 UPDATE 가능한 필드를 제한한다.

| 테이블 | 필드와 제약 |
| --- | --- |
| wallets | `id uuid PK`, `role varchar(16) CHECK BUYER/MERCHANT`, `label varchar(64)`, `initial_balance bigint`, `balance bigint`, `created_at timestamptz`. 두 잔액은 0~10^12 CHECK다. initial_balance·role은 데이터셋 내 불변이다. |
| payments | `id uuid PK`, `request_key varchar(128) UNIQUE`, `buyer_wallet_id uuid FK wallets`, `merchant_wallet_id uuid FK wallets`, `amount bigint CHECK 1..10^9`, `fault_mode varchar(32) CHECK NONE/AFTER_BUYER_DEBIT`, `status varchar(16)`, `execution_token uuid NULL`, `result_code varchar(48) NULL`, `created_at timestamptz`, `completed_at timestamptz NULL`. 양 지갑이 달라야 한다. |
| transfers | `id uuid PK`, `payment_id uuid UNIQUE FK payments`, `buyer_wallet_id uuid FK wallets`, `merchant_wallet_id uuid FK wallets`, `amount bigint CHECK 1..10^9`, `buyer_balance_before/after bigint`, `merchant_balance_before/after bigint`, `created_at timestamptz`. 잔액 범위·양 지갑 상이·구매자 차이=amount·가맹점 차이=amount CHECK를 둔다. |
| payment_attempts | `id uuid PK`, `payment_id uuid FK payments`, `request_id uuid UNIQUE`, `kind varchar(16) CHECK EXECUTE/REPLAY/CONFLICT/RECONCILE`, `execution_token uuid NULL`, `request_payload jsonb`, `outcome varchar(24)`, `error_code varchar(48) NULL`, `observed_payment_status varchar(16)`, `instance_id varchar(32)`, `stages jsonb`, `started_at timestamptz`, `finished_at timestamptz NULL`. payload는 지갑·금액·모드만 허용한다. |

`payments.status`는 PROCESSING/SUCCEEDED/REJECTED/ROLLED_BACK/FAILED 중 하나다. PROCESSING이면 execution_token이 있고 completed_at은 없다. 확정 상태이면 token은 NULL이고 completed_at·result_code가 있다. `payment_attempts`의 STARTED·UNCONFIRMED에는 finished_at이 없고 나머지 결과에는 있다. stages는 순서가 있는 `{name, observedAt, scope}` 배열이며 scope는 COMMITTED_RESULT/EXECUTION_OBSERVATION이다. JSON 형식과 길이도 백엔드에서 제한한다.

관계는 wallets 1:N payments(구매자·가맹점 각각), payments 1:0..1 transfers, payments 1:N payment_attempts다. execution_token은 실행 소유권을 확인하는 내부 토큰이며 FK가 아니다. 최초 EXECUTE 시도와 payments에 같은 값을 저장하고, 실행 때 일치 여부를 검사한다. 외부 API·로그에 토큰을 노출하지 않는다.

| 인덱스 | 목적 |
| --- | --- |
| 각 PK, payments(request_key) UNIQUE | ID 조회·키 중복 직렬화 |
| transfers(payment_id) UNIQUE | 결제별 확정 이동 최대 1건 |
| payments(created_at DESC, id DESC) | 최신 결제 목록·커서 페이지 |
| payments(status, created_at) | 상태 집계·미확정 목록 |
| payment_attempts(payment_id, started_at, id) | 결제별 시도 조회 |
| payment_attempts(request_id) UNIQUE | 개별 수신 요청 식별 |
| payments(buyer_wallet_id), payments(merchant_wallet_id) | FK 참조 확인·지갑별 조회 |
| transfers(buyer_wallet_id), transfers(merchant_wallet_id) | 지갑별 커밋 합계·FK 참조 |

UNIQUE·PK는 PostgreSQL이 만드는 인덱스를 재사용한다. 4개 테이블 사이의 상태·금액·지갑 일치와 지갑 역할은 일반 CHECK로 완전히 보장되지 않는다. 서비스의 원자적 변경, DB 제약, 독립 검증 쿼리를 함께 사용한다. 초기에는 트리거를 추가하지 않으며 앱 계정 외의 직접 수정도 차단한다.

## 4. 상태와 트랜잭션

### 결제 상태와 시도 결과

| 결제 상태 | 의미 |
| --- | --- |
| PROCESSING | 등록은 커밋되었으나 확정 결과가 아직 없다. 실행 중·실행 전 중단·확인 필요를 이 상태만으로 구분하지 않는다. |
| SUCCEEDED | 차감·증가·transfer·성공 상태가 함께 커밋되었다. |
| REJECTED | 잔액 부족 또는 잔액 상한 등 업무 조건으로 금액 이동 없이 거부되었다. |
| ROLLED_BACK | 지정된 오류 주입으로 실행 트랜잭션이 롤백되었음을 확인했다. |
| FAILED | 그 밖의 확인된 비커밋 종료다. 결과 확인에서 실행 중단을 확정한 경우도 포함하며 코드를 구분한다. |

시도 outcome은 STARTED, SUCCEEDED, REJECTED, ROLLED_BACK, FAILED, REPLAYED, IN_PROGRESS, KEY_CONFLICT, UNCONFIRMED, RECONCILED다. 중복 요청은 새 결제를 만들지 않지만 새 시도는 만든다. 입력 형식 오류처럼 등록 전 거부된 요청은 HTTP 로그만 남기며 시도 수에서 제외한다. 재조회 GET과 자동 새로고침은 시도 수를 늘리지 않는다.

프런트의 `confirmation`은 CONFIRMED/PENDING/REQUIRED다. 네트워크 오류 또는 UNCONFIRMED·중단 관측이면 REQUIRED로 표시한다. 이것은 결제 실패 상태가 아니다. STARTED만 남은 오래된 요청은 ‘처리 중 또는 결과 확인 필요’라고 안내하고 확인 버튼을 제공한다. 시간 경과는 안내 근거일 뿐 상태 변경 근거가 아니다.

### 세 개의 순차적 트랜잭션

서비스 조정 메서드 전체에 `@Transactional`을 붙이지 않는다. TransactionTemplate 호출을 순서대로 끝내고 다음 경계를 연다. 바깥 트랜잭션을 유지한 채 REQUIRES_NEW를 중첩하지 않는다. 모든 쓰기 경로는 같은 데이터셋용 shared transaction advisory lock을 먼저 잡아 초기화와 조정한다.

```mermaid
flowchart TD
    V[입력 검증] --> T1[T1: 요청과 STARTED 시도 등록 후 커밋]
    T1 --> K{새 키인가}
    K -->|아니오| R[동일 내용: 확정 결과 또는 202 / 다른 내용: 409]
    K -->|예| T2[T2: 결제 잠금 → 지갑 순서 잠금 → 결제 실행]
    T2 -->|정상 커밋| S[SUCCEEDED + transfer + 성공 시도 함께 보존]
    T2 -->|확인된 롤백| T3[T3: 결제 재잠금 → 실패 결과와 시도 보존]
    T2 -->|커밋 여부 불명| U[실패로 단정하지 않음 → 결과 재조회 및 잠금 확인]
    T3 --> Q[DB 결과 응답 및 재조회]
    S --> Q
```

**T1: 요청 등록.** READ COMMITTED에서 `INSERT ... ON CONFLICT (request_key) DO NOTHING`을 사용한다. 충돌 시 다음 SELECT로 커밋된 기존 행을 읽는다. UNIQUE가 다른 앱의 같은 키 등록도 직렬화한다. 같은 키는 금액·양 지갑·fault_mode를 정규화된 필드끼리 비교한다. 새 키이면 PROCESSING·소유 토큰과 STARTED 실행 시도를 같은 트랜잭션에 등록한다. 기존 키이면 REPLAYED/IN_PROGRESS/KEY_CONFLICT 시도를 그때 관측한 상태와 함께 기록하고 기존 결과를 반환한다. 고유 제약 대기 시간 초과는 결과 미확정으로 돌려주며 새 키로 바꾸지 않는다.

**T2: 결제 실행.** 결제 행을 `FOR NO KEY UPDATE`로 잠근 뒤 PROCESSING과 소유 토큰을 확인한다. 양 지갑은 ID 오름차순으로 각각 같은 잠금으로 잠근다. 결제의 키와 지갑 ID는 변경하지 않으므로 이 잠금으로 금액·상태 쓰기를 직렬화하면서, T1의 FK 확인용 KEY SHARE와 불필요하게 충돌하지 않게 한다. 특히 다른 요청 등록이 지갑 FK를 확인하는 순서 때문에 지갑 실행 잠금과 교착하지 않도록 한다. 실행·확정 경로의 명시적 잠금 순서는 데이터셋 shared advisory lock → 결제 → 작은 지갑 ID → 큰 지갑 ID다. 잔액·역할·상한을 잠근 상태에서 다시 검증한다. 구매자 차감 SQL의 영향 행 수 1을 확인한 즉시 오류 주입 지점을 둔다. 정상 경로는 가맹점 증가, transfer INSERT, 결제 SUCCEEDED, 최초 시도 SUCCEEDED를 같은 트랜잭션으로 커밋한다. 잔액 조건 실패와 오류 주입은 예외를 경계 밖으로 전달해 먼저 롤백한다. SQL의 조건부 차감과 DB CHECK를 방어선으로 유지한다.

**T3: 확인된 실패 결과 기록.** T2의 롤백 완료 뒤 새 트랜잭션에서 결제를 `FOR NO KEY UPDATE`로 잠그고 PROCESSING·동일 토큰·transfer 없음 조건을 재확인한다. 업무 거부는 REJECTED, 주입 오류는 ROLLED_BACK, 기타 확인된 롤백은 FAILED로 바꾼다. 시도 결과·오류 코드·실제로 관측한 단계도 함께 저장하고 토큰을 비운다. T1의 시도는 T2 밖에서 커밋되었으므로 롤백으로 사라지지 않는다. T3마저 실패하면 성공적으로 기록했다고 응답하지 않고 REQUIRED로 남긴다.

예외를 잡았다는 사실만으로 롤백을 확정하지 않는다. 커밋 호출 중 연결 단절·timeout, 롤백 완료를 확인할 수 없는 DB 오류는 커밋 불명 경로로 보낸다. 성공 결과와 transfer가 이미 커밋된 행을 후속 오류 처리로 FAILED나 UNCONFIRMED로 덮어쓰지 않는다. 안전하게 시도 기록을 갱신할 수 없으면 STARTED가 남을 수 있으며, 화면의 REQUIRED와 이후 DB 확인으로 처리한다.

시도 단계는 메모리에 관측을 모아 T2 성공 또는 T3 실패 기록에 넣는다. DB 변경 전후마다 독립 트랜잭션을 열어 이벤트를 쓰지 않는다. 따라서 프로세스 강제 종료 때 마지막 단계 일부가 유실될 수 있고, 그 부분은 ‘관측 없음’으로 둔다. 실패 시도의 차감 직후 잔액은 실행 중 관측값이며 현재 잔액·커밋된 transfer로 표시하지 않는다. 트랜잭션 안에서 기록한 이벤트를 ‘클라이언트 응답 수신 완료’나 ‘커밋 응답 확인 완료’라고 부르지 않는다.

### 커밋 불명·앱 종료·결과 확인

| 중단 시점 | 가능한 영속 상태 | 처리 |
| --- | --- | --- |
| T1 커밋 응답 유실 | 등록됨 또는 등록 안 됨 | 같은 키로 조회·재전송한다. 순간 404는 실행 실패의 증명이 아니다. UNIQUE로 등록을 다시 확인한다. |
| T1 후 T2 전 종료 | PROCESSING + STARTED, transfer 없음 | 시간만으로 실패 처리하지 않는다. 명시적 결과 확인으로 실행 소유권을 종료한다. |
| 차감 뒤 T2 중 종료 | DB의 열린 트랜잭션 또는 롤백 완료 | 잠금이 살아 있으면 202다. 잠금 획득 후 DB 상태로 판정한다. |
| T2 커밋 후 HTTP 응답 유실 | SUCCEEDED + transfer + 성공 시도 | 같은 키 재조회·재요청에 기존 성공을 반환한다. 다시 차감하지 않는다. |
| T2 롤백 후 T3 전 종료 | PROCESSING + STARTED, transfer 없음 | 최초 실행 관측이 유실될 수 있다. 복구 후 실행 중단으로 확정하며 주입 오류라고 추측하지 않는다. |

결과 확인 API는 운영자·테스트 환경에서만 사용한다. 새 트랜잭션에서 결제 행을 `FOR NO KEY UPDATE NOWAIT`로 잠근다. 잠금 획득 실패는 다른 변경 트랜잭션이 종료되지 않았다는 뜻이므로 202를 반환한다. 획득 후 SUCCEEDED와 transfer가 일치하면 기존 결과를 반환한다. PROCESSING이고 transfer가 없으면 같은 행 잠금을 지켜야 하는 T2는 현재 실행 중이 아니다. 이때 FAILED/EXECUTION_INTERRUPTED로 확정하고 토큰을 제거하며 미완료 실행 시도를 종료한다. 늦게 도착한 원래 실행자는 T2 시작의 상태·토큰 검사에 실패해 금액을 바꾸지 못한다. 이는 경과 시간이 아닌 DB 잠금과 소유권 종료에 따른 판정이다.

단순 GET 재조회는 상태를 변경하지 않는다. 명시적 결과 확정은 아직 시작하지 않은 실행도 종료할 수 있으므로 화면에서 이 효과를 설명하고 운영자가 선택하도록 한다. STARTED/UNCONFIRMED 시도의 완료 여부와 별도의 RECONCILE 기록을 남긴다. 결제 요청 시도 수는 EXECUTE·REPLAY·CONFLICT를 합산하고, 운영 확인 횟수인 RECONCILE은 따로 표시한다.

REJECTED/ROLLED_BACK/FAILED와 transfer 0건의 조합은 기존 확정 결과로 반환한다. PROCESSING+transfer 존재, SUCCEEDED+transfer 없음 같은 불일치는 자동 수정하지 않는다. REQUIRED와 INVARIANT_VIOLATION을 표시하고 쓰기 실험을 중단해 조사한다. DB 자체에 연결할 수 없으면 판정을 보류한다. 한 번 확정된 키는 재실행하지 않는다. 실패 후 새로운 실험은 새 키를 사용한다.

### 초기화와 기준 잔액

초기화는 별도 테스트 환경·관리자 경로·명시적 확인 문자열을 요구한다. 전용 transaction advisory lock을 exclusive로 획득해 모든 쓰기 트랜잭션과 직렬화하고, PROCESSING 또는 미완료 시도가 있으면 거부한다. 지갑 지급은 최초 생성·초기화에서만 수행한다. 기존 데이터셋의 지급·초기 잔액을 결제 중간에 수정하지 않는다. 이후 구현할 초기화는 FK 순서에 따른 삭제와 새 UUID 지갑 생성을 한 트랜잭션으로 수행하고, 화면의 기존 선택·기준값을 폐기한다. 실행 전 삭제 대상 DB·4개 테이블·증빙 보존 여부를 먼저 제시한다. 이번 작업에서는 수행하지 않는다.

## 5. API 계약

기본 경로는 `/api`다. 시간은 ISO 8601 UTC, ID·requestId는 UUID 문자열이다. 요청 키는 대소문자를 구분하는 ASCII `[A-Za-z0-9_-]{8,128}`이며 앞뒤 공백을 묵시적으로 제거하지 않는다. body의 amount는 정수 number로 받되 서버가 소수·초과·누락·문자열을 검증한다. 알 수 없는 faultMode도 거부한다. 관리 동작은 `X-Lab-Admin-Token` 헤더를 검증한다. 요청 키는 인증 토큰이 아니며 외부 입력 메시지를 SQL·로그에 그대로 이어 붙이지 않는다.

| 메서드·경로 | 요청 | 응답·의미 |
| --- | --- | --- |
| POST /payments | `Idempotency-Key` 헤더, buyerWalletId·merchantWalletId·amount·faultMode | 새 정상 성공 201, 기존 확정 결과 200, 처리 중 202, 키 충돌 409, 잔액 거부 422, 주입 롤백 409, 시스템 오류 503 |
| GET /payments | limit 기본 20/최대 100, 선택 status·cursor | `items`, `nextCursor`; 최신순 결제 목록이며 시도 목록과 다름 |
| GET /payments/{id} | 결제 ID | payment·transfer(null 가능)·현재 지갑·confirmation·observedAt |
| GET /payments/by-key/{key} | 최초 사용한 키 | 결제 결과 조회. by-key 고정 경로를 동적 ID 경로보다 우선 매핑 |
| GET /payments/{id}/attempts | limit·cursor | 실제 저장된 시도와 stages, 누락 관측은 생성하지 않음 |
| GET /dashboard | 없음 | 한 DB 스냅샷의 wallets·paymentCounts·attemptCounts·validation·observedAt |
| GET /validation | 없음 | 기준·실제 총액·지갑별 차이·위반 목록·checkedAt·source=DATABASE |
| POST /payments/{id}/reconcile | 운영자 확인 | DB 잠금 기반 결과 확인. 확정 결과 200, 잠금 중 202, 불일치 409 |
| POST /test-data/reset | `confirm: "RESET_TEST_DATA"` | 전용 테스트 데이터 생성/초기화, 200과 새 지갑·기준 잔액; 미완료 결제 409 |
| GET /health/live, /health/ready | 없음 | 생존과 DB 포함 준비 상태를 구분, 준비 안 됨 503; 비밀값·접속 상세 미노출 |

새 결제 요청 예시는 다음과 같다. 지갑 ID는 형태 설명용이다.

```json
{
  "buyerWalletId": "00000000-0000-4000-8000-000000000001",
  "merchantWalletId": "00000000-0000-4000-8000-000000000002",
  "amount": 10000,
  "faultMode": "NONE"
}
```

결제 결과 공통 응답의 필드는 다음과 같다. attemptId는 이번 POST 시도를 식별하며 원 결제의 최초 시도와 다를 수 있다. GET에서는 null이다. transfer의 전후 잔액은 상세에서 조회하며 현재 잔액과 혼합하지 않는다.

```json
{
  "requestId": "00000000-0000-4000-8000-000000000003",
  "payment": {
    "id": "00000000-0000-4000-8000-000000000004",
    "requestKey": "demo-normal-0001",
    "buyerWalletId": "00000000-0000-4000-8000-000000000001",
    "merchantWalletId": "00000000-0000-4000-8000-000000000002",
    "amount": 10000,
    "faultMode": "NONE",
    "status": "SUCCEEDED",
    "resultCode": "PAYMENT_SUCCEEDED",
    "createdAt": "2026-12-01T00:00:00Z",
    "completedAt": "2026-12-01T00:00:01Z"
  },
  "attemptId": "00000000-0000-4000-8000-000000000005",
  "replayed": false,
  "confirmation": "CONFIRMED",
  "observedAt": "2026-12-01T00:00:01Z",
  "error": null
}
```

오류 응답도 같은 외형을 유지한다. payment·attemptId는 등록 전 오류이면 null이다. `error`는 `{code, message, fieldErrors, retryAction}`이다. fieldErrors는 `{field, code}` 배열이고 retryAction은 FIX_INPUT/QUERY_SAME_KEY/NEW_KEY/NONE 중 하나다. SQL·스택·비밀값은 응답에 포함하지 않는다.

| HTTP·코드 | 의미와 재시도 |
| --- | --- |
| 400 INVALID_REQUEST | 형식·정수 범위·키 오류, 입력 수정 |
| 404 WALLET_NOT_FOUND / PAYMENT_NOT_FOUND | 관측 시점에 없음, 통신 불명 뒤 결제 실패로 단정하지 않음 |
| 422 WALLET_ROLE_MISMATCH / INSUFFICIENT_BALANCE / BALANCE_LIMIT_EXCEEDED | 지갑 역할 또는 업무 조건, 기존 확정 키는 새 실험에서 재사용하지 않음 |
| 409 KEY_CONFLICT | 기존 payment와 시도 ID를 제공, 내용을 바꾸지 말고 원 요청 확인 |
| 409 INJECTED_ROLLBACK | 의도적 오류 실험, 시스템 장애 지표와 분리 |
| 202 PROCESSING | `Retry-After: 1`, 같은 키 조회; 즉시 반복 송신하지 않음 |
| 503 RESULT_UNCONFIRMED | DB·커밋 판정 불가, confirmation=REQUIRED, 같은 키 조회 |
| 503 EXECUTION_FAILED | 비커밋 실패를 DB에서 확인한 경우만 FAILED·CONFIRMED |
| 409 INVARIANT_VIOLATION / RESET_BLOCKED | 불일치 조사 또는 미완료 결과 확인 우선 |
| 403 TEST_OPERATION_DISABLED | 테스트 프로필·관리자 경로·기능 플래그 조건 불만족 |

기존 키 재요청은 확정된 업무 결과를 200과 replayed=true로 반환하며 payment.status·resultCode를 보존한다. 따라서 HTTP 200만 보고 결제 성공으로 세지 않는다. 지갑 역할·존재를 만족하지 않는 신규 요청은 T1 등록 전에 거부한다. 키가 이미 존재하면 먼저 원본 내용과 비교하므로 변경된 요청을 원본 결과로 오인하지 않는다.

## 6. 화면과 검증

단일 화면 상단에는 현재 지갑 잔액, 결제 상태별 건수, 처리 시도 건수, 조회 시각을 둔다. 실험 패널은 금액·오류 주입·요청 키·신규 실행·같은 내용 재요청을 제공한다. 재요청 시 원본 내용이 고정되도록 한다. 중앙은 결제 목록, 상세는 선택 결제·당시 transfer 전후 잔액·현재 잔액·시도 타임라인, 하단은 불변 조건 검증 결과다.

요청 완료 뒤 재조회와 수동 새로고침으로 시작한다. 잔액을 낙관적으로 차감하거나 가상의 단계 애니메이션을 실행 증거로 쓰지 않는다. 응답 유실이면 원래 키를 화면에 유지하고 ‘결과 확인 필요’와 조회·확인 버튼을 표시한다. 요약·목록·상세의 조회 시각이 다르면 함께 보여주며 하나의 전역 스냅샷이라고 설명하지 않는다.

검증 API는 읽기 전용 REPEATABLE READ 트랜잭션의 같은 스냅샷에서 다음을 비교한다. `checkedAt`은 검증 스냅샷의 기준 시각이며 이후 커밋은 포함하지 않는다.

1. 현재 잔액 합계와 initial_balance 합계, 지갑별 ledger 재계산값과 현재 balance의 차이.
2. SUCCEEDED 결제의 transfer 수=1, 그 외=0, 결제별 transfer 수≤1.
3. transfer의 금액·지갑과 payment의 일치, 전후 차이·잔액 범위·음수 여부.
4. 미확정 결제·미완료 시도 수와 결과 기록 누락. 불일치와 ‘아직 확인되지 않음’을 다른 항목으로 보고.

검증은 캐시를 우회한다. 독립 통합 테스트와 점검 스크립트도 DB를 직접 읽어 화면과 대조한다. API 응답만 반복 비교해 DB 정합성 증명으로 삼지 않는다.

캐시는 인프라 단계에서 Nginx 내부에만 검토한다. 기본 `/dashboard`·`/validation`·결제·지갑·시도 응답은 no-store다. 필요하면 별도 GET `/statistics`의 상태별 집계만 짧은 TTL로 캐시하고 sourceAsOf·TTL·캐시 HIT/MISS·Age를 표시한다. 기본 대시보드의 DB 기준 잔액과 합쳐 ‘같은 시각의 검증’으로 사용하지 않는다. 캐시 도입 여부·범위는 S2의 병목 측정 후 결정한다.

## 7. 테스트·운영 설계 연결

### 요청 흐름 대시보드

요청 흐름도는 웹 요청 → 진입 경로 → 앱 서버 계층 → DB 최종 결과 순서로 배치한다. app-01/app-02는 관측된 이름이 아니면 설계상 구성·미관측으로 표시한다. 브라우저 응답의 `X-App-Instance`와 저장된 `Attempt.instanceId`를 구분하고 서버 생성 requestId·attemptId로 연결한다. GET 응답 서버와 최신 처리 시도를 과거 POST의 실행 서버·시도로 추정하지 않는다. 원 POST 응답이 유실되어 시도 ID를 모르면 결제 결과만 확인하고 실행 시도는 별도 선택하도록 한다.

진입 카드는 선택 POST 응답의 `X-Lab-Entry-Proxy: nginx`를 읽어 Nginx 경유 확인을 표시하고, 동일 응답의 `X-App-Instance`를 최종 응답 앱 서버로 표시한다. 헤더 누락·알 수 없는 값·응답 유실·이전 탭 기록에는 경유 정보를 추정하지 않는다. GET에서 확인한 헤더를 과거 결제에 연결하지 않는다. 기존 sessionStorage 관측에 필드가 없어도 미관측으로 처리한다. 카드는 콘텐츠 높이에 맞추고 관측 범위는 접힌 도움말로 제공한다. Nginx 오류 응답의 경유 확인은 앱 서버 응답 확인과 별개이며, 실패 upstream 접속·재시도·내부 시간은 로그 연동 없이는 표시하지 않는다.

T1 등록·T2 실행·T3 실패 결과 기록은 별도 경계로 표시한다. SQL 관측과 커밋 상태를 구분하며 T2 롤백은 실행 변경의 전체 취소로 표현한다. 판정은 알려진 단계·scope·outcome·confirmation·transfer를 함께 사용한다. 알려지지 않은 단계는 보조 원문을 보존한다. 단계 시각은 commit 완료 시각·SQL 소요시간이 아니며 처리 중 실시간 기록도 보장하지 않는다. 상세 판정 계약은 [API.md](./API.md)의 저장 단계와 화면 판정을 따른다.

소규모 실험은 기존 결제 API를 제한된 실행 풀로 호출한다. 단건과 별도로 요청별 미확정 원문을 sessionStorage에 보존하고 실행·초기화 충돌을 막는다. 분포·응답 수·고유 결제 집계는 현재 실험에 한정한다. 중단은 미발행 요청만 대상으로 하며 자동 재시도·자동 결과 확정은 없다. 실제 검증과 인프라 관측의 한계는 [UI-VERIFICATION.md](./UI-VERIFICATION.md)에 기록한다.

핵심 테스트는 실제 PostgreSQL에 수행하며 H2로 대체하지 않는다. rollback 기록 보존, T1/T2/T3 사이 중단, T2 커밋 직후 응답 단절, 서로 다른 앱의 같은 키, 교차 지갑 잠금, reset과 실행 충돌을 포함한다. 장애 주입은 전용 테스트 환경으로 제한한다. S1·S2, 백업 복구, 목표·지표·증빙과 버전 미확정 사항은 [PLAN.md](./PLAN.md)에서 관리한다.

논리 백업은 하나의 내보낸 PostgreSQL 스냅샷을 pg_dump와 비교용 행 조회에 함께 사용한다. 파일 SHA-256을 확인한 Mac 사본을 반환하여 새 격리 클러스터에 소유권·ACL과 함께 복원한다. 백업에 없는 클러스터 역할은 새 격리 비밀번호로 생성한다. 같은 백엔드 산출물을 loopback 전용 임시 앱으로 실행하여 readiness·정합성·정상 결제까지 확인하고 임시 컨테이너를 중지한다. 원본 서비스의 중단/데이터 삭제와 분리한 논리 복구 연습이며, 실제 명령·범위·RPO/RTO는 [DB 백업·복구 기록](./DB-BACKUP-RESTORE.md)을 따른다.

S1에서는 현재 Terraform ID의 app-01에만 정상 전원 stop/start를 허용한다. 5 RPS와 별도 readiness probe로 전환·복귀를 관측하고, Nginx upstream 로그·응답 requestId·DB 기록을 연결한다. 관측된 2초 연결 대기를 줄이기 위해 proxy_connect_timeout=1s를 사용하며 이미 전송한 POST의 무조건 재시도는 허용하지 않는다. Terraform prevent_destroy는 계획 단계의 삭제·교체 실수를 차단하고 실제 파괴 부정 계획으로 검증한다. 전체 재생성에는 최신 백업과 보호 변경을 포함한 별도 plan 검토가 필요하다. [실제 S1 시나리오](../scenarios/S1-app-failure/README.md)의 측정 범위를 전체 시스템 고가용성으로 확대하지 않는다.

### S2 대시보드 조회 집계

[S2](../scenarios/S2-traffic-growth/README.md)에서 대시보드 조회의 DB 왕복과 이력 객체 매핑 비용을 줄이기 위해 [DashboardQuery](../app/back/src/main/java/com/example/paymentlab/DashboardQuery.java)를 추가하였다. 기존 11개 SQL을 PostgreSQL의 한 SELECT/CTE 스냅샷 집계로 바꾸어 지갑·상태별 건수·시도별 건수·원장 검증·위반·처리 중 수를 동일 응답으로 반환한다. 결제·transfer 전체 행을 앱으로 가져오지 않는다. 기존 독립 `/api/validation`과 비교하는 실제 PostgreSQL 통합 테스트를 유지한다. 캐시나 요약 테이블을 사용하지 않아 판정 원천은 DB다.

신규 결제 사전 불변 조건 검사·요청 키 제약·행 잠금·차감/증가/transfer/성공 상태의 트랜잭션은 변경하지 않는다. 조회 중 필요한 검사 수가 줄어든 것으로 설명하지 않으며 검증은 동일하게 유지한다. DB가 집계 계산을 더 맡아 SQL 내부 비용과 데이터 이력 크기에 따른 O(n) 비용은 남는다. 앱 CPU 감소나 DB CPU 증가를 사전 가정하지 않고 실제 자원 샘플과 지연을 함께 보고한다. 현재 VM 4대의 사양과 연결 풀 10개/앱, PG 최대 연결 40개는 유지한다.

부하 생성기는 5/50 RPS·90/10 혼합을 일정 도착률로 실행하고 POST를 자동 재시도하지 않는다. 준비·측정·안전 probe·결과 확인 GET을 구분한다. 경로 단절로 중단된 회차와 늦은 키 조회는 별도 보존하며 완료 회차 통계로 실패를 숨기거나 원래 30초 성공으로 소급하지 않는다. 실제 명령·수치·한계는 S2 시나리오와 [시험 재현](../tests/README.md)을 따른다.
