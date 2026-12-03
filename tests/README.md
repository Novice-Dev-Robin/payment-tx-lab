# 외부 검증과 부하 시험

[비용 계산 도구](../scripts/estimate-cost.py)는 공식 단가 스냅샷으로 오프라인 USD 비교를 계산한다. `python3 -m unittest discover -s tests -p test_cost_model.py`에서 월 소계·사용자 배분·정지 후 보유 비용·전송 무료 구간·크레딧/확대·유효 범위를 검증한다. 실제 Solid 청구액이나 동등 성능 보장은 아니며 [가정·결과](../docs/COST.md)를 따른다.

정기 백업은 [예약/복원 검증](./verify-backup-schedule.py)으로 실제 calendar invocation을 관측하고, `--restore-check`로 선택한 사본의 Mac 보관·격리 복원·정상 결제를 확인한다. 원본 결제나 reset을 호출하지 않는다. [순환 보관 보호 검사](./test_scheduled_backup.py)와 [실제 기록](../docs/SCHEDULED-BACKUP.md)을 따른다.

전체 VM 재생성의 준비 명령·최신 백업·격리 및 빈 주 DB 복원·검토용 계획은 [재생성 기록](../docs/INFRA-REBUILD.md)을 따른다. 관련 거부 검사는 `python3 -m unittest discover -s tests -p test_rebuild_safety.py`로 실행한다. 실제 destroy/apply와 디스크 영구 회수는 별도 범위·plan 확인 전 실행하지 않는다.

로컬 PostgreSQL 핵심 통합 테스트는 [백엔드 안내](../app/back/README.md)의 전용 임시 DB 절차를 따른다. 이 경로는 클라우드 DB를 초기화하지 않는다.

## k6 / S2

Mac ARM64에서 [설치 도우미](../scripts/install-k6.py)로 공식 k6 1.8.3 ZIP과 SHA-256을 검증한다. 바이너리는 Git 제외 도구 경로에 둔다. OpenVPN 연결과 기존 배포·테스트 지갑이 필요하다. 개인키와 private inventory는 Git·제출물에 포함하지 않는다.

```bash
python3 scripts/install-k6.py --install
python3 tests/s2-load.py --phase before --rate 5
python3 tests/s2-load.py --phase before --rate 5 --execute
python3 tests/s2-load.py --phase before --rate 50 --execute
```

기본값은 조회만 수행하며 `--execute`가 있어야 유한한 부하 시험을 시작한다. 각 명령은 두 회차를 실행한다. [혼합 스크립트](./k6/mixed.js)는 일정 도착률 5 또는 50 RPS, 조회 90%·고유 키 1원 결제 10%, 준비 30초·drain 5초·측정 180초다. 시험 결제는 기존 데이터에 추가되고 합계는 보존되므로 같은 명령 재실행은 추가 결제를 발생시킨다. 종료 구간의 iteration 1회 차이는 누락과 구분하여 실제 요청 수를 보고한다.

GET은 항상 실시간 DB 검증이 포함된 `/api/dashboard`다. POST 자동 재시도·초기화·오류 주입·인프라 조작을 하지 않는다. 202·응답 유실은 원래 키의 GET으로만 최종 결과를 30초 이내 확인한다. 별도 safety readiness와 확인 GET은 정상 워크로드 RPS/오류율 분모와 분리한다. 의도적인 거부·주입 오류를 정상 성능 시험에 섞지 않는다.

목표와 집계 정의·계측 오류·조건·한계·실제 결과는 [S2 시나리오](../scenarios/S2-traffic-growth/README.md)를 따른다. 정상 HTTP 성공률 ≥99%, 시스템 오류율 <1%, 결제 30초 내 확정 ≥99%, 읽기 p95≤500ms, 결제 POST p95≤1000ms, dropped_iterations=0이다. 50 RPS에서도 같은 비교선을 사용하되 기본 사양의 성능 보장은 아니다. k6 threshold 종료 코드 99는 실패 지표가 있음을 뜻하므로 원본을 보존하고 해석하며 성공으로 바꾸지 않는다.

변경 전 네 회차를 끝낸 뒤에만 코드·설정 조치와 검증을 수행하고 같은 조건으로 `--phase after`의 5·50 RPS를 각각 실행한다. 앱 이미지 교체는 [순차 배포 도우미](../scripts/rollout-app.py)를 사용하며 이전 이미지 ID와 새 이미지 ID·아카이브가 명시적으로 필요하다. 루프백 후보 검증·기존 컨테이너 보존·실패 시 해당 앱 복구·DB 전후 동일성을 확인한다. 이 배포 구간은 부하 측정 창과 분리한다.

```bash
python3 tests/s2-load.py --phase after --rate 5 --execute
python3 tests/s2-load.py --phase after --rate 50 --execute
python3 tests/s2-analyze.py
python3 tests/s2-pack.py --compress
python3 -m unittest discover -s tests -p test_s2_evidence.py
```

[분석 도우미](./s2-analyze.py)는 네 프로파일이 각각 정확히 한 개 있고 완료된 상태에서 요청별 결과·Nginx ID·k6 summary의 분자/분모·전후 DB 정합성을 교차 대조한다. 기존 결과를 남긴 채 재시험할 경우 이전 프로파일을 명시적으로 별도 보존·분류하고 비교 대상을 선택해야 하며 임의 최신값으로 숨기지 않는다. 지연 백분위는 모든 요청 원본을 합쳐 선형 보간하며 회차별 p95를 평균내지 않는다.

[VM 샘플러](./s2-monitor.py)는 3초 간격 읽기 전용 컨테이너/OS 자원·DB 연결·활성 쿼리·잠금을 수집한다. Docker CPU 100%는 논리 코어 하나에 해당하므로 DB 2 vCPU의 포화 여부와 구분한다. [Mac 관측기](./s2-driver-monitor.py)는 별도 유한 실행으로 k6 프로세스 CPU/RSS·host load·VPN 경로 ICMP를 기록한다. ICMP를 HTTP RTT와 동일하다고 보지 않는다. 앱 풀 대기 계측은 없으며 DB 연결 수를 풀 대기 수로 대신하지 않는다.

원본·summary·요청별 결과·서버 샘플은 [S2 증빙](../evidence/S2-traffic-growth/)에 저장한다. 비공개 실행 로그는 Git 제외 경로에만 남기고 공개 시계열에서는 인프라 주소/ID를 역할명으로 치환한다. 시험 종료 후 무결성 검증이 통과해도 측정 창 밖과 장기 가용성을 보장하지 않는다.

[시계열 보관 도우미](./s2-pack.py)는 완료·분석된 8개 시계열만 무손실 gzip으로 보관한다. 압축을 다시 풀었을 때 원본 SHA-256과 일치하는지 확인한 후 공개 경로의 중복된 비압축 사본을 제거하며 private 원본은 보존한다. driver 관측 파일은 압축 대상이 아니다. 해시·크기는 metrics-archives.json에 남기고 기존 압축 파일을 덮어쓰지 않는다.

## 다른 검증

- [S1](../scenarios/S1-app-failure/README.md): 실제 app-01 VM stop/start, 복구와 측정 범위가 별도로 정의되어 있다.
- [백업·격리 복구](../docs/DB-BACKUP-RESTORE.md): 원본 DB를 유지한 논리 복원 시험이다.
- [클라우드 브라우저 검증](./cloud-browser.mjs): 기본 조회, 별도 플래그의 쓰기 범위를 소스와 기록에서 먼저 확인한다.
