# 요청 흐름·소규모 동시 실험 검증

2026-12-02 로컬 검증 기록이다. 실제 API·PostgreSQL 검증, 브라우저 응답 fixture, 고정 샘플 검증을 구분한다.

## 변경과 근거

- [BalanceComparison.tsx](../app/front/src/components/BalanceComparison.tsx)는 요청·프록시·앱 분기·DB 결과 흐름도와 T1/T2/T3 경계, 시도 선택, 작은 과거 잔액 비교, 검증 상세 진입을 제공한다. [flow.ts](../app/front/src/lib/flow.ts)는 scope·outcome·confirmation·transfer에 근거한 상태 판정을 담당한다. 재요청과 응답 유실 요청에 최초/최신 실행을 잘못 귀속시키지 않는다.
- [BatchExperiment.tsx](../app/front/src/components/BatchExperiment.tsx)·[batch.ts](../app/front/src/lib/batch.ts)·[App.tsx](../app/front/src/App.tsx)는 20건/동시 5건 기본값, 100건/동시 10건 상한, 세 실험 유형, 개별 결과·분포·고유 결제 집계, 미발행 중단과 선택 연결을 제공한다. [pending.ts](../app/front/src/lib/pending.ts)는 단건·일괄 미확정 요청을 분리 보존한다.
- [client.ts](../app/front/src/api/client.ts)·[payments.ts](../app/front/src/api/payments.ts)·[payment.ts](../app/front/src/types/payment.ts)는 HTTP 관측과 서버 요청·시도 ID를 보존한다. [RequestContextFilter.java](../app/back/src/main/java/com/example/paymentlab/RequestContextFilter.java)에는 논리 서버명 헤더만 추가하였다. 결제 SQL·잠금 순서·트랜잭션·DB 제약과 관리 접근 제한은 변경하지 않았다.
- [AttemptTimeline.tsx](../app/front/src/components/AttemptTimeline.tsx)는 한국어 단계·원문과 시도 선택을 연결한다. [global.css](../app/front/src/styles/global.css)는 기존 회색·흰색·검정·오렌지 스타일, 상태 기호·실선/점선, 모바일 세로 배치를 제공한다. 신규 의존성은 없다.

## 실제 수행 결과

| 검증 계층 | 실행·조건 | 결과 |
| --- | --- | --- |
| 프런트 정적 검사·빌드 | `npm run typecheck`, `npm run build` | 통과 |
| 프런트 회귀 테스트 | `npm test`, 기존 16건 + 추가 16건 | 32건 통과. 단계 판정·scope 불일치·응답 유실 시 시도 귀속 금지·동시 상한·중단·키 보존·중복/부분 결과 집계·관측 헤더를 확인하였다. |
| 실제 PostgreSQL 통합 테스트 | [test-postgres.sh](../app/back/scripts/test-postgres.sh), 매번 새 임시 클러스터·전용 DB | [PaymentIntegrationTest.java](../app/back/src/test/java/com/example/paymentlab/PaymentIntegrationTest.java) 19건 통과, 실패·오류·건너뜀 0건이다. 정상·롤백·잔액 부족·동시/중복·응답 유실·초기화/접근 제한과 실제 DB 불변 조건을 검증하였다. |
| 메타데이터 연결 | MockMvc 및 실제 HTTP를 사용하는 독립 JVM 2개 | X-App-Instance·X-Request-Id와 응답 attemptId·저장 시도의 instanceId/requestId 일치를 확인하였다. GET은 새 requestId를 가지며 처리 시도 수를 늘리지 않았다. 두 JVM은 서로 다른 로컬 포트로 직접 호출하였다. |
| 실제 브라우저·API | 기존 Chrome을 별도 임시 프로필로 실행, Vite 5188 → 단일 앱 ui-local-01 → 새 PostgreSQL | 정상 결제·차감 직후 롤백·잔액 부족·동일 키 재요청을 확인하였다. 입력 금액을 바꿔도 재요청의 원 키·양 지갑·금액·오류 모드가 유지되었다. |
| 실제 정상 일괄 실험 | 총 20건·동시 5건·100원 | POST 20회, 고유 키 20개, 성공 결제 증가 20건을 확인하였다. 요청 행과 흐름도의 시도 ID 연결도 확인하였다. |
| 실제 중복 일괄 실험 | 동일 키·내용, 총 20회·동시 5회 | POST 20회·시도 20개, 고유 결제·금액 이동은 1건 증가하였다. 일부 202는 미확정으로 보존하고 같은 키 GET으로 수동 조회하였다. |
| 실제 오류 일괄 실험 | 고유 키 총 20건·동시 5건·차감 직후 오류 | ROLLED_BACK 20건 증가, 구매자·가맹점 잔액 유지, 커밋된 금액 이동 없음이다. |
| 실제 커밋 후 응답 유실 | 브라우저 응답 경계에서 실제 POST 응답 한 건만 차단, 나머지 응답 수집 | 요청별 미확정·추가 결제 제한·새로고침 후 원 요청 보존·같은 키 GET 확인을 검증하였다. GET은 POST 집계·시도 수를 늘리지 않았다. 시도 ID를 모르는 원 POST에 상세 조회의 최신 시도를 대신 연결하지 않았다. |
| 실제 중단 | 시험 브라우저의 전송 직전 경계에서 첫 5개만 일시 보류한 뒤 중단·전송 재개 | 5개는 응답 완료, 나머지 15개는 미발행 중단이다. 백엔드 sleep·트랜잭션 중단·발행된 POST 취소는 사용하지 않았다. |
| 반응형·실행 오류 | 실제 API 화면 1440×1000, 1280×900, 390×844 | 흐름도·일괄 패널에서 페이지 가로 넘침 없음, 표는 내부 스크롤이다. 캡처를 직접 확인하였고 브라우저 Runtime 예외는 0건이다. |
| 브라우저 응답 fixture | 실제 GET 응답의 단계명 추가·빈 시도 배열·상세 응답 차단 | 알 수 없는 단계 원문 보존, 기록 없음 안내, 상세 오류와 샘플 대체 없음 확인이다. 실제 DB에 해당 비정상 기록을 만들었다는 의미가 아니다. |
| 읽기 전용 로딩 검사 | 2026-12-02T06:28:03Z, 브라우저에서 dashboard·상세 GET 응답만 잠시 보류·재개 | 최초 로딩·선택 상세 로딩 안내를 확인하였다. 로딩 중 이전 실행 단계가 표시되지 않았고 응답 재개 후 정상 결과로 복구하였다. POST·데이터 변경·Runtime 예외는 없었다. |
| 샘플 | 별도 Vite 5190 고정 예시 | 쓰기 비활성·재요청 시도 선택·PROCESSING/기록 없음 표현을 확인하였다. 실제 서버 분산 증빙이 아니다. |

브라우저 검증은 기존 개발 DB를 사용하지 않았다. 새 임시 DB에 최초 지갑을 명시적으로 생성하고, 중간 검증 실패 후에도 같은 전용 데이터셋을 삭제하지 않고 재실행하였다. 따라서 종료 시 누적값은 단일 20건 실험의 결과와 다르다. 최종 전체 브라우저 검증 시각은 2026-12-02T06:25:17Z이며 전용 데이터셋 누적 결제는 성공 137·거부 5·롤백 85·PROCESSING 0·FAILED 0건, 요청 시도 327회, 전체 잔액 100000원, validation.valid=true였다. 이 값은 배포 성능 수치나 현재 개발 DB 상태가 아니다. 미확인 행을 선택한 채 새로고침해도 임의의 성공 결제로 대체하지 않으며, 다른 키의 수동 조회가 기존 HTTP 관측과 섞이지 않는 것도 확인하였다.

브라우저 검증 스크립트·JSON 결과·캡처는 Git 제외 경로인 프런트의 `.preview/flow-*`에 보관하였다. 통합 테스트 보고서는 백엔드 `build/reports/tests/test/`에 생성하였다. 기존 환경 파일·개발 서버·개발 DB는 수정하거나 초기화하지 않았다. 클라우드·VPN·계정·VM에는 접속하지 않았다.

## 로컬 검증 종료 당시 미확인 범위

- Nginx 실제 부하 분산, upstream 내부 접속 실패·재시도, VM 중단과 장애 전환은 실행하지 않았다. 로컬 독립 JVM 직접 호출은 이를 증명하지 않는다.
- 배포 후 동일 산출물의 app-01/app-02에 서로 다른 논리명을 설정하고 Nginx를 통한 POST 응답·저장 시도 연결을 확인해야 한다. 프록시 로그 수집은 이번에 추가하지 않았다.
- 장시간 부하·RPS·SLO 달성·VM 장애 복구·RPO/RTO는 이번 브라우저 실험 범위가 아니다. 정밀 부하는 사전에 목표를 정의한 k6 시험으로 별도 수행해야 한다.
- 단계 기록은 처리 종료 시 주로 저장되며 commit 완료 시각·정확한 SQL 소요시간·프로세스 강제 종료 후 중단 위치를 보장하지 않는다. sessionStorage 사용 불가 시 추가 발행을 제한하며, 기존 단건 저장은 원래의 최선 노력 정책을 유지한다.

## 후속 실제 클라우드 검증

2026-12-03 KST에 웹·앱 2대·DB를 실제 VM에서 연결하고 사설 IP HTTP 화면을 검증하였다. 최초 randomUUID 사용 조건 오류를 수정하여 당시 프론트 테스트 35개·타입 검사·빌드가 통과하였다. [실제 Chrome 결과](../evidence/functional/cloud-browser-20261202T152716Z.json)에서 단건·재요청·롤백·잔액 부족과 20건/동시 5의 정상·중복·롤백 일괄 실험, 1440/1280/390 화면을 확인하였다. [Nginx·직접 SQL 대조](../evidence/functional/cloud-web-verification-20261202T152915Z.json)에서 결제 POST 64개의 요청 ID·서버 연결과 잔액·금액 이동이 일치하였다. 상세 명령·실제 오류·캡처·당시 보존 데이터는 [서버 구축 기록 8절](./SERVER-SETUP-LOG.md)을 따른다. 해당 단계에서는 UI의 진입 프록시 자동 관측과 VM 장애·k6·SLO·백업 복구를 추가하거나 측정하지 않았다.

## 진입 프록시 카드 개선

이후 실제 선택 POST의 `X-Lab-Entry-Proxy: nginx`·`X-App-Instance`를 카드에 연결하였다. [추가 Chrome 검증](../evidence/functional/cloud-browser-20261202T160633Z.json) 8개 묶음 검사와 프론트 38개 테스트·타입 검사·빌드가 통과하였다. 기존 성공 결제 재요청 1회로 실제 헤더 표시와 잔액·결제 수·금액 이동 유지, 과거 조회·새로고침에서 관측 추정 금지, 데스크톱·모바일 레이아웃을 확인하였다. 내부 재시도·시간은 미수집이며 [명령·실패와 수정 기록](./SERVER-SETUP-LOG.md)의 9절을 따른다.
