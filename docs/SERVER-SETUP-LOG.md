# VM 실행 환경 구축 명령·검증 기록

최종 문서 단계에서는 서버 명령을 추가로 실행하지 않았다. [보고서](./REPORT.md)·[PDF](./REPORT.pdf)·도식4개를 만들고 현재 증빙과 대조하였다. Mac에서 다음 재현 명령과 [제출 점검](./SUBMISSION.md)의 스캔·압축 절차를 사용한다. 실제 PDF 검증은18쪽·371개 본문/표/코드 단위·참조54개와 별도 렌더링 확인이다. 시크릿·덤프·빌드 결과를 제출하지 않으며 최종 후보 검사와 압축 CRC/SHA는 별도 영수증에 남긴다. 이 작업에서 VM·DB·VPN 설정을 변경하거나 LMS 업로드·Git 푸시를 하지 않았다.

```bash
python3 scripts/prepare-report-assets.py
.tools/report-venv/bin/python scripts/render-report.py
.tools/report-venv/bin/python scripts/verify-report.py
swift scripts/ocr-evidence.swift
python3 scripts/package-submission.py
python3 scripts/audit-submission.py STAGE
python3 scripts/package-submission.py --archive-stage STAGE
```

`STAGE`는 후보 생성 도구가 출력한 이번 실행의 고유 경로다. 검사와 현재 원본이 달라지면 압축을 거부하며 이미 만든 ZIP은 덮어쓰지 않는다. Gitleaks 최초 Git 탐지1,170건은 실제 원문을 대조한 실험 요청 키 오탐이며 전체 기본 규칙을 끄지 않았다. 현재 자격증명·인프라 주소/ID·개인키, PDF 텍스트·공개 gzip·캡처 OCR도 별도 점검한다.

작업일: 2026-12-02~03 KST. 보고서 작성 시 실제 실행 내용과 선택 이유를 참고하기 위한 기록이다. 1~5절은 VM 준비, 6절 PostgreSQL, 7절 앱, 8절 웹·브라우저 검증, 9절 프록시 관측, 10절 격리 복구, 11절 S1, 12절 k6/S2, 13절 재생성 준비, 14절 실제 전체 재생성, 15절 정기 백업과 예약본 복원 기록이다. 이전 절의 미실행 표기는 당시 상태다. 공개 가능한 명령·관측 결과만 남기고 실제 IP·키·설정 원본은 제외한다. 증빙 시각은 UTC 기준이다.

## 1. 시작 상태와 작업 범위

Terraform 생성·SSH 공개키 초기 설정 복구는 이전 단계에서 완료하였다. [이전 VM 검증](../evidence/terraform/all-vms-ssh-recovery-20261202T121849Z.json)과 [변경 없는 전체 plan](../evidence/terraform/plan-20261202T121801Z.txt)에 근거가 있다. 생성·교체 당시 명령과 오류는 [배포 기록](./DEPLOYMENT.md)에 보존한다. 이번에는 VM 재생성이나 Terraform apply를 수행하지 않는다.

| 대상 | 역할 | 사양 | 이번 작업 직전 실제 확인 |
| --- | --- | --- | --- |
| web-01 | Nginx·정적 프런트 제공 예정 | 1 vCPU / 2GiB | 키 로그인·sudo 정상, Docker 없음, UFW inactive |
| app-01 | Spring Boot 실행 예정 | 1 vCPU / 2GiB | 위와 같음 |
| app-02 | 동일 백엔드 산출물 실행 예정 | 1 vCPU / 2GiB | 위와 같음 |
| db-01 | 공통 PostgreSQL 실행 예정 | 2 vCPU / 4GiB | 위와 같음 |

네 VM 모두 Ubuntu 24.04.3 LTS·x86_64·cloud-init done을 확인하였다. VM마다 루트 디스크 사용량은 약 1.7GiB, 여유 공간은 약 17GiB였다. 기존 서비스가 없는 새 과제 VM만 대상으로 삼는다.

문서의 `MANAGEMENT_IP`, `WEB_IP`, `APP01_IP`, `APP02_IP`, `DB_IP`, `TARGET_IP`는 실제 실행 주소를 역할명으로 바꾼 표기다. 공개 문서에 실제 IP·CloudStack ID·비밀값을 넣지 않는다. 실행 당시에는 비공개 인벤토리의 실제 값을 사용하였다. 관리 출발지는 Mac의 Wi-Fi 주소를 추측하지 않고 각 VM의 `SSH_CONNECTION` 첫 번째 값으로 확인하였다. 네 VM에서 같은 IPv4 출발지가 관측되었다. 이 주소에 대한 /32 허용은 관측 주소를 허용한 것이며 VPN 사용자 개인을 식별하는 통제라고 주장하지 않는다.

## 2. 접속과 설치 전 확인

Mac에서 VPN 연결을 유지하고 저장소 루트에서 다음 도우미로 접속할 수 있다. 실제 작업은 같은 키·옵션을 사용하는 비대화형 SSH로 실행하였다.

```sh
python3 scripts/ssh-vm.py web-01
```

[접속 도우미](../scripts/ssh-vm.py)는 저장소 밖의 전용 키를 사용하고 `IdentitiesOnly=yes`, `StrictHostKeyChecking=yes`를 유지한다. 앱·DB에는 기존에 검증한 역할별 HostKeyAlias를 사용한다. 개인키를 VM에 복사하지 않는다.

각 VM에서 실행한 확인 명령은 다음과 같다. 여러 명령의 결과는 원격 Python으로 수집하였고, 아래는 개별 프로그램 호출로 정리한 것이다.

```sh
hostname
uname -m
cat /etc/os-release
sudo -n id -u
cloud-init status
printf '%s' "$SSH_CONNECTION"
sudo -n ufw status verbose
sudo -n ufw show added
ss -lnt
df -h /
```

기존 준비 표식·Docker 설치 여부도 조회하였다. `sudo -n id -u`의 0은 비밀번호 입력 없이 관리 명령을 실행할 수 있음을 의미한다. UFW는 inactive였으며 사용자 추가 허용 규칙이 없는지 확인하고 진행하였다. Docker·활성 방화벽·기존 컨테이너가 있다고 임의로 초기화하지 않는다.

## 3. Docker 설치와 방화벽 적용

[준비 스크립트](../scripts/prepare-vm.sh)는 IPv4 /32와 역할별 피어 수를 검사하고 새 Linux x86_64 VM에만 적용한다. 기존 준비 표식·활성 UFW·기존 Docker 컨테이너가 있으면 중단한다. 스크립트는 인증된 SSH의 표준 입력으로 전달해 VM의 `/home/ubuntu/payment-lab-prepare-vm.sh`에 권한 600으로 저장하였다. Mac과 VM의 SHA-256 일치를 확인한 다음 실행하였다.

자동 실행은 Mac의 Python에서 SSH 인자를 배열로 전달하였다. Mac의 해시는 `hashlib.sha256`으로 계산하고 VM에서는 `sha256sum`을 실행하였다. 아래는 이와 동등한 수동 재현 명령이며 실제 주소는 변수로 바꾸었다. `SSH_OPTIONS`에는 개인키 경로, BatchMode, IdentitiesOnly, StrictHostKeyChecking 및 필요한 HostKeyAlias를 넣는다. 역할마다 대상 주소·HostKeyAlias가 다르므로 그대로 한 호스트에 네 명령을 연속 실행하지 않는다.

```sh
# Mac → 선택한 VM: 스크립트 전송 및 해시 대조
ssh "${SSH_OPTIONS[@]}" "ubuntu@$TARGET_IP" \
  'umask 077; cat > /home/ubuntu/payment-lab-prepare-vm.sh' < scripts/prepare-vm.sh
shasum -a 256 scripts/prepare-vm.sh
ssh "${SSH_OPTIONS[@]}" "ubuntu@$TARGET_IP" \
  'sha256sum /home/ubuntu/payment-lab-prepare-vm.sh'
```

각 대상 VM에서 실행한 명령은 다음과 같다.

```sh
# web-01
sudo -n bash /home/ubuntu/payment-lab-prepare-vm.sh web "$MANAGEMENT_IP/32"
# app-01 및 app-02에서 각각 실행
sudo -n bash /home/ubuntu/payment-lab-prepare-vm.sh app "$MANAGEMENT_IP/32" "$WEB_IP"
# db-01
sudo -n bash /home/ubuntu/payment-lab-prepare-vm.sh db "$MANAGEMENT_IP/32" "$APP01_IP" "$APP02_IP"
```

스크립트 내부의 패키지 설치 순서는 다음과 같다. Ubuntu 저장소를 사용하며 별도 Docker 외부 저장소를 추가하지 않는다. `apt-cache policy`에서 후보 버전을 확인한 뒤 `패키지=정확한버전` 형태로 설치하였다. 재현 시점에 저장소에서 해당 버전이 사라질 수 있으며 패키지 파일까지 장기 보존한 것은 아니다. 자동 보안 갱신을 막는 hold도 설정하지 않는다.

```sh
apt-get update
apt-cache policy docker.io ufw curl
# 위에서 조회한 후보 버전을 넣어 실행한다.
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  "docker.io=$DOCKER_VERSION" "ufw=$UFW_VERSION" "curl=$CURL_VERSION"
systemctl enable --now docker
```

첫 VM의 다운로드 지연 후, 동일 Ubuntu 이미지인 나머지 세 VM에는 web-01의 APT 캐시에서 `.deb` 11개만 tar로 묶어 재사용하였다. Mac의 Git 제외 경로에 받은 캐시는 74,741,760바이트이며 SHA-256은 `fb73421baadb03fea48b1e5e380d00290c19463f50e98eb6d8efb598ef126ffa`다. 비밀 설정·VM 디스크·APT 인증 키를 복사하지 않았다. 대상별 `scp` 전송 후 SHA-256이 같음을 확인하고 다음 명령으로 APT 캐시에 풀었다. 각 VM의 `apt-get update`와 정확한 버전의 `apt-get install`은 그대로 실행하였다. `dpkg -i`로 의존성 처리를 우회하지 않았다.

```sh
# Mac → 각 app/db VM, SSH 옵션·대상 주소는 위와 동일한 방식으로 적용
scp "${SSH_OPTIONS[@]}" .tools/package-cache.tar \
  "ubuntu@$TARGET_IP:/home/ubuntu/payment-lab-package-cache.tar"
# 각 app/db VM
sha256sum /home/ubuntu/payment-lab-package-cache.tar
sudo -n tar --no-same-owner -xf /home/ubuntu/payment-lab-package-cache.tar \
  -C /var/cache/apt/archives
```

Docker 서비스 시작 후 방화벽을 활성화하기 전에 다음 임시 복구 타이머를 등록하였다. 새 SSH 연결 검증에 실패하면 3분 후 UFW를 비활성화하여 관리 접근 복구를 돕는다. 실패 시 UFW가 해제된 상태를 안전한 최종 상태로 간주하지 않는다.

```sh
systemd-run --unit=payment-lab-ufw-rollback --on-active=180s \
  --timer-property=AccuracySec=1s /usr/sbin/ufw disable
ufw default deny incoming
ufw default allow outgoing
ufw allow from "$MANAGEMENT_IP/32" to any port 22 proto tcp
```

| 대상 | 추가로 허용하는 TCP 수신 | 이유 |
| --- | --- | --- |
| web-01 | 관리·시험 출발지 /32 → 80 | VPN에서 대시보드 접속 |
| app-01, app-02 | web-01 /32 → 8080 | Nginx만 백엔드 API에 접속 |
| db-01 | app-01 /32, app-02 /32 → 5432 | 앱 서버만 DB에 접속 |

```sh
# 역할별로 해당 규칙만 실행한다.
ufw allow from "$MANAGEMENT_IP/32" to any port 80 proto tcp   # web
ufw allow from "$WEB_IP/32" to any port 8080 proto tcp        # app
ufw allow from "$APP01_IP/32" to any port 5432 proto tcp      # db
ufw allow from "$APP02_IP/32" to any port 5432 proto tcp      # db
ufw --force enable
```

기존 SSH 세션이 유지되는 것만으로 성공 판정하지 않고 새로운 SSH 연결로 다음을 확인한다. 관리 접속·활성 UFW·대기 중 타이머 확인 후에만 타이머를 취소한다.

```sh
sudo -n id -u
sudo -n ufw status verbose
sudo -n systemctl is-active payment-lab-ufw-rollback.timer
sudo -n systemctl stop payment-lab-ufw-rollback.timer
```

설치 표식은 `/etc/payment-lab-role`에, 실제 패키지 버전은 `/var/lib/payment-lab/packages.tsv`에 기록한다. 설치 확인에 사용한 명령은 다음과 같다.

```sh
dpkg-query -W -f='${Package}\t${Version}\n' docker.io ufw curl containerd runc
sudo -n docker version --format '{{.Server.Version}}'
systemctl is-active docker
systemctl is-enabled docker
sudo -n ufw status verbose
sudo -n ufw show added
sudo -n docker ps -aq
```

## 4. 컨테이너 실행·접근 제어 실측

이미지를 받기 전 web-01에서 공개 레지스트리의 HTTPS 응답을 확인하였다.

```sh
curl --silent --output /dev/null --write-out '%{http_code}\n' \
  --connect-timeout 5 --max-time 10 https://registry-1.docker.io/v2/
```

실제 결과는 HTTP 401·curl 종료 코드 0이다. 익명 요청에 인증 절차를 요구한 응답이며 네트워크 연결 오류로 기록하지 않는다. 이미지 다운로드·실행 성공 여부는 아래 실제 컨테이너 시험으로 별도 확인한다.

[검증 스크립트](../tests/verify-vm-network.py)는 서비스 배포 전에 전용 임시 Nginx 컨테이너를 각 VM의 예정 서비스 포트에 올렸다. 이미 포트를 사용하는 서비스가 있으면 교체하지 않고 중단한다. 고정 digest·linux/amd64 이미지, `--network host`를 사용하며 `-p` 포트 공개와 데이터 볼륨을 사용하지 않았다.

```sh
# Mac, VPN 연결 상태, 실제 서비스 배포 전에 실행
python3 tests/verify-vm-network.py
```

스크립트가 각 VM에서 실행한 핵심 명령은 다음과 같다. 변수 표기는 기록용이며 실제 실행은 원격 Python에서 인자를 조합하였다. `PROBE_NAME`은 이번 실행만의 컨테이너 이름, `RUN_ID`는 실행 시각, `PROBE_CONFIG`는 고유 응답 문자열이 포함된 Nginx 설정이다. 웹은 80, 앱 두 대는 8080, DB는 5432에 임시 HTTP 응답을 제공하였다. DB 포트의 성공은 PostgreSQL 인증·SQL 실행 성공을 의미하지 않는다.

```sh
IMAGE='nginx:stable-alpine@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3'
sudo -n docker pull --platform linux/amd64 "$IMAGE"
sudo -n docker run -d --name "$PROBE_NAME" \
  --label payment-lab.test=network-probe --label "payment-lab.run=$RUN_ID" \
  --network host --restart no --entrypoint /bin/sh "$IMAGE" \
  -c 'printf %s "$1" > /tmp/probe.conf; exec nginx -c /tmp/probe.conf -g "daemon off;"' \
  sh "$PROBE_CONFIG"
curl --fail --silent --max-time 3 "http://127.0.0.1:$PORT/"
sudo -n docker inspect "$PROBE_NAME" --format '{{json .}}'
# 허용/차단 요청을 보낸 뒤 loopback 응답을 다시 확인한다.
curl --fail --silent --max-time 3 "http://127.0.0.1:$PORT/"
# 아래 라벨 두 개가 이번 실행과 일치할 때만 제거한다.
sudo -n docker inspect "$PROBE_NAME" --format '{{json .Config.Labels}}'
sudo -n docker rm -f "$PROBE_NAME"
sudo -n docker ps -aq --filter "name=^/$PROBE_NAME$"
```

연결 시험은 Mac 또는 지정한 출발지 VM의 Python `socket.create_connection((대상_IP, 포트), timeout=2)`로 실행하였다. 허용 경로에서는 HTTP GET 후 고유 응답 문자열까지 대조하였다. 차단 경로에서는 `TimeoutError`를 확인하였다. VM 간 접속 시 SSH 개인키를 VM으로 옮기지 않고 Mac이 각 VM에 SSH 명령을 전달하여 해당 VM에서 TCP 연결을 시도하도록 하였다.

호스트 네트워크에서는 컨테이너가 호스트 네트워크 공간을 공유한다. [Docker 공식 설명](https://docs.docker.com/engine/network/drivers/host/)과 [Ubuntu UFW 설명](https://ubuntu.com/server/docs/how-to/security/firewalls/)을 참고하고 실제 허용/차단으로 정책을 검증한다. 이 구성은 Docker 브리지의 published-port 경로를 사용하지 않는다. TLS나 DB 인증 검증은 이번 시험 범위가 아니다.

검증 스크립트는 고유 응답 문자열로 다른 서비스에 잘못 접속한 경우를 거른다. 차단 성공은 TCP 연결 자체가 타임아웃일 때만 인정하며, 리스너가 없는 `ConnectionRefusedError`는 통과로 처리하지 않는다. 시험 전후 각 VM의 loopback 응답도 대조한다. 종료 시 이번 실행의 소유 라벨 두 개가 일치하는 임시 컨테이너만 제거하고 이미지 캐시는 보존한다.

## 5. 확정 결과와 다음 단계

[최종 환경 증빙](../evidence/security/vm-setup-20261202T125102Z.json)에서 네 VM의 Docker Server 29.1.3, systemd active/enabled, UFW active와 수신 기본 거부·송신 허용을 확인하였다. 방화벽 적용 후 모두 새 SSH 접속에 성공하고 임시 복구 타이머를 취소하였다. 최종 재조회에서도 타이머 inactive·컨테이너 없음·서비스 예정 포트 리스너 없음을 확인하였다. 설치된 패키지 버전과 준비 스크립트 SHA-256은 네 VM에서 동일하다.

| 패키지 | 실제 설치 버전 |
| --- | --- |
| docker.io | 29.1.3-0ubuntu3~24.04.2 |
| containerd | 2.2.1-0ubuntu1~24.04.4 |
| runc | 1.3.4-0ubuntu1~24.04.1 |
| ufw | 0.36.2-6 |
| curl | 8.5.0-2ubuntu10.16 |

[네트워크 실측 증빙](../evidence/security/vm-network-20261202T124954Z.json)은 다음 15개 항목 모두 통과하였다. 컨테이너 4개의 host 네트워크·빈 PortBindings·시험 전후 loopback 응답을 확인하였고, 임시 컨테이너 4개를 모두 제거하였다. 이미지 캐시는 남겨 두었고 DB 볼륨은 만들지 않았다.

| 출발지 → 대상 | 포트 | 실제 결과 | 건수 |
| --- | --- | --- | --- |
| 관리 PC → web | 80 | 연결·고유 HTTP 응답 성공 | 1 |
| web → app-01 / app-02 | 8080 | 연결·고유 HTTP 응답 성공 | 2 |
| app-01 / app-02 → db | 5432 | 연결·고유 HTTP 응답 성공 | 2 |
| 관리 PC → app-01 / app-02 / db | 8080 / 8080 / 5432 | TCP 연결 타임아웃 | 3 |
| web → db | 5432 | TCP 연결 타임아웃 | 1 |
| app-01 → app-02, db → app-01 | 8080 | TCP 연결 타임아웃 | 2 |
| app-01 / db → web | 80 | TCP 연결 타임아웃 | 2 |
| web → app-01, app-01 → db | 22 | TCP 연결 타임아웃 | 2 |

이번 실측은 IPv4 TCP 경로의 특정 시점 검증이다. IPv6 통신 시험·TLS·실제 API·DB 인증 시험은 수행하지 않았다. 웹과 DB는 여전히 단일 장애점이다. 다운로드 지연은 APT 프로세스와 캐시 크기 증가로 진행 여부를 확인하고 같은 설치 파일을 재사용해 대응하였으며, 이를 서비스 장애 시간·성능 개선 수치로 사용하지 않는다.

문서 정리 후 `bash -n scripts/prepare-vm.sh`, Python 구문 검사, `git diff --check`, 증빙 JSON의 네 VM·허용 5건·차단 10건 및 패키지/스크립트 해시 일치를 확인하였다. 관련 문서의 저장소 내부 상대 링크 100개를 검사하였다. Git에 포함될 파일을 대상으로 실제 API Key·Secret Key 문자열, 개인키 블록, 현재 비공개 인벤토리의 IP·ID를 대조한 결과 일치 0건이었다. 비공개 실행 기록은 Git 제외 경로와 권한 600으로 보관하였다.

VM 준비 종료 당시 다음 단계는 DB 설정·기동과 마이그레이션이었다. 후속 실제 실행은 아래 6절에 기록한다. 이후에도 앱 2대·웹 배포, 실제 결제·롤백·중복 요청, k6·S1/S2, 백업/복구의 RPO/RTO, 전체 인프라 삭제·재생성 시험이 필요하다. 이 문서에는 실제 실행한 단계만 완료로 기록한다.

## 6. PostgreSQL 구축·마이그레이션·권한 검증

2026-12-02 KST 기준 DB 기동 완료는 23:52, 스키마·권한 부여 완료는 23:54, 실제 권한 검증 완료는 23:56이다. 정확한 UTC 시각은 [DB 구축 증빙](../evidence/security/db-setup-20261202T145529Z.json)의 각 단계 시각을 따른다. 작업 직전 db-01·앱 두 대 모두 컨테이너·볼륨이 없고 Docker 29.1.3이 동작함을 재확인하였다. 기존 데이터 초기화·Terraform 변경·VM 재생성은 수행하지 않았다.

### 설정값과 선택 근거

| 항목 | 실제 설정 | 근거·범위 |
| --- | --- | --- |
| DB 이미지 | PostgreSQL 18.4-bookworm, 기존 고정 digest·linux/amd64 | 앞선 로컬 검증과 같은 버전 사용. 최신 버전이라는 뜻은 아님 |
| DB 이름 | payment_lab_test | 실제 결제 정보를 사용하지 않는 전용 실험 DB |
| 영속 저장 | payment-lab-pgdata → /var/lib/postgresql | PostgreSQL 18 이미지의 상위 데이터 경로. 컨테이너 쓰기 계층과 구분 |
| 실행 | host network, restart unless-stopped | 기존 UFW 수신 제어 사용, Docker published port 없음 |
| 수신 주소 | loopback와 DB의 사설 IPv4만 | 모든 인터페이스·IPv6 수신을 열지 않음 |
| 메모리 | 컨테이너 상한 3GiB, shared_buffers 256MB | VM 4GiB 중 OS 여유 확보. 3GiB를 실제로 전부 사용했다는 뜻은 아님 |
| 연결 수 | max_connections=40 | 예정 앱 풀 10개×2대와 관리·마이그레이션·헬스체크 여유. 처리량 측정값 아님 |
| 인증·시간 | SCRAM-SHA-256, UTC | 비밀번호 인증 방식 고정, 로그 시각 기준 통일 |
| 헬스체크 | 앱 계정으로 loopback SELECT 1 | 단순 포트 응답과 실제 SQL 인증 성공을 구분 |
| 로그 | Docker local, 최대 10m×3 | 컨테이너 로그의 디스크 사용량 제한 |

계정과 접속 정책은 다음과 같다. [HBA 템플릿](../config/postgres/pg_hba.conf.template)은 새 DB VM에서 실제 앱 IP로 치환하며 UFW 정책을 대체하지 않는다.

| 계정 | 허용 경로 | 권한 |
| --- | --- | --- |
| postgres | 컨테이너 내 OS postgres의 Unix socket·peer 인증 | 관리자. 앱 서버 TCP 접속은 거부 |
| payment_lab_migrator | DB loopback, app-01 /32 | DB·테이블 소유자, 일회성 Flyway·권한 부여에 사용 |
| payment_lab_app | DB loopback, app-01 /32, app-02 /32 | 업무 테이블 4개의 SELECT·INSERT·UPDATE·DELETE |

그 외 IPv4·IPv6 HBA 접속은 reject다. 앱 실행 계정은 DB·테이블 생성, 임시 테이블 생성, Flyway 이력 조회·변경 권한이 없다. 마이그레이터도 superuser·CREATEDB·CREATEROLE·REPLICATION·BYPASSRLS 속성을 갖지 않는다. DB 소유자로서 해당 DB 내 DDL을 수행하는 권한과 클러스터 관리자 권한을 구분한다. TLS는 이번 VPN 실험에 구성하지 않았다.

Mac의 저장소 밖 비공개 배포 설정에 독립적인 무작위 비밀번호 3개를 생성하고 권한 600으로 보존하였다. SSH를 통해 db-01의 `/etc/payment-lab/db.env`, app-01의 `/etc/payment-lab/migration.env`에 root 소유·600으로 저장하였다. 비밀번호를 명령 인자·문서에 직접 넣지 않는다. 초기 역할 생성 훅은 psql의 `\getenv`로 환경에서 값을 읽도록 보완하였다.

### 실제 실행 명령

Mac에서 인증된 SSH로 [DB 준비 스크립트](../scripts/setup-db.sh), [entrypoint](../config/postgres/entrypoint.sh), [역할 생성 훅](../config/postgres/init-roles.sh), HBA 템플릿을 db-01의 `/opt/payment-lab/db-setup` 아래 동일 상대 경로로 전송하였다. 원본과 서버 파일의 SHA-256을 대조한 뒤 다음을 실행하였다. 아래 주소 변수는 비공개 인벤토리의 실제 값에 대응한다.

```sh
# db-01: 새 DB에만 실행. 현재 구성 완료된 서버에 다시 실행하지 않는다.
sudo -n bash /opt/payment-lab/db-setup/scripts/setup-db.sh \
  /etc/payment-lab/db.env "$DB_IP" "$APP01_IP" "$APP02_IP"
```

스크립트는 기존 DB 컨테이너·볼륨이 있으면 중단한다. 고정 이미지를 먼저 받아 아키텍처를 확인한 다음 HBA 파일과 새 볼륨을 생성하였다. 세부 docker run 인자 원본은 준비 스크립트에 있다. 주요 명령은 다음과 같다.

```sh
IMAGE='postgres:18.4-bookworm@sha256:882236b897e39051d2368c5ccc6cda944904723506b2dfc97f2a8f5bc9afa382'
docker pull --platform linux/amd64 "$IMAGE"
docker image inspect "$IMAGE" --format '{{.Os}}/{{.Architecture}}'
docker volume create --label project=payment-lab payment-lab-pgdata
# setup-db.sh 내부: env-file·볼륨·read-only HBA/훅 mount와 메모리·헬스체크 설정을 포함해 실행
docker run -d --name payment-lab-db --restart unless-stopped --network host \
  --entrypoint sh --security-opt no-new-privileges --memory 3g \
  --env-file /etc/payment-lab/db.env \
  --log-driver local --log-opt max-size=10m --log-opt max-file=3 \
  --health-cmd 'PGPASSWORD="$APP_DB_PASSWORD" psql -X -h 127.0.0.1 -U payment_lab_app -d payment_lab_test -Atqc "SELECT 1" >/dev/null' \
  --health-interval 10s --health-timeout 5s --health-retries 6 --health-start-period 20s \
  -e POSTGRES_DB=payment_lab_test -e POSTGRES_USER=postgres \
  -e POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256 \
  --mount type=volume,source=payment-lab-pgdata,target=/var/lib/postgresql \
  --mount type=bind,source=/opt/payment-lab/db-setup/config/postgres/init-roles.sh,target=/payment-lab-init-roles.sh,readonly \
  --mount type=bind,source=/opt/payment-lab/db-setup/config/postgres/entrypoint.sh,target=/payment-lab-entrypoint.sh,readonly \
  --mount type=bind,source=/etc/payment-lab/pg_hba.conf,target=/etc/postgresql/pg_hba.conf,readonly \
  "$IMAGE" /payment-lab-entrypoint.sh postgres \
  -c "listen_addresses=127.0.0.1,$DB_IP" -c password_encryption=scram-sha-256 \
  -c hba_file=/etc/postgresql/pg_hba.conf -c max_connections=40 \
  -c shared_buffers=256MB -c timezone=UTC
```

이후 기존 백엔드 아카이브를 app-01로 scp하고 SHA-256 일치 후 load하였다. 실제 아카이브 SHA-256은 `ac04df45a0829f5defa6d6efa051cd4fc1b7743ed73f68ae5b9d1274e6999dc2`, 백엔드 이미지 ID는 `sha256:fe909ce696d6b4600a0a225eedd068ba8bcfd7015e15a1cdf827fb5631c72d44`다. 향후 app-02에도 같은 산출물을 사용해야 한다.

```sh
# app-01
sha256sum /home/ubuntu/payment-lab-back.tar
sudo -n docker load -i /home/ubuntu/payment-lab-back.tar
sudo -n docker image inspect payment-lab-back:local --format '{{.Id}}'
sudo -n docker run --name "$MIGRATION_JOB" --label payment-lab.job=migrate \
  --network host --read-only --tmpfs /tmp:rw,nosuid,noexec,size=128m \
  --cap-drop ALL --security-opt no-new-privileges --memory 768m \
  --env-file /etc/payment-lab/migration.env payment-lab-back:local \
  --spring.main.web-application-type=none
sudo -n docker inspect "$MIGRATION_JOB" --format '{{.State.ExitCode}}'
sudo -n docker rm "$MIGRATION_JOB"
```

Flyway는 V1 한 개를 적용하고 종료 코드 0으로 끝났다. [IP를 가린 실제 로그](../evidence/security/db-migration-20261202T145328Z.txt)에 결과를 보존하였다. 이 실행은 HTTP 서버가 없는 일회성 작업이며 상시 백엔드 배포가 아니다. app-01에 권한 부여 스크립트를 전송하고 다음 작업도 수행하였다.

```sh
sudo -n docker pull --platform linux/amd64 "$IMAGE"
sudo -n docker run --rm --network host --read-only --cap-drop ALL \
  --security-opt no-new-privileges --env-file /etc/payment-lab/migration.env \
  --mount type=bind,source=/opt/payment-lab/grant-runtime.sh,target=/grant-runtime.sh,readonly \
  --entrypoint sh "$IMAGE" /grant-runtime.sh
```

### 실제 검증 결과

관리자 검사는 [읽기 전용 SQL](../tests/db-configuration.sql)을 다음 명령의 표준 입력으로 전달하였다. 전체 `docker inspect`에는 환경변수 비밀번호가 있으므로 공개 기록에 붙이지 않고 필요한 항목만 추출하였다. SQL도 비밀번호 해시 대신 SCRAM 여부의 true/false만 조회하였다.

```sh
# db-01
sudo -n docker exec --user postgres -i payment-lab-db \
  psql -X -At -v ON_ERROR_STOP=1 -U postgres -d payment_lab_test
```

앱 두 대에서는 고정 PostgreSQL 이미지의 psql만 일회성으로 실행하였다. `CLIENT_ENV`는 해당 시험 계정의 비밀번호를 담은 root 소유·600 임시 파일이다. 검증 후 이번에 만든 파일 6개를 모두 제거하였다. 관리자 비밀번호를 정상 앱 설정에 넣지 않았다.

```sh
# app-01 / app-02: 검사 SQL을 표준 입력으로 전달
sudo -n docker run --rm -i --network host --read-only --cap-drop ALL \
  --security-opt no-new-privileges --tmpfs /var/lib/postgresql:rw,nosuid,noexec,size=1m \
  --env-file "$CLIENT_ENV" --entrypoint psql "$IMAGE" \
  -X -w -At -v ON_ERROR_STOP=1 -v VERBOSITY=verbose
```

| 검증 | 실제 결과 |
| --- | --- |
| DB·설정·역할·HBA | PostgreSQL 18.4, DB 소유자 migrator, 설정 일치, SCRAM, 상승된 역할 속성 없음, HBA 파싱 오류 0 |
| 스키마·권한 | 업무 4개+Flyway 이력 1개, V1 성공 1건, 업무 테이블 DML만 허용 |
| 앱 두 대 인증·DML | 접속·SELECT 및 [INSERT→UPDATE→SELECT→DELETE→ROLLBACK](../tests/db-runtime-permissions.sql) 성공 |
| 앱 두 대 DDL·Flyway UPDATE | 각각 SQLSTATE 42501로 거부 |
| 앱 두 대 postgres TCP | HBA reject로 거부 |
| app-02 migrator / app-01 잘못된 비밀번호 | 각각 HBA reject / 비밀번호 인증 실패 |
| 관리 PC·web → DB TCP | 실제 PostgreSQL 기동 중 연결 타임아웃 |
| 검증 후 데이터 | wallets·payments·transfers·payment_attempts 모두 0건, 추가 테이블 없음 |
| 실행·영속 설정 | healthy, host network, 빈 PortBindings, 3GiB 상한, unless-stopped, 전용 볼륨 mount 일치 |

[최종 증빙](../evidence/security/db-setup-20261202T145529Z.json)의 **23개 검사 모두 통과**하였다. 컨테이너 재생성·VM 삭제 후 데이터 보존이나 백업 복구를 실측한 것은 아니다. 최종 재조회에서 db-01에는 정상 DB 컨테이너 1개·데이터 볼륨 1개만 있고 앱 두 대에는 남은 컨테이너·볼륨이 없었다. 상시 백엔드·웹은 아직 미배포다.

공식 근거: [PostgreSQL 18 HBA의 주소·계정·인증 규칙](https://www.postgresql.org/docs/18/auth-pg-hba-conf.html), [psql 환경변수 읽기](https://www.postgresql.org/docs/18/app-psql.html), [공식 이미지의 PostgreSQL 18 데이터 경로](https://hub.docker.com/_/postgres). 실제 성공 여부는 위 SQL·컨테이너 증빙으로 별도 확인하였다. 다음 단계는 같은 산출물의 앱 2대 배포와 웹 Nginx 배포다.

## 7. 같은 백엔드 산출물의 앱 서버 2대 배포

2026-12-03 KST에 app-01·app-02 배포와 [30개 검사](../evidence/functional/app-deployment-20261202T151006Z.json)를 완료하였다. 시작 전 두 앱의 기존 컨테이너·앱 설정 없음, 8080 미사용, DB healthy를 확인하였다. 초기 데이터 생성·결제·DB 변경·새 이미지 빌드는 수행하지 않았다. 이 절 이전의 백엔드 미배포 표기는 당시 상태다.

### 산출물과 실행 설정

6절의 마이그레이션에 사용한 기존 아카이브를 그대로 사용하였다. app-01에 남아 있던 파일의 SHA-256을 대조하고 app-02에는 같은 파일을 scp한 뒤 해시 대조·docker load를 수행하였다. 두 서버의 이미지 ID가 기존 검증 값과 같은지 실행 전에 확인하였다.

| 항목 | 두 서버의 실제 공통 값 |
| --- | --- |
| 아카이브 SHA-256 | ac04df45a0829f5defa6d6efa051cd4fc1b7743ed73f68ae5b9d1274e6999dc2 |
| 이미지 ID | sha256:fe909ce696d6b4600a0a225eedd068ba8bcfd7015e15a1cdf827fb5631c72d44 |
| 플랫폼·실행 | linux/amd64, Java 21.0.13.1, Spring Boot 3.5.16 |
| DB 실행 계정 | payment_lab_app, DB_MIGRATION_ENABLED=false |
| 연결 풀 | DB_POOL_SIZE=10, 앱 두 대 합계 최대 20개 설정 |
| 실험 환경 | test 프로필, 전용 payment_lab_test DB, 테스트 동작 활성 |
| 관리 동작 출발지 | web-01의 직접 사설 IP만 허용 |
| 컨테이너 | host network, read-only rootfs, /tmp tmpfs 128MiB, 모든 capability 제거, no-new-privileges |
| 메모리·로그·재시작 | 메모리 상한 1400MiB, local 로그 10m×3, unless-stopped |

서버 식별자만 `APP_INSTANCE_ID=app-01` 또는 `app-02`로 다르게 전달하였다. DB·실험 환경을 포함한 나머지 컨테이너 환경변수가 같은지도 대조하였다. 새 관리 토큰을 무작위 생성해 저장소 밖 비공개 설정에 보존하고 앱 두 대의 root 소유·600 설정으로 전달하였다. 관리자·마이그레이터 DB 비밀번호는 정상 앱 컨테이너에 전달하지 않았다. 테스트 환경 활성화는 접근 제어를 해제한다는 뜻이 아니며, UFW와 직접 출발지 검사를 유지하였다.

### 실제 실행 명령

Mac에서 app-02로 기존 아카이브를 scp하였다. 전용 SSH 키·엄격한 호스트 키 확인·역할별 HostKeyAlias는 앞 절과 동일하다. app-01은 앞 단계에서 확인한 파일과 이미지가 그대로 있는지 대조하였다.

```sh
# app-01 / app-02: 두 서버 모두 해시·이미지 ID 대조
sha256sum /home/ubuntu/payment-lab-back.tar
# app-02: 전송한 같은 아카이브 load
sudo -n docker load -i /home/ubuntu/payment-lab-back.tar
sudo -n docker image inspect payment-lab-back:local --format '{{.Id}}'
```

[앱 배포 스크립트](../scripts/deploy-app.sh)를 두 서버의 `/opt/payment-lab/deploy-app.sh`에 전송하고 SHA-256을 대조하였다. `/etc/payment-lab/app.env`는 환경변수 예시를 실제 비공개 값으로 채워 root 소유·600으로 새로 생성하였다. 비밀값을 SSH 명령 문자열에 넣지 않고 표준 입력으로 전달하였다. 역할별 실제 실행은 다음과 같다.

```sh
# app-01
sudo -n bash /opt/payment-lab/deploy-app.sh /etc/payment-lab/app.env app-01
# app-02
sudo -n bash /opt/payment-lab/deploy-app.sh /etc/payment-lab/app.env app-02
```

스크립트 내부에서 각 VM에 다음 컨테이너를 생성하였다. 이미 이름이 같은 컨테이너가 있으면 자동 교체하지 않는다. `INSTANCE`만 두 역할에 맞게 달리 주입하였다.

```sh
docker image inspect payment-lab-back:local --format 'Image={{.Id}} Platform={{.Os}}/{{.Architecture}}'
docker run -d --name payment-lab-app --restart unless-stopped --network host \
  --read-only --tmpfs /tmp:rw,nosuid,noexec,size=128m --cap-drop ALL \
  --security-opt no-new-privileges --memory 1400m \
  --log-driver local --log-opt max-size=10m --log-opt max-file=3 \
  --env-file /etc/payment-lab/app.env -e "APP_INSTANCE_ID=$INSTANCE" payment-lab-back:local
```

기동 후 각 앱의 loopback으로 `/api/health/ready`를 조회해 DB 준비 상태를 기다렸다. 이후 웹 VM에서 두 앱 각각의 `/api/health/live`, `/api/health/ready`, `/api/dashboard`, `/api/validation`을 HTTP GET으로 조회하였다. 실제 자동 조회는 원격 Python urllib로 실행하였으며 아래 curl은 동등한 수동 확인 명령이다.

```sh
# 각 앱 VM: 프로세스 상태·기동 로그 확인
sudo -n docker inspect payment-lab-app --format '{{json .State}}'
sudo -n docker logs --tail 100 payment-lab-app
# web-01: TARGET_APP_IP를 각각 app-01 / app-02로 바꿔 확인
curl -i "http://$TARGET_APP_IP:8080/api/health/ready"
curl -i "http://$TARGET_APP_IP:8080/api/dashboard"
```

일반 로그는 [app-01 기동 기록](../evidence/functional/app-startup-app-01-20261202T150726Z.txt), [app-02 기동 기록](../evidence/functional/app-startup-app-02-20261202T150726Z.txt)에 실제 IP·비밀값을 제거하여 보존하였다. 전체 docker inspect의 Config.Env에는 비밀값이 있으므로 공개 파일에 복사하지 않았다.

### 실제 검증 결과와 남은 단계

| 확인 범위 | 실제 결과 |
| --- | --- |
| 두 컨테이너 | Running, 검사 시 RestartCount=0, 이미지 ID 동일 |
| 실행 제한·설정 파일 | 네트워크·read-only·capability·메모리·로그·재시작 설정 일치, env root 소유·600 |
| 웹 VM → 앱별 조회 4개씩 | 모두 200, health UP, X-App-Instance 역할명 일치, Cache-Control=no-store |
| 요청 식별자 | 조회 8개에 서로 다른 유효 UUID |
| DB 조회 | 두 앱 모두 빈 대시보드·정합성 valid=true·DATABASE 근거·처리 중 0건 |
| 앱 loopback의 유효한 초기화 요청 | 두 서버 모두 403 TEST_OPERATION_DISABLED로 거부. 데이터 초기화 수행 안 됨 |
| 관리 PC → 앱 8080 직접 접속 | 두 서버 모두 TCP 타임아웃 |
| DB에서 관측한 앱 세션 | 두 앱 각각 10개, 모두 payment_lab_app 계정 |
| 배포 후 업무 데이터·스키마 | 업무 4개 테이블 모두 0건, 성공 마이그레이션 기존 V1 1건 유지 |

최종 **30개 검사 모두 통과**하였다. DB 연결 20개는 해당 시점의 실제 세션 수이며 처리량·동시 결제 성능 수치가 아니다. 준비 상태는 HTTP/실제 SQL로 확인한 관측 결과이며 Docker HEALTHCHECK나 지속적인 장애 감시를 새로 추가한 것은 아니다.

이번 HTTP 요청은 web VM에서 앱 두 대로 직접 전송하였다. Nginx를 통한 분산·장애 전환 시험이나 브라우저 대시보드 접속 검증은 아직 수행하지 않았다. 다음 단계는 web-01에 기존 웹 산출물과 두 upstream 설정을 배포한 뒤 브라우저 흐름 및 별도로 승인된 초기 데이터·결제 시험을 진행하는 것이다.

## 8. 웹 배포·HTTP 오류 수정·실제 클라우드 브라우저 검증

2026-12-03 KST에 web-01을 배포하고 사설 IP의 HTTP 주소로 실제 Chrome 검증을 완료하였다. 7절까지의 미배포·빈 데이터 표기는 당시 상태다. 현재는 웹·앱 2대·DB가 모두 실행 중이며 가상 결제 검증 기록을 DB에 보존하였다. 접속은 VPN을 사용하고 TLS는 구성하지 않았다. 실제 IP는 비공개 인벤토리를 참조한다.

### 최초 배포와 발견한 오류

새 web-01의 기존 컨테이너·web env 없음과 80 미사용을 확인하였다. 기존 웹 아카이브를 scp한 뒤 SHA-256·이미지 ID를 대조하고 `/etc/payment-lab/web.env`에 두 앱의 사설 IP:8080을 root 소유·600으로 저장하였다. [웹 배포 스크립트](../scripts/deploy-web.sh)를 전송·해시 대조 후 다음을 실행하였다.

```sh
# web-01
sha256sum /home/ubuntu/payment-lab-web.tar
sudo -n docker load -i /home/ubuntu/payment-lab-web.tar
sudo -n bash /opt/payment-lab/deploy-web.sh /etc/payment-lab/web.env
sudo -n docker exec payment-lab-web nginx -t
sudo -n docker exec payment-lab-web nginx -v
```

Nginx 1.30.8·문법 검사·프록시 readiness는 성공했지만 최초 브라우저 화면은 `crypto.randomUUID is not a function`으로 요약 조회 전에 멈췄다. API 정상과 실제 브라우저 정상은 별도임을 확인한 오류다. HTTPS나 localhost 환경에서 동작한 randomUUID를 사설 IP HTTP에서도 사용할 수 있다고 가정한 것이 원인이다. [MDN randomUUID](https://developer.mozilla.org/en-US/docs/Web/API/Crypto/randomUUID)와 [getRandomValues](https://developer.mozilla.org/en-US/docs/Web/API/Crypto/getRandomValues)의 사용 조건을 대조하였다.

[UUID 생성 함수](../app/front/src/lib/uuid.ts)를 추가하여 native randomUUID가 있으면 사용하고, 없으면 getRandomValues의 16바이트에 v4·variant 비트를 적용하였다. 안전한 난수가 없으면 오류를 내며 Math.random으로 대체하지 않는다. [HTTP 클라이언트](../app/front/src/api/client.ts), [일괄 요청 생성](../app/front/src/lib/batch.ts), [단건 결제](../app/front/src/App.tsx)에 공통 적용하였다. API 형식·결제 규칙·중복 방지 키의 UUID 형식을 유지하였다. [회귀 테스트](../app/front/tests/uuid.test.ts)는 native 경로, 안전한 v4 생성, randomUUID 없는 환경의 조회·정상/중복 일괄 키를 검증한다.

초기 타입 초안은 프로젝트의 TypeScript 7 DOM 타입에 맞지 않아 빌드 오류가 났다. 구조적 타입과 Uint8Array의 ArrayBuffer 타입을 명시한 뒤 최종 타입 검사·빌드가 통과하였다. [최종 명령 증빙](../evidence/functional/frontend-uuid-fix-20261202T153002Z.json)에 프론트 테스트 **35개 통과**와 API 실험 모드 빌드 성공을 남겼다.

```sh
# Mac, 프런트 폴더
npm test
VITE_DATA_SOURCE=api VITE_ENABLE_TEST_ACTIONS=true npm run build
# Mac, 저장소 루트: 웹만 재빌드. 기존 백엔드는 변경하지 않는다.
docker build --platform linux/amd64 -f app/front/Dockerfile \
  --build-arg VITE_ENABLE_TEST_ACTIONS=true -t payment-lab-web:local .
docker save -o .tools/images/payment-lab-web-fixed.tar payment-lab-web:local
```

수정 전 웹 컨테이너는 중지·이름 변경하여 보존하고 새 컨테이너를 배포하였다. 앱·DB는 교체하지 않았고 볼륨·기존 거래를 삭제하지 않았다. `PREVIOUS_WEB`은 이번 교체 시각을 포함한 보존 이름이다.

```sh
# web-01, 수정 아카이브 전송·해시 대조 후
sudo -n docker load -i /home/ubuntu/payment-lab-web-fixed.tar
sudo -n docker stop --time 5 payment-lab-web
sudo -n docker rename payment-lab-web "$PREVIOUS_WEB"
sudo -n bash /opt/payment-lab/deploy-web.sh /etc/payment-lab/web.env
sudo -n docker exec payment-lab-web nginx -t
```

수정 이미지 ID는 `sha256:c8532c438048c616ab263bd242025b1ef022c7775fdfd5aa6f1ee929e8a0a61a`, 아카이브 SHA-256은 `91e31adb94a0dbce2efb00b914e2fa3b5daa4111876e059a99fa13027f343b96`이다. 컨테이너는 host network·256MiB 메모리 상한·unless-stopped·local 로그 10m×3으로 실행한다. 웹에는 DB 비밀번호나 관리 토큰을 전달하지 않았다.

### 실제 브라우저 시험과 보존 결과

통합 브라우저의 최초 화면에서 오류를 확인했으나 후속 제어 연결이 유지되지 않았다. 별도 제어 도구도 OpenSSL 설정 파일 접근 오류로 시작하지 못하였다. 기존 Chrome을 새 임시 프로필·headless 모드로 실행하고 기본 WebSocket/CDP로 검사하였다. 사용자 브라우저 프로필을 읽거나 새 자동화 라이브러리를 설치하지 않았다. 브라우저의 secureContext=false·randomUUID=undefined·getRandomValues=function을 직접 관측하고 수정한 실제 API 화면이 정상 조회됨을 확인하였다.

[클라우드 브라우저 검증 스크립트](../tests/cloud-browser.mjs)는 기본 실행에서 읽기 전용이다. 이번에는 전용 DB가 wallets 0개·결제/시도 0건임을 확인한 뒤 `--seed-empty`로 초기 가상 지갑 2개·총 100000원을 생성하였다. 생성 전에 기존 기록 0건과 보존 방침을 사용자에게 안내하였다. 비어 있지 않으면 초기화를 거부하므로 현재 데이터에서 아래 쓰기 명령을 재실행하지 않는다.

```sh
# Mac, 저장소 루트: 최초 빈 DB에서 이번에 실행한 명령
node tests/cloud-browser.mjs --seed-empty
# 이후 화면·읽기 전용 확인
node tests/cloud-browser.mjs
```

초기 데이터 생성은 관리자 모드·초기화 확인 대화상자를 통한 실제 UI로 수행하였다. 이 지급은 이후 결제의 잔액 보존 검증 구간에서 분리한다. 아래 모든 결제·일괄 요청도 실제 UI를 통해 발행하였고, 실패 시 자동 POST 재시도는 하지 않았다. 각 시험의 목표는 스크립트의 사전 assertion으로 정의하였다.

| 시험 | 실제 결과 |
| --- | --- |
| 정상 단건 1000원 | SUCCEEDED, 응답 요청 ID·저장된 시도·처리 서버 연결 일치 |
| 같은 결제 재요청 | 금액 입력을 777원으로 바꾸어도 원 키·내용 유지, 추가 차감 없음 |
| 차감 후 오류 100원 | ROLLED_BACK·CONFIRMED, transfer 없음, 잔액 유지, T2 롤백·T3 별도 기록 화면 확인 |
| 잔액 부족 100000원 | REJECTED, 시스템 실패와 구분 |
| 정상 20건·동시 5·100원 | 성공 20건, POST 응답 app-01 10건 / app-02 10건 |
| 같은 키 20회·동시 5 | 성공한 고유 결제 1건, 금액 이동 1건, 처리 시도 20개 |
| 차감 후 오류 20건·동시 5 | ROLLED_BACK 20건 증가, 잔액 변화 없음 |
| 선택한 일괄 행 → 흐름도 | 해당 응답의 attemptId와 저장 시도 연결 일치 |
| 화면 | 1440×1000·1280×900·390×844 가로 넘침 없음, 수정 후 Runtime 예외 0건 |

[브라우저 결과](../evidence/functional/cloud-browser-20261202T152716Z.json)의 13개 묶음 검사가 통과하였다. [롤백 흐름 캡처](../evidence/functional/cloud-rollback-flow-20261202T152716Z.png), [데스크톱](../evidence/functional/cloud-dashboard-1440-20261202T152716Z.png), [1280 화면](../evidence/functional/cloud-dashboard-1280-20261202T152716Z.png), [모바일](../evidence/functional/cloud-dashboard-390-20261202T152716Z.png)을 직접 확인하였다. 최종 상태는 다음과 같다.

| 구분 | 보존한 실제 값 |
| --- | --- |
| 고유 결제 | 44건 = 성공 22·거부 1·롤백 21, PROCESSING/FAILED 0 |
| 결제 API 요청·처리 시도 | 64회, 운영 확정 0회 |
| 커밋된 금액 이동 | 22건 |
| 잔액 | 구매자 96900원 + 가맹점 3100원 = 100000원 |
| 정합성 | validation.valid=true, 잔액·원장 불일치 0, 성공·transfer 불일치 0 |

중복 시험 중 202/IN_PROGRESS 응답은 미확정으로 유지한 뒤 UI의 같은 키 GET으로 확인하였다. GET은 최초 POST 관측·시도 수를 덮어쓰거나 추가하지 않았다. 최종 시도 outcome에는 REPLAYED 16회·IN_PROGRESS 4회가 남지만 현재 PROCESSING 결제나 미완료 시도는 0건이다.

### Nginx·브라우저·직접 SQL 교차 대조

서버의 Nginx JSON 로그에서 결제 POST의 requestId·upstream·instance·status를 추출하고 브라우저의 응답 헤더와 대조하였다. 원본 로그의 실제 IP는 비공개 실행 기록에만 보존한다. 로그 조회 명령은 다음과 같다.

```sh
# web-01, WEB_DEPLOYED_AT은 수정 이미지 배포 UTC 시각
sudo -n docker logs --since "$WEB_DEPLOYED_AT" payment-lab-web
# db-01, 직접 SQL을 표준 입력으로 전달
sudo -n docker exec --user postgres -i payment-lab-db \
  psql -X -At -U postgres -d payment_lab_test -v ON_ERROR_STOP=1
```

SQL에서는 전체 잔액·음수 잔액·지갑 원장 기대값·성공 상태와 금액 이동 일치·중복 키의 금액 이동 1건을 조회하였다. 결제 요청 64개의 requestId와 payment_attempts.request_id·instance_id가 전부 일치하였다. 전체 POST 응답 분포는 app-01 31회 / app-02 33회다. 각 일괄 20회의 10/10 분포와 단건을 합한 전체 분포를 구분한다.

[서버 교차 검증](../evidence/functional/cloud-web-verification-20261202T152915Z.json)은 개별 로그 64건 대조를 포함한 74개 검사가 통과하였다. 이 수를 독립 기능 74개나 서비스 처리량으로 해석하지 않는다. 이전 웹 컨테이너가 중지 상태로 보존된 것도 확인하였다.

8절 작업 종료 당시 UI의 진입 경로는 보수적으로 ‘진입 프록시 미확인’을 표시하였다. Nginx 응답 헤더·로그는 외부 검증에서 확인했지만 UI 연결은 9절에서 추가하였다. VM 중단·실패한 upstream 재시도·장시간 부하·SLO·백업 복구/RPO/RTO는 이번 시험 범위가 아니다. 다음 단계는 목표를 정의한 S1/S2·k6·백업 복구와 전체 인프라 재생성 검증이다.

## 9. 진입 프록시 관측과 카드 개선

2026-12-03 KST에 고정 ‘미확인’ 문구를 실제 응답 헤더 기반 표시로 변경하였다. [HTTP 수집기](../app/front/src/api/client.ts)가 `X-Lab-Entry-Proxy`의 정확한 `nginx` 값만 관측으로 인정한다. [흐름 카드](../app/front/src/components/BalanceComparison.tsx)는 선택 POST의 Nginx 경유와 최종 응답 앱 서버를 표시하고, 긴 설명은 접힌 관측 범위 도움말로 옮겼다. 카드 높이는 내용에 맞춘다. 백엔드·DB·Nginx 라우팅 규칙과 기존 API DTO는 변경하지 않았다.

### 실제 실행 명령

Mac의 저장소 루트에서 프론트 테스트·타입 검사·빌드 후 웹 이미지만 다시 생성하였다.

```sh
npm --prefix app/front test
npm --prefix app/front run build
docker build --platform linux/amd64 -f app/front/Dockerfile \
  --build-arg VITE_ENABLE_TEST_ACTIONS=true -t payment-lab-web:local .
docker save -o .tools/images/payment-lab-web-entry-proxy.tar payment-lab-web:local
```

엄격한 호스트 키 확인과 기존 전용 SSH 키로 파일을 전송하고 양쪽 SHA-256을 대조하였다. web-01에서 다음 명령을 실행하였다. `PREVIOUS_WEB_CONTAINER`는 실제 배포 기록의 보존 컨테이너명이다. 기존 컨테이너는 중지·이름 변경하여 보존하고 앱·DB 컨테이너는 교체하지 않았다. 배포·Nginx 검사·API 확인이 실패하면 새 컨테이너를 중지·별도 이름으로 보존하고 이전 컨테이너를 원래 이름으로 복원·시작하도록 실행하였다.

```sh
sudo -n docker load -i /home/ubuntu/payment-lab-web-entry-proxy.tar
sudo -n docker stop --time 5 payment-lab-web
sudo -n docker rename payment-lab-web "$PREVIOUS_WEB_CONTAINER"
sudo -n bash /opt/payment-lab/deploy-web.sh /etc/payment-lab/web.env
sudo -n docker exec payment-lab-web nginx -t
```

[배포 증빙](../evidence/functional/entry-proxy-deployment-20261202T160549Z.json)에 이미지 ID·파일 해시·이전 컨테이너 이름을 기록하였다. 웹 서비스가 200과 프록시 헤더를 반환하고 DB 검증 결과가 유효한 것도 확인하였다.

### 실제 검증과 한계

```sh
# 기본 실행은 조회 전용이다. 아래 옵션만 기존 성공 결제 재요청 1회를 실행한다.
node tests/cloud-browser.mjs --entry-proxy-check
```

[브라우저 검증](../evidence/functional/cloud-browser-20261202T160633Z.json)의 8개 묶음 검사가 통과하였다. 기존 성공 결제를 한 번 재요청하고, Nginx 경유·실제 응답 앱 서버가 표시되며 도움말이 닫힌 상태인지 확인하였다. 재요청 전후 지갑·결제 상태별 건수·기존 금액 이동은 동일하고 처리 시도만 1회 증가하였다. 해당 시도는 REPLAYED이며, 초기화나 새 결제는 수행하지 않았다. 1440·390 화면에 가로 넘침이 없고 [데스크톱](../evidence/functional/cloud-entry-proxy-1440-20261202T160633Z.png)·[모바일](../evidence/functional/cloud-entry-proxy-390-20261202T160633Z.png) 캡처를 직접 확인하였다. 새로고침 후 POST 관측이 없는 과거 결제에 경유 정보를 붙이지 않는 것도 확인하였다.

프론트 회귀 테스트 38개·타입 검사·프로덕션 빌드가 통과하였다. 헤더 누락·알 수 없는 값·502 응답·연결 오류가 직전 요청의 경유 정보를 물려받지 않는 경우를 포함한다. 첫 브라우저 검증은 검증 스크립트가 화면 모델의 `experiment`를 실제 DTO에 적용하여 기존 성공 결제를 찾지 못하고 중단되었다. POST는 0회였으며 실제 DTO의 `faultMode`로 수정한 뒤 통과하였다. [실패 기록](../evidence/functional/cloud-browser-failed-20261202T160559Z.json)을 보존하였다.

web-01의 `docker logs --since`와 db-01의 `docker exec --user postgres -i payment-lab-db psql -X -At -U postgres -d payment_lab_test -v ON_ERROR_STOP=1`로 읽기 전용 교차 대조도 수행하였다. [대조 결과](../evidence/functional/entry-proxy-verification-20261202T160633Z.json)에서 이번 POST의 Nginx requestId·upstream·instance·status가 브라우저 응답과 일치하고 DB 시도 outcome=REPLAYED·instance도 일치하였다. 음수 잔액·지갑 원장 불일치·성공과 금액 이동 불일치는 모두 0건이다. 새 웹 이미지 실행·256MiB 제한·host network·이전 웹 컨테이너 중지 보존도 확인하였다.

경유 확인은 선택 HTTP 응답의 헤더를 근거로 한다. 프록시 내부 접속 실패·재시도·내부 처리 시간의 UI 수집은 추가하지 않았다. 오래된 sessionStorage 기록에 새 필드가 없으면 경유 정보 없음으로 표시한다. 기존 8절의 44건·64회 수치는 당시 스냅샷이며 이후 사용자 수동 시험과 이번 재요청으로 누적 데이터가 달라질 수 있다.

## 10. 백업·격리 복구와 실제 측정

사용자가 백업·복구 진행과 명령·결과 기록을 요청하여 [전용 실행 기록](./DB-BACKUP-RESTORE.md)을 작성하였다. [백업 스크립트](../scripts/backup-db.sh)·[복원 스크립트](../scripts/restore-db.sh)·[공통 구현](../scripts/db-recovery.py)과 [Mac 실행 도구](../tests/backup-restore.py)로 재현한다. 실제 실행은 `python3 tests/backup-restore.py`, 실패 원인 수정 후 추가 원본 결제 없이 `python3 tests/backup-restore.py --resume 20261202T173435Z`였다. 서버 명령과 버전별 설치 경로, 선택 이유, 파일 권한, 타임라인은 전용 문서에 모두 기록하였다.

[원본 JSON 증빙](../evidence/backup-restore/drill-20261202T173435Z.json)에서 동일 스냅샷 백업 32,522바이트·Mac 사본과 반환 파일의 SHA-256 일치, 5개 테이블의 전체 행·제약·인덱스·권한 비교, 부정 입력 4건 거부, 복구 앱 readiness와 새 1원 정상 결제 성공을 확인하였다. 원본 DB에는 백업 전후의 1원 결제 두 건만 추가하고 삭제·중단하지 않았다. 원본 총잔액 100,000원과 정합성 유지, 앱 두 대 실행 상태 유지, 임시 DB·앱 중지와 볼륨 보존을 확인하였다.

실측 RPO는 커밋 시각의 관측 범위를 고려하여 약 4.481~4.949초다. 복원본에는 백업 후의 가상 1원 결제 1건이 없으며 원본에는 보존되어 있다. RTO는 첫 실패와 표현 차이 분석·수정 시간까지 포함하여 약 549.471초다. PostgreSQL이 동등한 배열 형변환을 다르게 출력하여 첫 문자열 비교가 중단된 사실과 실제 제약 거부 검사로 보완한 과정도 기록하였다. SQL 복원 0.324초만을 전체 RTO로 사용하지 않는다.

이번 결과는 같은 VM의 격리 논리 복구 연습에 한정한다. 실제 서비스 중단·VM 재생성·정기 백업 보장까지 완료한 것으로 기록하지 않는다. 다음은 S1/S2·k6·SLI/SLO·인프라 전체 재생성과 최종 보고서다.

## 11. S1 앱 VM 한 대 중단·복구

사용자 요청으로 app-01 VM stop/start를 실제 수행하였다. [시나리오 기록](../scenarios/S1-app-failure/README.md)에 시험 전 목표·150초 조건·장애 대상·복구 절차, 조치 전후 2회씩의 수치, 분·초 타임라인·설정 변경·Terraform 조치·포스트모템을 기록하였다. [요약 증빙](../evidence/S1-app-failure/summary.json)과 각 회차 HTTP·probe·Nginx·자원·events JSON을 보존한다.

Mac에서 실행한 핵심 명령은 다음과 같다. 가상 결제는 신규 키 1원이며 초기화 없이 보존하였다. 기본 전원 도구는 조회만 수행하고 `--execute`가 있는 실험 도구만 VM을 조작한다.

```sh
python3 scripts/cloudstack-power.py
python3 -m unittest discover -s tests -p test_s1_safety.py
python3 tests/s1-app-failure.py --phase before --execute
# 조치: Nginx 연결 제한 2s→1s, 추적 로그 추가, 웹 이미지만 회차 사이 교체
python3 tests/s1-app-failure.py --phase after --execute
```

VM을 중단할 때 SSH의 shutdown 명령이나 Docker stop으로 대체하지 않았다. [전원 도구](../scripts/cloudstack-power.py)가 지원 API를 조회하고 Terraform state·인벤토리·API의 현재 app-01 ID와 이름을 확인한 후 stopVirtualMachine/startVirtualMachine을 호출하였다. 비동기 작업 결과와 실제 Stopped/Running을 확인하고, 알 수 없는 결과에 변이 요청을 자동 재제출하지 않는다. web·app-02·DB의 전원은 조작하지 않았다. 실행이 끊기면 `python3 scripts/cloudstack-power.py --recover-only`로 먼저 상태를 조회하고 명시적인 시작 전용 복구를 사용한다.

회차당 750건의 정상 워크로드와 150건의 별도 readiness probe를 발행하였다. 총 일반 요청 3000/3000·결제 확정 300/300 성공, 시스템 오류 0, 생성 누락 0이다. 중단 요청부터 app-02의 연속 정상 probe 10회까지 9.926~10.949초, 시작 요청부터 app-01 응답 재편입까지 49.909~55.937초였다. 이는 그 시간 동안 서비스가 실패했다는 뜻이 아니다. Nginx 내부의 실패 upstream 시도는 최종 성공 응답과 구분하여 기록하였다.

원인 관측은 `504,200` upstream 상태와 약 2초의 첫 접속 대기였다. 연결 제한을 1초로 줄이고 같은 조건으로 반복하였다. 일반 요청 최대 지연은 전 2106.9ms·후 1070.9ms였고, 전체 지연 지표가 모두 좋아졌다고 주장하지 않는다. 설정 의미·웹 교체 명령·보존 컨테이너·해시는 시나리오 문서와 [배포 증빙](../evidence/S1-app-failure/nginx-change-20261202T180552Z.json)에 기록하였다. POST의 non_idempotent 재시도는 추가하지 않았다.

Terraform에는 `lifecycle.prevent_destroy=true`를 추가하고 fmt·validate·TFLint를 통과하였다. 읽기 전용 파괴 계획은 네 VM 모두 보호 오류로 거부되었고 최종 일반 plan은 No changes였다. apply/destroy는 실행하지 않았다. 향후 전체 재생성 전에는 최신 백업과 삭제·보존 범위, 보호 변경을 명시한 plan 검토가 필요하다.

Nginx·HTTP requestId/status/instance 3600건과 실제 DB의 결제 300개·시도·각 transfer 1건을 교차 검증하였다. API로 Stopped를 확인한 구간의 일반 요청은 회차별 271·266·271·266건 모두 app-02가 응답하였다. 최종 지갑 2·결제 347(성공 324·거부 1·롤백 22)·금액 이동 324·시도 370, 구매자 85598원·가맹점 14402원으로 총잔액 100000원을 유지하였다. 음수 잔액·원장/성공 불일치·미완료 기록은 0이다. 네 VM Running·두 앱의 Nginx readiness 복귀·이전 웹 컨테이너 중지 보존을 확인하였다.

범위는 앱 VM 한 대 정상 종료와 짧은 합성 워크로드다. 강제 전원 차단, 웹/DB 장애, 월간 가용성, 50 RPS와 k6는 검증하지 않았다. 다음은 S2 부하·병목 분석, 전체 재생성·최종 보고서다.


## 12. k6 부하와 S2 조회 비용 조치

2026-12-03 KST 작업이다. [S2 시나리오](../scenarios/S2-traffic-growth/README.md)와 [시험 재현](../tests/README.md)에 목표·조건·원본·실패 회차·포스트모템을 모은다. 최초 기준은 5/50 RPS, 조회90%/고유 키 정상결제10%, 1원, 준비30초·drain5초·측정180초, 전후 각2회다. 측정 중 데이터를 초기화하지 않는다.

### Mac에서 실제 실행한 명령

공식 k6 1.8.3 ARM64 ZIP과 체크섬을 먼저 대조하고, 같은 바이너리를 [공개 설치 도우미](../scripts/install-k6.py)로 다시 확인하였다. k6 Cloud·추가 JS 라이브러리는 사용하지 않았다. 설치·시험 명령은 저장소 루트에서 실행하였다.

```bash
python3 scripts/install-k6.py --install
python3 tests/s2-load.py --phase before --rate 5 --execute
python3 tests/s2-load.py --phase before --rate 50 --execute
```

[부하 드라이버](../tests/s2-load.py)는 private inventory의 실제 주소를 환경변수로만 전달하여 `k6 run --quiet --no-color --console-output PRIVATE_LOG --out json=PRIVATE_METRICS tests/k6/mixed.js`를 호출하였다. 원본 공개 사본에서는 인프라 주소/ID를 역할명으로 치환한다. 원본 타임스탬프는 UTC다. 별도로 `python3 tests/s2-driver-monitor.py --seconds 2100`과 재시험 때 `--seconds 600`으로 Mac k6 CPU/RSS·host load·경로 ICMP를 관측하였다. k6 실행 수명에만 `caffeinate -i -w K6_PID`를 붙여 idle sleep을 막았다.

조회 비용 후보의 회귀 검증은 Mac의 백엔드 경로에서 `bash scripts/test-postgres.sh`로 실행하였다. 원본 개발 DB·클라우드 DB와 분리한 임시 PostgreSQL18.4에서 22개 통합 테스트가 통과하였다. [JUnit·환경 증빙](../evidence/S2-traffic-growth/backend-verification.json)을 보존하였다. 3개 추가 시험은 빈/혼합/처리 중 데이터와 원장·금액 변조·결과 기록 누락·역할 변경을 기존 독립 검증과 대조한다.

```bash
docker build --platform linux/amd64 -f app/back/Dockerfile -t payment-lab-back:s2 .
docker save -o .tools/images/payment-lab-back-s2.tar payment-lab-back:s2
python3 scripts/rollout-app.py --archive .tools/images/payment-lab-back-s2.tar --image sha256:0951adef88b7916ec07548f14c1f4010aa82c2dc6147f570b26feb588abf3701 --expected-old-image sha256:fe909ce696d6b4600a0a225eedd068ba8bcfd7015e15a1cdf827fb5631c72d44 --execute
python3 tests/s2-load.py --phase after --rate 5 --execute
python3 tests/s2-load.py --phase after --rate 50 --execute
```

마지막 50 RPS 명령의 최초 시도는 경로 단절로 중단되어 원본을 별도 보존한 뒤 같은 명령으로 두 회차 전체를 재실행하였다. [중단 기록](../evidence/S2-traffic-growth/interruption.json)에 실패 지표와 늦은 GET 조회를 남겼으며 실패를 성공 회차로 바꾸지 않았다. POST를 재전송하거나 테스트 데이터를 초기화하지 않았다.

### 서버에서 실행한 프로그램과 보존 범위

[순차 배포 도우미](../scripts/rollout-app.py)는 같은 파일을 SCP·SHA-256 대조 후 각 앱 VM의 `docker load -i`로 읽었다. 새 이미지를 loopback 18081의 별도 후보 컨테이너로 먼저 실행하여 readiness와 대시보드/독립 validation을 비교하고 후보를 중지하였다. 이어 기존 `payment-lab-app`을 `docker stop --time 15`·`docker rename`으로 보존하고 새 이미지에 `payment-lab-back:local` 태그를 붙인 뒤 기존 배포 스크립트를 호출하였다. app-01 완료 후 app-02로 진행하였다.

원격 실행은 기존 root600 `/etc/payment-lab/app.env`, migrations=false, 풀10, host network, read-only·tmpfs·cap-drop·1400MiB 제한을 유지하였다. 이전 컨테이너 `payment-lab-app-before-s2-20261203t045915z`와 중지한 후보 `payment-lab-app-s2-check-20261203t045915z`는 각 앱 VM에 보존하였다. 서비스 데이터·스키마·DB 권한·웹 이미지·VM 사양은 바꾸지 않았다. [배포 증빙](../evidence/S2-traffic-growth/app-rollout-20261203T045915Z.json)의 전후 전체 행 해시 동일성을 확인하였다.

[VM 샘플러](../tests/s2-monitor.py)는 `sudo -n python3 -`로 실행하고 3초마다 `docker stats --no-stream --format` 및 PG 컨테이너의 postgres 로컬 `psql -XqAt`로 pg_stat_activity를 읽었다. Nginx는 `docker logs --since TRIAL_START payment-lab-web`에서 probeId·requestId·upstream·상태·시간을 수집하였다. Docker/SSH 출력의 설정 원본은 공개하지 않았다.

### 선택 이유와 측정 한계

기존 대시보드는 11개 SQL과 전체 payment/transfer의 Java 객체 매핑을 수행하였다. [새 집계](../app/back/src/main/java/com/example/paymentlab/DashboardQuery.java)는 한 SQL·같은 스냅샷에서 응답을 만들고 기존 독립 검증을 유지한다. 결제 실행·사전 불변 조건 검사·DB 고유 제약·잠금 순서·트랜잭션 경계는 변경하지 않았다. 캐시는 적용하지 않았다.

변경 전 단독 EXPLAIN ANALYZE의 후보 집계 median은 16.718ms이며 기존 개별 SQL 시간과 직접 같은 총비용이 아니다. 왕복·Java 매핑을 줄이는 대신 DB 집계 비용이 늘 수 있으므로 HTTP/Nginx와 DB CPU를 함께 비교한다. [쿼리 원본 계획](../evidence/S2-traffic-growth/before-query-diagnostics.json)을 보존한다. 데이터 누적·JIT·DB 버퍼·VPN 편차가 있고, Linux 이미지의 로컬 Docker 빌드가 변경 전 50 RPS 일부와 겹친다. Mac 관측은 최초 기본 부하 일부를 제외한 샘플이며 정확한 네트워크 원인을 특정하지 못한다.

변경 전 5 RPS의 DB sampler 괄호 누락으로 해당 연결·잠금 샘플은 미측정이다. 50 RPS 전에 실제 SQL/SSH 경로를 확인해 수정하였다. 중단 회차의 저장 순서 오류와 보완도 원본·AI 기록에 남겼다. 앱 풀 대기는 계측하지 않아 DB 연결 수로 대체하지 않는다.

실제 CloudStack·Terraform state 대상과 앱 풀을 조회해 [규모 확인](../evidence/S2-traffic-growth/capacity-verification.json)을 기록하였다. VM4대·5vCPU·10GiB·루트80GiB, 앱당 풀10·DB max_connections40을 유지하였다. S2에서 실제 Terraform 자원 변경·apply·destroy·VM 증설을 수행하지 않았다. S1의 삭제 보호는 유지한다. 아래 S2 사양 입력 분리와 대안 plan을 IaC 변경으로 별도 기록하고 앱 코드 조치를 인프라 확장 효과로 설명하지 않는다.

최종 교차 검증에서 완료 회차 측정 39,607/39,607건·결제 3,967/3,967건과 생성 누락0을 확인하였다. 준비 구간 포함 46,212건·신규 결제4,632건이며 별도 중단 회차의 실제 커밋255건을 더해 4,887원을 이동하였다. 전체 잔액100000원과 정합성을 유지하였다. 최종 payments5234·transfers5211·attempts5257는 이 단계의 스냅샷이다.

| 조건 | 측정 요청 / 성공 | 확정 결제 | 실제 RPS / TPS | 조회 p50 / p95 / p99 ms | 결제 p95 ms |
| --- | --- | --- | --- | --- | --- |
| 변경 전 5 RPS | 1,801 / 1,801 | 181 / 181 | 5.003 / 0.503 | 50.0 / 204.1 / 780.4 | 201.0 |
| 변경 전 50 RPS | 18,002 / 18,002 | 1,802 / 1,802 | 50.006 / 5.006 | 54.0 / 135.0 / 452.0 | 169.0 |
| 변경 후 5 RPS | 1,802 / 1,802 | 182 / 182 | 5.006 / 0.506 | 39.0 / 74.1 / 224.6 | 136.9 |
| 변경 후 50 RPS | 18,002 / 18,002 | 1,802 / 1,802 | 50.006 / 5.006 | 40.0 / 110.0 / 210.0 | 166.8 |

50 RPS의 Nginx 조회 p95는48→38ms지만 결제 내부 p95는80→88ms, DB CPU median은46.83→82.76%로 증가하였다. 앱 CPU 샘플은 감소하였다. 데이터 누적·JIT·VPN 편차가 있으므로 전체 성능 향상이나 인과 개선률을 단정하지 않는다. [최종 summary](../evidence/S2-traffic-growth/summary.json)에 요청·Nginx·k6·DB 교차 검증과 원본 지표를 보존하였다. `python3 tests/s2-analyze.py`로 재현하고 `python3 tests/s2-pack.py --compress`로 원본 byte/hash 복원 일치를 확인한 무손실 gzip 보관을 수행하였다. 중단/계측 실패는 위와 같이 별도 보존하였다.

### S2 Terraform 사양 선택과 대안 계획

기존 안내서 경로의 파일명이 달라 현재 [안내서](</Users/junho/Desktop/3학년/인프라설계및구축/인프라 기말 과제/기말과제_안내서.pdf>)를 찾아 4·5쪽 텍스트와 4쪽 렌더링을 다시 확인하였다. 시나리오별 Terraform 변경 내역 포함 요구에 대응하여 [변수](../terraform/variables.tf)·[연결](../terraform/main.tf)·[예시](../terraform/terraform.tfvars.example)에 앱 Small/Medium 선택을 분리하고 기본값 Small을 유지하였다. 실제 조회한 기존 data source만 사용한다.

저장소 루트에서 다음을 실행하였다. 모든 계획은 읽기 전용이며 apply하지 않았다.

```bash
terraform -chdir=terraform fmt main.tf variables.tf
python3 scripts/terraform-readonly.py fmt
python3 scripts/terraform-readonly.py validate
python3 scripts/terraform-readonly.py plan
python3 scripts/terraform-readonly.py plan-s2-app-scale
```

기본 [Small plan](../evidence/terraform/plan-20261203T065009Z.txt)은 No changes, 대안 [Medium plan](../evidence/terraform/plan-s2-app-scale-20261203T065009Z.txt)은 앱 두 대의 계획상 in-place update인 0 add/2 change/0 destroy였다. [fmt](../evidence/terraform/fmt-20261203T065007Z.txt)·[validate](../evidence/terraform/validate-20261203T065008Z.txt)·[TFLint](../evidence/security/tflint-s2.json)는 모두 통과하였다. TFLint는 기존 고정 digest 이미지·linux/amd64·읽기 전용 Terraform mount·`--network none`으로 실행하였다.

[IaC 계획 요약](../evidence/S2-traffic-growth/terraform-capacity-plans.json)에 현재 5vCPU/10GiB와 적용하지 않은 대안 7vCPU/14GiB를 구분하였다. 현재 50 RPS 목표와 앱 CPU 샘플을 근거로 Small을 채택하였다. 대안 적용 전 최신 쿼터·비용·VM 중단 가능성·메모리 제한·DB 영향과 새 plan 검토가 필요하다. 계획상 in-place를 실제 무중단 확대 검증으로 해석하지 않으며 현재 VM 자원은 그대로다.

## 13. 전체 재생성 준비 — 원본 유지, 실제 삭제 미실행

2026-12-03 KST에 [준비 도구](../scripts/prepare-rebuild.py)를 `--backup-and-verify`로 실행하였다. 실제 VM 네 대와 원래 VM 다섯 대·할당량을 조회하고, 최신 배포 이미지 SHA와 state·실행 설정을 비공개로 보존하였다. 원본에 marker 결제를 만들지 않는 `--verify-snapshot` 모드를 추가하였다. DB VM에서는 새로운 시험 경로에 다음을 실행하고, Mac으로 내린 덤프를 다른 경로로 되돌려 실제 복원하였다. 아래 `RUN`은 실행별 고유 경로 자리표시자다.

```bash
sudo bash /opt/payment-lab/rebuild-RUN/backup-db.sh \
  --output /var/backups/payment-lab/rebuild-RUN/backup
sudo bash /opt/payment-lab/rebuild-RUN/restore-db.sh \
  --archive /home/ubuntu/payment-lab-rebuild-RUN/restore-from-mac.dump \
  --manifest /home/ubuntu/payment-lab-rebuild-RUN/restore-from-mac.manifest.json \
  --output /var/backups/payment-lab/rebuild-RUN/verification \
  --run-id RUN --backend-image CURRENT_S2_IMMUTABLE_IMAGE_ID --verify-snapshot
```

실행 경로·시각·버전·해시는 [증빙](../evidence/terraform/rebuild-preparation-20261203T070737Z.json)에 보관하였다. 16:08 KST snapshot은 1,408,545bytes이며 결제5,234·거래5,211·시도5,257·총잔액100,000원이다. Mac SHA 확인, 같은 snapshot의 행 해시·스키마·권한 비교, 별도 DB의 정상 1원 결제, 원본 불변·임시 컨테이너 중지를 확인하였다.

새 VM의 빈 DB에 복원하는 [별도 도구](../scripts/restore-empty-db.py)도 추가하였다. 같은 VM의 독립 PostgreSQL 25432에서 `pg_restore --single-transaction --exit-on-error --dbname payment_lab_test`를 실행하여 snapshot 일치와 재복원 거부를 확인하였다. [실측 1.988초](../evidence/terraform/rebuild-primary-rehearsal-20261203T071439Z.json)는 SQL 복원·대조 범위이며 실제 VM RTO가 아니다. 데이터가 있는 원본에는 이 명령을 실행하지 않았다.

Mac에서 `python3 scripts/plan-rebuild.py`를 실행하여 복사 설정·state의 [4 destroy](../evidence/terraform/rebuild-review-destroy-20261203T071248Z.txt)와 빈 상태의 [4 create](../evidence/terraform/rebuild-review-create-20261203T071248Z.txt)를 만들었다. 실제 삭제 방지·state는 그대로다. 이 복사본 plan은 적용용이 아니다. 실제 구성의 [최종 plan](../evidence/terraform/plan-20261203T072201Z.txt)은 No changes였다.

API의 기본 스토리지 여유40GiB와 새 ROOT80GiB를 비교하여 과제 네 ROOT의 영구 회수 범위를 별도 명시하였다. [회수 도구](../scripts/cleanup-rebuild-vm.py)의 `--execute` 없는 DB 조회에서 Running·state 관리 중·ROOT 한 개를 확인하였고 변경 API는 호출하지 않았다. 원래 다섯 VM과 공용 네트워크는 보존 대상이다. 실제 expunge는 미실행이다.

최초 API 목록의 `pagesize`에 `page`를 누락하여 HTTP431이 발생하였다. 실패2회 영수증을 남기고 `page=1`과 페이지 완전성 검사를 추가하여 성공하였다. 비밀값을 출력하지 않고 오류 본문은 비공개로 보관하였다. [재생성 절차](./INFRA-REBUILD.md)에 명령·보존 경계·새 IP/호스트 키/방화벽·Flyway 실행 순서·측정 기준을 기록하였다. 로컬 복구 보호4개와 재생성 보호4개 검사를 통과하였다. 실제 삭제·디스크 회수·신규 VM 전체 복구는 별도 plan 확인 뒤 진행한다.


## 14. 실제 전체 재생성 완료

실제 Terraform VM 4대 삭제·ROOT 디스크 회수·동일 사양 4대 재생성·새 DB 복원·동일 최신 앱/웹 배포·정상/재요청/롤백을 완료하였다. 원래 VM 5대·다른 디스크·Shared Network를 보존하였다. 복원 당시 결제5,234·거래5,211·시도5,257의 전체 해시·스키마·권한이 일치하였다. 시험 후 결제5,236·거래5,212·시도5,260, 총잔액100,000원이다. [재생성 기록](./INFRA-REBUILD.md) 6절에 실제 명령·설정 변경·UTC 단계표·복구 측정·오류 조치를 기록하였다. [최종 증빙](../evidence/terraform/rebuild-complete-20261203T075350Z.json)에서 기존 다섯 VM·그 외 디스크 보존, 네 새 ID, 원래 네 VM/ROOT 부재, 같은 네트워크·사양·이미지·새 IP 설정, root0600 env·정확한 UFW 규칙·서비스 응답·시크릿 제외를 확인하였다.

변경 요청 차단부터 검증 완료까지 1469.826초, 삭제 제출부터 검증된 복구까지 1381.971초였다. 승인 대기·도구 준비·태그 오류 수정까지 포함한 보수적 전체 시간이다. 연속 HTTP 장애 측정이나 기존 논리 복원 RTO로 해석하지 않는다. 통제된 cutoff에서 확정 결제 유실0건이며 무통제 장애 RPO/정기 백업 보장은 아니다. 첫 앱 배포의 s2/local 태그 가정을 수정한 실패 기록을 보존하였다. 소스·인프라·이미지를 Git에 커밋/푸시한 작업은 별도로 하지 않았다.

## 15. 정기 백업과 실제 예약본 복원

DB VM의 메모리 약3.27GiB·디스크 약15.4GiB 여유, PostgreSQL healthy·기존 unit/예약 경로 부재를 확인한 뒤 [예약 설치](../scripts/install-backup-schedule.py)를 수행하였다. 보관 범위는 새 scheduled 경로의 이번 작업 소유 성공본30개로 한정하여 기존 수동·재생성·실패·손상·외부 파일을 보존하였다. 2분 calendar·마지막 성공본 나이300초 점검·root0700/0600·원본 처리 중 snapshot 거부·실패 로그·상호 배제와 timeout을 적용하였다.

Mac 저장소 루트에서 다음을 실행하였다. 설치는 기존 unit을 덮어쓰지 않는다.

```bash
python3 -m unittest discover -s tests -p test_scheduled_backup.py
python3 scripts/install-backup-schedule.py --execute
python3 tests/verify-backup-schedule.py --restore-check
python3 -m unittest discover -s tests -p 'test_*.py'
```

DB VM에서는 버전별 스크립트와 [service](../config/systemd/payment-lab-backup.service.template)·[timer](../config/systemd/payment-lab-backup.timer)를 전송하고 SHA를 확인한 뒤 다음을 실행하였다. service 수동 start는 하지 않았다.

```bash
sudo systemd-analyze verify /etc/systemd/system/payment-lab-backup.service /etc/systemd/system/payment-lab-backup.timer
sudo systemctl daemon-reload
sudo systemctl enable --now payment-lab-backup.timer
```

[설치 증빙](../evidence/backup-restore/scheduled-install-20261203T081419Z.json)과 [실제 예약/복원 증빙](../evidence/backup-restore/scheduled-verification-20261203T081629Z.json)에 UTC08:16/08:18의 다른 invocation 두 번·119.992926초 간격·정상 종료를 남겼다. 두 번째1,409,505bytes 덤프를 Mac에 받아 SHA 확인 후 다른 파일명으로 반환하였다. 별도 loopback PostgreSQL과 동일 앱에서 전체 snapshot·스키마·권한·제약 거부·1원 정상 결제를 검증하였다. SQL 복원0.955226초·격리 환경 시작부터 검증12.676629초이며 VM 복구 RTO가 아니다. 원본은 결제5,236·거래5,212·시도5,260·총잔액100,000원으로 불변이고 임시 컨테이너는 중지·파일/볼륨은 보존하였다.

로컬 보호 검사25개가 통과하였다. 순환 보관 경계는 임시 디렉터리의31개 성공본으로 검증했으며 실제 DB VM에서 인위적인31개 생성/삭제는 수행하지 않았다. 상세 정책·점검 명령·측정/미측정 경계는 [정기 백업 기록](./SCHEDULED-BACKUP.md)을 따른다. VM 타이머는 Mac/VPN과 독립적이나 Mac 사본은 이번 시점의 수동 외부 보관이다. 외부 사본 자동화·장기/지속부하/재부팅 시험은 미완료다.

## 16. 비용 산정 — 자원 변경 없는 읽기 전용 확인

2026-12-03 KST에 현재 네 VM을 Terraform state와 대조하고 CloudStack `listApis`, `listServiceOfferings`, `listVirtualMachines`, `listVolumes`만 호출하였다. 5vCPU·10GiB·80GiB 및 Running을 확인하였다. 가격 필드·계정에 보이는 단가 API는 확인되지 않아 실제 청구액·지원 정책을 미확정으로 남겼다. 서버에 설치·재시작·정지·삭제 명령을 보내지 않았다.

Mac에서 Python `urllib.request`로 AWS 공식 EC2/DataTransfer 서울 CSV와 요금 페이지를 조회하였다. SKU·Linux/Shared/Used·가격 구간을 확인하고 [단가 스냅샷](../evidence/cost/aws-prices.json)을 작성하였다. 처음 정적 가격 응답의 gzip을 UTF-8로 바로 읽어 실패한 뒤 magic bytes를 확인하여 압축을 해제하였다. EBS 정적 URL 추정은404였으므로 공식 Bulk CSV로 전환하였다. CSV 사용량 필드의 대소문자 가정 때문에 0행이 추출된 경우 실제 header `usageType`을 확인해 다시 추출하고 정확히 한 gp3·첫 송신 구간인지 확인하였다. 추출0행을 단가0으로 사용하지 않았다.

저장소 루트에서 다음 명령을 실행하였다. 계산은 저장된 단가를 사용하며 네트워크 호출이나 인프라 조작이 없다.

```bash
python3 scripts/estimate-cost.py
python3 scripts/estimate-cost.py --egress-gb 500
python3 scripts/estimate-cost.py --free-egress-gb 0
python3 scripts/estimate-cost.py --app-size medium
python3 scripts/estimate-cost.py --compute-hours 48 --storage-hours 48 --ipv4-hours 48
python3 scripts/estimate-cost.py --compute-hours 48
python3 scripts/estimate-cost.py --surplus-vcpu-hours 100
python3 -m unittest discover -s tests -p test_cost_model.py
```

[계산 결과](../evidence/cost/estimates.json)의 기본 월 소계는 $137.97이며 사용자1/10/100명 배분은 $137.97/$13.80/$1.38이다. 이는 AWS 8vCPU/10GiB·730시간·송신50GB·무료 구간 할당·T3 유상 초과0의 가정이며 현재 Solid의 5vCPU와 동등 성능이 아니다. 별도 외부 백업·VPN/NAT·세금·운영 인건비 등은 제외하였다. 로컬 백업 디스크는 ROOT 안에서 중복 계상하지 않았다. [비용 기록](./COST.md)에 민감도·실제 과금 시간 미확인·월 활동량 가정·상용화 위험을 정리하였고 산식 검사5개가 통과하였다.
