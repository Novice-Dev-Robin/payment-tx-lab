import type { Dashboard } from '../types/payment'
import { dateTime, won } from '../lib/format'
import Icon from './Icon'

export default function DataValidation({ data, sample }: { data: Dashboard; sample: boolean }) {
  return <section className="panel validation-panel section-anchor" id="validation" tabIndex={-1} aria-labelledby="validation-title">
    <div className="section-heading"><div><span className="eyebrow">DATA INTEGRITY</span><h2 id="validation-title">데이터 일치 여부</h2></div><span className={`integrity-label ${data.validation.valid ? 'is-valid' : 'is-invalid'}`}><Icon name={data.validation.valid ? 'shield' : 'alert'} />{data.validation.valid ? '검증 통과' : '불일치 검출'}{sample ? ' 예시' : ''}</span></div>
    <p className="section-description">{sample ? '샘플 검증 예시' : 'DATABASE 기준'} · {dateTime(data.validation.checkedAt)} · 미확정 결제 {data.validation.pendingPayments}건은 불일치와 별개입니다.</p>
    <div className="validation-checks">{data.checks.map(check => <article className={`validation-check check-${check.status.toLowerCase()}`} key={check.label}><Icon name={check.status === 'PASS' ? 'check' : check.status === 'FAIL' ? 'alert' : 'clock'} /><div><strong>{check.label}</strong><p>{check.description}</p></div><span>{check.status === 'PASS' ? '통과' : check.status === 'FAIL' ? '불일치' : '확인 필요'}</span></article>)}</div>
    {data.checks.length === 0 && <p className="empty-state">조회된 검증 기록이 없습니다.</p>}
    <details className="validation-details"><summary>잔액 검증 상세와 위반 기록</summary><p>기준 합계 {won(data.validation.initialTotal)} · 현재 합계 {won(data.totalBalance)} · 운영 확인 {data.reconciliations}회</p>
      {data.validation.walletChecks.length > 0 && <div className="table-scroll"><table><thead><tr><th>지갑 ID</th><th>서버 계산 기대 잔액</th><th>실제 잔액</th><th>차이</th></tr></thead><tbody>{data.validation.walletChecks.map(check => <tr key={check.walletId}><td><code>{check.walletId}</code></td><td>{won(check.expectedBalance)}</td><td>{won(check.actualBalance)}</td><td>{won(check.difference)}</td></tr>)}</tbody></table></div>}
      {data.validation.violations.map((violation, index) => <p className="violation" key={index}>{violation.code} · 결제 {violation.paymentId ?? '해당 없음'} · 지갑 {violation.walletId ?? '해당 없음'}</p>)}
      {!data.validation.valid && <p className="violation">DB 불일치가 검출되었습니다. 쓰기 실험을 중단하고 데이터를 확인하세요.</p>}
      <p>요청 시도(EXECUTE·REPLAY·CONFLICT)와 운영 확인(RECONCILE)은 별도로 집계합니다. 테스트 잔액 지급·초기화는 결제의 잔액 보존 구간에서 제외합니다.</p>
    </details>
  </section>
}
