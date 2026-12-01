import type { PaymentDetail } from '../types/payment'
import { won } from '../lib/format'
import CopyField from './CopyField'
import StatusBadge from './StatusBadge'
import Icon from './Icon'

interface Props { detail: PaymentDetail | null; loading: boolean; error: string | null; canReplay: boolean; onReplay: () => void }
export default function SelectedPayment({ detail, loading, error, canReplay, onReplay }: Props) {
  const requests = detail?.attempts.filter(attempt => attempt.kind !== 'RECONCILE').length
  return <section className="selected-payment" aria-labelledby="selected-title" aria-busy={loading}>
    <div className="section-heading"><h2 id="selected-title">선택한 결제</h2><Icon name="arrows" /></div>
    {loading ? <p className="empty-state" role="status">선택 결제를 불러오는 중입니다…</p> : error ? <p role="alert">{error}</p> : !detail ? <div className="empty-state"><Icon name="wallet" /><p>거래 내역에서 결제를 선택하세요.</p></div> : <><strong className="selected-amount">{won(detail.payment.amount)}</strong><StatusBadge status={detail.payment.status} /><div className="selected-meta"><span>조회된 요청 시도</span><strong>{requests}회{detail.nextAttemptCursor ? ' 이상' : ''}</strong></div><CopyField label="결제 ID" value={detail.payment.id} /><CopyField label="요청 키" value={detail.payment.requestKey} /></>}
    <button className="button light full-width" disabled={!canReplay} onClick={onReplay}><Icon name="arrows" />같은 키로 재요청</button><p className="selected-note">원래 금액·지갑·오류 옵션을 그대로 사용합니다.</p>
  </section>
}
