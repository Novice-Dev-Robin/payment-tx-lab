import { useState } from 'react'
import type { BatchConfig, BatchKind, BatchRow, BatchRun } from '../lib/batch'
import { rowOutcome, summarizeBatch, validBatch } from '../lib/batch'
import { dateTime } from '../lib/format'
interface Props { run: BatchRun | null; running: boolean; stopping: boolean; blocked: boolean; queryBusy: boolean; faultEnabled: boolean; sample: boolean; selectedRowId: string | null; onRun: (config: BatchConfig) => void; onStop: () => void; onSelect: (row: BatchRow) => void; onQuery: (key: string) => void }
export default function BatchExperiment(props: Props) {
  const [total, setTotal] = useState('20'), [concurrency, setConcurrency] = useState('5'), [amount, setAmount] = useState('100')
  const [kind, setKind] = useState<BatchKind>('NORMAL')
  const config: BatchConfig = { total: /^\d+$/.test(total) ? Number(total) : NaN, concurrency: /^\d+$/.test(concurrency) ? Number(concurrency) : NaN, amount: /^\d+$/.test(amount) ? Number(amount) : NaN, kind }
  const valid = validBatch(config)
  const summary = props.run ? summarizeBatch(props.run) : null
  const unresolved = props.run?.rows.filter(row => rowOutcome(row) === '결과 미확정') ?? []
  return <section className="panel batch-panel" aria-labelledby="batch-title">
    <div className="section-heading"><div><span className="eyebrow">SMALL BATCH EXPERIMENT</span><h2 id="batch-title">소규모 동시 요청 실험</h2><p className="section-description">브라우저 실험 · 동시 요청 수는 RPS가 아니며 정밀 부하 시험은 k6로 수행합니다.</p></div></div>
    <form onSubmit={event => { event.preventDefault(); if (valid && !props.blocked) props.onRun(config) }}>
      <fieldset disabled={props.running || props.sample} className="batch-fields"><label>전체 요청 수<input aria-label="전체 요청 수" inputMode="numeric" value={total} onChange={e => setTotal(e.target.value)} /><small>1~100건</small></label><label>최대 동시 요청 수<input aria-label="최대 동시 요청 수" inputMode="numeric" value={concurrency} onChange={e => setConcurrency(e.target.value)} /><small>1~10건</small></label><label>건당 금액<input aria-label="일괄 건당 금액" inputMode="numeric" value={amount} onChange={e => setAmount(e.target.value)} /><small>1~1,000,000,000원</small></label><label>실험 유형<select value={kind} onChange={e => setKind(e.target.value as BatchKind)} aria-label="일괄 실험 유형"><option value="NORMAL">서로 다른 키 · 정상 결제</option><option value="DUPLICATE">같은 키·내용 · 중복 요청</option><option value="FAIL_AFTER_DEBIT" disabled={!props.faultEnabled}>서로 다른 키 · 차감 직후 오류</option></select></label></fieldset>
      {!valid && <p className="input-error detail-note" role="alert">요청 수·동시 수·금액 범위의 정수를 입력하세요.</p>}
      <div className="batch-actions"><button className="button primary" disabled={props.blocked || !valid || kind === 'FAIL_AFTER_DEBIT' && !props.faultEnabled}>일괄 실험 실행</button><button type="button" className="button secondary" disabled={!props.running || props.stopping} onClick={props.onStop}>{props.stopping ? '미발행 요청 중단 중…' : '미발행 요청 중단'}</button><span>{props.sample ? '샘플 모드 · 조회 전용' : '자동 재시도 없음 · 이미 발행된 POST는 결과를 기다립니다.'}</span></div>
    </form>
    {props.run && summary && <div className="batch-results">
      <p className="detail-note"><strong>현재 실험</strong> <code>{props.run.id}</code> · 이전 실험·요약 조회 요청은 집계하지 않습니다.</p>
      <div className="batch-stats">{[
        ['예정', props.run.config.total], ['발행', summary.issued], ['미발행 대기', summary.queued], ['응답 대기', summary.waiting], ['응답 수신', summary.received], ['미발행 중단', summary.stopped],
        ['성공 결과 확인', summary.outcomes['성공'] ?? 0], ['거부', summary.outcomes['거부'] ?? 0], ['롤백', summary.outcomes['롤백'] ?? 0], ['시스템 실패', summary.outcomes['시스템 실패'] ?? 0], ['결과 미확정', summary.outcomes['결과 미확정'] ?? 0], ['확인된 고유 결제', summary.known], ['성공한 고유 결제', summary.succeeded],
      ].map(([label, value]) => <div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>
      <p className="detail-note">현재 실험의 POST 응답 서버 분포: {Object.entries(summary.servers).map(([server, count]) => `${server} ${count}건`).join(' · ') || '응답 관측 없음'}</p>
      <p className="detail-note">HTTP 200·201, 응답 수신 건수, 고유 성공 결제 수는 서로 다릅니다. 재요청의 성공은 추가 금액 이동을 의미하지 않습니다.</p>
      {!!unresolved.length && <div className="pending-banner"><strong>현재 실험 미확정 요청 · 새로고침 후에도 원 키·내용 보존</strong><p>404·연결 오류만으로 결제 실패를 확정하지 않습니다.</p>{[...new Set(unresolved.map(row => row.request.requestKey))].map(key => <button key={key} className="button secondary batch-query" disabled={props.queryBusy || props.sample} onClick={() => props.onQuery(key)}>같은 키로 결과 조회 · {key}</button>)}</div>}
      <div className="table-scroll batch-table"><table><thead><tr><th>요청 선택</th><th>원 요청 키</th><th>결과</th><th>HTTP · 응답 서버</th><th>관측 시각 · 시간</th></tr></thead><tbody>{props.run.rows.map((row, index) => <tr key={row.id} className={row.id === props.selectedRowId ? 'selected-row' : ''}><td><button className="button secondary" disabled={row.state === 'queued' || row.state === 'sending' || row.state === 'stopped'} onClick={() => props.onSelect(row)}>#{index + 1} 흐름 보기</button><code>{row.id}</code></td><td><code>{row.request.requestKey}</code><small>결제 {row.result?.paymentId ?? row.resolution?.paymentId ?? '미확인'}</small><small>시도 {row.result?.attemptId ?? '미확인'}</small></td><td>{rowOutcome(row)}<small>{row.error ?? row.result?.message}</small>{row.resolution && <small>수동 결과 조회: {row.resolution.message}</small>}</td><td>{row.observation?.status ?? '—'} · {row.observation?.server ?? '미관측'}<small>서버 요청 ID {row.result?.requestId ?? row.observation?.requestId ?? '미관측'}</small></td><td>{row.observation?.receivedAt ? dateTime(row.observation.receivedAt) : '미관측'}<small>{row.observation ? `${row.observation.durationMs} ms` : '—'}</small></td></tr>)}</tbody></table></div>
    </div>}
  </section>
}
