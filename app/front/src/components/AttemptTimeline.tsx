import type { PaymentDetail } from '../types/payment'
import { dateTime } from '../lib/format'
import Icon from './Icon'
import { kindLabel, outcomeLabel, stageLabel } from '../lib/flow'

interface Props { detail: PaymentDetail | null; loading: boolean; error: string | null; onMore: () => void; moreBusy: boolean; sample: boolean; selectedId: string | null; onSelect: (id: string) => void }
export default function AttemptTimeline({ detail, loading, error, onMore, moreBusy, sample, selectedId, onSelect }: Props) {
  const attempts = detail?.attempts ?? []
  return <section className="activity-panel section-anchor" id="attempt-records" tabIndex={-1} aria-labelledby="attempt-title" aria-busy={loading}>
    <div className="section-heading"><div><span className="eyebrow">{sample ? 'SAMPLE OBSERVATIONS' : 'OBSERVED RECORDS'}</span><h2 id="attempt-title">처리 시도 기록</h2></div><span className="activity-symbol"><Icon name="layers" /></span></div>
    <div className="activity-overview"><strong>{detail ? attempts.length : '—'}<small>회 표시</small></strong><p>실행 관측과 커밋 결과를<br />구분해서 확인합니다.</p></div>
    {loading ? <div className="empty-state" role="status">처리 시도를 불러오는 중입니다…</div> : error ? <p className="inline-error" role="alert">{error}</p> : !detail ? <div className="empty-state">결제를 선택하면 기록이 표시됩니다.</div> : attempts.length === 0 ? <div className="empty-state">관측된 처리 시도 기록이 없습니다. 마지막 저장 관측 이후 진행 상태 확인 불가</div> : <div className="attempt-list">{attempts.map(attempt => <details className="attempt-card" key={attempt.id} open={attempt.id === selectedId}>
      <summary><span className={`attempt-marker ${attempt.error ? 'has-error' : ''}`}><Icon name={attempt.error ? 'alert' : 'layers'} /></span><span className="attempt-heading"><strong>{outcomeLabel(attempt.outcome)}</strong><time dateTime={attempt.startedAt}>{dateTime(attempt.startedAt)}</time></span><Icon name="chevron" className="attempt-chevron" /></summary>
      <div className="attempt-body">
        <button className="button secondary" aria-pressed={attempt.id === selectedId} onClick={() => onSelect(attempt.id)}>이 시도 흐름 보기</button>
        <p className="attempt-meta">{kindLabel(attempt.kind)} · {attempt.instanceId ?? '서버 미관측'}<br /><code>시도 {attempt.id}</code><br /><code>요청 {attempt.requestId ?? '미관측'}</code></p>
        {attempt.error && <p className="attempt-error"><Icon name="alert" />{attempt.error}</p>}
        {attempt.steps.length ? <ol className="timeline">{attempt.steps.map((step, stepIndex) => <li key={`${step.name}-${stepIndex}`}><div><strong>{stageLabel(step.name)}</strong><code>{step.name}</code>{step.at && <time dateTime={step.at}>{dateTime(step.at)}</time>}</div>{step.note && <p>{step.note}</p>}</li>)}</ol> : <p className="detail-note muted">단계별 관측 기록이 없습니다.</p>}
      </div>
    </details>)}</div>}
    {detail?.nextAttemptCursor && <button className="button dark-secondary full-width" disabled={moreBusy} onClick={onMore}>처리 시도 더 불러오기</button>}
    <p className="activity-footnote"><Icon name="info" />요청 시도와 운영 확인은 별개입니다. SQL 실행만으로 잔액 변경이 확정되지는 않습니다.</p>
  </section>
}
