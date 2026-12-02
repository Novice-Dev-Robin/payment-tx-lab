# 백엔드 API 계약 v1.3

2026-12-01. 기준: `origin/frontend`의 SPEC·DESIGN·PLAN(4cc1c8e). 현재 main에 없는 문서는 체크아웃 없이 읽었다. 기존 설계의 경로·상태·응답 외형을 유지하고 아래 필드와 커서를 구체화한다. 예시는 실행 증빙이 아니다.

## 공통 표현

기본 경로 `/api`, JSON UTF-8, 응답 `Cache-Control: no-store`다. 요청별 서버 생성 UUID를 `X-Request-Id`와 응답 requestId에 제공한다. 요청 헤더의 requestId는 신뢰하지 않는다. ID는 UUID string, 시각은 ISO 8601 UTC string(`2026-12-01T12:00:00.123456Z`), 금액은 원 단위 정수 number다. amount 1..1,000,000,000, balance 0..1,000,000,000,000이며 JS 안전 정수 범위다. 소수·문자열·null 금액은 거부한다. 명시한 nullable 필드 이외에는 null이 아니며 응답 필드는 항상 존재한다. 알 수 없는 요청 필드는 400이다.

응답 헤더 `X-App-Instance`는 서버의 `APP_INSTANCE_ID` 논리명(`[A-Za-z0-9_-]{1,32}`, 기본 `local-01`)이다. 실제 IP·호스트명·시크릿을 제공하지 않는다. 동일 출처 `/api` 프록시를 전제로 하며 JSON 외형은 유지한다. 이 헤더는 **해당 HTTP 응답 서버**이며 과거 결제 실행 서버를 뜻하지 않는다. 실행 서버는 `Attempt.instanceId`로 확인한다. POST의 `requestId`·`attemptId`를 저장된 시도와 연결하고, GET의 새 requestId를 원 실행의 requestId로 사용하지 않는다. 프런트는 논리명 형식을 검사해 잘못된 값은 미관측으로 처리하며, 헤더와 본문의 requestId가 다르면 계약 오류로 처리한다. 헤더 없는 기존 응답은 응답 서버 미관측으로 수용한다.

### 상태

| 구분 | 값 |
| --- | --- |
| payment.status | PROCESSING, SUCCEEDED, REJECTED, ROLLED_BACK, FAILED |
| faultMode | NONE, AFTER_BUYER_DEBIT |
| attempt.kind | EXECUTE, REPLAY, CONFLICT, RECONCILE |
| attempt.outcome | STARTED, SUCCEEDED, REJECTED, ROLLED_BACK, FAILED, REPLAYED, IN_PROGRESS, KEY_CONFLICT, UNCONFIRMED, RECONCILED |
| confirmation | CONFIRMED(확정), PENDING(처리 중), REQUIRED(확인 필요) |
| stage.scope | EXECUTION_OBSERVATION, COMMITTED_RESULT |
| error.retryAction | FIX_INPUT, QUERY_SAME_KEY, NEW_KEY, NONE |

PROCESSING은 실패가 아니다. 네트워크 오류·503 뒤에는 같은 키를 유지해 조회한다. 404도 이전 요청의 비커밋 증명이 아니다. GET은 시도를 추가하거나 상태를 바꾸지 않는다. 결제 수와 요청 시도 수, RECONCILE 횟수를 구분한다.

## 결제 요청과 결과

`POST /payments`는 `Content-Type: application/json`, 필수 `Idempotency-Key: demo-normal-0001`을 받는다. 키는 대소문자를 구분하는 ASCII `[A-Za-z0-9_-]{8,128}`이며 trim하지 않는다. 아래 네 필드는 모두 필수·non-null이다.

```json
{"buyerWalletId":"00000000-0000-4000-8000-000000000001","merchantWalletId":"00000000-0000-4000-8000-000000000002","amount":10000,"faultMode":"NONE"}
```

양 지갑은 다른 UUID string이어야 하고 BUYER→MERCHANT만 허용한다. 같은 키는 amount·양 지갑·faultMode 네 필드가 모두 같아야 한다. 기존 확정 요청은 실행 없이 HTTP 200/replayed=true다. 다른 내용은 409 KEY_CONFLICT이며 기존 payment와 이번 충돌 attemptId를 반환한다. 기존 키와의 비교는 지갑 존재·역할 검사보다 먼저다. 새 키의 입력·지갑 오류는 등록하지 않는다.

```json
{
  "requestId":"00000000-0000-4000-8000-000000000003",
  "payment":{
    "id":"00000000-0000-4000-8000-000000000004",
    "requestKey":"demo-normal-0001",
    "buyerWalletId":"00000000-0000-4000-8000-000000000001",
    "merchantWalletId":"00000000-0000-4000-8000-000000000002",
    "amount":10000,"faultMode":"NONE","status":"SUCCEEDED",
    "resultCode":"PAYMENT_SUCCEEDED",
    "createdAt":"2026-12-01T12:00:00Z","completedAt":"2026-12-01T12:00:01Z"
  },
  "attemptId":"00000000-0000-4000-8000-000000000005",
  "replayed":false,"confirmation":"CONFIRMED",
  "observedAt":"2026-12-01T12:00:01Z","error":null
}
```

| 필드 | 타입·null |
| --- | --- |
| requestId, observedAt | UUID string, UTC string |
| payment | Payment 또는 null(등록 전 오류·DB 확인 불가) |
| attemptId | UUID string 또는 null(GET·등록 전 오류) |
| replayed | boolean |
| confirmation | enum string |
| error | Error 또는 null |
| Payment.id,requestKey,buyerWalletId,merchantWalletId | string |
| Payment.amount | integer number |
| Payment.faultMode,status | enum string |
| Payment.resultCode,completedAt | string 또는 null(PROCESSING) |
| Payment.createdAt | UTC string |

결제 POST와 모든 오류는 위 외형이다. 조회 성공은 다음 상세 외형이다. 202에는 `Retry-After: 1`을 제공한다. 확정 실패의 replay는 200이어도 status를 그대로 보존하며 error=null이다.

## 조회·목록

| 메서드·경로 | 요청 | 성공 응답 |
| --- | --- | --- |
| GET /payments | limit 기본20/1..100, 선택 status·cursor | 200 Page<Payment> |
| GET /payments/{id} | UUID | 200 Detail |
| GET /payments/by-key/{key} | 원 키 | 200 Detail |
| GET /payments/{id}/attempts | limit 기본20/1..100, 선택 cursor | 200 Page<Attempt> |
| GET /dashboard | 없음 | 200 Dashboard |
| GET /validation | 없음 | 200 Validation |
| GET /health/live | 없음 | 200 {status:"UP"} |
| GET /health/ready | 없음 | 200 {status:"UP"}, DB 불가 503 공통 오류 |

Page는 `{items:[],nextCursor:null}`다. items는 필수 배열, nextCursor는 string|null이다. payments는 createdAt DESC,id DESC, attempts는 startedAt DESC,id DESC다. cursor는 해당 마지막 행의 UTC 시각·UUID를 인코딩한 불투명 string이며 클라이언트가 해석·수정하지 않는다. status는 payment 상태 enum이다. 잘못된 limit·cursor·status는 400이다. 다음 페이지에도 같은 status를 유지한다. 페이지 간 새 데이터 커밋은 가능하며 여러 페이지를 하나의 DB 스냅샷이라고 해석하지 않는다.

Detail 예시:

```json
{
  "requestId":"00000000-0000-4000-8000-000000000003",
  "payment":{"id":"00000000-0000-4000-8000-000000000004","requestKey":"demo-normal-0001","buyerWalletId":"00000000-0000-4000-8000-000000000001","merchantWalletId":"00000000-0000-4000-8000-000000000002","amount":10000,"faultMode":"NONE","status":"SUCCEEDED","resultCode":"PAYMENT_SUCCEEDED","createdAt":"2026-12-01T12:00:00Z","completedAt":"2026-12-01T12:00:01Z"},
  "transfer":{"id":"00000000-0000-4000-8000-000000000006","paymentId":"00000000-0000-4000-8000-000000000004","buyerWalletId":"00000000-0000-4000-8000-000000000001","merchantWalletId":"00000000-0000-4000-8000-000000000002","amount":10000,"buyerBalanceBefore":100000,"buyerBalanceAfter":90000,"merchantBalanceBefore":0,"merchantBalanceAfter":10000,"createdAt":"2026-12-01T12:00:01Z"},
  "wallets":[{"id":"00000000-0000-4000-8000-000000000001","role":"BUYER","label":"구매자","initialBalance":100000,"balance":90000,"createdAt":"2026-12-01T12:00:00Z"},{"id":"00000000-0000-4000-8000-000000000002","role":"MERCHANT","label":"가맹점","initialBalance":0,"balance":10000,"createdAt":"2026-12-01T12:00:00Z"}],
  "attemptId":null,"replayed":false,"confirmation":"CONFIRMED","observedAt":"2026-12-01T12:00:02Z","error":null
}
```

Detail은 POST 외형에 transfer(Transfer|null)·wallets(Wallet[])를 추가한다. Transfer의 모든 필드는 non-null이며 ID는 string, 금액·전후 잔액은 integer number, createdAt은 UTC string이다. Wallet도 모두 non-null이며 role=BUYER|MERCHANT, label=string, initialBalance·balance=integer number다. transfer는 커밋된 과거 값이고 wallets는 현재 값이다.

Attempt 예시(모든 필드 필수):

```json
{"id":"00000000-0000-4000-8000-000000000005","paymentId":"00000000-0000-4000-8000-000000000004","requestId":"00000000-0000-4000-8000-000000000003","kind":"EXECUTE","requestPayload":{"buyerWalletId":"00000000-0000-4000-8000-000000000001","merchantWalletId":"00000000-0000-4000-8000-000000000002","amount":10000,"faultMode":"NONE"},"outcome":"SUCCEEDED","errorCode":null,"observedPaymentStatus":"SUCCEEDED","instanceId":"local-01","stages":[{"name":"BUYER_DEBIT_EXECUTED","observedAt":"2026-12-01T12:00:01Z","scope":"EXECUTION_OBSERVATION"}],"startedAt":"2026-12-01T12:00:00Z","finishedAt":"2026-12-01T12:00:01Z"}
```

Attempt ID·requestId·instanceId는 string, kind·outcome·observedPaymentStatus는 위 enum, requestPayload는 위 결제 입력 객체, stages는 Stage[]다. Stage의 name·scope·observedAt은 non-null string이다. 알려진 단계명은 아래 관측 계약에 따라 화면 상태 판정에 사용할 수 있으나 단계명만으로 최종 성공·실패를 판정하지 않는다. 알 수 없는 단계는 원문을 보존하고 추가 실행·커밋으로 해석하지 않는다. errorCode·finishedAt만 string|null이다. STARTED·UNCONFIRMED는 finishedAt=null이다. 실행 토큰은 외부에 노출하지 않는다.

### 저장 단계와 화면 판정

| 경계 | 알려진 단계 | 근거와 한계 |
| --- | --- | --- |
| T1 요청·시도 등록 | REQUEST_REGISTERED(EXECUTION_OBSERVATION), REQUEST_REGISTRATION_COMMITTED(COMMITTED_RESULT) | 요청 등록과 결제 실행은 별도 트랜잭션이다. 재요청도 자체 등록 기록을 가진다. |
| T2 실행 관측 | PAYMENT_LOCK_ACQUIRED, WALLETS_LOCK_ACQUIRED, BUYER_DEBIT_EXECUTED, MERCHANT_CREDIT_EXECUTED, TRANSFER_INSERT_EXECUTED, SUCCESS_STATUS_UPDATED | 모두 EXECUTION_OBSERVATION이다. SQL 실행은 커밋 완료를 의미하지 않는다. |
| T2 결과 기록 | PAYMENT_AND_TRANSFER_RECORDED(COMMITTED_RESULT) | T2 내부에서 저장되는 결과 기록이다. 이 단계 시각은 commit 완료 시각이 아니다. CONFIRMED·SUCCEEDED와 transfer의 금액·전후 차액·합계 일치를 함께 확인한다. |
| T2 롤백 → T3 결과 기록 | EXECUTION_ERROR_OBSERVED, EXECUTION_ROLLBACK_CONFIRMED(EXECUTION_OBSERVATION) | 실행 시도에서 롤백 확인 단계, 종료 시각, 동일한 최종 실패 상태·outcome, CONFIRMED, transfer 부재가 함께 확인되면 T2 전체 롤백 및 T3 별도 결과 저장으로 표시한다. T3 기록 단계 이벤트·정확한 commit 시각을 추가로 생성하지 않는다. |
| 운영 확인 | DATABASE_RESULT_CHECKED, PAYMENT_LOCK_BUSY, EXECUTION_OWNERSHIP_TERMINATED | 결제 실행 단계와 분리한다. 실행 기록 부재를 롤백 증거로 취급하지 않는다. |

실행 시도는 `EXECUTE`일 때만 T2 실행 관측을 연결한다. `REPLAY`·`CONFLICT`·`RECONCILE`에서는 원 실행 단계를 재현하지 않고 현재 최종 결과를 별도 표시한다. 성공 상태·transfer·scope·시도 outcome이 모순되면 계약·결과 불일치로 표시한다. 기록 없음과 PROCESSING·REQUIRED는 실패·롤백으로 바꾸지 않는다. 단계 기록은 주로 처리 종료 시 저장되므로 실시간 단계 저장·정확한 SQL 소요시간·응답 단절 시 중단 지점을 보장하지 않는다.

### 브라우저 소규모 실험과 관측 범위

추가 일괄 API는 없다. 기존 `POST /payments`를 총 1..100건, 최대 동시 1..10건의 실행 풀로 호출한다. 기본값은 20건·동시 5건·100원이다. 정상/차감 직후 오류 실험은 각 요청에 고유 키를 사용하고, 중복 실험은 키·금액·양 지갑·faultMode를 전부 고정한다. 브라우저가 만든 요청 행 ID와 공통 HTTP 계층의 clientRequestId, 서버 requestId, attemptId는 각각 보존한다.

예정·발행·미발행 대기·응답 대기·응답 수신·미발행 중단, 요청별 성공·거부·롤백·확인된 시스템 실패·미확정, 확인된 고유 결제·성공한 고유 결제를 구분한다. 분포의 분모는 **현재 실험의 POST HTTP 응답**이며 GET 요약·상세·결과 조회는 포함하지 않는다. HTTP 응답 수신에는 JSON 계약 오류 응답도 포함되며 결제 성공을 뜻하지 않는다. 네트워크 오류에는 응답 서버를 추정하지 않는다. 수동 결과 조회는 별도 resolution으로 기록하여 최초 POST 관측을 덮어쓰지 않는다.

단건 미확정 저장 키를 유지하고 일괄 행은 별도 sessionStorage 키 `payment-lab.batch.v1`에 발행 전 저장한다. 새로고침하면 발행 중 행은 미확정, 미발행 행은 중단으로 복원한다. 원 키·내용은 보존하며 자동 POST 재시도·자동 GET 확정은 없다. 미확정 요청이 있거나 실행 중이면 새로운 실험과 초기화를 제한한다. 중단은 미발행 요청만 대상으로 한다. 각 응답마다 요약을 재조회하지 않고 일괄 종료 후 한 번 갱신한다. 동시 요청 수는 RPS가 아니며 이 기능은 k6 부하 시험을 대체하지 않는다.

Vite 개발 프록시와 프로덕션의 미확인 진입 경로를 구분한다. app-01/app-02는 해당 이름이 관측되지 않으면 설계상 구성·미관측으로 표시한다. 마지막 응답은 VM 전체 정상·생존 증거가 아니다. 프록시 내부 전달 기록은 미수집이며 upstream 실패·재시도·실제 부하 분산·장애 전환을 브라우저 관측만으로 추론하지 않는다.

Dashboard 예시:

```json
{"wallets":[],"paymentCounts":{"PROCESSING":0,"SUCCEEDED":0,"REJECTED":0,"ROLLED_BACK":0,"FAILED":0},"attemptCounts":{"total":0,"paymentRequests":0,"reconciliations":0,"byOutcome":{"STARTED":0,"SUCCEEDED":0,"REJECTED":0,"ROLLED_BACK":0,"FAILED":0,"REPLAYED":0,"IN_PROGRESS":0,"KEY_CONFLICT":0,"UNCONFIRMED":0,"RECONCILED":0}},"validation":{"valid":true,"initialTotal":0,"currentTotal":0,"walletChecks":[],"violations":[],"pendingPayments":0,"unfinishedAttempts":0,"checkedAt":"2026-12-01T12:00:00Z","source":"DATABASE"},"observedAt":"2026-12-01T12:00:00Z","testOperationsEnabled":false}
```

wallets는 Wallet[], 모든 count·total은 integer number다. paymentRequests=EXECUTE+REPLAY+CONFLICT, reconciliations=RECONCILE이다. byOutcome은 모든 결과 키를 0도 포함한다. testOperationsEnabled는 프로필·서버 플래그 설정이며 현재 브라우저의 관리 권한을 보증하지 않는다. 대시보드와 validation은 각각 읽기 전용 REPEATABLE READ 단일 스냅샷이다.

Validation은 위 validation 객체다. valid는 boolean, 합계·count는 integer number, source는 DATABASE 고정이다. walletChecks는 `{walletId:string,initialBalance:number,incoming:number,outgoing:number,expectedBalance:number,actualBalance:number,difference:number}[]`, violations는 `{code:string,paymentId:string|null,walletId:string|null}[]`다. 미확정 건수는 위반과 별도로 제공하며 valid=true도 pendingPayments=0을 의미하지 않는다. 빈 데이터셋은 0원/빈 배열이다.

## 관리 동작과 초기 데이터

모든 테스트 동작은 local 또는 test 프로필, `LAB_TEST_OPERATIONS_ENABLED=true`, 허용된 직접 출발지 IP를 만족해야 한다. 기본 허용 IP는 loopback이며 X-Forwarded-For는 신뢰하지 않는다. 오류 주입·초기화는 토큰을 요구하지 않는다. 결과 확정은 추가로 비어 있지 않은 `LAB_ADMIN_TOKEN`과 `X-Lab-Admin-Token` 헤더의 일치를 요구한다. 프록시 배포는 별도 망 제한이 필요하다. 관리 토큰을 브라우저 영구 저장소에 넣지 않는다.

- 오류 주입: POST /payments의 faultMode=AFTER_BUYER_DEBIT는 위 테스트 환경·활성화·출발지 조건만 검사하며 토큰 헤더를 요구하지 않는다. 실제 차감 SQL 영향 행 수 1 확인 직후 예외를 발생시킨다. 정상적인 오류 주입 결과는 403이 아닌 409 INJECTED_ROLLBACK이며 금액 이동은 전부 롤백한다. 일반 NONE 요청은 관리 권한이 필요 없다.
- `POST /payments/{id}/reconcile`: 관리 헤더와 `{ "confirm":"RECONCILE_PAYMENT" }` 필수다. 아직 시작하지 않은 실행도 종료할 수 있음을 먼저 화면에 안내한다. DB NOWAIT 잠금 확인 후 PROCESSING+transfer 없음이면 FAILED/EXECUTION_INTERRUPTED로 확정한다. 확정 결과 200, 잠금 중 202, 불일치 409이며 응답은 결제 POST 외형이다. 자동 복구·재실행을 하지 않는다.
- `POST /test-data/reset`: 토큰 헤더 없이 `{ "confirm":"RESET_TEST_DATA" }`를 보낸다. 위 테스트 환경·활성화·직접 출발지 조건과 서버 `LAB_TEST_DATABASE_NAME`이 실제 연결된 DB 이름과 같은 조건을 만족해야 한다(미지정 시 403). 실행 전 현재 연결된 전용 테스트 DB의 wallets/payments/transfers/payment_attempts 전체 삭제 및 증빙 별도 보존 필요를 화면에 안내한다. 응답은 `{wallets:Wallet[],initialTotal:100000,observedAt:string}`이다. 구매자 100000원·가맹점 0원을 새 UUID로 생성한다. PROCESSING/미완료 시도가 있으면 409 RESET_BLOCKED다. DB advisory exclusive 잠금으로 결제 쓰기와 직렬화한다. 기존 선택 ID를 폐기해야 한다.

서버 시작 시 자동 삭제·지급을 하지 않는다. 전용 DB에 마이그레이션 적용 후 관리 reset을 명시적으로 호출해 최초 데이터를 만든다. 재시작은 데이터를 보존한다.

## HTTP 오류

```json
{"requestId":"00000000-0000-4000-8000-000000000003","payment":null,"attemptId":null,"replayed":false,"confirmation":"CONFIRMED","observedAt":"2026-12-01T12:00:00Z","error":{"code":"INVALID_REQUEST","message":"요청 형식을 확인해야 한다.","fieldErrors":[{"field":"amount","code":"INVALID_VALUE"}],"retryAction":"FIX_INPUT"}}
```

Error.code·message·retryAction은 non-null string, fieldErrors는 `{field:string,code:string}[]`다. SQL·접속 정보·스택은 노출하지 않는다.

| HTTP | 코드·의미 |
| --- | --- |
| 201 | 신규 정상 결제 성공 |
| 200 | 조회·초기화·확정 재요청·결과 확인 |
| 202 | PROCESSING, PENDING, Retry-After:1 |
| 400 | INVALID_REQUEST: 본문·금액·키·UUID·커서·확인 문자열 오류 |
| 404 | PAYMENT_NOT_FOUND, WALLET_NOT_FOUND |
| 422 | WALLET_ROLE_MISMATCH, INSUFFICIENT_BALANCE, BALANCE_LIMIT_EXCEEDED |
| 409 | KEY_CONFLICT, INJECTED_ROLLBACK, INVARIANT_VIOLATION, RESET_BLOCKED |
| 403 | TEST_OPERATION_DISABLED: 프로필·플래그·출발지·초기화 대상 DB 이름 불만족, 또는 결과 확정의 토큰 불만족 |
| 503 | RESULT_UNCONFIRMED(REQUIRED/QUERY_SAME_KEY), EXECUTION_FAILED(확인된 FAILED), 준비 상태 실패 |
| 405 / 415 | INVALID_REQUEST: 메서드·Content-Type 오류 |

PROCESSING은 error=null이다. 등록 전 명백한 입력 거부는 confirmation=CONFIRMED이며 결제가 확정되었다는 뜻이 아니다. DB/커밋 불명은 payment·attemptId가 null일 수도 있고 confirmation=REQUIRED다. 오류 주입·업무 거부·시스템 오류는 별도 집계한다.

## 계약 변경 기록

- v1: DESIGN의 초안을 구현 계약으로 구체화하였다. 추가 확정: Detail.wallets, Cursor 정렬, validation·attemptCounts 필드, reset 최초 생성 방식, reconcile 확인 문자열, 직접 출발지 IP 검사. 기존 경로·상태·금액·기본 응답은 유지하였다.
- v1 구현 안전 보강: reset은 명시적인 LAB_TEST_DATABASE_NAME과 실제 DB 이름의 일치를 추가 검사한다. HTTP 요청·응답 형식은 바뀌지 않는다.
- v1.1 (2026-12-02): 개인 로컬 사용에 대한 사용자 요청으로 오류 주입의 토큰 검사만 제거하였다. 초기화·결과 확정의 토큰 검사와 모든 테스트 동작의 프로필·활성화·직접 출발지 제한은 유지한다. 경로·본문·응답 JSON은 바뀌지 않는다.
- v1.2 (2026-12-02): 토큰 없이 초기화를 호출하는 프런트와 일치하도록 초기화의 토큰 검사도 제거하였다. 확인 문자열·전용 DB 이름·환경 제한·미완료 데이터 거부·advisory lock은 유지한다. 결과 확정의 토큰 검사는 유지하며 경로·본문·응답 JSON은 바뀌지 않는다.
- v1.3 (2026-12-02): 응답 서버 논리명 헤더 X-App-Instance를 추가하고 요청·시도 연결, 알려진 단계와 판정 근거, 소규모 실험 집계·미확정 저장·관측 한계를 명시하였다. 결제 SQL·잠금·트랜잭션·DB 제약·JSON 외형·접근 제한은 유지한다.
