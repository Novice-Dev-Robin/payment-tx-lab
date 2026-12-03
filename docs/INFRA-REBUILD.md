# 전체 인프라 재생성 준비 및 실행 절차

**후속 실제 실행 완료:** 실제 Terraform VM 4대 삭제·ROOT 디스크 회수·동일 사양 4대 재생성·새 DB 복원·동일 최신 앱/웹 배포·정상/재요청/롤백을 완료하였다. 원래 VM 5대·다른 디스크·Shared Network를 보존하였다. 복원 당시 결제5,234·거래5,211·시도5,257의 전체 해시·스키마·권한이 일치하였다. 시험 후 결제5,236·거래5,212·시도5,260, 총잔액100,000원이다. [최종 증빙](../evidence/terraform/rebuild-complete-20261203T075350Z.json)에 실제 인프라·서비스·보존·측정 결과를 기록하였다. 아래 1~5절은 실행 전 준비 기록이며 6절이 최신 결과다.

2026-12-03 KST 기준 **준비·격리 복원·검토용 계획만 완료**하였다. 실제 Terraform destroy/apply, VM 중단, 기존 디스크 회수는 실행하지 않았다. 실제 상태의 `prevent_destroy = true`를 유지하였다. 전체 재생성 성공과 인프라 포함 RTO는 미측정이다.

[최종 점검](../evidence/terraform/rebuild-final-audit-20261203T072453Z.json)에서 원본 snapshot 불변·서비스 네 개 실행·기존 VM 다섯 대 유지·DB healthy·웹 readiness/dashboard/독립 validation·실제 state 불변·삭제 방지·Mac 백업 해시와 권한·임시 컨테이너 중지와 복구 포트 닫힘을 확인하였다. 로컬 보호 검사 8개, 문서 링크 195개, Git 후보의 실제 시크릿/비공개 인프라 식별자 일치 0건을 확인하였다. 점검 시점과 검사 범위에 한정한 결과다.

## 1. 실제 완료한 준비

저장소 루트의 Mac 터미널에서 다음을 실행하였다. VPN·외부 SSH 키·비공개 인벤토리·자격증명 파일이 필요하다. 자격증명은 표준 출력에 출력하지 않는다.

```bash
python3 scripts/prepare-rebuild.py --backup-and-verify
python3 scripts/plan-rebuild.py
python3 -m unittest discover -s tests -p test_db_recovery_safety.py
python3 -m unittest discover -s tests -p test_rebuild_safety.py
```

[준비 도구](../scripts/prepare-rebuild.py)는 읽기 API와 Terraform 상태·인벤토리의 VM ID/IP를 대조한다. 네 VM의 실행 설정·state·배포 비밀 설정을 Mac의 Git 제외 비공개 디렉터리에 보관한다. 현재 웹·S2 백엔드 tar의 SHA-256과 실제 컨테이너 이미지 ID를 비교한다. SSH 개인키는 VM에 복사하지 않는다.

### 최신 백업과 실제 격리 복원

[실측 증빙](../evidence/terraform/rebuild-preparation-20261203T070737Z.json)의 snapshot 시각은 2026-12-03 07:08:06.803608 UTC(16:08:06 KST)이다. 덤프는 1,408,545 bytes, SHA-256은 `0d8cabe4cf19f4159a35a59be59b2ebc84acb837845475a4fdca5348bd1c0708`이다. Mac의 `.tools/rebuild/20261203t070737z/`에 dump·manifest·설정·state를 보관하였다. 디렉터리 0700·비공개 파일 0600으로 관리하며 제출물에서 제외한다.

| 대상 | 원본 및 복원 직후 행 수 |
| --- | ---: |
| wallets | 2 |
| payments | 5,234 |
| transfers | 5,211 |
| payment_attempts | 5,257 |
| flyway_schema_history | 1 |

원본 잔액은 구매자 80,711원·가맹점 19,289원·합계 100,000원이다. Mac으로 받은 덤프를 다른 파일명으로 VM에 재전송하여 해시를 확인하고, 별도 볼륨과 loopback 15432/18080에서 PostgreSQL과 현재 S2 백엔드를 실행하였다. 전체 행 해시·제약·인덱스·권한을 대조하고 제약 거부 시험과 정상 1원 결제를 실행하였다. 이 결제는 격리 복원 DB에만 반영되었다. 원본 전후 manifest는 일치하고 원본 결제를 추가하지 않았다. 임시 컨테이너는 중지하고 파일·볼륨은 보존하였다.

기존 [복원 도구](../scripts/db-recovery.py)에 `--verify-snapshot`을 추가하였다. 기존 두 marker 방식은 유지하되 이번 준비에서는 원본 marker를 생성하지 않는다. 이번 결과는 신규 백업의 복원 가능성 확인이며, 운영 백업 주기나 VM 재해 복구 성공을 의미하지 않는다.

### 새 주 DB용 절차 검증

기존 [격리 복원 wrapper](../scripts/restore-db.sh)는 새 주 DB용 명령이 아니다. 신규 [빈 DB 복원 도구](../scripts/restore-empty-db.py)를 추가하였다. 새 VM에서 [DB 초기화](../scripts/setup-db.sh)로 역할·HBA·빈 DB를 만든 뒤 **Flyway와 앱을 실행하기 전에** 사용한다.

- 정확한 컨테이너 ID·고정 PostgreSQL 이미지·호스트명·DB 역할을 확인한다.
- public 스키마에 테이블·시퀀스·뷰 등이 하나라도 있거나 다른 DB 연결이 있으면 거부한다.
- `pg_restore --single-transaction --exit-on-error --dbname payment_lab_test`를 사용한다. `DROP`, `--clean`, 기존 볼륨 덮어쓰기는 사용하지 않는다.
- 복원 후 snapshot의 전체 행 해시·제약·인덱스·DB/스키마/테이블 권한을 대조한다. 실패 시 앱 트래픽을 열지 않는다.

빈 DB 초기화와 같은 역할·권한을 가진 별도 loopback 25432 PostgreSQL에서 실제 실행하였다. [검증 증빙](../evidence/terraform/rebuild-primary-rehearsal-20261203T071439Z.json)에서 복원·대조 1.988초, snapshot 일치와 데이터가 있는 대상의 두 번째 복원 거부를 확인하였다. 원본은 그대로이며 임시 컨테이너를 중지하였다. 1.988초는 VM 설치·배포를 포함하는 RTO가 아니다.

신규 DB VM에서의 명령 형식은 다음과 같다. 현재 서버에서 실행한 명령이 아니며, 실제 새 컨테이너 ID와 승인된 백업 경로로 대체해야 한다.

```bash
sudo python3 /opt/payment-lab/recovery/restore-empty-db.py \
  --archive /var/backups/payment-lab/approved/database.dump \
  --manifest /var/backups/payment-lab/approved/manifest.json \
  --output /var/backups/payment-lab/approved/primary-restore \
  --expected-hostname db-01 \
  --expected-container-id NEW_CONTAINER_FULL_ID
```

## 2. 검토할 파괴 범위와 할당량

| 구분 | 대상 및 조치 |
| --- | --- |
| 삭제 대상 | 현재 Terraform 관리의 과제 VM 4대: web-01, app-01, app-02, db-01 |
| 별도 영구 회수 대상 | 위 네 VM의 각 20GiB ROOT 디스크, 합계 80GiB. VM 내부 Docker 볼륨·로컬 백업·로그도 소실됨 |
| 보존 | 과제 이전 VM 5대와 그 디스크·Shared Network·Mac 백업·최신 앱/웹 이미지·비공개 설정·소스/공개 증빙 |
| 재생성 | web/app 두 대 Small, DB Medium, 각 20GiB: 합계 CPU 5코어·RAM 10GiB·ROOT 80GiB |

이번 API 잔여량은 VM 7대·CPU 3코어·RAM 6GiB·기본 스토리지 40GiB·볼륨 6개다. 기존 네 대를 유지한 채 같은 네 대를 추가할 여유가 없다. `expunge=false`인 Terraform 삭제는 Destroyed VM과 디스크를 남길 수 있어 **destroy 완료만으로 공간 확보를 판단하지 않는다.**

실행 승인 범위에는 네 VM 삭제뿐 아니라 해당 네 ROOT 디스크의 영구 회수도 명시해야 한다. [회수 도구](../scripts/cleanup-rebuild-vm.py)는 백업 디렉터리의 원래 상태·인벤토리를 기준으로 역할 한 개만 처리한다. 현재 state가 관리하는 ID에는 실행을 거부한다. Destroyed 상태·정확한 이름/ID·20GiB ROOT 한 개·Mac 백업 해시/복원 증빙을 확인한 뒤에만 `--execute`로 expunge한다. 다른 볼륨 삭제 API는 사용하지 않는다. **실제 expunge는 미실행·미검증이다.** 결과가 불명확하면 재제출하지 않고 비공개 영수증과 실제 상태를 확인한다.

## 3. Terraform 검토용 계획

[삭제 계획](../evidence/terraform/rebuild-review-destroy-20261203T071248Z.txt)은 **0 add / 0 change / 4 destroy**, [생성 계획](../evidence/terraform/rebuild-review-create-20261203T071248Z.txt)은 **4 add / 0 change / 0 destroy**다. [기계 대조](../evidence/terraform/rebuild-review-20261203T071248Z.json)에서 managed 대상이 정확히 과제 VM 네 대인지 확인하였다. 생성 세대는 `rebuild1`로 계획하여 기존 Destroyed 호스트 이름과 충돌을 피한다.

[계획 도구](../scripts/plan-rebuild.py)는 Git 제외 경로에 설정·state를 복사한다. 복사본에서만 삭제 방지를 해제하고, 생성 계획은 빈 상태에서 작성한다. 실제 설정·state·삭제 방지는 변경하지 않았다. **복사된 state의 계획은 실환경에 apply하면 안 된다.** 실제 실행 시 사람의 범위 확인 후 실제 상태에서 최신 계획을 다시 생성·검토한다. 생성 계획은 공간 확보를 가정하며, 실제 할당량 충족·생성 성공을 보장하지 않는다.

## 4. 승인 후 실행 순서 — 아직 미실행

1. Nginx 진입점에서 변경 요청을 임시 차단하고 기존 요청이 끝났는지 DB에서 확인한다. GET 유지·POST 차단을 검증하고 원래 설정을 비공개로 보존한다. 진행 중 기록이 없음을 확인한 뒤 **최종 백업과 격리 복원**을 다시 수행한다. 이번 snapshot 이후 추가 결제가 없다고 추정하지 않는다.
2. 최종 Mac 백업 해시·복원 검증, VM/디스크 ID·보존 대상·할당량을 다시 확인한다. 실제 설정에서 삭제 방지를 일시 조정하고 실제 state 기반 destroy plan을 작성한다. 사람이 확인한 정확한 plan만 apply한다. state 제거로 삭제 방지를 우회하지 않는다.
3. Terraform 삭제 후 네 ID가 state에서 제거되었는지 확인한다. 승인한 네 Destroyed VM과 ROOT 디스크만 역할별로 회수한다. API 잔여량 확인 후 생성한다. 기존 디스크에는 서버 내부 복구 사본도 있으므로 Mac 사본이 복구 기준이다.
4. 실제 설정에 `rebuild1` 세대를 반영하고 삭제 방지를 다시 켠다. 최신 실제 상태에서 생성 plan을 작성·검토하고 apply한다. ID·IP를 출력에서 다시 받고 cloud-init·호스트 키 지문을 신뢰 가능한 콘솔과 대조한다. known_hosts 검사를 끄거나 예전 지문을 새 VM의 증거로 사용하지 않는다.
5. [VM 준비](../scripts/prepare-vm.sh)로 Docker·UFW를 설치한다. 실제 SSH 관리 원본 /32와 새 IP로 UFW·HBA·DB_URL·Nginx upstream을 갱신한다. 이전 DB ID에 결합된 비밀 설정은 새 ID 확인 뒤 의도적으로 갱신한다. DB 초기화 → 빈 DB 복원 → snapshot 대조 → [동일 최신 앱 이미지 두 대 배포](../scripts/deploy-app.sh) → [웹 배포](../scripts/deploy-web.sh) 순서다. 복원 전에 Flyway로 테이블을 생성하지 않는다.
6. 복원 직후 전체 행 해시·스키마·권한·잔액을 먼저 대조하고 정상/동일 키 재요청/롤백·두 앱 분산을 짧게 검증한다. 검증용 결제는 snapshot 이후 변화로 구분한다. 네트워크 허용/거부·동일 앱 이미지를 확인하고 변경 요청 차단을 해제한다. fmt/validate/TFLint·전체 plan No changes·보존 대상 상태를 확인한다.

삭제 시작·삭제 완료·디스크 회수·VM 생성·cloud-init/SSH·DB 복원·앱/웹 준비·기능 검증 완료를 각각 UTC로 기록한다. 사용자 관점 중단부터 검증 완료까지를 전체 복구 시간으로 기록하며 SQL 복원 시간과 구분한다. RPO는 최종 백업 이후 확정 원본 결제와 복구 DB 대조로 판정한다. 새 IP는 비공개로 관리한다.

## 5. 실제 오류 및 미완료

최초 목록 조회에서 `pagesize`만 전달하여 HTTP 431, `page parameter is required`가 발생하였다. [첫 실패](../evidence/terraform/rebuild-preparation-20261203T070629Z.json)·[진단 재시도](../evidence/terraform/rebuild-preparation-20261203T070652Z.json)를 보존하였다. `page=1`과 전체 count 확인을 추가한 뒤 성공하였다. 실패 시점에는 SSH 백업·VM 변경을 실행하지 않았다. 오류 응답 원본은 비공개 로그에만 보관한다.

전체 destroy/apply·영구 회수·새 VM의 SSH/방화벽·새 주 DB의 실제 복원·전체 복구 시간·정기 백업은 미완료다. 이번 준비를 전체 VM 복구 성공으로 해석하지 않는다.

## 6. 승인 후 실제 삭제·재생성·복원 결과

사용자에게 과제 VM 네 대와 각 ROOT 20GiB 영구 회수, Mac 백업·기존 다섯 VM·공용 네트워크 보존 범위를 제시한 뒤 승인받아 실행하였다. [Terraform 실행 도구](../scripts/rebuild-lab.py)·[VM 복구 배포](../scripts/rebuild-deploy.py)·[서비스 검증](../tests/rebuild-verify.py)·[최종 감사](../scripts/rebuild-audit.py)를 저장소에 남겼다. 인프라는 Terraform, 게스트 설치·배포는 스크립트, Terraform이 Destroyed로 남긴 VM의 영구 회수만 제한 API로 수행하였다.

Mac 저장소 루트에서 실제 수행한 순서는 다음과 같다. 재실행 안내가 아니라 이번 실행 기록이며, `active.private.json`은 실행별 단계를 보존한다. 새 작업에서 그대로 반복 실행하지 않는다.

```bash
python3 scripts/rebuild-lab.py freeze-backup --execute
python3 scripts/rebuild-lab.py plan-destroy --execute
python3 scripts/rebuild-lab.py apply-destroy --execute
# 각 web-01/app-01/app-02/db-01에 대해, 최종 백업 scope와 원래 ID를 대조
python3 scripts/cleanup-rebuild-vm.py --scope-dir .tools/rebuild/20261203t072911z --role ROLE --execute
python3 scripts/rebuild-lab.py plan-create --execute
python3 scripts/rebuild-lab.py apply-create --execute
python3 scripts/rebuild-lab.py ssh --execute
# ROLE별 순차 실행: web-01, app-01, app-02, db-01
python3 scripts/rebuild-deploy.py prepare --role ROLE --execute
python3 scripts/rebuild-deploy.py db --execute
python3 scripts/rebuild-deploy.py restore --execute
python3 scripts/rebuild-deploy.py apps --execute
python3 scripts/rebuild-deploy.py web --execute
python3 tests/rebuild-verify.py --exercise-and-open
python3 scripts/rebuild-audit.py
```

실제 [삭제 적용](../evidence/terraform/rebuild-apply-destroy-20261203T073036Z.txt)은 0 added/0 changed/4 destroyed, [생성 적용](../evidence/terraform/rebuild-apply-create-20261203T073557Z.txt)은 4 added/0 changed/0 destroyed였다. 두 실제 plan의 주소·ID·사양·template·network·root 크기를 승인 범위와 대조하였다. 복사본 review plan을 apply하지 않았다. destroy 후 네 대상이 state에서 제거되었음을 확인하고 각 Destroyed VM 및 ROOT를 회수하였다. 기존 다섯 VM과 그 외 디스크는 최종 읽기 API로 재대조하였다. 네 새 VM은 모두 새 ID이며 원래 Shared Network를 참조한다.

최종 snapshot은 2026-12-03T07:29:20.684226+00:00 UTC, 덤프 1,408,545bytes, SHA-256 `e16f36b7d8425d14b3c200d2e5519c76efc54b7e89e4767e8db408b7578eb8b6`이다. 원본 변경 요청을 503으로 차단하고 진행 중 결제/시도가 없음을 확인하였다. 백업 후 및 삭제 요청 직전 원본의 전체 manifest가 snapshot과 일치하였다. 새 DB 초기화는 역할·HBA·빈 DB까지만 수행하고 Flyway를 실행하지 않았다. 빈 DB용 단일 트랜잭션 복원 뒤 전체 행 해시·제약·인덱스·권한을 먼저 대조한 후 앱을 시작하였다.

새 SSH 호스트 키는 사용 이력이 없는 역할별 rebuild1 alias에 최초 접속 신뢰(TOFU)로 등록하였다. 이후 접속은 StrictHostKeyChecking=yes로 검사하였으며 호스트명·cloud-init·sudo·API ID/IP를 대조하였다. **콘솔 지문과의 독립 대조는 수행하지 않았다.** 이는 준비 절차의 독립 지문 확인 목표에 미달한 검증 한계이며 확인한 것처럼 서술하지 않는다. 비밀번호/호스트 키 검사를 해제하지 않았다.

### 기능·네트워크·정합성

[서비스 검증](../evidence/terraform/rebuild-service-verification-20261203T075314Z.json)에서 실제 Nginx 경유 GET 8회로 두 앱을 관측하고 IPv4 허용5·차단10건을 실제 실행 중인 서비스로 확인하였다. 복구 후 웹도 변경 요청 차단을 유지했다. 검증 중에는 SSH에서 접근하는 Nginx loopback POST만 허용하고 외부 POST는 503으로 유지하였다. 정상 가상1원 1건·동일 키 재요청1회·오류 주입 롤백1건을 시험한 뒤 외부 차단을 해제하였다. 의도한 rollback409와 초기화하지 않는 입력검증400은 시스템 오류와 구분한다.

| 검증 항목 | 실제 결과 |
| --- | --- |
| 정상 결제 | HTTP201·CONFIRMED·SUCCEEDED, 금액 이동1건 |
| 동일 키 재요청 | HTTP200·replayed, 같은 결제 ID·추가 금액 이동0 |
| 구매자 차감 후 오류 | HTTP409·CONFIRMED·ROLLED_BACK, 지갑·금액 이동 불변 |
| 기존 결제/거래/시도 | 신규 시험 결제를 제외한 모든 행 해시가 기존 snapshot과 일치 |
| 최종 행 수 | payments 5,236, transfers 5,212, attempts 5,260 |
| 최종 잔액 | 구매자80,710원·가맹점19,290원·합계100,000원 |
| DB 설정 | 역할 SCRAM/권한 제한·HBA 오류0·durable defaults·pool10/앱 유지 |
| 웹/앱 | 동일 최신 이미지 ID·새 DB_URL/upstream·HTML/JS·ready/dashboard/독립 validation 확인 |
| Terraform | 삭제 방지 복구, [전체 No changes](../evidence/terraform/plan-20261203T074151Z.txt), fmt/validate/[TFLint](../evidence/security/tflint-rebuild.json) 통과 |

단위 보호 검사20개를 통과하였다. 기존 핵심 PostgreSQL 통합 테스트22개와 S1/S2 정량 실험은 이전 기록을 보존하며 새 VM에서 전부 재실행했다고 주장하지 않는다. 새 VM에서는 위 짧은 실서비스 검증을 수행하였다.

### 실제 측정과 범위

| 구간 | 측정초 |
| --- | ---: |
| 쓰기 차단 확인 → 기능 검증 완료·차단 해제 확인 | 1469.826 |
| Terraform 삭제 제출 → 검증된 서비스 복구 완료 | 1381.971 |
| Terraform 삭제 제출 → 삭제·보존 확인 완료 | 10.925 |
| Terraform 생성 제출 → 생성·보존 확인 완료 | 67.421 |

전체 시간은 승인 대기·실행 도구 준비·게스트 설치·태그 오류 진단/수정·복원·검증을 포함한다. 복구 완료 시각까지의 보수적 측정이며 매초 HTTP를 연속 표본 추출한 정확한 HTTP 장애 시간은 아니다. S1 앱 전환 시간 및 이전 격리 논리 복원 RTO와 범위가 다르다. 전체 재생성에 별도 사전 RTO 목표를 확정하지 않았으므로 임의 목표 달성을 주장하지 않는다. 통제된 쓰기 차단/최종 snapshot 대조에서 기존 확정 결제 유실은0건이다. 갑작스러운 장애의 RPO0 또는 정기 백업 주기 보장을 의미하지 않는다.

### 실제 오류와 조치

첫 앱 배포는 S2 tar가 `payment-lab-back:s2`를 보존하는데 도우미가 `payment-lab-back:local` 존재를 가정하여 컨테이너 시작 전에 중단되었다. [실패 증빙](../evidence/terraform/rebuild-deploy-apps-all-20261203T074603Z.json)을 보존하였다. tar 해시와 불변 이미지 ID·linux/amd64를 검증한 뒤 배포용 local 태그를 지정하도록 수정하였다. 두 앱의 실제 동일 이미지와 snapshot 불변을 검증한 뒤 이어갔다. 원본/복원 DB 초기화나 결제 재시도는 수행하지 않았다.

| UTC 시각 | 실제 단계 |
| --- | --- |
| 2026-12-03T07:29:06.206075+00:00 | freeze_started |
| 2026-12-03T07:29:10.063977+00:00 | writes_frozen_verified |
| 2026-12-03T07:29:51.064409+00:00 | final_backup_restored_and_cutoff_verified |
| 2026-12-03T07:30:03.901832+00:00 | destroy_plan_verified |
| 2026-12-03T07:30:37.919598+00:00 | destroy_apply_submitted |
| 2026-12-03T07:30:48.844926+00:00 | destroy_apply_completed |
| 2026-12-03T07:34:58.218892+00:00 | create_plan_verified |
| 2026-12-03T07:35:57.706238+00:00 | create_apply_submitted |
| 2026-12-03T07:37:05.127576+00:00 | create_apply_completed |
| 2026-12-03T07:37:05.129416+00:00 | new_inventory_saved_all_four_ids_changed |
| 2026-12-03T07:38:48.301691+00:00 | all_new_vms_ssh_verified |
| 2026-12-03T07:40:04.030565+00:00 | web-01_docker_firewall_ready |
| 2026-12-03T07:40:58.711122+00:00 | app-01_docker_firewall_ready |
| 2026-12-03T07:41:50.168925+00:00 | app-02_docker_firewall_ready |
| 2026-12-03T07:42:43.128528+00:00 | db-01_docker_firewall_ready |
| 2026-12-03T07:43:48.577509+00:00 | new_db_initialized_empty |
| 2026-12-03T07:44:20.252054+00:00 | new_primary_snapshot_restored_and_verified |
| 2026-12-03T07:46:29.359833+00:00 | deploy_apps_failed |
| 2026-12-03T07:49:24.440081+00:00 | app-01_latest_app_ready |
| 2026-12-03T07:50:08.992317+00:00 | app-02_latest_app_ready |
| 2026-12-03T07:52:09.286971+00:00 | new_web_ready_with_write_gate |
| 2026-12-03T07:53:39.890149+00:00 | service_recovered_functionally_verified |

정기 백업 스케줄·무통제 DB 장애 RPO·비용 산정·최종 동일 내용 MD/PDF 및 제출 ZIP 검사는 남아 있다. 새 주소·인프라 ID·비밀 설정·state·dump·개인키는 공개 기록 및 제출물에 포함하지 않는다.
