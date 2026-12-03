# 의존성·도구·이미지 출처

## 최종 보고서·제출 검사 보조 도구

애플리케이션·서버에는 추가하지 않고 Mac의 프로젝트 전용 가상환경/도구 경로에서만 사용하였다. 해당 바이너리·가상환경·소스 패키지는 제출하지 않는다. PDF는 생성된 문서이며 도구 코드의 재배포물이 아니다. 실제 버전·라이선스 metadata는 [도구 목록](./docs/report-tool-dependencies.json), 고정 목록은 [requirements](./scripts/requirements-report.txt)에 보관하였다.

| 항목 | 실제 버전 | 라이선스·공식 출처 |
| --- | --- | --- |
| ReportLab | 5.1.3 | BSD, https://pypi.org/project/reportlab/5.1.3/ |
| pypdf | 7.2.0 | BSD-3-Clause, https://pypi.org/project/pypdf/7.2.0/ |
| PyMuPDF | 1.26.7 | AGPL-3.0 또는 별도 상용 조건, 로컬 렌더링·검증 도구로 사용; https://pypi.org/project/PyMuPDF/1.26.7/ |
| Pillow | 13.0.0 | MIT-CMU, https://pypi.org/project/pillow/13.0.0/ |
| charset-normalizer | 3.5.3 | MIT, https://pypi.org/project/charset-normalizer/3.5.3/ |
| Gitleaks | 8.30.1 | MIT, https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1 |
| Nanum Gothic Regular/Bold | [고정 Google Fonts commit·SHA](./docs/report-tool-sources.json) | SIL OFL-1.1, https://github.com/google/fonts/tree/main/ofl/nanumgothic |
| Apple PDFKit·Vision | 현재 macOS 제공 프레임워크 | 과제 PDF 추출·렌더링, 로컬 캡처 OCR에만 사용. Apple SDK 이용 조건, 프레임워크 재배포 없음 |

한글 글꼴은 PDF에 서브셋으로 포함하고 원본 [OFL 고지](./docs/diagrams/NanumGothic-OFL.txt)를 동봉한다. Gitleaks 공식 archive/checksum의 SHA를 대조하였다. 처음 최신 PyMuPDF2.2가 자동 포함한 미사용 layout/LLM 의존성은 도구 환경에서 제거하고 렌더링용1.26.7로 고정하였다. 최종 `pip check`와 PDF 내용 일치를 다시 확인하였다.

기준일: 2026-12-03. 실제 채택 버전과 이미지 digest를 기록한다. OS 이미지에는 여러 패키지의 별도 라이선스가 포함되므로 아래 대표 라이선스만으로 이미지 전체를 단일 라이선스라고 해석하지 않는다. 원본의 LICENSE·NOTICE를 보존하며 실제 제출·재배포 범위에 맞게 고지를 포함한다.

## 애플리케이션

프런트의 정확한 직접 의존성 버전·라이선스·출처는 [DEPENDENCIES.md](./app/front/DEPENDENCIES.md), 전체 버전 해석은 [package-lock.json](./app/front/package-lock.json)을 따른다. 신규 npm 의존성은 추가하지 않았다.

| 항목 | 버전 | 라이선스 | 출처 |
| --- | --- | --- | --- |
| Spring Boot | 3.5.16 | Apache-2.0 | https://github.com/spring-projects/spring-boot |
| Spring Framework/JDBC | 6.2.19 | Apache-2.0 | https://github.com/spring-projects/spring-framework |
| PostgreSQL JDBC | 42.7.11 | BSD-2-Clause | https://github.com/pgjdbc/pgjdbc |
| Flyway | 11.20.2 | 채택한 community Maven 아티팩트의 Apache-2.0, 배포판별 조건 구분 | https://github.com/flyway/flyway |
| Gradle wrapper | 8.14.3 | Apache-2.0 | https://github.com/gradle/gradle |

백엔드 직접·전이 버전은 [Gradle 잠금 파일](./app/back/gradle.lockfile)로 고정한다. 상용 Flyway 기능은 추가하지 않았다.

## 배포 이미지와 도구

| 항목 | 고정 기준 | 대표 라이선스·출처 |
| --- | --- | --- |
| Node 빌드 이미지 | node:24-bookworm-slim, 아래 digest | Node MIT 및 포함 패키지별 조건; https://hub.docker.com/_/node |
| Temurin JDK/JRE | 21-jdk-jammy / 21-jre-jammy, 실제 런타임 21.0.13.1+2 | OpenJDK GPL-2.0 with Classpath Exception 및 포함 패키지별 조건; https://github.com/adoptium/containers |
| Nginx | stable-alpine, 실제 1.30.8 | BSD-2-Clause 및 Alpine 패키지별 조건; https://nginx.org/en/LICENSE / https://hub.docker.com/_/nginx |
| PostgreSQL | 18.4-bookworm | PostgreSQL License 및 Debian 패키지별 조건; https://www.postgresql.org/about/licence/ / https://hub.docker.com/_/postgres |
| CloudStack Terraform Provider | 0.5.0, Terraform lock 파일 | Apache-2.0; https://github.com/apache/cloudstack-terraform-provider/tree/v0.5.0 |
| Terraform CLI | 실제 1.16.1 | BUSL-1.1, CLI 도구 사용; https://github.com/hashicorp/terraform |
| TFLint | 0.66.0, bundled ruleset 0.17.0 | MPL-2.0; https://github.com/terraform-linters/tflint/tree/v0.66.0 |
| Docker CLI/Server | Mac에서 29.8.2 | Engine/Moby Apache-2.0과 Docker Desktop 별도 이용약관 구분; https://github.com/moby/moby / https://www.docker.com/legal/ |
| Python 표준 라이브러리 | 백업·복구 실행 시 Mac 3.14.7 / Ubuntu VM 3.12.3 | PSF License 및 포함 구성요소별 조건; https://docs.python.org/3/license.html |
| Grafana k6 | 1.8.3, commit 58bbfd8e48, go1.26.11, darwin/arm64 | AGPL-3.0 및 포함 구성요소별 조건; https://github.com/grafana/k6/tree/v1.8.3 / https://github.com/grafana/k6/releases/tag/v1.8.3 |

고정 이미지 digest는 다음과 같다. 여러 아키텍처 index digest를 사용하고 빌드/실행 플랫폼을 linux/amd64로 명시한다.

```text
node:24-bookworm-slim sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f
eclipse-temurin:21-jdk-jammy sha256:d8f38a1b0dd10ea48bfdd161614157d29ef6154ca86371446dcd54cadcda8faf
eclipse-temurin:21-jre-jammy sha256:a1f290685211bdddc1bae17d9de360807e6e2c21db84111d9420416786905e9c
nginx:stable-alpine sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3
postgres:18.4-bookworm sha256:882236b897e39051d2368c5ccc6cda944904723506b2dfc97f2a8f5bc9afa382
ghcr.io/terraform-linters/tflint:latest sha256:65b9944a9274c4989492c1d79998c2801664bf8a55fddb4bd3a9e6d73a006ddc
```

태그만으로 이미지를 다시 받아 고정 digest를 우회하지 않는다.

k6는 Mac ARM64 공식 ZIP과 릴리스 체크섬 파일을 대조하여 프로젝트의 Git 제외 도구 경로에만 설치하였다. ZIP SHA-256은 `ca33d6435a410f7c90e77bd345b2e71bb46fdbf1c1dfefcc3ab9c27ee62ad3da`, 체크섬 파일 SHA-256은 `40ef1a1d2f1dfb0359d6394950b1928a7f9837f705f2cfc6367cb9652c7e8501`이다. k6 Cloud, 추가 JS 라이브러리, 브라우저 확장은 사용하지 않는다. 설치 확인은 [S2 사전 검사](./evidence/S2-traffic-growth/preflight.json)를 따른다.

백업·복구는 기존 Python 표준 라이브러리, 기존 OpenSSH/Docker와 PostgreSQL 18.4 이미지 안의 pg_dump/pg_restore/psql을 사용한다. 추가 pip 패키지·DB 버전·서버 패키지는 설치하지 않았다. 실제 실행·복구 범위는 [DB 백업·복구 기록](./docs/DB-BACKUP-RESTORE.md)을 따른다.

## Ubuntu VM 실행 패키지

2026-12-02 Ubuntu 24.04.3 LTS x86_64 VM 준비 시 Ubuntu 저장소의 후보를 조회한 뒤 정확한 버전을 명시하여 설치하였다. 실제 버전은 VM의 `/var/lib/payment-lab/packages.tsv`와 [서버 구축 기록](./docs/SERVER-SETUP-LOG.md)에 남긴다. 다음 라이선스는 대표 upstream 기준이며, 설치된 `/usr/share/doc/<package>/copyright`에서 여러 라이선스 표기를 확인하였다. 번들·패키징 파일은 각 파일에 적용되는 별도 조건을 따른다.

| 패키지 | 실제 패키지 버전 | 대표 라이선스·upstream |
| --- | --- | --- |
| docker.io | 29.1.3-0ubuntu3~24.04.2, Server 29.1.3 | Apache-2.0 및 포함 파일별 조건; https://github.com/moby/moby |
| containerd | 2.2.1-0ubuntu1~24.04.4 | Apache-2.0 및 포함 파일별 조건; https://github.com/containerd/containerd |
| runc | 1.3.4-0ubuntu1~24.04.1 | Apache-2.0 및 포함 파일별 조건; https://github.com/opencontainers/runc |
| ufw | 0.36.2-6 | GPL-3, 일부 BSD-3-clause; https://code.launchpad.net/ufw |
| curl | 8.5.0-2ubuntu10.16 | curl 라이선스 및 포함 파일별 조건; https://curl.se/ |

첫 VM의 APT 캐시 11개 패키지는 나머지 동일 OS VM 설치에 재사용하였다. 저장소에 바이너리를 추가하지 않았고 원본 라이선스·NOTICE를 제거하지 않았다. 고정된 Nginx 이미지는 호스트 네트워크 검증용 임시 컨테이너에도 사용하며 별도 라이브러리를 추가하지 않는다.

정기 백업은 기존 Ubuntu의 systemd `255.4-1ubuntu8.10`과 Python 표준 라이브러리만 추가로 직접 사용하였다. 새 패키지를 설치하지 않았다. [upstream](https://www.freedesktop.org/wiki/Software/systemd)과 DB VM의 `/usr/share/doc/systemd/copyright`를 확인하였다. 배포본의 파일별 표기는 LGPL-2.1+, GPL-2+, GPL-2 with Linux-syscall-note exception, CC0-1.0, Expat, public-domain이다. 하나의 라이선스로 모든 포함 파일을 단정하지 않는다. unit·운영 스크립트와 [실제 기록](./docs/SCHEDULED-BACKUP.md)을 저장소에 남겼다.
