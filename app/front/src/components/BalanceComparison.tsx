import { useSyncExternalStore } from 'react'
import type { Dashboard, HttpObservation, PaymentDetail } from '../types/payment'
import { dateTime, won } from '../lib/format'
import { deriveFlow, evidenceLabels, kindLabel, outcomeLabel, stageLabel } from '../lib/flow'
import { getHttpObservations, logicalInstance, subscribeHttpObservations } from '../api/client'
import Icon from './Icon'

interface Props {
  detail: PaymentDetail | null; loading: boolean; error: string | null; sample: boolean; data: Dashboard; onValidation: () => void
  attemptId: string | null; onAttempt: (id: string) => void
  selectedRequest?: { key: string; observation?: HttpObservation; label: string }
}
export default function BalanceComparison({ detail, loading, error, sample, data, onValidation, attemptId, onAttempt, selectedRequest }: Props) {
  const observations = useSyncExternalStore(subscribeHttpObservations, getHttpObservations)
  const attempt = detail?.attempts.find(a => a.id === attemptId) ?? null
  const visibleDetail = !loading && !error ? detail : null
  const flow = visibleDetail ? deriveFlow(visibleDetail, attempt) : null
  const browser = !sample && !loading && !error ? selectedRequest?.observation ?? observations.find(o => !!attempt?.requestId && o.requestId === attempt.requestId && o.method === 'POST') : undefined
  const processingServer = !sample && visibleDetail ? logicalInstance(attempt?.instanceId) : null
  const observedServer = browser?.server ?? null
  const entryObserved = browser?.entryProxy === 'nginx'
  const servers = [...new Set(['app-01', 'app-02', processingServer, observedServer].filter((s): s is string => !!s))]
  const transfer = visibleDetail?.transfer
  const scope = selectedRequest?.label ?? '선택 결제의 저장된 처리 시도'
  return <section className="panel comparison-panel" aria-labelledby="comparison-title" aria-busy={loading}>
    <div className="section-heading"><div><span className="eyebrow">REQUEST → TRANSACTION</span><h2 id="comparison-title">요청 경로와 트랜잭션</h2><p className="section-description">{sample ? '샘플 예시 · 실제 관측 아님' : scope}</p></div><button className="button secondary" onClick={onValidation}><Icon name="shield" />검증 상세</button></div>
    <div className="flow-selection">
      <div><span>선택 요청 키</span><code>{selectedRequest?.key ?? detail?.payment.requestKey ?? '결제 미선택'}</code><small>결제 ID: {detail?.payment.id ?? '미확인'}</small></div>
      <label>처리 시도 선택<select aria-label="흐름도 처리 시도" value={attemptId ?? ''} disabled={loading || !!error || !detail?.attempts.length} onChange={e => onAttempt(e.target.value)}>
        {!attempt && <option value={attemptId ?? ''}>{attemptId ? '선택 시도 미로딩 · 기록 더 불러오기' : detail?.attempts.length ? '이 요청의 시도 ID 미확인 · 직접 선택' : '시도 기록 없음'}</option>}
        {detail?.attempts.map((a, i) => <option key={a.id} value={a.id}>{i + 1}. {kindLabel(a.kind)} · {outcomeLabel(a.outcome)}</option>)}
      </select></label>
    </div>
    {loading ? <p className="empty-state" role="status">선택 요청의 기록을 불러오는 중입니다…</p> : error ? <p className="inline-error" role="alert">{error}</p> : !detail && <p className="detail-note">결제를 선택하면 저장된 실행 기록을 연결합니다. {selectedRequest ? '이 HTTP 요청의 결제 결과는 미확인입니다.' : ''}</p>}
    <p className="flow-legend">실선 ◉ 선택 시도 관측 · 점선 ○ 설계상 구성·미관측 · ✓ 커밋 확인 · ↶ T2 롤백 · ? 미확정 · ⚠ 불일치</p>
    <div className="request-flow" aria-label="요청부터 DB 결과까지의 계층">
      <div className={`flow-tier ${browser ? 'is-observed' : ''}`}><span className="eyebrow">01 / CLIENT</span><h3>사용자 웹 요청</h3><strong>{browser ? `HTTP ${browser.status ?? '응답 없음'}` : 'HTTP 관측 미연결'}</strong><p>{browser ? `${browser.durationMs} ms · 브라우저 왕복 관측` : '현재 탭에서 연결 가능한 POST 응답 기록 없음'}</p><small>응답 수신: {browser?.receivedAt ? dateTime(browser.receivedAt) : '미관측'}</small><code>브라우저 요청 ID: {browser?.clientRequestId ?? '미관측'}</code><code>서버 요청 ID: {attempt?.requestId ?? browser?.requestId ?? '미관측'}</code></div>
      <div className={`flow-tier entry-tier ${entryObserved ? 'is-observed path-observed' : ''}`}><span className="eyebrow">02 / ENTRY</span><h3>진입 경로</h3><strong>{sample ? '샘플 · 경유 관측 없음' : entryObserved ? '◉ Nginx 경유 확인' : '경유 정보 없음'}</strong><p>{entryObserved ? '선택 HTTP 응답 헤더 기준' : browser?.receivedAt ? '선택 응답에 프록시 식별 헤더 없음' : '현재 탭에서 요청을 실행하면 확인할 수 있습니다.'}</p><div className="entry-destination"><span>최종 응답 앱 서버</span><strong>{observedServer ?? '미관측'}</strong></div><details className="entry-help"><summary>관측 범위</summary>{entryObserved && <p><code>X-Lab-Entry-Proxy: nginx</code></p>}<p>현재 탭의 선택 POST 응답 기준입니다. 과거 기록이나 응답 유실 시 경유 여부를 추정하지 않습니다.</p>{import.meta.env.DEV && !entryObserved && <p>개발 설정은 Vite /api 프록시입니다. 실제 경유 관측과 구분합니다.</p>}<p>실패한 upstream 접속·재시도와 내부 처리 시간은 Nginx 로그 연동이 필요합니다.</p></details></div>
      <div className={`server-tier ${browser || processingServer ? 'path-observed' : ''}`}><span className="eyebrow">03 / APPLICATION</span><h3>앱 서버 계층</h3><div className="app-branches">{servers.map(server => {
        const processed = processingServer === server, responded = observedServer === server
        const last = !sample ? [...observations].reverse().find(o => o.server === server && o.receivedAt) : undefined
        return <div key={server} className={`app-node ${processed || responded ? 'is-observed' : 'is-designed'}`}><strong>{processed || responded ? '◉' : '○'} {server}</strong><span>{processed ? '선택 시도 처리 서버' : responded ? '선택 HTTP 응답 서버' : '설계상 구성·미관측'}</span>{processed && responded && <span>선택 HTTP 응답 서버</span>}<small>마지막 응답: {last?.receivedAt ? dateTime(last.receivedAt) : responded && browser?.receivedAt ? dateTime(browser.receivedAt) : '미관측'}</small></div>
      })}</div><small>최근 응답은 VM 전체 정상·생존 판정이 아닙니다.</small></div>
      <div className={`flow-tier flow-final ${flow ? `evidence-${flow.finalState}` : ''} ${flow?.execution && processingServer ? 'path-observed' : ''}`}><span className="eyebrow">04 / DATABASE</span><h3>DB 트랜잭션 · 최종 결과</h3><strong>{flow ? evidenceLabels[flow.finalState] : '○ 결제 결과 미확인'}</strong><p>{visibleDetail ? `${visibleDetail.payment.status} · ${visibleDetail.confirmation ?? '확정 여부 미관측'}` : '저장 결과 조회 필요'}</p><small>상세 관측 시각: {visibleDetail?.observedAt ? dateTime(visibleDetail.observedAt) : '미관측'}</small><p>현재 결제 최종 결과입니다. 재요청 서버의 실행 증거와 구분합니다.</p></div>
    </div>
    {attempt && visibleDetail && <div className="flow-attempt-meta"><strong>{kindLabel(attempt.kind)} · {outcomeLabel(attempt.outcome)}</strong><code>시도 ID: {attempt.id}</code><span>시도 등록: {dateTime(attempt.startedAt)} · 종료 기록: {attempt.finishedAt ? dateTime(attempt.finishedAt) : '없음'}</span></div>}
    {flow && <>
      <p className="detail-note">{flow.note}</p>
      <div className="transaction-boundaries"><div className={`stage-node evidence-${flow.nodes[0]!.state}`}><strong>{flow.nodes[0]!.title}</strong><span>{evidenceLabels[flow.nodes[0]!.state]}</span><small>{flow.nodes[0]!.note}</small></div><div className="t2-boundary"><span className="boundary-label">T2 · 결제 실행 트랜잭션 {flow.execution ? '선택 실행 시도' : '설계 흐름 · 선택 시도 실행 아님'}</span><ol className="execution-flow">{flow.nodes.slice(1).map(node => <li className={`stage-node evidence-${node.state}`} key={node.title}><strong>{node.title}</strong><span>{evidenceLabels[node.state]}</span><small>{node.note}</small></li>)}</ol></div></div>
      <div className={`t3-result ${flow.rollback ? 'evidence-rolledback' : ''}`}>{flow.t3}</div>
      {attempt && <details className="raw-observations"><summary>선택 시도 단계별 관측 · 원문과 시각</summary>{attempt.steps.length ? <ul>{attempt.steps.map((step, index) => <li key={index}><strong>{stageLabel(step.name)}</strong> · {step.scope === 'COMMITTED_RESULT' ? '커밋 결과 기록' : '실행 관측'}<code>{step.name}</code><small>{step.at ? dateTime(step.at) : '시각 미관측'}</small></li>)}</ul> : <p>관측 기록 없음 · 마지막 저장 관측 이후 진행 상태 확인 불가</p>}</details>}
    </>}
    <div className="compact-balances"><div><strong>커밋 당시 잔액 전 → 후</strong><p>현재 잔액으로 과거 값을 역산하지 않습니다.</p></div>{transfer ? <><div>구매자 <strong>{won(transfer.buyerBefore)} → {won(transfer.buyerAfter)}</strong></div><div>가맹점 <strong>{won(transfer.merchantBefore)} → {won(transfer.merchantAfter)}</strong></div></> : <p>조회된 커밋 잔액 기록 없음</p>}<span>전체 데이터 검증: {data.validation.valid ? '✓ 일치' : '⚠ 불일치'}{sample ? ' 예시' : ''}</span></div>
  </section>
}
