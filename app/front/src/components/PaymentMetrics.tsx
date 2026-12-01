import type { Dashboard } from '../types/payment'
import Icon from './Icon'

export default function PaymentMetrics({ data }: { data: Dashboard }) {
  return <section className="metric-grid" aria-label="결제와 처리 시도 지표">
    <article className="metric-card metric-success"><div className="metric-heading"><span>성공 결제</span><Icon name="check" /></div><strong>{data.counts.SUCCEEDED}<small>건</small></strong><p>서버가 확정한 성공 상태</p></article>
    <article className="metric-card metric-failure"><div className="metric-heading"><span>시스템 실패 결제</span><Icon name="alert" /></div><strong>{data.counts.FAILED}<small>건</small></strong><p>업무 거부 {data.counts.REJECTED}건 · 롤백 {data.counts.ROLLED_BACK}건 별도</p></article>
    <article className="metric-card metric-pending"><div className="metric-heading"><span>처리 중 결제</span><Icon name="clock" /></div><strong>{data.counts.PROCESSING}<small>건</small></strong><p>시간 경과로 실패 판정하지 않음</p></article>
    <article className="metric-card metric-unconfirmed"><div className="metric-heading"><span>결과 확인 필요 시도</span><Icon name="info" /></div><strong>{data.unconfirmedAttempts}<small>회</small></strong><p>UNCONFIRMED · 미완료 시도 {data.validation.unfinishedAttempts}회</p></article>
  </section>
}
