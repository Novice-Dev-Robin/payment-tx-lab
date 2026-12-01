import { useState } from 'react'
import type { Payment, PaymentStatus, Wallet } from '../types/payment'
import { dateTime, statusLabels, won } from '../lib/format'
import StatusBadge from './StatusBadge'
import { matchesPayment } from '../lib/search'

export default function PaymentTable({ payments, wallets, selectedId, onSelect, nextCursor, onMore, busy, search }: { payments: Payment[]; wallets: Wallet[]; selectedId: string | null; onSelect: (id: string) => void; nextCursor: string | null; onMore: () => void; busy: boolean; search: string }) {
  const [filter, setFilter] = useState<PaymentStatus | 'ALL'>('ALL')
  const visible = payments.filter(payment => (filter === 'ALL' || payment.status === filter) && matchesPayment(payment, search))
  return <section className="panel payment-list section-anchor" id="payments" tabIndex={-1} aria-labelledby="list-title">
    <div className="section-heading"><div><span className="eyebrow">PAYMENT LOG</span><h2 id="list-title">결제 목록 <span className="count-label">{payments.length}</span></h2></div><label className="filter-label"><span className="sr-only">결제 상태 필터</span><select value={filter} onChange={event => setFilter(event.target.value as PaymentStatus | 'ALL')}><option value="ALL">모든 상태</option>{Object.entries(statusLabels).map(([status, label]) => <option key={status} value={status}>{label}</option>)}</select></label></div>
    <p className="section-description">불러온 {payments.length}건 안에서 검색·필터합니다. 결제를 선택해 상세를 확인하세요.</p>
    <div className="table-scroll"><table><thead><tr><th scope="col">결제 / 요청 키</th><th scope="col">구매자 → 가맹점</th><th scope="col" className="money-cell">금액</th><th scope="col">결제 상태</th><th scope="col">시도 횟수</th><th scope="col">생성 시각</th></tr></thead><tbody>
      {visible.map(payment => <tr className={selectedId === payment.id ? 'selected-row' : ''} key={payment.id}>
        <td><button className="row-select" onClick={() => onSelect(payment.id)} aria-pressed={selectedId === payment.id} aria-label={`결제 ${payment.id} 선택`}><strong title={payment.id}>{payment.id}</strong><code title={payment.requestKey}>{payment.requestKey}</code>{payment.experiment === 'FAIL_AFTER_DEBIT' && <span className="test-label">오류 주입</span>}</button></td>
        <td className="wallet-route"><span title={payment.buyerWalletId}>{wallets.find(wallet => wallet.id === payment.buyerWalletId)?.name ?? payment.buyerWalletId}</span><small>→</small><span title={payment.merchantWalletId}>{wallets.find(wallet => wallet.id === payment.merchantWalletId)?.name ?? payment.merchantWalletId}</span></td><td className="money-cell">{won(payment.amount)}</td><td><StatusBadge status={payment.status} /></td><td className="numeric">{payment.attemptCount === null ? <span title="목록 API는 시도 횟수를 제공하지 않습니다. 상세 기록을 확인하세요.">—</span> : `${payment.attemptCount}회`}</td><td className="time-cell">{dateTime(payment.createdAt)}</td>
      </tr>)}
    </tbody></table></div>
    {visible.length === 0 && <div className="empty-state">{payments.length === 0 ? '아직 결제 기록이 없습니다.' : search.trim() ? '검색 조건에 맞는 결제가 없습니다.' : '이 상태의 결제가 없습니다.'}</div>}
    <div className="table-footer"><span>조회된 목록 내 필터 · 결제와 시도 횟수 구분</span><span>{visible.length}건 표시</span></div>
    {nextCursor && <div className="load-more"><button className="button secondary" disabled={busy} onClick={onMore}>결제 더 불러오기</button><p>페이지별 조회 시각은 다를 수 있습니다.</p></div>}
  </section>
}
