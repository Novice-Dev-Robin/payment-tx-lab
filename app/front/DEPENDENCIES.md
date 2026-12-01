# 프런트엔드 의존성 출처

2026-12-01 설치된 패키지 메타데이터에서 버전·라이선스·저장소를 확인하였다. Node 24.22.1에서 타입 검사·프로덕션 빌드를 실행하였다. package.json과 package-lock.json으로 버전을 고정한다.

| 패키지 | 버전 | 라이선스 | 원본 저장소 |
| --- | --- | --- | --- |
| react | 19.3.1 | MIT | https://github.com/react/react |
| react-dom | 19.3.1 | MIT | https://github.com/react/react |
| vite | 8.4.0 | MIT | https://github.com/vitejs/vite |
| @vitejs/plugin-react | 6.3.0 | MIT | https://github.com/vitejs/vite-plugin-react |
| typescript | 7.0.2 | Apache-2.0 | https://github.com/microsoft/TypeScript |
| @types/react | 19.3.3 | MIT | https://github.com/DefinitelyTyped/DefinitelyTyped/tree/master/types/react |
| @types/react-dom | 19.3.0 | MIT | https://github.com/DefinitelyTyped/DefinitelyTyped/tree/master/types/react-dom |
| @types/node | 24.19.4 | MIT | https://github.com/DefinitelyTyped/DefinitelyTyped/tree/master/types/node |

의존성 설치 직후 npm audit 결과는 취약점 0건이었다. 이는 해당 시점의 npm 알려진 취약점 검사 결과이며 전체 보안 검증을 의미하지 않는다. 전이 의존성의 해석 버전·라이선스는 잠금 파일과 설치 패키지의 라이선스를 함께 확인한다. 배포·제출 시 사용하는 의존성 라이선스 원문과 고지를 보존해야 한다. 저장소 공통 문서 담당자가 이 내용을 루트 THIRD_PARTY.md에 반영해야 한다.

외부 이미지·아이콘 패키지·웹폰트를 다운로드하지 않는다. 아이콘은 프로젝트 내 SVG 경로이며 글꼴은 시스템 폴백을 사용한다.
