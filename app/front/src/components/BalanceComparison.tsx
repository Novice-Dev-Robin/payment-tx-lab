import type { Dashboard, PaymentDetail } from '../types/payment'
import { won } from '../lib/format'
import Icon from './Icon'
import StatusBadge from './StatusBadge'

interface Props { detail: PaymentDetail | null; loading: boolean; error: string | null; sample: boolean; data: Dashboard; onValidation: () => void }
export default function BalanceComparison({ detail, loading, error, sample, data, onValidation }: Props) {
  const transfer = detail?.transfer
  const maximum = transfer ? Math.max(transfer.buyerBefore, transfer.buyerAfter, transfer.merchantBefore, transfer.merchantAfter, 1) : 1
  const rows = transfer ? [{ label: '구매자', before: transfer.buyerBefore, after: transfer.buyerAfter }, { label: '가맹점', before: transfer.merchantBefore, after: transfer.merchantAfter }] : []
  return <section className="panel comparison-panel" aria-labelledby="comparison-title" aria-busy={loading}>
    <div className="section-heading"><div><span className="eyebrow">TRANSACTION VERIFICATION</span><h2 id="comparison-title">트랜잭션 검증</h2><p className="section-description">선택 결제의 당시 잔액 · 커밋된 금액 이동{sample ? ' 예시' : ''}</p></div><button className="button secondary" onClick={onValidation}><Icon name="shield" />검증 상세</button></div>
    <div className="comparison-layout"><div className="balance-comparison">
      <div className="chart-legend"><span><i />결제 전</span><span><i />결제 후</span><small>정확한 원 단위 금액</small></div>
      {loading ? <p className="empty-state" role="status">당시 잔액 기록을 불러오는 중입니다…</p> : error ? <p className="inline-error" role="alert">{error}</p> : rows.length ? rows.map(row => <div className="balance-bars" key={row.label}><h3>{row.label}</h3>{([{ label: '전', value: row.before }, { label: '후', value: row.after }] as const).map((bar, index) => <div className="bar-row" key={bar.label}><span>{bar.label}</span><div className="bar-track"><div className={`bar-fill ${index ? 'after' : 'before'}`} style={{ width: `${bar.value / maximum * 100}%` }} /></div><strong>{won(bar.value)}</strong></div>)}</div>) : <div className="empty-state comparison-empty"><Icon name="layers" /><strong>{detail ? '조회된 커밋 기록 없음' : '결제를 선택해 주세요'}</strong><p>커밋된 전후 잔액이 없어 막대를 표시하지 않습니다.<br />현재 잔액으로 과거 값을 역산하지 않습니다.</p></div>}
    </div><div className="comparison-result"><span className="eyebrow">SELECTED RESULT</span><div className="comparison-amount">{detail ? won(detail.payment.amount) : '—'}</div>{detail && <StatusBadge status={detail.payment.status} />}<dl><div><dt>확정된 금액 이동</dt><dd>{transfer ? won(transfer.amount) : '—'}</dd></div><div><dt>전체 데이터 검증</dt><dd className={data.validation.valid ? 'positive' : 'negative'}>{data.validation.valid ? '✓ 일치' : '△ 불일치'}{sample ? ' 예시' : ''}</dd></div></dl><p>현재 잔액은 상단 지갑에서 확인하세요. SQL 실행 관측과 커밋 결과는 구분합니다.</p></div></div>
  </section>
}
