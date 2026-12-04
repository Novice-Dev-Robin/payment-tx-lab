# 제출물 구성과 최종 점검

기준일: 2026-12-04 KST. LMS에는 PDF·Markdown·코드·캡처를 담은 ZIP1개를 제출한다. 제출과 Git 커밋/푸시/공개는 별개다. 이번 문서 작성은 LMS 업로드나 원격 공개를 수행하지 않는다.

## 보고서와 원본

2026-12-04에 사용자가 직접 수정한 주제 선정·설계 판단·회고를 유지하여 PDF를 다시 생성하였다. 사용자 요청에 따라 비용 가정·금액 산정 결과와 관련 인용은 최종 보고서에서 제외하였다. 과거 개발·측정 자료는 삭제하지 않고 별도 기록으로 보존한다. 이번 제출 정리는 서버 변경·LMS 업로드·Git 커밋/푸시를 수행하지 않는다.

[REPORT.md](./REPORT.md)가 내용 원본이며 [생성 도구](../scripts/render-report.py)가 같은 원본의 텍스트·표·이미지·명시적 쪽 구분을 읽어 [REPORT.pdf](./REPORT.pdf)를 생성한다. 한글 글꼴은 Google Fonts의 Nanum Gothic을 포함하고 [OFL 고지](./diagrams/NanumGothic-OFL.txt)를 동봉한다. [도구·글꼴 출처와 해시](./report-tool-sources.json)를 보관하였다.

도식은 [아키텍처](./diagrams/architecture.json)·[트랜잭션](./diagrams/transaction.json)·[배포](./diagrams/deployment.json)·[대응](./diagrams/response.json)의 JSON을 편집하고 SVG/PDF를 함께 다시 생성한다. 현재 사실과 별도 대안·미검증 항목을 구분하였다. 캡처 부록은 실제 촬영 당시의 과거 데이터다.

재생성은 저장소 루트에서 전용 가상환경·출처에 명시된 한글 글꼴을 준비한 뒤 실행한다. 가상환경·다운로드한 바이너리는 ZIP에 포함하지 않는다. 보고서 도구 버전은 [의존성 기록](../THIRD_PARTY.md)을 따른다.

```bash
python3 -m venv .tools/report-venv
python3 scripts/prepare-report-assets.py
.tools/report-venv/bin/python -m pip install -r scripts/requirements-report.txt
.tools/report-venv/bin/python scripts/render-report.py
.tools/report-venv/bin/python scripts/verify-report.py
```

## 압축 범위와 제외

원본을 변경하거나 지우지 않고 제출 후보를 따로 복사·검사한 뒤 ZIP을 만든다. 소스·설정·Terraform 구성/lock/example·시험·시나리오·공개 증빙·보고서·라이선스 고지를 포함한다. Gradle wrapper JAR는 실행 재현용으로 포함한다.

Git 이력·.terraform·state/backup·실제 tfvars·plan·.env·개인키·VPN 설정·DB 덤프·node_modules·빌드 결과·도구 캐시·가상환경·기존 ZIP은 제외한다. .env.example과 비밀값 없는 tfvars.example은 포함한다. k6 원본 공개 시계열의 gzip은 증빙이므로 별도로 허용한다. 삭제 후 재생성처럼 파괴적 절차는 제출물을 받았다는 이유만으로 실행하지 않는다.

Markdown의 과거 개발 기록에는 현재 제출본에서 제외한 build 산출물 링크가 남을 수 있다. 보고서 본문의 인용 대상과 필수 동봉 파일은 압축 후보에서 별도로 확인한다. 과거 실패 증빙을 성공으로 바꾸거나 지우지 않는다.

첫 후보 ZIP에서 원본 gradlew0755가0644로 바뀐 것을 발견하였다. 단순 복사가 실행 권한을 보존하지 않은 원인이었다. 해당 첫 압축본·영수증을 비공개 진단 경로에 보존하고 copymode·점검 시 mode 기록·원본/후보/ZIP 권한 대조를 추가하였다. 최종 압축은 내용 해시와 CRC뿐 아니라 실행 권한도 검증한다. 이전 제출 점검 영수증을 새 후보에 먼저 넣지 않고 새 점검 후 삽입하여 자기참조를 피한다.

## 시크릿·PDF·압축본 검사 범위

Gitleaks8.30.1 공식 macOS ARM64 배포와 공식 checksum 파일의 SHA-256을 대조하였다. 모든 로컬 Git 참조의 전체 이력, 제출 후보 디렉터리, PDF 추출 텍스트·공개 gzip 내용·캡처 OCR을 검사한다. 현재 실제 자격증명·VM 주소/ID·개인키 패턴과의 일치도 별도로 확인한다. 원격 미수신 브랜치·PR·삭제된 원격 참조까지 모두 확인했다고 주장하지 않는다.

초기 Git 이력 스캔은174개 커밋에서 generic-api-key1,170건을 탐지하였다. 원문을 모두 대조하였고 request_key1,107건은 생성된 S1/S2 실험 키, key63건은 브라우저의 가상 결제 UUID 키였다. 이 수는 여러 커밋에서 반복된 탐지를 포함하며 서로 다른 인증정보 수가 아니다. 규칙이나 전체 증빙 경로를 무시하여0건으로 만들지 않고 오탐 분류를 남긴다. 최종 검사와 압축본 SHA/파일 목록은 제출 검증 증빙을 따른다.

자동 검사는 모든 형태의 비밀값·모든 OCR 누락을 보장하지 않는다. PDF는 전체 쪽을 렌더링하여 한글·표·도식·페이지 경계를 시각 확인하고, Markdown의 텍스트/표/코드와 PDF 추출 내용을 대조한다. 압축 목록·CRC·필수 파일·제외 패턴·시크릿 결과를 함께 확인한다.

실제 공개 증빙은 [보고서 내용 검증](../evidence/report/report-verification.json)·[제출 후보/로컬 Git 이력 점검](../evidence/report/submission-audit.json)에 보관한다. [후보 생성·압축 도구](../scripts/package-submission.py)는 원본을 삭제하지 않고 Git 공개 후보 중 명시된 경로만 복사한다. [독립 점검 도구](../scripts/audit-submission.py)는 기본 Gitleaks 규칙을 유지하고 실제 Git 원문과 생성된 결제 키 형식을 대조한다. 잘못된 값은 출력하지 않고 중단한다.

```bash
swift scripts/ocr-evidence.swift
python3 scripts/package-submission.py
# 위 출력의 고유 STAGE 경로를 그대로 사용한다.
python3 scripts/audit-submission.py STAGE
python3 scripts/package-submission.py --archive-stage STAGE
```

Gitleaks 바이너리는 별도 준비하며 [공식 배포·체크섬 출처](./report-tool-sources.json)를 따른다. 점검 도구는 현재 비공개 설정과 Git 이력이 있는 작성자의 작업 환경용이다. ZIP을 내려받은 다른 계정에서 그 자격증명이 있다고 가정하지 않는다. 압축 도구는 점검 후 파일이 바뀌면 거부하며 기존 ZIP을 덮어쓰지 않는다. 최종 ZIP의 SHA-256 영수증과 같은 이름의 `.receipt.json`은 자기참조를 피하기 위해 압축본 바깥에 나란히 보관한다. 안내서의 파일명인 `32222615_양준호_최종과제.zip`으로 생성하며, 같은 이름의 이전 ZIP과 영수증은 비공개 보관 경로에 먼저 보존한다. 재생성 시 표지1·본문15·부록2의 총18쪽과 두 추출기 내용 일치를 확인하였다.

## 제출 전 사용자가 확인할 항목

본문의 설계·측정 결과와 미구현 항목을 직접 설명할 수 있어야 한다. 특히 S2 중단 회차, 웹/DB SPOF, 논리 복구와 전체 재생성의 시간 차이, 측정 범위를 확인한다.

LMS의 정확한 마감 날짜·ZIP 용량 제한·업로드 완료 여부는 이 저장소에서 확인하지 않았다. 시연 영상은 미제작이다. 공개 가산을 위한 원격 저장소 주소·공개 여부와 제출본 일치는 별도 확인이 필요하다. VM·데이터는 현재 유지하며 과제 종료 뒤 별도 범위 확인 없이 destroy하지 않는다.
