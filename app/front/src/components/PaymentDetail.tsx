import type { PaymentDetail as Detail } from '../types/payment'
import { dateTime, won } from '../lib/format'
import StatusBadge from './StatusBadge'
import CopyField from './CopyField'
import Icon from './Icon'

export default function PaymentDetail({ detail, loading, error, sample }: { detail: Detail | null; loading: boolean; error: string | null; sample: boolean }) {
  return <section className="panel payment-detail section-anchor" id="payment-detail" tabIndex={-1} aria-labelledby="detail-title" aria-busy={loading}>
    <div className="section-heading"><div><span className="eyebrow">TRANSACTION DETAILS</span><h2 id="detail-title">선택한 결제 상세</h2></div>{detail && <StatusBadge status={detail.payment.status} />}</div>
    {loading ? <div className="empty-state" role="status">처리 기록을 불러오는 중입니다…</div> : error ? <div className="inline-error" role="alert">{error}</div> : !detail ? <div className="empty-state">목록에서 확인할 결제를 선택해 주세요.</div> : <>
      <div className="detail-amount"><span>요청 금액</span><strong>{won(detail.payment.amount)}</strong><small>{detail.payment.experiment === 'NORMAL' ? '정상 결제' : '구매자 차감 직후 오류 주입'}</small></div>
      {detail.confirmation && detail.confirmation !== 'CONFIRMED' && <p className="notice">{detail.confirmation === 'PENDING' ? '처리 중 · 확정 결과는 재조회가 필요합니다.' : '결과 확인 필요 · 실패로 판정하지 않습니다.'}</p>}
      <div className="detail-meta"><CopyField label="결제 ID" value={detail.payment.id} /><CopyField label="요청 키" value={detail.payment.requestKey} /></div>
      {detail.payment.resultMessage && <p className="result-message">{detail.payment.resultMessage}</p>}
      <section className="transfer-section"><div className="detail-subheading"><h3>당시 잔액 전후 비교</h3><span className="commit-label">커밋된 기록{sample ? ' 예시' : ''}</span></div><p className="muted detail-note">과거 결제 시점의 값입니다. 상단의 현재 잔액과 구분합니다.</p>
        {detail.transfer ? <>
          <div className="table-scroll"><table className="balance-table"><thead><tr><th scope="col">지갑</th><th scope="col">결제 전</th><th scope="col">결제 후</th></tr></thead><tbody><tr><th scope="row">구매자</th><td>{won(detail.transfer.buyerBefore)}</td><td>{won(detail.transfer.buyerAfter)}</td></tr><tr><th scope="row">가맹점</th><td>{won(detail.transfer.merchantBefore)}</td><td>{won(detail.transfer.merchantAfter)}</td></tr></tbody></table></div>
          <dl className="transfer-meta"><div><dt>확정된 이동 금액</dt><dd>{won(detail.transfer.amount)}</dd></div><div><dt>금액 이동 기록 시각</dt><dd>{dateTime(detail.transfer.committedAt)}</dd></div></dl>
          <CopyField label="금액 이동 ID" value={detail.transfer.id} />
        </> : <div className="no-transfer"><Icon name="layers" /><strong>조회된 커밋 기록 없음</strong><p>{detail.payment.status === 'PROCESSING' ? '최종 결과는 재조회가 필요합니다.' : '당시 잔액 전후 값은 관측 기록이 없어 표시하지 않습니다.'}</p></div>}
      </section>
      {detail.observedAt && <p className="detail-note muted">상세 관측 {dateTime(detail.observedAt)} · 요약·목록과 별도 시점</p>}
      <a className="text-link" href="#attempt-records">처리 시도와 단계별 기록 보기<Icon name="arrow" /></a>
    </>}
  </section>
}
