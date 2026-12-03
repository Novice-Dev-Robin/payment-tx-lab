# Payment Lab

최종 제출용 [보고서 원본](./docs/REPORT.md)·[PDF](./docs/REPORT.pdf)를 작성하였다. 본문15개 절·표지·캡처 부록을 포함한 총18쪽이며 실제 성공/실패 증빙과 미검증 범위를 구분한다. [제출 점검](./docs/SUBMISSION.md)에 PDF 동일성·도식 원본·시크릿 검사·ZIP 제외 항목을 정리하였다. 아래 단계별 ‘남은 작업’은 당시 기록이며 현재 제출 준비 상태는 이 문서를 우선한다. LMS 업로드·Git 푸시·공개 변경은 수행하지 않는다.

최신 비용 검토: [비용 산정](./docs/COST.md)에 실제 과제 자원 5vCPU·10GiB·80GiB와 Solid 단가 미확인을 구분하였다. AWS 서울의 별도 사양·월730시간·송신50GB/무료 구간 할당·T3 유상 초과0 가정에서 인프라 비교 소계는 $137.97/월이다. 실제 교내 청구액이나 동등 성능 견적이 아니다. 사용자1/10/100명 배분·트래픽/사양/보유 기간 민감도·공식 단가·재계산 도구를 보관하였다. 다음은 최종 보고서와 제출물 정리다. 아래 미완료 표기는 당시 기록이다.

최신 백업 검증: [정기 백업](./docs/SCHEDULED-BACKUP.md)을 DB VM systemd에서 2분마다 실행하고 성공본30개를 보관하도록 설정하였다. 실제 예약2회(간격119.993초), Mac 사본 SHA·선택본 격리 복원·정상 결제와 원본 불변을 검증하였다. 기존 수동 백업을 보존한다. DB 내부 백업과 Mac의 시점별 외부 사본을 구분하며 외부 사본 자동 갱신·장기 검증은 미완료다. 아래 미구성 표기는 과거 단계의 상태다.

최신 재생성 검증: 실제 Terraform VM 4대 삭제·ROOT 디스크 회수·동일 사양 4대 재생성·새 DB 복원·동일 최신 앱/웹 배포·정상/재요청/롤백을 완료하였다. 원래 VM 5대·다른 디스크·Shared Network를 보존하였다. 복원 당시 결제5,234·거래5,211·시도5,257의 전체 해시·스키마·권한이 일치하였다. 시험 후 결제5,236·거래5,212·시도5,260, 총잔액100,000원이다. [실행 기록](./docs/INFRA-REBUILD.md)·[최종 증빙](./evidence/terraform/rebuild-complete-20261203T075350Z.json)을 따른다. 아래 이전 단계의 수치는 당시 기록이다. 정기 백업·비용·최종 보고서는 남아 있다.

최신 검증: 2026-12-03 KST에 k6 5/50 RPS 전후 각2회, 측정 39,607건·결제3,967건이 모두 성공하였다. 50 RPS 조회 p95는135→110ms, Nginx 내부48→38ms였다. DB 집계 부하 증가와 경로 단절로 중단한 별도 회차를 함께 보존하였다. 최신 DB 스냅샷은 payments5234·transfers5211·attempts5257, 총잔액100000원이다. 아래 초기 배포 수치는 각 단계 당시 기록이며 [S2](./scenarios/S2-traffic-growth/README.md)와 [서버 명령 기록](./docs/SERVER-SETUP-LOG.md) 12절이 최신 상태다. 전체 재생성·정기 백업·비용·최종 보고서는 남아 있다.

「인프라 설계 및 구축」 기말과제용 가상 결제 트랜잭션 검증 서비스다. 개발자가 정상·롤백·중복 요청과 소규모 동시 요청을 실험하고, 처리 서버·단계·잔액·커밋된 기록을 비교한다. 실제 돈이나 개인정보를 사용하지 않는다.

배포 기준안은 Nginx 웹 1대, 같은 백엔드 산출물의 앱 2대, 공통 PostgreSQL 1대다. 1순위는 앱 한 대 장애에 대한 가용성, 2순위는 성능·확장이다. 웹과 DB는 단일 장애점이며 전체 고가용성이라고 설명하지 않는다.

- [요구사항](./docs/SPEC.md) / [설계](./docs/DESIGN.md) / [평가 대응·계획](./docs/PLAN.md)
- [기능·UI 검증](./docs/UI-VERIFICATION.md) / [배포 준비·재현·미실행 경계](./docs/DEPLOYMENT.md)
- [서버 구축 명령·실측 기록](./docs/SERVER-SETUP-LOG.md)
- [DB 백업·격리 복구 명령·RPO/RTO 실측](./docs/DB-BACKUP-RESTORE.md)
- [비용 산정·사용자당 비용·확대 가정](./docs/COST.md)
- [S1 앱 VM 장애·설정 조치·전후 비교](./scenarios/S1-app-failure/README.md)
- [S2 k6 부하·조회 집계·전후 비교·중단 회차](./scenarios/S2-traffic-growth/README.md)
- [API 계약](./docs/API.md) / [Terraform](./terraform/README.md)
- [AI 활용·실제 오류 기록](./ai-log.md) / [의존성·라이선스](./THIRD_PARTY.md)

2026-12-02 현재 Terraform으로 생성한 VM 4대의 SSH 초기 설정 복구를 완료하였다. 모두 Running이며 공개키 로그인·x86_64·sudo·cloud-init 완료, 총 5 vCPU·10GiB RAM·80GiB 루트 디스크와 전체 plan 변경 없음을 확인하였다. 이전 VM·디스크는 회수되었고 스토리지 잔여량은 40GiB다. 과제 이전 VM 5대의 ID·실행 상태도 유지되었다. 해당 단계의 [VM 검증](./evidence/terraform/all-vms-ssh-recovery-20261202T121849Z.json)을 보존한다.

이후 네 VM의 Docker Server 29.1.3 설치·자동 시작·UFW 접근 제어·새 SSH 재접속 확인을 완료하였다. 임시 host-network 컨테이너로 IPv4 TCP 허용 5건·차단 10건을 모두 검증하고 임시 컨테이너를 정리하였다. [환경 준비 증빙](./evidence/security/vm-setup-20261202T125102Z.json)과 [네트워크 실측](./evidence/security/vm-network-20261202T124954Z.json)을 따른다.

PostgreSQL 18.4·영속 볼륨·계정별 HBA 설정, app-01의 일회성 Flyway V1 실행과 업무 테이블 DML 권한 부여도 완료하였다. [DB 검증 23건](./evidence/security/db-setup-20261202T145529Z.json)이 모두 통과했으며 해당 단계에서는 업무 데이터가 0건이었다.

2026-12-03 KST에 같은 백엔드 이미지를 앱 두 대에 배포하였다. [앱 배포 검사 30건](./evidence/functional/app-deployment-20261202T151006Z.json)이 모두 통과했고 웹 VM에서 두 앱의 readiness·조회 응답과 서버 논리명을 확인하였다. 앱 배포 직후에는 업무 데이터 0건을 유지하였다.

이어 웹 Nginx를 배포하고 사설 IP HTTP에서 발생한 UUID API 오류를 수정하였다. [실제 클라우드 Chrome 검증](./evidence/functional/cloud-browser-20261202T152716Z.json)과 [Nginx·DB 교차 대조](./evidence/functional/cloud-web-verification-20261202T152915Z.json)가 통과하였다. 정상 20건·동시 5에서 각 앱 10건 응답, 같은 키 20회에서 금액 이동 1건, 오류 20건의 전체 롤백을 확인하였다. 보존 데이터는 지갑 2개·결제 44건·시도 64회·금액 이동 22건, 총잔액 100000원이다. 프론트 테스트 35개·타입 검사·빌드도 통과하였다. 명령·수정·캡처는 서버 구축 기록 8절을 따른다. S1/S2·k6·SLO·백업 복구·전체 재생성 시험은 남아 있다.

후속으로 진입 카드를 실제 선택 POST의 Nginx 응답 헤더·최종 응답 앱 서버와 연결하고 웹에 반영하였다. [추가 브라우저 검사 8개 묶음](./evidence/functional/cloud-browser-20261202T160633Z.json)과 [Nginx·SQL 대조](./evidence/functional/entry-proxy-verification-20261202T160633Z.json), 프론트 38개 테스트·타입 검사·빌드가 통과하였다. 기존 성공 결제 재요청 1회만 수행하여 잔액·결제 수·금액 이동을 유지하였다. 위 44건·64회는 앞선 시험 종료 시점의 스냅샷이며 이후 수동 시험을 포함한 현재 누적값을 의미하지 않는다. 상세 명령은 서버 구축 기록 9절을 따른다. 프록시 내부 재시도·시간 수집은 추가하지 않았다.

DB 논리 백업을 Mac에 보관한 후 격리 PostgreSQL·동일 백엔드에서 복원·정상 결제를 검증하였다. [백업·복구 증빙](./evidence/backup-restore/drill-20261202T173435Z.json)에서 RPO 약 4.481~4.949초, 첫 실패·수정 포함 보수적 RTO 549.471초를 확인하였다. 백업 후 가상 1원 결제 1건이 복원본에는 없고 원본에는 보존된다. 원본 서비스는 유지하고 임시 컨테이너는 중지하였다. 전체 재생성·실제 VM 장애와 정기 백업 보장은 별도 미검증이며 명령·한계는 전용 문서를 따른다.

S1에서 app-01 VM stop/start를 조치 전후 각 2회 수행하였다. [실제 증빙](./evidence/S1-app-failure/summary.json)에서 3000건의 일반 요청·300건의 신규 가상 결제 모두 성공, 전환 기준 9.93~10.95초·재편입 49.91~55.94초·DB 불일치 0을 확인하였다. 연결 제한 2s→1s 조치 후 관측 최대 지연은 약 2.11초→1.07초였으며 모든 지표의 개선을 주장하지 않는다. 네 VM과 두 앱을 복구하였다. Terraform 삭제 보호와 부정 plan 거부·일반 plan No changes도 확인했으며 apply/destroy는 수행하지 않았다. 짧은 앱 장애 실험이고 웹/DB 장애나 월간 가용성 검증은 아니다.

VPN 연결 후 Mac의 저장소 루트에서 `python3 scripts/ssh-vm.py app-01`로 로그인한다. 역할은 web-01·app-01·app-02·db-01 중 선택한다. [SSH 접속 도우미](./scripts/ssh-vm.py)는 비공개 인벤토리와 저장소 밖 개인키를 사용하며, 이미 검증한 호스트 키를 엄격히 확인한다.

로컬 개발은 [프런트 실행 안내](./app/front/README.md)와 [백엔드 실행 안내](./app/back/README.md)를 따른다. 별도 Docker 검증은 저장소 루트에서 다음을 실행한다. 기존 개발 DB는 사용하지 않는다.

```sh
bash scripts/build.sh
python3 scripts/compose-smoke.py
```

실제 설정·키·state·tfvars·plan·빌드 산출물은 제출하지 않는다. Terraform 검사는 VPN 연결 상태에서 [읽기 전용 래퍼](./scripts/terraform-readonly.py)를 사용하며 사람이 plan을 확인하기 전 apply하지 않는다.
