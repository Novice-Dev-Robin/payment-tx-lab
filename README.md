# Payment Lab

「인프라 설계 및 구축」 기말과제용 가상 결제 트랜잭션 검증 서비스다. 개발자가 정상·롤백·중복 요청과 소규모 동시 요청을 실험하고, 처리 서버·단계·잔액·커밋된 기록을 비교한다. 실제 돈이나 개인정보를 사용하지 않는다.

배포 기준안은 Nginx 웹 1대, 같은 백엔드 산출물의 앱 2대, 공통 PostgreSQL 1대다. 1순위는 앱 한 대 장애에 대한 가용성, 2순위는 성능·확장이다. 웹과 DB는 단일 장애점이며 전체 고가용성이라고 설명하지 않는다.

- [요구사항](./docs/SPEC.md) / [설계](./docs/DESIGN.md) / [평가 대응·계획](./docs/PLAN.md)
- [기능·UI 검증](./docs/UI-VERIFICATION.md) / [배포 준비·재현·미실행 경계](./docs/DEPLOYMENT.md)
- [API 계약](./docs/API.md) / [Terraform](./terraform/README.md)
- [AI 활용·실제 오류 기록](./ai-log.md) / [의존성·라이선스](./THIRD_PARTY.md)

2026-12-02 현재 실제 CloudStack API 읽기 전용 조회와 Terraform plan까지 확인했으며 apply·실제 VM 배포·k6·S1/S2·백업 복구는 수행하지 않았다. 측정 전 목표는 실측 성능 수치가 아니다.

로컬 개발은 [프런트 실행 안내](./app/front/README.md)와 [백엔드 실행 안내](./app/back/README.md)를 따른다. 별도 Docker 검증은 저장소 루트에서 다음을 실행한다. 기존 개발 DB는 사용하지 않는다.

```sh
bash scripts/build.sh
python3 scripts/compose-smoke.py
```

실제 설정·키·state·tfvars·plan·빌드 산출물은 제출하지 않는다. Terraform 검사는 VPN 연결 상태에서 [읽기 전용 래퍼](./scripts/terraform-readonly.py)를 사용하며 사람이 plan을 확인하기 전 apply하지 않는다.
