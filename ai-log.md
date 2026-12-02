# AI 활용·오류 검증 기록

2026-12-02 배포 준비 작업에서 AI는 기존 API/검증 문서 확인, Docker·Nginx·Compose·Terraform·VM 배포 스크립트 초안, 읽기 전용 계정 조회와 검사 보조를 수행하였다. 저장소 지침과 과제 안내서의 Terraform 필수·사람의 plan 확인·시크릿 제외·실제 증빙 구분을 기준으로 삼았다. VM apply/destroy와 기존 개발 DB 삭제는 수행하지 않았다.

## 실제 오류: Provider 데이터 소스 스키마 오인

AI가 최초 Terraform 초안에서 Zone·사양의 name을 filter 없이 지정하고 template에 지원되지 않는 zone 인자를 넣었다. 실제 Provider 0.5.0의 validate가 `Insufficient filter blocks`와 `Unsupported argument`로 거부하였다. 공식 0.5.0 data source 문서와 설치된 Provider 검증을 대조하여 filter 블록으로 수정하고 지원되지 않는 인자를 제거하였다. 수정 후 validate 성공·TFLint 종료 코드 0·실제 data source 조회 plan 4 add/0 change/0 destroy를 확인하였다. 최초 생성 시점에 스키마를 먼저 확인하지 못한 AI 오류다.

## 실제 오류: API 목록 페이지 인자 누락

앞선 읽기 전용 계정 확인에서 AI가 pagesize만 지정하여 다섯 목록 API가 HTTP 431을 반환하였다. listZones 인증은 성공하여 인증 자체 실패와 구분하였다. page=1을 함께 지정한 재조회에서 사양·이미지·네트워크·계정 한도·기존 VM 조회가 모두 성공하였다. API 인증 정보와 실제 자원 ID는 출력하지 않았다. 이는 잘못 구성한 요청을 실제 응답으로 확인·수정한 사례다.

배포 검증의 새 오류는 실제 원인이 확인된 경우에만 추가한다. 검사 실패를 삭제하거나 목표·예상을 성공 수치로 바꾸지 않는다.

## 실제 오류: DB 초기화 훅 직접 실행 의존

AI가 초기화 훅을 official image의 init 경로에 바로 bind mount하였다. Docker 검증에서 훅 직접 실행이 `/bin/sh: bad interpreter: Permission denied`로 실패하여 DB가 종료 코드 126으로 중단되었다. 이미지 자체의 postgres --version은 성공하여 이미지 아키텍처 실패와 구분하였다. 호스트 파일 권한 변경만으로는 해결되지 않았다. 훅을 컨테이너 내부에 복사하고 0644로 고정하여 공식 entrypoint가 소싱하도록 바꾼 뒤, 새 전용 DB에서 정상 20건·중복 20회·롤백·한 앱 컨테이너 중단 후 다른 앱 재요청과 직접 SQL 검증이 모두 통과하였다. 최초 구현이 mount 실행 특성에 의존한 오류이며 기존 사용자 DB에는 시험하지 않았다.
