# 의존성·도구·이미지 출처

기준일: 2026-12-02. 실제 채택 버전과 이미지 digest를 기록한다. OS 이미지에는 여러 패키지의 별도 라이선스가 포함되므로 아래 대표 라이선스만으로 이미지 전체를 단일 라이선스라고 해석하지 않는다. 원본의 LICENSE·NOTICE를 보존하며 실제 제출·재배포 범위에 맞게 고지를 포함한다.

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

고정 이미지 digest는 다음과 같다. 여러 아키텍처 index digest를 사용하고 빌드/실행 플랫폼을 linux/amd64로 명시한다.

```text
node:24-bookworm-slim sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f
eclipse-temurin:21-jdk-jammy sha256:d8f38a1b0dd10ea48bfdd161614157d29ef6154ca86371446dcd54cadcda8faf
eclipse-temurin:21-jre-jammy sha256:a1f290685211bdddc1bae17d9de360807e6e2c21db84111d9420416786905e9c
nginx:stable-alpine sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3
postgres:18.4-bookworm sha256:882236b897e39051d2368c5ccc6cda944904723506b2dfc97f2a8f5bc9afa382
ghcr.io/terraform-linters/tflint:latest sha256:65b9944a9274c4989492c1d79998c2801664bf8a55fddb4bd3a9e6d73a006ddc
```

태그만으로 이미지를 다시 받아 고정 digest를 우회하지 않는다. VM의 Docker/Ubuntu 패키지는 이번에 설치하지 않았으므로 실제 버전은 VM 준비 시 기록한다.
