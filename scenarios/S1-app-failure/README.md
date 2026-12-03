# S1 앱 VM 한 대 중단

시험 전 계획일: 2026-12-03 KST. 대상은 현재 Terraform state·비공개 인벤토리·CloudStack API의 ID가 일치하는 app-01 한 대다. VM 생성·삭제·교체와 DB 초기화는 수행하지 않는다. web·app-02·DB는 유지하고 각 시험 끝에 app-01을 시작하여 앱 준비와 부하 분산 복귀를 확인한다. 새 키의 가상 1원 결제는 시험 데이터에 보존한다.

## 사전 조건·목표

| 항목 | 시험 전에 정한 조건 |
| --- | --- |
| 부하 | Mac/VPN에서 5 RPS, 조회 dashboard 90%·새 정상 결제 10%, 오류 주입·잔액 부족 제외 |
| 독립 probe | readiness GET 1초 간격, 실제 응답 앱 서버 기록. 5 RPS 분모와 별도로 집계 |
| 시간 | 각 회차 150초: 정상 기준 30초 → app-01 중단 요청 → 90초에 시작 요청 → 150초까지 복귀 관측 |
| 반복 | 현재 설정 2회, 결과에 근거한 조치 후 동일 조건 2회. 단순 반복을 독립 사용자 규모로 해석하지 않음 |
| 가용성 목표 | 정상 워크로드 HTTP 성공 ≥99%, 시스템 오류 <1%. 거부·주입·미확정 별도 집계 |
| 결제 완료 | 유효한 새 결제의 확정 SUCCEEDED를 30초 내 확인한 비율 ≥99%. 자동 POST 재시도 없음 |
| 전환 목표 | 중단 요청부터 app-02 readiness 응답 10회 연속 성공까지 ≤30초. API의 Stopped 확인 기준도 별도 기록 |
| 지연 목표 | 조회 p95≤500ms, 정상 결제 POST p95≤1000ms를 참고 비교. 장애 구간도 분리하여 보고 |
| 재편입 | 시작 요청 이후 60초 이내 app-01 응답 재관측, 시험 종료 시 두 앱·DB 정상 |
| 정합성 | 음수 잔액·잔액 원장·성공/금액 이동 불일치 0, 결제별 중복 transfer 0. 미확정은 실패로 추측하지 않음 |
| 안전 중단 | readiness 연속 5회 실패 또는 DB 불일치면 실험을 중단하고 app-01 복구를 우선 |

HTTP 요청 타임아웃은 15초, 스레드 상한은 일반 요청 20개·probe 별도 4개다. 생성 지연·발행 누락을 분리한다. k6의 대규모 성능 검증은 후속 S2에서 수행하며 이 도구의 결과를 k6 결과로 기록하지 않는다. CloudStack stop은 기본 정상 종료 요청으로 VM 자체를 중단한다. 프로세스 종료나 전원 강제 차단을 실행했다고 주장하지 않는다.

## 재현·복구 명령

```sh
# 기본은 조회 전용. 실제 중단 전 현재 ID·상태·API 지원 확인
python3 scripts/cloudstack-power.py
python3 -m unittest discover -s tests -p test_s1_safety.py
# 현재 설정의 2회 장애 실험. 종료 시 app-01 복구를 수행한다.
python3 tests/s1-app-failure.py --phase before --execute
# 조치 후 동일 조건을 반복한다.
python3 tests/s1-app-failure.py --phase after --execute
```

중간에 실행이 끊기면 새 stop을 제출하지 않는다. VM·진행 중 작업을 확인하고 아래 시작 전용 절차를 사용한다. 이미 Running이면 변경하지 않는다. 상태가 Stopping/Starting이면 완료를 확인한 뒤 필요한 동작을 한 번만 요청한다.

```sh
python3 scripts/cloudstack-power.py --recover-only
python3 scripts/cloudstack-power.py --recover-only --execute
```

아래는 위 사전 조건으로 실행한 결과다. 사전 목표를 결과에 맞춰 변경하지 않았다. VM 전원 API 호출은 운영 시험이며 Terraform의 생성·삭제 관리를 대체하지 않는다. Terraform 변경은 fmt/validate/정적 검사·plan을 수행하고 사람이 확인하기 전 apply하지 않는다.

## 실제 수행·조치

2026-12-03 KST에 app-01 VM 정상 종료·시작을 조치 전 2회·후 2회 수행하였다. [조치 전 원본](../../evidence/S1-app-failure/before-20261202T175901Z.json), [조치 후 원본](../../evidence/S1-app-failure/after-20261202T180604Z.json), [교차 검증 요약](../../evidence/S1-app-failure/summary.json)을 보존하였다. VM 전원 API 접수/완료와 상태 Running→Stopped→Running을 기록하였다. 각 회차의 요청별 HTTP·probe·Nginx·자원·이벤트 JSON은 같은 증빙 디렉터리에 있다. 실제 키·IP·VM/작업 ID·서명·원본 로그는 Git 제외 경로에만 보존한다.

기존 설정에서도 모든 요청은 최종 성공하였으나, Nginx 로그의 `upstreamStatus="504, 200"`, `upstreamSeconds="2.000, ..."`에서 중단된 앱 연결에 약 2초를 쓰고 app-02로 전달되는 지연을 확인하였다. [Nginx 설정](../../config/nginx/default.conf.template)의 `proxy_connect_timeout`을 2초에서 1초로 줄였다. `max_fails=1`, `fail_timeout=10s`, 전송/응답 제한 12초와 최대 다음 upstream 시도 2회는 유지하였다. 이미 upstream에 전송한 POST를 다시 보내는 `non_idempotent` 옵션은 추가하지 않았다. 요청 추적을 위해 로그에 probeId와 upstreamConnectSeconds를 추가하였다.

웹 이미지만 다시 만들고 측정 회차 사이에 교체하였다. [웹 배포 증빙](../../evidence/S1-app-failure/nginx-change-20261202T180552Z.json)에 이미지·파일 해시·보존 컨테이너명을 기록하였다. Nginx 구문·실제 1초 설정·기존 DB 검증을 확인하고 조치 후 실험을 시작하였다. 두 앱의 소스·이미지·DB·VM 사양은 변경하지 않았다. 웹 교체 구간은 아래 S1 부하 측정 창 밖이며 그 시간을 성공률 분모에 포함하지 않았다.

```sh
# Mac: Nginx 설정을 포함하는 웹 이미지만 빌드
docker build --platform linux/amd64 -f app/front/Dockerfile \
  --build-arg VITE_ENABLE_TEST_ACTIONS=true -t payment-lab-web:local .
docker save -o .tools/images/payment-lab-web-s1.tar payment-lab-web:local
# web-01: 엄격한 SSH 키 확인으로 전송·SHA-256 비교 후 실행
sudo -n docker load -i /home/ubuntu/payment-lab-web-s1.tar
sudo -n docker stop --time 5 payment-lab-web
sudo -n docker rename payment-lab-web "$PREVIOUS_WEB_CONTAINER"
sudo -n bash /opt/payment-lab/deploy-web.sh /etc/payment-lab/web.env
sudo -n docker exec payment-lab-web nginx -t
```

`PREVIOUS_WEB_CONTAINER`는 배포 증빙의 실제 보존 이름이다. 이전 웹 컨테이너는 중지 상태로 보존하였다. 배포·구문·HTTP 확인 실패 시 이전 컨테이너를 원래 이름으로 복원하도록 실행하였다. 측정 중 설정 교체는 수행하지 않았다.

### Terraform 조치

S1의 VM 전원 조작에 VM 삭제·교체가 필요하지 않으므로 [인스턴스 정의](../../terraform/instances.tf)에 다음 보호를 추가하였다.

```hcl
lifecycle {
  prevent_destroy = true
}
```

[fmt](../../evidence/terraform/fmt-20261202T180054Z.txt)·[validate](../../evidence/terraform/validate-20261202T180055Z.txt)·[TFLint](../../evidence/security/tflint-s1.json)가 통과하였다. [파괴 부정 계획](../../evidence/terraform/plan-destroy-guard-20261202T180844Z.txt)은 네 VM 모두 `Instance cannot be destroyed`로 거부되었다. 이는 의도한 종료 코드 1이고 실제 destroy를 실행한 결과가 아니다. [최종 일반 plan](../../evidence/terraform/plan-20261202T181220Z.txt)은 No changes였다. apply는 실행하지 않았다. 이 보호는 현재 Terraform 구성에 대한 계획 검사이며 CloudStack 콘솔/API 전체에 삭제 방지 잠금을 거는 기능은 아니다.

```sh
python3 scripts/terraform-readonly.py fmt
python3 scripts/terraform-readonly.py validate
# 부정 검사: prevent_destroy 오류로 종료 코드 1이어야 한다.
python3 scripts/terraform-readonly.py plan-destroy-guard
python3 scripts/terraform-readonly.py plan
```

추후 과제의 전체 destroy/apply 시험에는 백업·보존 대상·정확한 삭제 범위를 제시하고 보호 변경을 명시한 새 plan을 사람이 검토해야 한다. 이 단계에서 규칙을 제거하거나 state를 우회하지 않았다.

## 결과·타임라인

| 회차 | 일반 요청/오류 | 성공 결제 | 전환: 중단 요청→app-02 연속 10회 | 시작 요청→app-01 응답 | 조회 p95 / 최대 | 결제 POST p95 / 최대 |
| --- | --- | --- | --- | --- | --- | --- |
| 조치 전 1 | 750 / 0 | 75 | 9.930초 | 54.062초 | 94.8 / 2058.3ms | 145.2 / 2106.9ms |
| 조치 전 2 | 750 / 0 | 75 | 9.930초 | 55.937초 | 160.8 / 2076.6ms | 155.9 / 291.0ms |
| 조치 후 1 | 750 / 0 | 75 | 9.926초 | 49.909초 | 113.6 / 1064.8ms | 193.4 / 1036.0ms |
| 조치 후 2 | 750 / 0 | 75 | 10.949초 | 49.936초 | 86.8 / 1070.9ms | 139.9 / 343.8ms |

각 회차 일반 요청 750건=조회 675건+새 1원 결제 75건, 별도 readiness probe 150건이다. 전체 HTTP 업무 성공률은 **3000/3000=100%**, 시스템 오류 0건, 결제 확정 비율 **300/300=100%**다. 별도 probe 600건도 실패가 없었다. 실제 일반 요청 발행률은 회차별 5 RPS이며 생성 누락은 0건, 최대 생성 지연은 회차별 약 8.1~21.9ms였다. 유효한 계약 응답·실제 응답 앱 서버와 DB 결과를 확인했으며 단순 TCP 접속만을 성공으로 세지 않았다.

| 두 회차를 합친 지연 | 조치 전 | 조치 후 |
| --- | --- | --- |
| 조회 p95 / p99 | 107.7 / 272.8ms | 96.8 / 348.0ms |
| 결제 POST p95 / p99 | 145.9 / 535.1ms | 144.6 / 503.4ms |
| 일반 요청 전체 최대 | 2106.9ms | 1070.9ms |
| Nginx 여러 upstream 시도 기록 | 18건 | 18건 |

개선은 관측된 연결 대기로 인한 최대 지연 감소다. 오류율은 이미 0건이어서 가용성 비율이 개선되었다고 주장하지 않는다. 조회 p99는 오히려 증가하였으며 모든 지연 지표가 개선된 것은 아니다. VM 부팅·JVM 준비·수동적 장애 감지와 워밍업, 누적 데이터의 영향도 있으므로 재편입·CPU 차이 전체를 1초 설정의 인과 효과로 단정하지 않는다. 데이터 초기화나 캐시 초기화는 수행하지 않았고 시작/종료 데이터는 회차별 JSON에 기록하였다.

아래는 첫 회차의 분·초 단위 타임라인이다. 모든 회차의 정확한 UTC와 상대 초는 원본 events에 있다.

| 기준 시작 후 | 실제 사건 |
| --- | --- |
| 00:00 | 정상 부하·probe·자원 관측 시작 |
| 00:30.110 | app-01 stopVirtualMachine 요청 |
| 00:35.832 | 비동기 작업 완료·VM Stopped 확인 |
| 약 00:40.040 | app-02 readiness 10회 연속 성공 완료 |
| 01:30.110 | app-01 startVirtualMachine 요청 |
| 01:46.793 | 비동기 작업 완료·VM Running 확인 |
| 약 02:24.172 | Nginx 경유 app-01 응답 재관측 |
| 02:30 | 예정 부하 종료, 앱 준비·DB 교차 검증 |

전환 시간 9.93~10.95초는 **연속 정상 probe 10회가 모이는 관측 기준**이다. 같은 시간 동안 서비스가 실패했다는 뜻이 아니다. VM Stopped 확인을 시작점으로 계산한 값은 약 9.14~9.21초다. 최종 API 상태 Running과 앱의 실제 응답 준비는 별개로 기록하였다. 일시적 미관측 장애가 전혀 없었다거나 월간 99.9%를 달성했다고 주장하지 않는다.

Nginx 로그와 브라우저가 아닌 시험 HTTP 클라이언트 응답의 requestId·status·instance를 **3600건** 대조하였다. API로 Stopped가 확인된 구간의 일반 요청은 전부 app-02에서 정상 응답하였다. 300개 결제의 requestId와 DB의 실행 시도·SUCCEEDED·transfer 1건을 직접 대조하였다. 전체 잔액 100,000원 유지, 음수 잔액·원장 불일치·성공/금액 이동 불일치·처리 중/미완료 모두 0건이다.

자원 관측은 web·app-02·DB의 Docker stats와 DB 연결/잠금 표본이다. 관측 최대 DB 연결은 21/설정 한도 40, 관측한 잠금 대기는 0이었다. 이는 모든 순간의 무대기를 증명하지 않는다. app-02 컨테이너 CPU 표본 최대는 전 19.31%·후 6.61%였으며 워밍업·표본 차이를 포함해 기록한다. VM 전체 CPU 사용량이나 증설 효과로 해석하지 않는다. app-01은 중단 대상이므로 클라우드 상태·재편입을 별도 관측하였다. 해당 부하는 Mac/VPN을 포함하며 네트워크 지연을 별도로 분리해 측정하지 않았다.

## 포스트모템·현재 상태

첫 영향 요청은 중단된 앱 연결 실패를 만났지만, Nginx가 다른 앱으로 전달하여 최종 HTTP 실패 없이 처리하였다. 최종 응답만 보면 이 내부 실패를 알기 어려워 Nginx upstream별 상태·시간과 requestId 대조가 필요했다. 장애 감지·운영 복구에 VM Running만 사용하지 않고 실제 readiness와 응답 서버를 함께 확인하였다.

가용성 99%·전환 30초·재편입 60초·지연·정합성의 사전 목표를 네 회차 모두 충족하였다. 두 앱의 동일 산출물·공유 DB·DB 고유 제약을 유지하여 중복 금액 이동도 없었다. 시험 후 네 VM은 Running이고 Nginx에서 app-01/app-02 readiness 응답을 다시 확인하였다. 가상 결제 300건·300원의 이동은 보존하였다. 중단한 VM을 삭제하지 않았고 Terraform apply/destroy나 원본 데이터 초기화는 수행하지 않았다.

범위는 앱 VM 한 대의 정상 종료 장애다. 강제 전원 차단·두 앱 동시 장애·웹/DB 장애·장기 운영·50 RPS는 검증하지 않았다. 단일 웹·DB는 계속 단일 장애점이다. 다음 단계는 k6의 기본 5 RPS/증가 50 RPS와 S2 병목 분석, 전체 인프라 재생성·보고서·비용 산정이다.

동작 의미 확인에는 [Nginx 다음 upstream 문서](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_next_upstream), [upstream 서버 문서](https://nginx.org/en/docs/http/ngx_http_upstream_module.html#server), [Terraform lifecycle 문서](https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle)를 참고하였다. 실제 지원·실행 결과는 위 설치 환경·API·로그와 plan을 기준으로 판단하였다.

[최종 환경 점검](../../evidence/S1-app-failure/final-audit.json)에서 네 컨테이너 실행, DB healthy, 두 앱의 동일 이미지, root 소유 0600 환경 파일, Nginx HTML·JS 제공, 시크릿·비공개 인프라 식별자 노출 0, 상대 문서 링크 111개와 안전 검사 4개를 확인하였다. 현재 데이터가 이전 백업 이후 증가했으므로 전체 인프라 삭제·재생성 전에 최신 백업을 새로 확보해야 한다.
