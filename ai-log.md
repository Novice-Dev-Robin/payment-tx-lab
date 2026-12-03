# AI 활용·오류 검증 기록

## 최종 보고서·도식·제출 점검

실제 압축 오류: 첫 제출 ZIP은 CRC와 내용 해시가 일치했지만 gradlew의 원본0755가0644로 바뀌었다. AI의 후보 복사가 파일 권한을 보존하지 않은 원인이었다. 첫 ZIP을 삭제하지 않고 보존한 뒤 copymode와 후보/원본/ZIP mode 대조를 추가하였다. 내용 일치만으로 실행 재현성을 확인할 수 없다는 사례다. 새 후보에서 전체 검사를 다시 수행한다.

과제 안내서 실제7쪽과 현재 코드·증빙을 대조하여 [보고서 원본](./docs/REPORT.md)·[PDF](./docs/REPORT.pdf)를 작성하였다. 표지1·본문15·과거 캡처 부록2의18쪽이며 JSON 원본4개에서 SVG와 PDF 도식을 생성하였다. S2 중단 회차·DB CPU 증가·논리 복구/전체 재생성 시간·단일 장애점·미구현 정책/캐시/외부 백업 자동화를 명시하였다. PDF를 만들어 내용 일치로 간주하지 않고 PyMuPDF와 pypdf의371개 텍스트 단위·표·코드, 참조54개·실측 핵심값·배치 경계를 대조하고 전체 페이지 렌더링을 검토하였다.

Gitleaks 공식 checksum·archive를 검증하고 모든 로컬 참조의 이력을 검사하였다. 첫1,170건은 request_key1,107건과 key63건의 합이며 원문을 읽어 생성된 실험 키/가상 결제 UUID임을 확인하였다. 전체 경로를 무시하거나 기본 규칙을 끄지 않고 오탐을 분류한다. 캡처9장은 로컬 OCR과 이미지 SHA를 연결하고 실제 IP·자격증명도 별도로 검사한다. Git 전체 원격 공개 상태나 OCR의 완전성을 주장하지 않는다.

보고서 도구의 최신 PyMuPDF가 미사용 layout/LLM 패키지를 포함하여 전용 도구 환경을 렌더링용1.26.7과 실제 필요한5개 패키지로 줄이고 다시 검사하였다. 앱·서버의 의존성이나 VM은 변경하지 않았다. [제출 점검](./docs/SUBMISSION.md)에 원본 보존·제외 범위·독립 스캔·압축 해시 절차를 기록하였다. 실제 최종 수치와 압축 결과는 공개 검사 증빙 및 ZIP 옆 영수증을 따른다. LMS 업로드·Git 커밋/푸시는 수행하지 않았다.

## 실제 오류: localhost에서만 확인한 UUID 생성 API를 HTTP 배포에 사용

웹 배포 후 Nginx 문법·readiness는 성공했으나 실제 브라우저의 첫 조회에서 `crypto.randomUUID is not a function`이 발생하였다. AI가 secure context에서 제공되는 API를 사설 IP HTTP에서도 사용할 수 있다고 가정한 오류다. MDN의 [randomUUID 조건](https://developer.mozilla.org/en-US/docs/Web/API/Crypto/randomUUID)·[getRandomValues 조건](https://developer.mozilla.org/en-US/docs/Web/API/Crypto/getRandomValues)과 실제 Chrome의 secureContext=false·randomUUID=undefined·getRandomValues=function을 대조하였다. API 성공을 브라우저 성공으로 대신 판정하지 않았다.

[공통 UUID 함수](./app/front/src/lib/uuid.ts)로 native 경로와 안전한 getRandomValues 기반 v4 경로를 분기하고 HTTP 클라이언트·단건·일괄 요청에 적용하였다. Math.random이나 인증 제한 해제를 사용하지 않았다. 초기 타입 초안은 현재 TypeScript DOM 타입과 맞지 않아 빌드가 실패하였으며 구조적 타입과 Uint8Array<ArrayBuffer> 명시로 수정하였다. [최종 프론트 명령](./evidence/functional/frontend-uuid-fix-20261202T153002Z.json)은 테스트 35개·타입 검사·빌드 통과다. 웹만 다시 빌드하고 이전 웹 컨테이너를 중지·보존하여 교체하였다.

통합 브라우저 후속 제어와 별도 도구의 OpenSSL 접근 오류는 검증 도구의 문제로 구분하였다. 기존 Chrome을 새 임시 프로필·기본 CDP로 실행하여 [실제 클라우드 UI](./evidence/functional/cloud-browser-20261202T152716Z.json)와 [Nginx·DB](./evidence/functional/cloud-web-verification-20261202T152915Z.json)를 확인하였다. 빈 DB만 초기 생성해 정상·재요청·잔액 부족·차감 후 롤백·동시·중복을 시험하고 결과를 보존하였다. 결제 POST 64개의 요청 ID·서버·처리 시도가 모두 일치했고 44개 결제·22개 금액 이동·전체 잔액 100000원을 확인하였다. 기존 과제 외 VM이나 개발 DB는 변경하지 않았다. VM 장애·성능·복구 수치를 만들지 않았다.

## 동일 백엔드 이미지의 앱 VM 두 대 배포

2026-12-03 KST 사용자의 배포 요청에 따라 기존 DB 건강 상태와 새 앱 VM의 포트·컨테이너 충돌 없음을 확인하였다. 마이그레이션 때 사용한 아카이브 SHA-256과 이미지 ID를 기준으로 두 앱에 같은 산출물을 배포하였다. 앱 DB 계정만 사용하고 Flyway를 끄며, 환경변수는 논리 식별자 외 동일하게 전달하였다. 비밀 설정은 root 소유·600이고 관리자·마이그레이터 DB 비밀번호를 실행 컨테이너에 넣지 않았다. 기존 읽기 전용 실행·임시 영역·capability 제거·메모리 상한을 유지하고 로그 크기 제한·플랫폼 검사를 보완하였다.

웹 VM에서 각 앱의 실제 live·ready·dashboard·validation 응답을 확인하고, 응답 논리명·요청 UUID·DB 스냅샷을 대조하였다. 허용되지 않은 loopback 초기화는 두 앱 모두 403, 관리 PC의 직접 앱 TCP는 타임아웃이었다. 실제 DB 세션은 두 출발지 각각 10개·앱 계정이며 업무 데이터 0건·V1 1건을 유지하였다. [30개 검사](./evidence/functional/app-deployment-20261202T151006Z.json)가 모두 통과하였다. [명령 기록 7절](./docs/SERVER-SETUP-LOG.md)에 로그와 근거를 연결하였다. Nginx 분산·브라우저·클라우드 결제 쓰기·장애 전환 검증은 아직 수행하지 않았다.

## PostgreSQL 설정·실제 SQL 권한 검증

사용자의 설정 진행 요청에 따라 기존 DB·볼륨이 없음을 확인한 새 db-01만 초기화하였다. 고정 PostgreSQL 18.4와 전용 볼륨, loopback/사설 주소 수신, 역할·출발지별 HBA, SCRAM, 3GiB 상한·연결 40개·버퍼 256MB·SQL 헬스체크를 적용하였다. DB 비밀번호는 무작위 생성해 비공개 600 설정으로만 보존하고 역할 생성 시 psql 환경변수 읽기로 명령 인자 노출을 줄였다. 공식 PostgreSQL 18 HBA·psql·공식 이미지의 18 데이터 경로와 실제 동작을 대조하였다.

기존 백엔드 아카이브를 app-01에 해시 대조 후 전달해 HTTP 서버 없는 일회성 Flyway를 실행하였다. V1 적용 종료 코드 0과 업무 테이블 DML 권한 부여를 확인하였다. 두 앱 출발지의 인증·롤백되는 DML, DDL/Flyway 변경 거부, 관리자 TCP 및 app-02 마이그레이터 거부, 잘못된 비밀번호, 관리 PC·웹의 DB TCP 차단 등 [23개 검사](./evidence/security/db-setup-20261202T145529Z.json)가 모두 통과하였다. 임시 인증 파일 6개를 제거하고 업무 데이터 0건을 확인하였다. [실행 명령 기록](./docs/SERVER-SETUP-LOG.md) 6절에 근거를 보존하였다. 앱·웹 상시 배포나 결제 기능의 클라우드 검증은 아직 수행하지 않았다. 새로운 AI 오류 사례를 만들어 추가하지 않았다.

## VM Docker·방화벽 준비와 실행 명령 기록

사용자의 다음 단계 진행·명령 기록 요청에 따라 새 과제 VM 네 대만 Docker·UFW 설정을 수행하였다. 실제 SSH 출발지 /32·기존 방화벽 비활성·컨테이너 없음·sudo·cloud-init을 먼저 확인하고, 정확한 APT 후보 버전을 지정해 Docker Server 29.1.3 등을 설치하였다. 수신 기본 거부와 역할별 /32 허용을 적용하되 3분 UFW 해제 타이머를 두고 새 SSH 연결 성공 후 취소하였다. 첫 VM의 공개 패키지 캐시는 동일 OS의 나머지 VM으로 해시 대조 후 재사용하였다. 다운로드 지연을 오류나 성능 개선 측정으로 기록하지 않는다.

고정 Nginx 이미지를 host network로 실행하여 IPv4 TCP 허용 5건·차단 10건을 모두 검증하였다. 시험 전후 loopback 고유 응답·컨테이너 실행 상태·PortBindings 없음과 시험용 컨테이너 네 개의 정리를 확인하였다. [서버 구축 명령·결과](./docs/SERVER-SETUP-LOG.md), [설치 최종 확인](./evidence/security/vm-setup-20261202T125102Z.json), [네트워크 실측](./evidence/security/vm-network-20261202T124954Z.json)에 보존한다. 실제 서비스·PostgreSQL 배포·S1/S2·백업 복구는 아직 수행하지 않았다.

2026-12-02 초기 배포 준비 작업에서 AI는 기존 API/검증 문서 확인, Docker·Nginx·Compose·Terraform·VM 배포 스크립트 초안, 읽기 전용 계정 조회와 검사 보조를 수행하였다. 저장소 지침과 과제 안내서의 Terraform 필수·사람의 plan 확인·시크릿 제외·실제 증빙 구분을 기준으로 삼았다. 초기 준비 시점에는 VM apply/destroy와 기존 개발 DB 삭제를 수행하지 않았다.

## 승인 후 VM 최초 생성

사용자가 최신 plan의 네 VM·사양·할당량·네트워크 연결 범위를 검토하고 실행을 승인하였다. AI는 저장 plan 해시와 create 4건·변경/삭제 0건, 현재 할당량과 이름 충돌을 재확인한 뒤 별도 실행으로 apply하였다. 실제 결과는 4 added / 0 changed / 0 destroyed다. CloudStack API의 Running·사양·ROOT 볼륨·Terraform IP 일치, 인증 전 SSH 포트·배너, 생성 후 plan exit 0을 대조하였다. [생성·검증 기록](./docs/DEPLOYMENT.md)에 증빙을 연결하였다. 이 최초 생성 시점에는 SSH 로그인·VM 내부 설정·서비스 배포·destroy·재생성·기존 DB 삭제를 수행하지 않았다. 실제 state·IP 인벤토리는 Git에서 제외하고 권한 600으로 보존하였다.

## 실제 오류: 프록시 UI 검증에서 DTO와 화면 모델 혼동

2026-12-03 KST 진입 프록시 카드 개선 검증에서 AI가 성공 결제를 찾는 조건에 화면 모델의 `experiment=NORMAL`을 사용하였다. 실제 목록 DTO는 `faultMode=NONE`이므로 기존 성공 결제가 있어도 검증 스크립트가 중단되었다. [실패 증빙](./evidence/functional/cloud-browser-failed-20261202T160559Z.json)의 POST 0회와 실제 계약을 확인하고 필드명을 수정하였다. 이후 기존 성공 결제 재요청 1회로 [브라우저 검사](./evidence/functional/cloud-browser-20261202T160633Z.json) 8개 묶음과 [Nginx·DB 대조](./evidence/functional/entry-proxy-verification-20261202T160633Z.json)가 통과하였다. 서비스 오류로 기록하지 않으며 잔액·결제 수·금액 이동을 유지하였다.

## 실제 오류: 복원 제약의 SQL 표현 문자열을 동일성 기준으로 사용

AI가 격리 복구 시험에서 `pg_get_constraintdef` 문자열 전체를 그대로 비교하여, 동등한 varchar 배열→text 배열 형변환의 출력 차이를 복원 불일치로 판정하였다. 실제 첫 복원은 모든 행·인덱스·권한이 같았고 7개 제약의 표현만 달랐다. [첫 실패](./evidence/backup-restore/drill-20261202T173435Z-failed-20261202T174341Z.json)를 보존하고 해당 열거형 배열 표현만 정규화하였다. 값·연산자 변경을 계속 검출하는 안전 검사와 실제 음수 잔액·상태·중복 키·중복 금액 이동 거부 검사를 추가하였다. 추가 원본 결제 없이 같은 Mac 백업으로 [재개 검증](./evidence/backup-restore/drill-20261202T173435Z.json)을 통과하였다. 첫 복구 시작을 유지하여 분석·수정 시간을 포함한 RTO 549.471초를 기록하였다. [상세 명령·측정 한계](./docs/DB-BACKUP-RESTORE.md)를 함께 남겼다.

## S1 실제 장애 실행과 검증 범위

2026-12-03 사용자가 S1 진행을 요청하여 AI는 사전 목표·조건·복구 절차와 app-01 한 대만 허용하는 도구를 작성하였다. 실제 CloudStack VM stop/start 4회, 일반 요청 3000건·독립 probe 600건·신규 1원 결제 300건을 실행하고 Nginx requestId·실제 DB와 교차 검증하였다. 2초 연결 대기 관측에 근거해 Nginx를 1초로 조정하고 같은 조건에서 재측정하였다. Terraform 삭제 보호와 파괴 계획 거부·일반 무변경 plan도 확인하였다. apply/destroy는 하지 않았으며 백엔드 소스·이미지와 DB 구조를 바꾸지 않았다. [시나리오](./scenarios/S1-app-failure/README.md)에 명령·전후 수치·단일 장애점·표본 한계를 기록하였다. 성공한 실험을 AI 오류 사례로 만들어내지 않으며, 최대 지연 감소를 모든 성능 지표나 월간 가용성 개선으로 확대하지 않았다.

## 실제 오류: S2 DB 계측 SQL과 실패 자료 저장 순서

AI가 작성한 DB 활동 샘플 SQL에 닫는 괄호가 하나 누락되어 변경 전 5 RPS 두 회차에서 JSONDecodeError를 기록하였다. [실패 샘플·수정 기록](./evidence/S2-traffic-growth/instrumentation-error.json)을 보존하고, DB 연결·잠금을 0으로 보지 않고 미측정으로 표시하였다. 실제 PostgreSQL SQL 실행과 SSH sampler 실행 경로를 확인한 후 50 RPS부터 수정본을 사용하였다. HTTP·Nginx·컨테이너 수집과 전후 DB 검증은 유효한 별도 증거다.

변경 후 50 RPS 첫 시도는 경로 ICMP 손실 100%·readiness 연속 실패로 중단되었다. controller가 타임아웃 요청도 반드시 DB에 등록되었다고 가정한 assertion을 공개 저장보다 먼저 실행하여 실패 회차 자원 sampler 자료를 남기지 못했다. [중단 증빙](./evidence/S2-traffic-growth/interruption.json)과 private HTTP/k6 원본·Nginx를 복원하고, 미확정 29건을 원래 키 GET으로 확인하였다. 1건은 이미 커밋, 28건은 미등록이었으며 늦게 확인한 성공을 원래 30초 SLO에 소급하지 않았다. 관측 자료를 대조보다 먼저 저장하고 HTTP 실패·미등록·DB 정합성 오류를 구분하도록 수정하였다. 서버의 트랜잭션 오류로 단정하지 않으며 정확한 VPN/단말/네트워크 단절 원인은 미확정이다. [S2](./scenarios/S2-traffic-growth/README.md)에 실패값과 재측정 기준을 함께 기록한다.

## 실제 오류: 새 VM의 SSH 인증 방식 가정

AI가 사용자가 확인한 기존 VM의 ubuntu·비밀번호 인증을 새 Ubuntu_24.04 VM에도 적용할 수 있다고 가정하고, SSH 공개키 없이 hostname만 설정한 VM을 생성하였다. 실제 web-01 로그인은 `Permission denied (publickey)`로 실패하였다. Mac의 비밀번호 인증 활성화와 서버가 제시한 publickey만의 인증 목록을 읽기 전용으로 대조하여 문제를 확인하였다. 이미지 API도 passwordenabled=false·sshkeyenabled=false였으나 이 속성만으로 게스트 설정을 단정하지 않고 실제 SSH 응답을 근거로 삼았다. 서버 로그인 준비를 사전에 검증하지 못한 오류다. 사용자는 콘솔 로그인에도 실패했다고 확인하였다. 이후 저장소 밖에 전용 키를 생성하고 공개키만 넣는 cloud-config로 web 한 대를 먼저 검증한 뒤, 별도 승인으로 나머지 세 대를 순차 교체하였다. 네 VM의 실제 키 로그인·sudo·cloud-init 완료와 최종 plan 변경 없음을 확인하였다. VM Running·SSH 배너 응답만으로 인증 로그인 성공을 주장하지 않는다.

## 실제 오류: Destroyed VM의 호스트 이름 재사용 가정

AI는 expunge=false인 기존 VM을 Destroyed 상태로 남긴 뒤 같은 이름으로 새 VM을 만들 수 있다고 가정하였다. 승인된 web 교체에서 삭제는 완료됐지만 CloudStack이 Shared Network 도메인의 같은 hostName 중복을 HTTP 431로 거부하여 생성이 실패하였다. state·API를 다시 조회하여 기존 web Destroyed와 다른 세 VM ID 유지를 확인한 뒤, 역할별 세대 접미사로 새 실제 이름을 사용하였다. 추가 삭제 없는 후속 plan 1 add / 0 change / 0 destroy를 검증하고 승인한 web 복구 범위에서 생성하였다. 생성·SSH 인증·sudo·cloud-init·API 상태까지 실제로 검증하였으며 기존 VM을 임의 영구 삭제하지 않았다. 다음 교체에는 이름 점유와 잔존 ROOT 볼륨의 스토리지 사용도 함께 검토한다.

후속 작업에서는 사용자가 기존 VM·디스크 정리와 남은 세 역할의 순차 교체를 승인하였다. 원래 web은 이미 회수된 사실을 먼저 확인하여 불필요한 삭제를 하지 않았다. 각 앱·DB는 Terraform 교체 후 실제 공개키 로그인·sudo·cloud-init을 확인한 다음, state에서 제거된 원래 Destroyed ID·20GiB ROOT만 API로 정리하였다. 최종 원래 VM·볼륨 잔존 0개, 과제 이전 VM 5대의 ID·실행 상태 유지, 전체 plan 변경 없음과 정리 보호 검사 5개 통과를 기록하였다. 이 로그인 복구를 서비스 배포·장애 시나리오·데이터 복구 완료로 기록하지 않는다.

## 실제 오류: Provider 데이터 소스 스키마 오인

AI가 최초 Terraform 초안에서 Zone·사양의 name을 filter 없이 지정하고 template에 지원되지 않는 zone 인자를 넣었다. 실제 Provider 0.5.0의 validate가 `Insufficient filter blocks`와 `Unsupported argument`로 거부하였다. 공식 0.5.0 data source 문서와 설치된 Provider 검증을 대조하여 filter 블록으로 수정하고 지원되지 않는 인자를 제거하였다. 수정 후 validate 성공·TFLint 종료 코드 0·실제 data source 조회 plan 4 add/0 change/0 destroy를 확인하였다. 최초 생성 시점에 스키마를 먼저 확인하지 못한 AI 오류다.

## 실제 오류: API 목록 페이지 인자 누락

앞선 읽기 전용 계정 확인에서 AI가 pagesize만 지정하여 다섯 목록 API가 HTTP 431을 반환하였다. listZones 인증은 성공하여 인증 자체 실패와 구분하였다. page=1을 함께 지정한 재조회에서 사양·이미지·네트워크·계정 한도·기존 VM 조회가 모두 성공하였다. API 인증 정보와 실제 자원 ID는 출력하지 않았다. 이는 잘못 구성한 요청을 실제 응답으로 확인·수정한 사례다.

배포 검증의 새 오류는 실제 원인이 확인된 경우에만 추가한다. 검사 실패를 삭제하거나 목표·예상을 성공 수치로 바꾸지 않는다.

## S2 정량 검증과 IaC 선택

AI는 사전 정의한 5/50 RPS 혼합 조건의 완료8회 측정39,607건·정상 결제3,967건을 요청/Nginx/DB로 대조하고, 별도 경로 단절 회차의 실패값·미등록·응답 유실을 보존하였다. 대시보드 11 SQL/전체 이력 매핑을 단일 집계로 바꾸고 실제 PG 통합 테스트22개·두 앱의 독립 검증·동일 이미지 배포를 확인하였다. 조회 지연 감소와 DB CPU·결제 내부 시간 증가를 함께 기록하였다.

현재 안내서의 시나리오별 Terraform 변경 내역 요구를 재확인하고 앱 사양 입력을 Small/Medium으로 분리하였다. fmt/validate/TFLint·기본 Small No changes·Medium 대안 0 add/2 change/0 destroy를 실제로 검증하였다. 확대 계획은 적용하지 않았고 현재 사양 유지와 변경 대안을 구분하였다. [S2 기록](./scenarios/S2-traffic-growth/README.md)·[계획 증빙](./evidence/S2-traffic-growth/terraform-capacity-plans.json)에 재현 방법과 한계를 남겼다. 실행하지 않은 확대의 성능·가용성·비용 절감 효과를 만들지 않았다.

## 전체 인프라 재생성 준비와 API 오류 검증

최신 DB snapshot의 Mac 백업·격리 복원·별도 앱 결제·새 빈 DB 복원 절차를 실제 검증하였다. 두 복원 DB의 전체 행 해시·제약·인덱스·권한을 원본과 대조하고 원본 결제/잔액이 바뀌지 않았음을 확인하였다. 복사 state의 정확한 네 VM 삭제/생성 계획만 작성하였고 실제 삭제 방지·state·서비스는 유지하였다. [준비 기록](./docs/INFRA-REBUILD.md)에 실행·미실행 경계를 남겼다.

AI가 새 CloudStack 조회에서 `pagesize`만 넣고 필수 `page`를 빠뜨려 HTTP431이 발생하였다. 오류 본문을 비공개로 읽어 원인을 확인하고 `page=1`과 count 검사를 추가한 뒤 실제 API 조회·백업·복원이 통과하였다. [첫 실패](./evidence/terraform/rebuild-preparation-20261203T070629Z.json)와 [진단 실패](./evidence/terraform/rebuild-preparation-20261203T070652Z.json)를 삭제하지 않았다. 실제 VM 파괴나 백업 손실은 발생하지 않았다.

## 실제 오류: DB 초기화 훅 직접 실행 의존

AI가 초기화 훅을 official image의 init 경로에 바로 bind mount하였다. Docker 검증에서 훅 직접 실행이 `/bin/sh: bad interpreter: Permission denied`로 실패하여 DB가 종료 코드 126으로 중단되었다. 이미지 자체의 postgres --version은 성공하여 이미지 아키텍처 실패와 구분하였다. 호스트 파일 권한 변경만으로는 해결되지 않았다. 훅을 컨테이너 내부에 복사하고 0644로 고정하여 공식 entrypoint가 소싱하도록 바꾼 뒤, 새 전용 DB에서 정상 20건·중복 20회·롤백·한 앱 컨테이너 중단 후 다른 앱 재요청과 직접 SQL 검증이 모두 통과하였다. 최초 구현이 mount 실행 특성에 의존한 오류이며 기존 사용자 DB에는 시험하지 않았다.

## 전체 재생성 실제 실행 및 이미지 태그 가정 오류

사용자의 대상 범위 승인 후 최종 백업·쓰기 차단·Terraform 삭제4/생성4·네 ROOT 영구 회수·새 VM 설치·DB 복원·동일 앱/웹 배포·기능 검증을 실행하였다. [실제 기록](./docs/INFRA-REBUILD.md)·[증빙](./evidence/terraform/rebuild-complete-20261203T075350Z.json)에 통제된 데이터 유실0과 전체 시간·범위·미측정 항목을 구분하였다. 새 SSH는 세대별 TOFU이며 독립 콘솔 지문 대조는 미수행임을 명시하였다.

AI가 새 배포 도우미에서 S2 tar를 load하면 local 태그도 존재한다고 가정하였다. 실제 출력은 s2 태그만 로드하였고 local inspect가 실패하였다. [실패](./evidence/terraform/rebuild-deploy-apps-all-20261203T074603Z.json)를 보존하고 컨테이너 시작 전 중단을 확인하였다. 불변 이미지 ID/아키텍처 검증 후 local을 명시적으로 태그하도록 수정하고 양 앱의 동일 이미지·준비·DB 불변을 확인하였다. 이 실패와 수정 시간을 전체 복구 시간에서 빼지 않았다.

## 정기 백업과 실제 calendar 검증

2분 systemd timer·작업 소유 성공본30개 보관·실패 로그·마지막 성공본 나이 점검을 구현하였다. 로컬 임시 파일의31개 경계·수동/손상/symlink 보존 검사를 포함한25개를 통과하였다. 실제 service 수동 start 없이 두 invocation의 성공·119.992926초 간격을 journal/manifest와 대조하였다. 선택한 예약본의 Mac 사본 SHA·격리 복원·정상1원 결제·원본 불변·임시 컨테이너 중지를 검증하였다. [정기 백업 기록](./docs/SCHEDULED-BACKUP.md)에 주기·성과·미검증 범위를 남겼다.

예약 실행 주기를 보장 RPO로, DB 내부 사본을 VM 손실에 독립적인 사본으로, 하나의 선택본 복원을 모든 예약본 검증으로 표현하지 않았다. 원본 처리 중 snapshot 거부로 주기가 누락될 수 있음을 명시하였다. Mac 외부 사본은 수동 시점 보관이며 자동 갱신·장기/지속부하/재부팅은 미검증이다. 이번 단계에 발생하지 않은 AI 오류를 추가하지 않았다.

## 비용 산정과 공식 단가 대조

[비용 기록](./docs/COST.md)에 현재 자원량·Solid 단가 미확인·별도 AWS 비교 사양과 가정을 구분하였다. 공식 CSV의 SKU/발효일/버전·가격 구간, 현재 네 VM과 Terraform state를 대조하였다. 오프라인 Decimal 계산과 독립 기대값5개로 월 $137.97·사용자 배분·보유 비용·전송 무료 구간·크레딧·확대 민감도를 확인하였다. 실제 교내 청구액·사용자 수·월 운영 실적·비용 절감 효과로 제시하지 않았다.

실제 조회 오류는 gzip 응답의 직접 UTF-8 해석, 추정한 EBS 정적 URL404, CSV 사용량 필드의 대소문자 불일치였다. 압축 형식 확인·공식 Bulk CSV 전환·실제 `usageType` header 대조로 수정하였다. 단가 누락/0행 추출을 무료라고 취급하지 않았다. 기록 문서 패치도 실제 제목과 다른 문맥 때문에2회 거부되어 적용되지 않았고, 실제 제목을 읽은 뒤 올바른 문맥으로 다시 적용하였다. 이 단계에서 유료 자원 생성이나 과제 VM 변경은 없었다.
