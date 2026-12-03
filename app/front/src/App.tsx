import { useCallback, useEffect, useRef, useState } from 'react'
import { paymentsApi } from './api/payments'
import { createUuid } from './lib/uuid'
import type { Dashboard, Experiment, PaymentDetail as Detail, PaymentRequest } from './types/payment'
import { dateTime, parseAmount, won } from './lib/format'
import { clearBatch, readBatch, readPendingRequest, saveBatch, savePendingRequest } from './lib/pending'
import { createBatch, rowOutcome, runPool } from './lib/batch'
import type { BatchConfig, BatchRow, BatchRun } from './lib/batch'
import { RequestError } from './api/client'
import { chooseAttemptId } from './lib/flow'
import BatchExperiment from './components/BatchExperiment'
import Icon from './components/Icon'
import WalletSummary from './components/WalletSummary'
import ExperimentPanel from './components/ExperimentPanel'
import PaymentTable from './components/PaymentTable'
import PaymentDetail from './components/PaymentDetail'
import ResetDialog from './components/ResetDialog'
import BalanceComparison from './components/BalanceComparison'
import SelectedPayment from './components/SelectedPayment'
import AttemptTimeline from './components/AttemptTimeline'
import PaymentMetrics from './components/PaymentMetrics'
import DataValidation from './components/DataValidation'
import type { IconName } from './components/Icon'

const messageOf = (error: unknown) => error instanceof Error ? error.message : '요청을 확인하지 못했습니다. 다시 조회해 주세요.'
const sections: { id: string; label: string; icon: IconName }[] = [
  { id: 'dashboard', label: '개요', icon: 'grid' },
  { id: 'experiment', label: '결제 실험', icon: 'flask' },
  { id: 'payments', label: '거래 내역', icon: 'list' },
  { id: 'payment-detail', label: '처리 상세', icon: 'layers' },
]

export default function App() {
  const sample = paymentsApi.mode === 'sample'
  const [data, setData] = useState<Dashboard | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [detail, setDetail] = useState<Detail | null>(null)
  const [loading, setLoading] = useState(true)
  const [detailLoading, setDetailLoading] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [detailError, setDetailError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [resetOpen, setResetOpen] = useState(false)
  const [adminMode, setAdminMode] = useState(false)
  const [moreBusy, setMoreBusy] = useState(false)
  const [pending, setPending] = useState<PaymentRequest | null>(() => readPendingRequest(sessionStorage))
  const [revision, setRevision] = useState(0)
  const [amount, setAmount] = useState('12000')
  const [experiment, setExperiment] = useState<Experiment>('NORMAL')
  const [search, setSearch] = useState('')
  const [activeSection, setActiveSection] = useState('dashboard')
  const refreshController = useRef<AbortController | null>(null)
  const actionInFlight = useRef(false)
  const initialSelection = useRef(true)
  const [batch, setBatch] = useState<BatchRun | null>(() => readBatch(sessionStorage))
  const [batchRunning, setBatchRunning] = useState(false)
  const [batchStopping, setBatchStopping] = useState(false)
  const batchStop = useRef(false)
  const [selectedBatchRowId, setSelectedBatchRowId] = useState<string | null>(null)
  const [attemptSelection, setAttemptSelection] = useState<{ paymentId: string; id: string } | null>(null)
  const unresolvedBatch = !!batch?.rows.some(row => rowOutcome(row) === '결과 미확정')

  const refresh = useCallback(async (preferredId?: string) => {
    refreshController.current?.abort()
    const controller = new AbortController()
    refreshController.current = controller
    setLoading(true)
    setLoadError(null)
    try {
      const next = await paymentsApi.getDashboard(controller.signal)
      if (controller.signal.aborted) return
      setData(next)
      const fallback = initialSelection.current ? next.payments.find(payment => payment.status === 'SUCCEEDED')?.id ?? next.payments[0]?.id ?? null : null
      initialSelection.current = false
      // 선택 ID는 첫 페이지 밖에서도 유지한다. 미확인 행의 null 선택을 임의 결제로 바꾸지 않는다.
      setSelectedId(current => preferredId ?? current ?? fallback)
      setRevision(value => value + 1)
    } catch (error) {
      if (!controller.signal.aborted) setLoadError(messageOf(error))
    } finally {
      if (!controller.signal.aborted) setLoading(false)
    }
  }, [])

  useEffect(() => { void refresh(); return () => refreshController.current?.abort() }, [refresh])
  useEffect(() => {
    const controller = new AbortController()
    setDetail(null)
    setDetailError(null)
    if (!selectedId) { setDetailLoading(false); return }
    setDetailLoading(true)
    void paymentsApi.getDetail(selectedId, controller.signal).then(next => {
      if (!controller.signal.aborted) setDetail(next)
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setDetailError(messageOf(error))
    }).finally(() => { if (!controller.signal.aborted) setDetailLoading(false) })
    return () => controller.abort()
  }, [selectedId, revision])

  async function submit(request: PaymentRequest) {
    if (!paymentsApi.canWrite || actionInFlight.current || unresolvedBatch) return
    actionInFlight.current = true
    setBusy(true)
    setNotice(null)
    setSelectedBatchRowId(null)
    setPending(request)
    savePendingRequest(sessionStorage, request)
    let preferredId: string | undefined
    try {
      const result = await paymentsApi.submit(request)
      if (result.confirmation === 'CONFIRMED') {
        setPending(null)
        savePendingRequest(sessionStorage, null)
      }
      preferredId = result.paymentId ?? undefined
      if (result.paymentId && result.attemptId) setAttemptSelection({ paymentId: result.paymentId, id: result.attemptId })
      setNotice(`${result.confirmation === 'CONFIRMED' ? '확정 응답' : '결과 확인 필요'}: ${result.message}`)
    } catch (error) {
      setNotice(`결과 확인 필요: ${messageOf(error)}`)
    } finally {
      await refresh(preferredId)
      setBusy(false)
      actionInFlight.current = false
    }
  }

  async function queryKey(request: PaymentRequest) {
    if (!paymentsApi.canWrite || actionInFlight.current) return
    actionInFlight.current = true
    setBusy(true)
    setSelectedBatchRowId(null)
    setAttemptSelection(null)
    let preferredId: string | undefined
    try {
      const result = await paymentsApi.getByKey(request.requestKey)
      preferredId = result.paymentId ?? undefined
      if (result.confirmation === 'CONFIRMED' && pending?.requestKey === request.requestKey) {
        setPending(null)
        savePendingRequest(sessionStorage, null)
      }
      setNotice(`${result.confirmation === 'CONFIRMED' ? '조회된 확정 결과' : '결과 확인 필요'}: ${result.message}`)
    } catch (error) { setNotice(`결과 확인 필요: ${messageOf(error)}`) }
    finally { await refresh(preferredId); setBusy(false); actionInFlight.current = false }
  }

  async function loadMore(kind: 'payments' | 'attempts') {
    if (moreBusy || loading || busy) return
    setMoreBusy(true)
    try {
      if (kind === 'payments' && data?.nextPaymentCursor) {
        const next = await paymentsApi.getPayments(data.nextPaymentCursor)
        setData(current => current ? { ...current, payments: [...current.payments, ...next.payments.filter(p => !current.payments.some(old => old.id === p.id))], nextPaymentCursor: next.nextCursor } : current)
      } else if (kind === 'attempts' && detail?.nextAttemptCursor) {
        const id = detail.payment.id
        const next = await paymentsApi.getAttempts(id, detail.nextAttemptCursor)
        setDetail(current => current?.payment.id === id ? { ...current, attempts: [...current.attempts, ...next.attempts.filter(a => !current.attempts.some(old => old.id === a.id))], nextAttemptCursor: next.nextCursor } : current)
      }
    } catch (error) { setNotice(`추가 조회 오류: ${messageOf(error)}`) }
    finally { setMoreBusy(false) }
  }

  async function reset() {
    if (!paymentsApi.canWrite || !paymentsApi.testActionsEnabled || actionInFlight.current || pending || unresolvedBatch) return
    actionInFlight.current = true
    setBusy(true)
    try {
      await paymentsApi.reset()
      setSelectedId(null)
      setSelectedBatchRowId(null)
      setBatch(null)
      clearBatch(sessionStorage)
      setResetOpen(false)
      setNotice('테스트 데이터 초기화 응답을 수신했습니다. 재조회된 데이터를 확인하세요.')
    } catch (error) {
      setResetOpen(false)
      setNotice(`초기화 결과 확인 필요: ${messageOf(error)}`)
    } finally {
      await refresh()
      setBusy(false)
      actionInFlight.current = false
    }
  }

  const selected = data?.payments.find(payment => payment.id === selectedId) ?? (detail?.payment.id === selectedId ? detail.payment : null)
  const selectedDetail = detail?.payment.id === selectedId ? detail : null
  const selectedBatchRow = batch?.rows.find(row => row.id === selectedBatchRowId)
  // 응답 유실 행은 GET으로 결제를 찾더라도 원 POST의 시도 ID를 추정하지 않는다.
  const selectedAttemptId = chooseAttemptId(selectedDetail, attemptSelection?.paymentId === selectedId ? attemptSelection.id : null, selectedBatchRow ? selectedBatchRow.result?.attemptId ?? null : undefined)
  const parsedAmount = parseAmount(amount)
  const buyer = data?.wallets.find(wallet => wallet.role === 'BUYER')
  const merchant = data?.wallets.find(wallet => wallet.role === 'MERCHANT')
  const refreshing = loading || busy || moreBusy
  const actionsBlocked = !paymentsApi.canWrite || refreshing || !!pending || unresolvedBatch || !!loadError || data?.validation.valid !== true
  const canCreate = !actionsBlocked && parsedAmount !== null && !!buyer && !!merchant && buyer.id !== merchant.id
  const canReplay = !actionsBlocked && !!selected && (selected.experiment === 'NORMAL' || paymentsApi.testActionsEnabled)
  const connectionLabel = sample ? '샘플 · API 미조회' : loading ? '조회 중' : loadError ? '마지막 조회 실패' : data ? '마지막 조회 성공' : '조회 전'
  const connectionTone = sample ? 'sample' : loadError ? 'error' : loading || !data ? 'pending' : 'success'

  async function runBatch(config: BatchConfig) {
    if (actionsBlocked || actionInFlight.current || !buyer || !merchant || config.kind === 'FAIL_AFTER_DEBIT' && !paymentsApi.testActionsEnabled) return
    let current = createBatch(config, buyer.id, merchant.id)
    if (!saveBatch(sessionStorage, current)) { setNotice('브라우저 저장소에 요청을 보존할 수 없어 일괄 발행을 시작하지 않았습니다.'); return }
    actionInFlight.current = true
    batchStop.current = false
    setBatchStopping(false)
    setBatchRunning(true)
    setBusy(true)
    setBatch(current)
    setSelectedBatchRowId(null)
    setNotice(null)
    function update(id: string, patch: Partial<BatchRow>): boolean {
      current = { ...current, rows: current.rows.map(row => row.id === id ? { ...row, ...patch } : row) }
      setBatch(current)
      const saved = saveBatch(sessionStorage, current)
      if (!saved) { batchStop.current = true; setBatchStopping(true); setNotice('저장소 기록에 실패했습니다. 추가 발행을 중단하며 이미 발행된 요청은 원 키로 확인해야 합니다.') }
      return saved
    }
    try {
      await runPool(current.rows, config.concurrency, async row => {
        if (!update(row.id, { state: 'sending' })) { update(row.id, { state: 'stopped' }); return }
        try {
          const result = await paymentsApi.submit(row.request)
          update(row.id, { state: 'finished', result, observation: result.observation })
        } catch (error) {
          update(row.id, { state: 'unknown', error: messageOf(error), observation: error instanceof RequestError ? error.observation : undefined })
        }
      }, () => batchStop.current)
    } finally {
      current = { ...current, rows: current.rows.map(row => row.state === 'queued' ? { ...row, state: 'stopped' } : row) }
      setBatch(current)
      saveBatch(sessionStorage, current)
      await refresh()
      setBatchRunning(false)
      setBusy(false)
      actionInFlight.current = false
    }
  }
  async function queryBatchKey(key: string) {
    if (actionInFlight.current || !paymentsApi.canWrite || !batch) return
    actionInFlight.current = true
    setBusy(true)
    if (batch.rows.find(row => row.id === selectedBatchRowId)?.request.requestKey !== key) {
      setSelectedBatchRowId(null)
      setAttemptSelection(null)
    }
    try {
      const resolution = await paymentsApi.getByKey(key)
      const next = { ...batch, rows: batch.rows.map(row => row.request.requestKey === key && row.state !== 'queued' && row.state !== 'stopped' ? { ...row, resolution } : row) }
      setBatch(next)
      if (!saveBatch(sessionStorage, next)) setNotice('수동 조회 결과를 저장하지 못했습니다. 원 요청 키는 유지됩니다.')
      await refresh(resolution.paymentId ?? undefined)
    } catch (error) { setNotice(`일괄 요청 결과 확인 필요: ${messageOf(error)}`) }
    finally { setBusy(false); actionInFlight.current = false }
  }
  function selectBatchRow(row: BatchRow) {
    setSelectedBatchRowId(row.id)
    const paymentId = row.result?.paymentId ?? row.resolution?.paymentId ?? null
    setSelectedId(paymentId)
    setAttemptSelection(paymentId && row.result?.attemptId ? { paymentId, id: row.result.attemptId } : null)
    goToSection('comparison-title')
  }
  function selectAttempt(id: string) {
    if (!selectedId) return
    setAttemptSelection({ paymentId: selectedId, id })
    setSelectedBatchRowId(null)
  }

  function goToSection(id: string) {
    const element = document.getElementById(id)
    if (!element) return
    if (sections.some(section => section.id === id)) setActiveSection(id)
    element?.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth', block: 'start' })
    element?.focus({ preventScroll: true })
  }
  function runNew(nextExperiment: Experiment) {
    if (!canCreate || parsedAmount === null || !buyer || !merchant || (nextExperiment === 'FAIL_AFTER_DEBIT' && !paymentsApi.testActionsEnabled)) return
    setExperiment(nextExperiment)
    void submit({ requestKey: createUuid(), amount: parsedAmount, buyerWalletId: buyer.id, merchantWalletId: merchant.id, experiment: nextExperiment })
  }
  function replaySelected() {
    if (!canReplay || !selected) return
    void submit({ requestKey: selected.requestKey, amount: selected.amount, buyerWalletId: selected.buyerWalletId, merchantWalletId: selected.merchantWalletId, experiment: selected.experiment })
  }
  function refreshAll() { setNotice(null); void refresh() }
  function toggleAdmin() {
    if (refreshing || !paymentsApi.testActionsAvailable) return
    const enabled = !adminMode
    paymentsApi.setAdminMode(enabled)
    setAdminMode(enabled)
    if (!enabled) setExperiment('NORMAL')
  }

  return <div className="app-shell">
    <a href="#main" className="skip-link">본문 바로가기</a>
    <header className="app-header">
      <a href="#dashboard" className="project-brand" onClick={event => { event.preventDefault(); goToSection('dashboard') }}><span className="brand-mark"><Icon name="arrows" /></span><span><strong>Payment Lab</strong><small>트랜잭션 검증</small></span></a>
      <nav className="top-navigation" aria-label="섹션 이동">{sections.map(section => <a key={section.id} className={activeSection === section.id ? 'active' : ''} href={`#${section.id}`} aria-current={activeSection === section.id ? 'location' : undefined} onClick={event => { event.preventDefault(); goToSection(section.id) }}>{section.label}</a>)}</nav>
      <div className="toolbar-actions"><button className="icon-button toolbar-refresh" aria-label="새로고침" title="잔액과 기록 새로고침" disabled={refreshing} onClick={refreshAll}><Icon name="refresh" className={loading ? 'spinning' : ''} /></button><div className="environment-label"><strong>{sample ? '샘플 · 조회 전용' : '실제 API 모드'}</strong><span>{import.meta.env.DEV ? 'Vite 개발 환경' : '프로덕션 빌드'}</span></div></div>
    </header>
    <div className="workspace-layout">
      <aside className="icon-rail" aria-label="빠른 섹션 이동">{sections.map(section => <a key={section.id} className={`rail-link${activeSection === section.id ? ' active' : ''}`} href={`#${section.id}`} aria-label={section.label} title={section.label} aria-current={activeSection === section.id ? 'location' : undefined} onClick={event => { event.preventDefault(); goToSection(section.id) }}><Icon name={section.icon} /><span className="rail-tooltip">{section.label}</span></a>)}</aside>
      <div className="main-shell">
      <main id="main" tabIndex={-1} className="main-panel">
        <section id="dashboard" tabIndex={-1} className="section-anchor dashboard-intro" aria-labelledby="page-title">
          <div className="page-heading"><div><span className="eyebrow">PAYMENT LAB <span className="eyebrow-divider">/</span> OVERVIEW</span><h1 id="page-title">결제 트랜잭션 실험실</h1><p>정상 처리 · 롤백 · 중복 요청을 검증하고, 잔액과 기록의 변화를 확인하세요.</p></div><span className={`connection-status connection-${connectionTone}`}><span />{connectionLabel}</span></div>
          <div className={`source-banner${sample ? '' : ' api-banner'}`}><Icon name="info" /><p><strong>{sample ? '샘플 데이터로 화면을 확인하고 있습니다.' : '실제 API 모드 · 서버 응답 기준'}</strong><span>{sample ? '모든 값과 실행 단계는 고정 예시입니다. 실제 DB 결과나 과제 증빙이 아닙니다.' : '요약·목록·상세는 각기 다른 조회 시점입니다. 연결 오류를 샘플 데이터로 대체하지 않습니다.'}</span></p></div>
        </section>
        <div className="observation-line"><span>{sample ? '샘플 기준 시각' : '서버 관측 기준 시각'} <time>{data ? dateTime(data.observedAt) : '—'}</time></span><span>{data ? `전체 결제 ${data.totalPayments}건 · 요청 시도 ${data.totalAttempts}회` : '요청 완료 후 재조회 · 수동 새로고침'}</span></div>
        {pending && <section className="pending-banner" role="alert"><strong><Icon name="alert" />결과 확인 필요 · 새 결제 전에 기존 요청을 확인하세요.</strong><p>{won(pending.amount)} · <code>{pending.requestKey}</code></p><p>확정 결과가 확인되지 않은 요청입니다. 결제 실패로 판정하지 않습니다.</p><div className="pending-actions"><button className="button secondary" disabled={!paymentsApi.canWrite || refreshing} onClick={() => void queryKey(pending)}>같은 키로 결과 조회</button><button className="button secondary" disabled={!paymentsApi.canWrite || refreshing || (pending.experiment === 'FAIL_AFTER_DEBIT' && !paymentsApi.testActionsEnabled) || data?.validation.valid !== true} onClick={() => void submit(pending)}>같은 키·내용 재요청</button></div></section>}
        {notice && <div className="notice" role="status">{notice}</div>}
        {loadError && <div className="inline-error" role="alert"><strong>조회하지 못했습니다.</strong> {loadError}{data && <p>아래는 마지막 조회 값입니다. 최신 상태가 확인될 때까지 결제 실행을 제한합니다.</p>}</div>}
        {loading && !data ? <div className="initial-loading" role="status"><span className="loading-marker" /><h2>잔액과 결제 기록을 불러오고 있습니다.</h2><p>서버의 결과를 기다리고 있습니다.</p></div> : data ? <div className="dashboard-content" aria-busy={loading}>
          <div className="overview-grid"><WalletSummary data={data} sample={sample} onNormal={() => { setExperiment('NORMAL'); goToSection('experiment') }} onRollback={() => { setExperiment('FAIL_AFTER_DEBIT'); goToSection('experiment') }} /><PaymentMetrics data={data} /></div>
          <BalanceComparison detail={selectedDetail} loading={detailLoading} error={detailError} sample={sample} data={data} onValidation={() => goToSection('validation')} attemptId={selectedAttemptId} onAttempt={selectAttempt} selectedRequest={selectedBatchRow ? { key: selectedBatchRow.request.requestKey, observation: selectedBatchRow.observation, label: '현재 실험 · 선택 HTTP 요청' } : undefined} />
          <div className="experiment-grid">
          <ExperimentPanel wallets={data.wallets} selected={selected} gateway={paymentsApi} busy={refreshing || !!loadError || !data.validation.valid} unresolved={!!pending || unresolvedBatch} amount={amount} experiment={experiment} adminActive={adminMode && paymentsApi.testActionsEnabled} onAdmin={toggleAdmin} onAmountChange={setAmount} onExperimentChange={setExperiment} onRun={runNew} onReplay={replaySelected} onReset={() => setResetOpen(true)} />
          <SelectedPayment detail={selectedDetail} loading={detailLoading} error={detailError} canReplay={canReplay} onReplay={replaySelected} />
          </div>
          <BatchExperiment run={batch} running={batchRunning} stopping={batchStopping} blocked={actionsBlocked} faultEnabled={paymentsApi.testActionsEnabled} sample={sample} selectedRowId={selectedBatchRowId} onRun={config => void runBatch(config)} onStop={() => { batchStop.current = true; setBatchStopping(true) }} onSelect={selectBatchRow} onQuery={key => void queryBatchKey(key)} queryBusy={refreshing} />
          <div className="transactions-toolbar"><div className="search-field"><Icon name="search" /><label className="sr-only" htmlFor="payment-search">결제 검색</label><input id="payment-search" type="search" placeholder="결제 ID · 요청 키 · 금액 검색" value={search} onChange={event => setSearch(event.target.value)} aria-describedby="search-scope" /></div><span id="search-scope">현재 불러온 목록 {data.payments.length}건 내 검색</span></div>
          <PaymentTable payments={data.payments} wallets={data.wallets} selectedId={selectedId} onSelect={id => { setSelectedId(id); setAttemptSelection(null); setSelectedBatchRowId(null) }} nextCursor={data.nextPaymentCursor} onMore={() => void loadMore('payments')} busy={refreshing} search={search} />
          <div className="details-grid"><PaymentDetail detail={selectedDetail} loading={detailLoading} error={detailError} sample={sample} /><AttemptTimeline detail={selectedDetail} loading={detailLoading} error={detailError} onMore={() => void loadMore('attempts')} moreBusy={refreshing} sample={sample} selectedId={selectedAttemptId} onSelect={selectAttempt} /></div>
          {selected?.status === 'PROCESSING' && !sample && <button className="button secondary" disabled={refreshing} onClick={() => void queryKey(selected)}>선택한 요청의 결과 조회</button>}
          <DataValidation data={data} sample={sample} />
        </div> : <div className="panel empty-state"><Icon name="database" /><h2>표시할 서버 데이터가 없습니다.</h2><p>연결 설정과 API 계약을 확인한 뒤 새로고침해 주세요.</p></div>}
      </main>
      <footer className="page-footer"><span><Icon name="arrows" />Payment Lab</span><p>가상 잔액 전용 · 실제 결제를 처리하지 않습니다.</p><span>{sample ? '샘플 / 조회 전용' : '서버 응답 / 수동 갱신'}</span></footer>
    </div>
    </div>
    {resetOpen && <ResetDialog busy={busy} onCancel={() => setResetOpen(false)} onConfirm={() => void reset()} />}
  </div>
}
