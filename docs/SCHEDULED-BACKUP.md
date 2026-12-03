# 정기 백업 정책과 실행 기록

2026-12-03 KST에 DB VM의 systemd 타이머를 설치하였다. 최신 실제 예약 실행·Mac 사본·복원 검증 결과는 아래 추가 실측 절을 따른다. VM 내부 자동 백업과 Mac의 시점별 외부 사본을 구분한다.

## 1. 정책과 소유 범위

| 항목 | 설정 |
| --- | --- |
| 실행 | DB VM systemd calendar, UTC 짝수 분마다 120초 간격 |
| 보관 | 이번 타이머 소유의 검증된 성공본 최근 30개, 약 1시간 범위 |
| 위치 | DB VM의 `/var/backups/payment-lab/scheduled/`, root 0700·파일0600 |
| 기존 사본 | 수동·재생성·복원 검증 백업은 자동 정리 대상에서 제외 |
| 실패/손상 | 실패·손상·소유 불일치·추가 파일·symlink 포함 디렉터리는 삭제하지 않음 |
| 중복 실행 | systemd oneshot과 파일 잠금으로 동일 예약 작업의 중복 실행 방지 |
| 제한 | 백업 호출90초·service110초, 시작 전 여유1GiB, 제어 프로세스256MiB |
| 상태 | 마지막 시도 결과·마지막 성공 snapshot·나이·systemd journal 기록 |
| 로컬 신선도 | snapshot 나이300초 초과 또는 마지막 실행 실패 시 점검 필요 |
| 외부 보관 | 이번 검증에서 Mac에 수동으로 확보. 자동 갱신은 미구현 |

2분은 실행 주기이며 보장된 RPO가 아니다. 기존 [백업 도구](../scripts/db-recovery.py)는 같은 PostgreSQL repeatable-read snapshot으로 전체 행 해시·무결성과 pg_dump를 함께 검사한다. 처리 중 결제·미완료 시도가 포함되면 성공본으로 등록하지 않는다. 지속적인 부하나 실패로 여러 회차가 빠질 수 있어 마지막 성공본의 나이를 확인해야 한다. 시간 경과만으로 결제 실패를 확정하거나 원본 데이터를 변경하지 않는다.

[예약 도구](../scripts/scheduled-backup.py)는 덤프 SHA와 아카이브 catalog를 검사한 뒤 성공 marker를 생성한다. 모든 예약 성공본을 복원 시험했다는 의미는 아니다. 정리할 때 소유 marker·파일명·허용 파일 목록·실제 SHA를 다시 대조한다. 성공본이 30개를 넘을 때만 오래된 정상 성공본을 지운다. 실패본이 누적되면 용량 점검과 별도 정리가 필요하다. 시작 전 여유 검사는 백업 도중의 디스크 사용량 증가를 완전히 제한하는 장치는 아니다.

DB 내부 백업은 DB와 같은 ROOT 디스크에 있어 VM/디스크 파괴에 독립적이지 않다. Mac 사본은 그 시점의 외부 보관본이지만 이후 자동 갱신되지 않는다. 따라서 VM 전체 손실에 대한 RPO300초나 무중단·장기 운영 신뢰성을 보장하지 않는다.

## 2. 실제 설치 명령과 구성

Mac에서 VPN 연결 후 저장소 루트에서 다음을 실행하였다. 비공개 인벤토리·전용 SSH 키와 현재 Terraform VM ID를 대조한다. 기존 unit 또는 예약 디렉터리가 있으면 덮어쓰지 않고 거부한다.

```bash
python3 -m unittest discover -s tests -p test_scheduled_backup.py
python3 scripts/install-backup-schedule.py --execute
python3 tests/verify-backup-schedule.py --restore-check
```

[설치 도구](../scripts/install-backup-schedule.py)는 DB VM에 버전별 Python 파일을 전송하여 SHA를 확인하고 다음을 수행하였다.

```bash
sudo systemd-analyze verify /etc/systemd/system/payment-lab-backup.service /etc/systemd/system/payment-lab-backup.timer
sudo systemctl daemon-reload
sudo systemctl enable --now payment-lab-backup.timer
```

service를 수동 start하지 않았다. [timer](../config/systemd/payment-lab-backup.timer)는 `OnCalendar=*-*-* *:0/2:00 UTC`, `AccuracySec=1s`, `Persistent=true`를 사용한다. Persistent는 중지 중 놓친 실행을 재활성화 후 한 번 따라잡는 설정이며, 재부팅 복구 자체는 이번에 실험하지 않았다.

[service 템플릿](../config/systemd/payment-lab-backup.service.template)은 root로 기존 Docker/PG 관리 경로를 호출한다. 새 비밀번호·API 키를 unit에 넣지 않는다. UMask0077, ProtectSystem=strict·ProtectHome·PrivateTmp·NoNewPrivileges, 쓰기 경로 제한을 적용하였다. Docker 관리 소켓에 접근하므로 이 설정을 완전한 권한 격리로 설명하지 않는다. 앱/DB 중단·재시작, 방화벽·Terraform 변경은 하지 않았다.

## 3. 점검과 재현

Mac에서 [SSH 도구](../scripts/ssh-vm.py)로 DB VM에 접속한 다음 실행한다.

```bash
sudo systemctl status payment-lab-backup.timer
sudo systemctl show payment-lab-backup.service -p Result -p ExecMainStatus -p TriggeredBy
sudo journalctl -u payment-lab-backup.service --since today --no-pager
```

service는 oneshot이므로 회차 사이 `inactive (dead)`여도 실패를 의미하지 않는다. timer의 active/enabled와 service의 Result/ExecMainStatus·최근 journal·마지막 성공 snapshot 나이를 함께 본다. 설치된 버전 경로에서 다음처럼 상태를 조회할 수 있다. `INSTALL_REV`는 실제 배포 시각 디렉터리로 대체한다.

```bash
sudo python3 /opt/payment-lab/scheduled-backup/INSTALL_REV/scheduled-backup.py --status
```

`local_snapshot_fresh=true`, 마지막 시도 success, 나이300초 이하인지 확인한다. status 명령은 실패/오래된 상태에 종료 코드1을 반환한다. journal은 비밀값을 담지 않는 요약만 남기고 원시 오류는 root0600 파일에 보관한다. 외부 알림 전송은 구성하지 않았다.

중지가 필요할 때 `sudo systemctl disable --now payment-lab-backup.timer`로 예약만 해제한다. 이미 실행 중인 oneshot은 마무리될 수 있으며 기존 백업·DB·앱은 삭제하지 않는다. unit/스크립트 갱신은 기존 설치 보호를 우회해 무작정 재설치하지 않고 새 버전·정책을 검토한다.

## 4. 검증 기준과 한계

실행 전에 다음 통과 조건을 정하였다.

- service 수동 start 없이 서로 다른 systemd invocation의 성공본2개와 실제 journal을 대조한다.
- 두 snapshot 간격90~150초, 마지막 성공 snapshot 나이300초 이하를 확인한다.
- 예약 성공본 하나를 Mac으로 내려 SHA를 확인하고 다른 파일명으로 되돌려 별도 PostgreSQL/동일 최신 앱에 복원한다.
- 전체 데이터·제약·인덱스·권한을 대조하고 복원 DB에서만 1원 결제를 실행한다. 원본 전후 manifest 일치와 임시 컨테이너 중지를 확인한다.
- 31개 성공본 중 오래된1개만 삭제, 수동/실패/손상/외부 파일/symlink 보존, 잘못된 보관 개수·소유 marker 거부를 로컬 임시 디렉터리에서 시험한다.

로컬 [보호 검사](../tests/test_scheduled_backup.py) 5개가 통과하였다. 실제 운영 디렉터리에 성공본31개를 인위적으로 생성하여 삭제 시험하지 않았다. 복원 시험은 선택한 성공본 한 개에 한정되며 새 VM 재생성이나 원본 장애를 일으킨 시험이 아니다. 장기간·지속 부하·재부팅·디스크 고갈·외부 사본 자동화는 검증하지 않았다. 실제 관측 수치와 원본 증빙은 후속 실측 절에 기록한다.

## 5. 실제 예약 실행과 복원 결과

[설치 증빙](../evidence/backup-restore/scheduled-install-20261203T081419Z.json)에서 calendar 해석·unit verify·전송 SHA·timer enabled/active를 확인하였다. 실제 설치 버전은 `/opt/payment-lab/scheduled-backup/20261203t081419z/`이다. [검증 증빙](../evidence/backup-restore/scheduled-verification-20261203T081629Z.json)에서 다음 두 성공본을 서로 다른 systemd invocation과 journal로 대조하였다. service를 수동 start하지 않았다.

| snapshot UTC(KST는 +9시간) | 실제 완료 UTC | 덤프 bytes |
| --- | --- | ---: |
| 2026-12-03 08:16:00.463682 | 08:16:01.310896 | 1,409,505 |
| 2026-12-03 08:18:00.456608 | 08:18:01.263989 | 1,409,505 |

두 snapshot 간격은 **119.992926초**였다. 검증 종료 시 마지막 snapshot 나이는42.171337초였고 service Result=success/ExecMainStatus=0, timer active/enabled였다. 이는 두 회차를 관측한 짧은 구간의 결과다. 정기 실행이 이미 두 번 성공했다고 장기간 신뢰성이나 모든 시간대의 RPO 달성을 주장하지 않는다.

선택한 두 번째 파일을 Mac의 Git 제외 `.tools/scheduled-backup/verification-20261203t081629z/`에 보관하였다. 디렉터리0700·dump/manifest0600이며 SHA-256은 `e1b2e116758a34fba86069aa860da6dc948173af9293fc2544f46d1280f14d60`이다. Mac 사본을 다른 파일명으로 DB VM에 되돌려 해시를 다시 확인하고 loopback15432/18080의 별도 PostgreSQL·동일 최신 S2 백엔드에 복원하였다.

복원 직후 결제5,236·거래5,212·시도5,260·지갑2·Flyway1의 전체 행 해시·제약·인덱스·권한이 선택한 snapshot과 일치하였다. 제약 거부 검사와 복원 DB에서의 정상1원 결제가 통과하였다. SQL 복원은0.955226초, 격리 DB 시작부터 앱/결제·검증 완료까지12.676629초였다. VM 복구를 포함한 RTO나 장애로 인한 서비스 중단 시간이 아니다.

원본 DB의 전후 manifest가 같고 서비스 validation이 정상임을 확인하였다. 원본 결제·잔액은 바꾸지 않았으며 임시 복구 컨테이너를 중지하고 볼륨·파일은 보존하였다. 예약 타이머는 계속 활성 상태로 유지하였다. 로컬 보호 검사 전체25개도 통과하였다. 새 pip 패키지·컨테이너 이미지 버전·VM·방화벽 규칙을 추가하지 않았다.

[최종 감사](../evidence/backup-restore/scheduled-final-audit-20261203T082344Z.json) 시점에는 성공본4개·마지막 snapshot 나이100.017404초·timer active/enabled·service 정상 종료를 확인하였다. 원본 네 서비스·원본 snapshot 불변, 기존 수동 복원 덤프 SHA 보존, Mac 사본 해시/0700·0600, 설치 스크립트 SHA, 임시 컨테이너 중지/복구 포트 닫힘을 대조하였다. Git 후보의 실제 시크릿·비공개 인프라 식별자 일치0건, 문서 링크316개와 diff 검사를 통과하였다. 점검 시점과 검사 범위에 한정한 결과이며 실제 보관 개수30개 초과 시점의 삭제는 아직 관측하지 않았다.
