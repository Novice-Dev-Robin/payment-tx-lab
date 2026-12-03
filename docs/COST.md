# 비용 구조와 규모 확대 검토

기준일은 2026-12-03 KST다. **DKU Solid Cloud의 실제 청구액은 단가·지원 정책 미확인으로 미확정이다.** 아래 금액은 AWS 서울 리전 공개 요금으로 산정한 가상의 인프라 비교 소계다. AWS로 이전하거나 유료 자원을 생성한 결과가 아니다. 과제 안내서 5쪽의 비용·상용화 검토 및 7쪽의 월 비용·사용자당 비용 항목에 대응한다.

## 1. 확인한 현재 자원과 실제 비용의 경계

[읽기 전용 API 증빙](../evidence/cost/solid-resources.json)에서 현재 Terraform state와 VM ID를 내부 대조하고 네 VM의 Running·ROOT 디스크를 확인하였다. 공개 증빙에는 ID·주소·계정·키를 넣지 않았다.

| 역할 | Solid 사양 | vCPU | 메모리 | ROOT |
| --- | --- | ---: | ---: | ---: |
| web-01 | Small | 1 | 2GiB | 20GiB |
| app-01 | Small | 1 | 2GiB | 20GiB |
| app-02 | Small | 1 | 2GiB | 20GiB |
| db-01 | Medium | 2 | 4GiB | 20GiB |
| 합계 | 4대 | 5 | 10GiB | 80GiB |

Small·Medium 조회 응답에 가격·통화 필드가 없고, 현재 계정에 보이는 관련 API는 사용 이력 조회와 quota 활성 여부였다. 이 사실로 무상 제공이나 청구액 0원을 확정할 수 없다. 계정 전체의 다른 VM 5대와 그 디스크는 과제 비용에 포함하지 않는다.

Solid 비용은 다음 식으로 남긴다. `s`·`m`은 Small·Medium 시간 단가, `d`는 디스크 GiB·월 단가, `h`는 해당 자원의 과금 시간이다. 지원 차감과 네트워크·추가 백업 단가는 별도 확인이 필요하다.

```text
월 비교 비용 = 730 × (3s + m) + 80d + 별도 백업 저장 + 네트워크 - 지원 금액
실제 과제 비용 = VM별 실제 과금 시간 × 해당 단가 + 실제 저장·통신 비용 - 지원 금액
```

현재 세대의 생성 시각은 2026-12-03 16:35:58 KST다. 이 시각만으로 최초 배포·교체·S1 정지·전체 재생성까지의 실제 누적 Running 시간이나 청구 시간을 알 수 없다. 전체 사용 이력·단가·지원 정책 없이 실제 과제 총액을 만들지 않았다.

## 2. 공개 클라우드 비교의 사양과 단가

서울 `ap-northeast-2`, Linux, Shared tenancy, On-Demand, 월 730시간, 예약 할인·Spot·계정 크레딧·환율·세금 제외 기준이다. 730시간은 월간 비교를 위한 가정이며 특정 달의 실제 과금 시간은 아니다. 아래 공식 가격표의 통화는 USD다.

| 항목 | 비교에 쓰는 단가 | 근거 |
| --- | ---: | --- |
| web/app용 t3.small | $0.026/시간 | [AWS EC2 서울 Price List](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/current/ap-northeast-2/index.csv) |
| app 확대 비교용 t3.medium | $0.052/시간 | 같은 EC2 공식 가격표 |
| DB용 c6i.large | $0.096/시간 | 같은 EC2 공식 가격표 |
| EBS gp3, Single-AZ | $0.0912/GB·월 | 같은 EC2 공식 가격표 |
| 공인 IPv4 1개 | $0.005/IP·시간 | [AWS VPC 요금](https://aws.amazon.com/vpc/pricing/) |
| 인터넷 송신, 무료 구간 초과 후 첫 10TB | $0.126/GB | [AWS Data Transfer 서울 Price List](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSDataTransfer/current/ap-northeast-2/index.csv) |
| T3 Linux Unlimited 유상 초과 CPU | $0.05/vCPU·시간 | [EC2 요금의 Unlimited 항목](https://aws.amazon.com/ec2/pricing/on-demand/) |

[단가 스냅샷](../evidence/cost/aws-prices.json)에 조회 시각·공식 URL·SKU·rate code·구간·발효일·카탈로그 버전·다운로드 SHA-256을 보관하였다. EC2 카탈로그 발행일은 2026-12-01, 전송 카탈로그는 2026-11-19이며 사용 단가의 발효일은 2026-11-01이다. 재산정 시 현재 요금과 비교해야 한다.

웹·앱은 각각 t3.small(2vCPU/2GiB), DB는 c6i.large(2vCPU/4GiB)를 비교에 사용한다. **AWS 쪽은 합계 8vCPU/10GiB로, 현재 Solid의 5vCPU/10GiB와 CPU가 다르다.** 메모리·x86 실행·역할 수에 맞춘 비교이며 CPU 성능이나 50 RPS 달성을 동등하게 보장하지 않는다.

DB는 [S2](../scenarios/S2-traffic-growth/README.md)에서 CPU 중앙값82.755%·최대117.39%를 관측하였다. Docker의 100%는 1코어다. 장기 부하는 미측정이지만 비교 모델에서 DB에 CPU 크레딧 변수를 추가하지 않도록 c6i.large를 선택하였다. 더 저렴한 t3.medium은 메모리는 같으나 CPU 크레딧에 의존한다. [공식 크레딧 표](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/burstable-credits-baseline-concepts.html)의 t3.small/medium 기준은 vCPU당20%이며 이 표를 Solid의 CPU 비율과 동일시하지 않는다.

웹·앱의 T3 초과 CPU는 기본 계산에서 0 vCPU·시간으로 가정한다. 실제 Unlimited 초과 사용료가 0이라고 검증한 것이 아니다. Standard 모드의 성능 제한이나 Unlimited의 추가 요금을 운영 전 검토해야 한다.

비교 구성은 한 AZ의 VM 4대·각20GiB gp3·웹 공인 IPv4 1개다. Nginx와 PostgreSQL은 직접 운영하며 별도 ALB·RDS·NAT Gateway·관리형 VPN을 포함하지 않는다. 기존 교내 VPN 환경과 완전히 같은 AWS 접근 환경을 구축한 견적은 아니다.

## 3. 월 소계와 사용자당 비용

월 인터넷 송신 50GB, 계정 전체 월 무료 송신100GB 중 필요한 분량을 이 프로젝트에 할당할 수 있다고 가정한다. 무료 송신은 VM마다 별도로 제공되는 양이 아니다. 적용 범위는 [공식 EC2 전송 요금](https://aws.amazon.com/ec2/pricing/on-demand/)을 따른다. 50GB는 계측 결과가 아닌 소규모 실습 예산 가정이다. API·정적 파일·백업 다운로드 등 전체 송신을 이 예산에 포함한다.

| 항목 | 산식 | 월 USD |
| --- | --- | ---: |
| 웹 1대 | 0.026 × 730 | 18.98 |
| 앱 2대 | 0.026 × 730 × 2 | 37.96 |
| DB 1대 | 0.096 × 730 | 70.08 |
| 디스크 80GB | 0.0912 × 80 | 7.296 |
| 공인 IPv4 1개 | 0.005 × 730 | 3.65 |
| 인터넷 송신 50GB | max(50−100, 0) × 0.126 | 0.00 |
| T3 유상 초과 CPU | 기본 가정 0 vCPU·시간 | 0.00 |
| **인프라 비교 소계** | **137.966 → 소수 둘째 자리 반올림** | **137.97** |

현재 정기 백업은 DB의 ROOT20GiB 안에 있으므로 저장 공간 요금을 추가로 중복 계상하지 않는다. 최근 확인 덤프1,409,505bytes가 그대로 유지된다는 단순 가정에서 성공본30개는 약40.33MiB이며 metadata·기존 수동본·데이터 증가는 별도다. 이것은 실제 전체 백업 사용량 측정치가 아니다. Mac 외부 사본은 수동 시점 보관이다. Mac 저장 장치와 작업 시간의 비용, 자동 외부 백업 서비스·저장·요청료는 소계에서 제외하며 무상이라고 주장하지 않는다. 정책은 [정기 백업 기록](./SCHEDULED-BACKUP.md)을 따른다.

| 가정한 월 이용자 | 월 소계/이용자 | 해석 |
| ---: | ---: | --- |
| 1명 | $137.97 | 개인 실습자가 전체를 부담하는 배분 |
| 10명 | $13.80 | 동일 총부하·동일 자원을 공유하는 배분 |
| 100명 | $1.38 | 동일 총부하·동일 자원을 공유하는 배분 |

월 이용자는 동시 접속자 수가 아니다. 사용자 수·활성 시간·요청량의 관계는 미검증이다. 위 표는 사용자 증가에 따른 비용 감소나 100명 동시 처리 성능을 입증하지 않는다.

부가세·환율, 개발·운영 인건비, 도메인·인증·TLS 운영, 유료 모니터링, 외부 백업 자동화, 다중 AZ 전송·추가 gp3 IOPS/처리량, NAT·VPN·ALB·관리형 DB는 제외하였다. 따라서 상용 서비스의 총원가나 판매가격으로 사용하지 않는다. [gp3 공식 요금 설명](https://aws.amazon.com/ebs/pricing/)의 기본 성능 범위 안을 가정한다.

## 4. 사용 시간과 트래픽에 따른 민감도

[계산 증빙](../evidence/cost/estimates.json)은 다음 경우를 구분한다. 기본 외 조건은 변경하지 않는다.

| 가정 | USD 소계 | 의미 |
| --- | ---: | --- |
| 기본 월730시간 | 137.97 | 앞 절의 기본 비교 |
| 48시간 후 VM·디스크·IPv4 모두 해제 | 9.07 | 디스크48/730 월 환산, 송신50GB의 비교 가정 |
| VM48시간, 디스크·IPv4는 한 달 보유 | 19.30 | VM을 정지해도 보유 자원 비용은 남음 |
| 월 송신500GB·무료100GB 할당 | 188.37 | 유상400GB × 0.126 = $50.40 추가 |
| 월 송신50GB·무료 송신을 다른 서비스가 소진 | 144.27 | 유상50GB = $6.30 추가 |
| 앱 두 대를 t3.medium으로 변경 | 175.93 | 기본 대비 $37.96 증가, 실제 변경 안 함 |
| T3 유상 초과 CPU 합계100vCPU·시간 | 142.97 | 기본 대비 $5.00 추가 |

48시간은 실제 과제 운영 시간이 아니다. 부분 월 디스크 요금도 730시간으로 통일한 비교이며 AWS 실제 청구는 해당 월의 시간·과금 규칙을 적용한다. 현재 자원을 삭제하거나 정지한 작업이 아니다.

요청 기준 보조 비교는 월30시간(하루1시간×30일) 활성, 조회90%·결제10%를 가정한다. 5 RPS이면 월540,000요청·신규결제54,000건이다. 기본 소계를 요청에 배분하면 100만 요청당 $255.49다. 50 RPS이면 월5,400,000요청·신규결제540,000건이다. 송신 예산도 50→500GB로 늘리는 가정에서는 100만 요청당 $34.88다. 이는 고정비 배분이며 API 호출 자체의 종량 단가가 아니다. 송신 예산은 응답 크기를 측정해 산출한 값이 아니므로 실제 body·프로토콜·정적 파일·백업 bytes 계측 후 대체해야 한다.

S2에서 검증한 것은 짧은 5/50 RPS 회차다. 월30시간 지속 부하·이력 증가·백업 실행 중 처리량을 보장하지 않는다. 요청10배가 사용자10배·비용10배라는 결론으로 이어지지 않는다.

## 5. 확대 우선순위와 상용화 판단

현재 S2의 50 RPS 목표를 만족하므로 실제 Solid Small 앱 두 대를 유지한다. 조회 집계 변경 전후 VM 수·사양이 같아 **공개 단가 모델의 고정비 변화는 0**이다. 지연 변화가 금액 절감이나 같은 비용에서의 최대 처리량 증가를 입증하지 않는다.

Solid의 앱 두 대 Medium 대안은 7vCPU/14GiB/80GiB로, [기존 plan](../evidence/S2-traffic-growth/terraform-capacity-plans.json)만 검토하고 적용하지 않았다. AWS t3.medium 앱 대안은 8vCPU/14GiB이며 이 경우에도 vCPU 증가 양상이 다르다. 모델의 월 $37.96 증가는 AWS 비교값이고 Solid의 인상액이 아니다. 앱의1400MiB 컨테이너 제한과 Hikari10을 그대로 두면 VM 확대만으로 이를 늘릴 수 없다.

추가 부하가 필요하면 DB 집계·공유 지갑의 행 잠금·이력량·디스크와 백업 시간을 먼저 재측정한다. 통계 캐시를 검토하더라도 기준 시각·지연을 표시하고 결제 판단·중복 방지·잔액 검증에는 사용하지 않는다. DB 확대·복제·백업 외부화·테넌트별 데이터 격리는 별도 설계와 비용 평가가 필요하다.

상용화 가설은 개발자가 정상·롤백·중복·장애를 재현하고 처리 시도와 커밋을 구분하는 교육·검증 도구다. 실제 결제 대행 상품이 아니다. 현재 웹·DB는 SPOF이고 인증·사용자별 격리·보안 운영·외부 복구 체계가 부족하다. 사용자 수요·학습 효과·유료 전환·매출은 검증하지 않았으므로 수익이나 손익분기점을 제시하지 않는다.

## 6. 재계산과 확인한 범위

Mac 저장소 루트에서 Python 표준 라이브러리만으로 실행한다. 네트워크나 자원 변경은 발생하지 않는다. 가격은 저장된 스냅샷을 사용하므로 실행할 때 최신 요금으로 자동 갱신되지는 않는다.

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

[계산 도구](../scripts/estimate-cost.py)는 Decimal로 계산하고 마지막에 반올림한다. [독립 기대값 검사](../tests/test_cost_model.py) 5개에서 월 소계·사용자 배분·정지 후 보유 비용·무료 송신 공유·CPU 크레딧·확대 민감도·음수/비수치/미지원 구간 거부를 확인하였다. 공개 증빙은 [자원 확인](../evidence/cost/solid-resources.json)·[가격](../evidence/cost/aws-prices.json)·[비교값](../evidence/cost/estimates.json)이다. Solid 실제 단가·지원 범위와 전체 과금 사용 이력은 미확인으로 남긴다.

[최종 검증](../evidence/cost/verification.json)에서 CLI7개와 저장 결과의 일치·산식 검사5개·잘못된 CLI 입력3개 거부·문서 링크·diff 형식을 확인하였다. 공개 후보 파일에서 현재 자격증명·현재 VM ID/주소와 일치하는 값은 없었다. 이 검사는 Git 전체 이력의 시크릿 검사를 대체하지 않는다.
