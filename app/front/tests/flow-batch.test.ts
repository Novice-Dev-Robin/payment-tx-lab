import test from 'node:test'
import assert from 'node:assert/strict'
import { chooseAttemptId, deriveFlow, stageLabel } from '../src/lib/flow.ts'
import { createBatch, rowOutcome, runPool, summarizeBatch, validBatch } from '../src/lib/batch.ts'
import { readBatch, saveBatch } from '../src/lib/pending.ts'
import { logicalInstance, requestJson, RequestError } from '../src/api/client.ts'
import type { BatchRun } from '../src/lib/batch.ts'
import type { PaymentAttempt, PaymentDetail } from '../src/types/payment.ts'

const at = '2026-12-02T00:00:00Z'
const attempt: PaymentAttempt = { id: 'a', requestId: 'r', kind: 'EXECUTE', instanceId: 'app-01', outcome: 'SUCCEEDED', startedAt: at, finishedAt: at, error: null, steps: [
  { name: 'REQUEST_REGISTRATION_COMMITTED', scope: 'COMMITTED_RESULT', at, note: null },
  ...['PAYMENT_LOCK_ACQUIRED', 'WALLETS_LOCK_ACQUIRED', 'BUYER_DEBIT_EXECUTED', 'MERCHANT_CREDIT_EXECUTED', 'TRANSFER_INSERT_EXECUTED', 'SUCCESS_STATUS_UPDATED'].map(name => ({ name, scope: 'EXECUTION_OBSERVATION' as const, at, note: null })),
  { name: 'PAYMENT_AND_TRANSFER_RECORDED', scope: 'COMMITTED_RESULT', at, note: null },
] }
const detail: PaymentDetail = { payment: { id: 'p', requestKey: 'original-key', buyerWalletId: 'buyer', merchantWalletId: 'merchant', amount: 100, experiment: 'NORMAL', status: 'SUCCEEDED', createdAt: at, attemptCount: 1, resultMessage: null }, confirmation: 'CONFIRMED', observedAt: at,
  transfer: { id: 't', amount: 100, committedAt: at, buyerBefore: 1000, buyerAfter: 900, merchantBefore: 0, merchantAfter: 100 }, attempts: [attempt] }
const config = { total: 20, concurrency: 5, amount: 100, kind: 'NORMAL' as const }

test('SQL 실행 관측과 최종 커밋을 분리한다', () => {
  const result = deriveFlow(detail, attempt)
  assert.equal(result.finalState, 'committed')
  assert.equal(result.nodes[2]?.state, 'observed')
  assert.equal(result.nodes[0]?.state, 'committed')
  assert.equal(result.nodes[5]?.state, 'committed')
})
test('차감 후 T2 전체 롤백과 별도 T3 결과 기록을 구분한다', () => {
  const aborted = { ...attempt, outcome: 'ROLLED_BACK', steps: attempt.steps.slice(0, 4).concat({ name: 'EXECUTION_ROLLBACK_CONFIRMED', scope: 'EXECUTION_OBSERVATION', at, note: null }) }
  const result = deriveFlow({ ...detail, payment: { ...detail.payment, status: 'ROLLED_BACK' }, transfer: null }, aborted)
  assert.equal(result.finalState, 'rolledback')
  assert.equal(result.nodes[2]?.state, 'rolledback')
  assert.equal(result.nodes[3]?.state, 'absent')
  assert.match(result.t3, /T3.*확인/)
  assert.match(result.nodes[2]?.note ?? '', /최종 반영 취소/)
})
test('잔액 부족에서 관측되지 않은 차감을 만들어내지 않는다', () => {
  const rejected = { ...attempt, outcome: 'REJECTED', steps: attempt.steps.slice(0, 3).concat({ name: 'EXECUTION_ROLLBACK_CONFIRMED', scope: 'EXECUTION_OBSERVATION', at, note: null }) }
  const result = deriveFlow({ ...detail, payment: { ...detail.payment, status: 'REJECTED' }, transfer: null }, rejected)
  assert.equal(result.rollback, true)
  assert.equal(result.nodes[2]?.state, 'absent')
})
test('재요청 서버에 최초 실행을 귀속시키지 않는다', () => {
  const replay = { ...attempt, kind: 'REPLAY', outcome: 'REPLAYED', instanceId: 'app-02', steps: [{ name: 'REQUEST_REGISTERED', scope: 'EXECUTION_OBSERVATION' as const, at, note: null }] }
  const result = deriveFlow(detail, replay)
  assert.equal(result.finalState, 'committed')
  assert.equal(result.execution, false)
  assert.ok(result.nodes.slice(1).every(n => n.state === 'absent'))
})
test('응답 유실 후 GET으로 결제를 찾아도 최신 시도를 원 POST에 귀속시키지 않는다', () => {
  const found = { ...detail, attempts: [{ ...attempt, id: 'other-request', instanceId: 'app-02', kind: 'REPLAY', outcome: 'REPLAYED' }, attempt] }
  assert.equal(chooseAttemptId(found, null, null), null)
  assert.equal(chooseAttemptId(found, 'other-request', 'a'), 'a')
  assert.equal(chooseAttemptId(found, null, 'unloaded-original'), 'unloaded-original')
  assert.equal(chooseAttemptId(found, null), 'other-request')
})
test('PROCESSING·기록 없음·네트워크 미확정에서 롤백·중단 지점을 추측하지 않는다', () => {
  const pending = { ...detail, confirmation: 'REQUIRED' as const, payment: { ...detail.payment, status: 'PROCESSING' as const }, transfer: null }
  const result = deriveFlow(pending, { ...attempt, outcome: 'STARTED', finishedAt: null, steps: [] })
  assert.equal(result.finalState, 'unknown')
  assert.equal(result.rollback, false)
  assert.match(result.note, /마지막 저장 관측 이후/)
  assert.equal(deriveFlow(pending, null).finalState, 'unknown')
})
test('알 수 없는 단계는 보조 원문을 보존하고 판정을 확장하지 않는다', () => {
  assert.equal(stageLabel('FUTURE_STAGE'), '알 수 없는 단계')
  const future = { ...attempt, steps: [{ name: 'FUTURE_STAGE', scope: 'EXECUTION_OBSERVATION' as const, at, note: null }] }
  assert.equal(deriveFlow(detail, future).nodes[2]?.state, 'absent')
  assert.equal(future.steps[0]?.name, 'FUTURE_STAGE')
})
test('성공·transfer·금액·scope·시도 결과 불일치를 숨기지 않는다', () => {
  assert.equal(deriveFlow({ ...detail, transfer: null }, attempt).finalState, 'inconsistent')
  assert.equal(deriveFlow({ ...detail, transfer: { ...detail.transfer!, buyerAfter: 999 } }, attempt).finalState, 'inconsistent')
  assert.equal(deriveFlow({ ...detail, payment: { ...detail.payment, status: 'ROLLED_BACK' } }, attempt).finalState, 'inconsistent')
  assert.equal(deriveFlow(detail, { ...attempt, steps: [{ name: 'BUYER_DEBIT_EXECUTED', at, note: null, scope: 'COMMITTED_RESULT' }] }).finalState, 'inconsistent')
})
test('일괄 입력 경계와 원 요청 옵션·키를 보존한다', () => {
  for (const patch of [{ total: 101 }, { total: 0 }, { concurrency: 11 }, { concurrency: 1.5 }, { amount: 0 }, { amount: 1e9 + 1 }]) assert.equal(validBatch({ ...config, ...patch }), false)
  const unique = createBatch(config, 'buyer', 'merchant')
  assert.equal(new Set(unique.rows.map(r => r.request.requestKey)).size, 20)
  const duplicate = createBatch({ ...config, kind: 'DUPLICATE' }, 'buyer', 'merchant')
  assert.equal(new Set(duplicate.rows.map(r => r.request.requestKey)).size, 1)
  assert.equal(new Set(duplicate.rows.map(r => r.id)).size, 20)
  const fault = createBatch({ ...config, kind: 'FAIL_AFTER_DEBIT' }, 'buyer', 'merchant')
  assert.ok(fault.rows.every(r => r.request.experiment === 'FAIL_AFTER_DEBIT'))
})
test('총 20건 실행 풀이 최대 동시 5건을 지키며 각각 한 번만 발행한다', async () => {
  let active = 0, peak = 0
  const seen = new Set<number>()
  await runPool(Array.from({ length: 20 }, (_, i) => i), 5, async i => {
    active++; peak = Math.max(peak, active); assert.ok(!seen.has(i)); seen.add(i)
    await new Promise(resolve => setTimeout(resolve, 1)); active--
  }, () => false)
  assert.equal(peak, 5); assert.equal(seen.size, 20)
})
test('중단은 미발행만 막고 발행된 작업 다섯 개는 완료한다', async () => {
  let stop = false, completed = 0, issued = 0
  await runPool(Array.from({ length: 20 }, (_, i) => i), 5, async () => {
    issued++
    await new Promise(resolve => setTimeout(resolve, 1))
    stop = true; completed++
  }, () => stop)
  assert.equal(issued, 5); assert.equal(completed, 5)
})
test('중복 응답 20회와 성공한 고유 결제 한 건을 분리한다', () => {
  const run = createBatch({ ...config, kind: 'DUPLICATE' }, 'buyer', 'merchant')
  for (const row of run.rows) {
    row.state = 'finished'; row.result = { paymentId: 'p', confirmation: 'CONFIRMED', status: 'SUCCEEDED', message: '기존 결과' }
    row.observation = { clientRequestId: row.id, requestId: 'r', server: 'app-01', status: 200, durationMs: 1, method: 'POST', receivedAt: at }
  }
  const summary = summarizeBatch(run)
  assert.equal(summary.issued, 20); assert.equal(summary.received, 20)
  assert.equal(summary.known, 1); assert.equal(summary.succeeded, 1); assert.equal(summary.servers['app-01'], 20)
})
test('부분 거부·롤백·미확정·미발행과 수동 조회를 별도로 집계한다', () => {
  const run = createBatch({ ...config, total: 5 }, 'buyer', 'merchant')
  run.rows[0] = { ...run.rows[0]!, state: 'finished', result: { paymentId: null, confirmation: 'CONFIRMED', message: '입력 거부' } }
  run.rows[1] = { ...run.rows[1]!, state: 'finished', result: { paymentId: 'p', confirmation: 'CONFIRMED', status: 'ROLLED_BACK', message: '오류 주입' } }
  run.rows[2] = { ...run.rows[2]!, state: 'unknown', error: '연결 단절' }
  run.rows[3] = { ...run.rows[3]!, state: 'stopped' }
  assert.equal(rowOutcome(run.rows[2]!), '결과 미확정')
  assert.equal(summarizeBatch(run).received, 0)
  run.rows[2]!.resolution = { paymentId: 'p2', confirmation: 'CONFIRMED', status: 'SUCCEEDED', message: '수동 조회' }
  const summary = summarizeBatch(run)
  assert.equal(summary.received, 0); assert.equal(summary.issued, 3); assert.equal(summary.succeeded, 1)
  assert.equal(summary.outcomes['거부'], 1); assert.equal(summary.outcomes['롤백'], 1)
})
test('새로고침 시 발행 중 요청은 미확정, 미발행은 중단으로 복원하며 키·옵션을 유지한다', () => {
  const memory = new Map<string, string>()
  const storage = { getItem: (key: string) => memory.get(key) ?? null, setItem: (key: string, value: string) => { memory.set(key, value) } }
  const run: BatchRun = createBatch({ ...config, kind: 'FAIL_AFTER_DEBIT' }, 'buyer', 'merchant')
  run.rows[0]!.state = 'sending'
  assert.equal(saveBatch(storage, run), true)
  const restored = readBatch(storage)!
  assert.equal(restored.rows[0]?.state, 'unknown'); assert.equal(restored.rows[1]?.state, 'stopped')
  assert.deepEqual(restored.rows.map(r => r.request), run.rows.map(r => r.request))
  assert.equal(readBatch({ getItem: () => '{broken' }), null)
  assert.equal(saveBatch({ setItem() { throw new Error('quota') } }, run), false)
})
test('응답 헤더·서버 생성 요청 ID를 연결하며 GET 응답과 POST 관측을 구분한다', async t => {
  const requestId = '00000000-0000-4000-8000-000000000003'
  t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({ requestId }), { headers: { 'X-Request-Id': requestId, 'X-App-Instance': 'app-02', 'X-Lab-Entry-Proxy': 'nginx' } }))
  let observed
  await requestJson('/test', v => v, { method: 'POST' }, true, value => { observed = value })
  assert.equal(observed!.server, 'app-02'); assert.equal(observed!.requestId, requestId); assert.equal(observed!.method, 'POST')
  assert.ok(observed!.receivedAt)
  assert.equal(observed!.entryProxy, 'nginx')
  assert.equal(logicalInstance('private.internal.example'), null)
})
test('프록시 헤더가 없거나 알 수 없는 값이면 Nginx 경유를 추정하지 않는다', async t => {
  for (const value of [null, 'other-proxy']) {
    const headers = value ? { 'X-Lab-Entry-Proxy': value } : undefined
    const mock = t.mock.method(globalThis, 'fetch', async () => new Response('{}', { headers }))
    let observed
    await requestJson('/test', v => v, { method: 'POST' }, true, value => { observed = value })
    assert.equal(observed!.entryProxy, null)
    mock.mock.restore()
  }
})
test('Nginx 오류 응답의 경유 확인을 앱 서버 응답과 구분한다', async t => {
  t.mock.method(globalThis, 'fetch', async () => new Response('Bad Gateway', { status: 502, headers: { 'X-Lab-Entry-Proxy': 'nginx' } }))
  await assert.rejects(requestJson('/test', v => v, { method: 'POST' }), (error: unknown) => error instanceof RequestError
    && error.observation?.entryProxy === 'nginx' && error.observation.server === null && error.status === 502)
})
test('이전 Nginx 응답이 있어도 연결 오류 요청에는 경유 정보를 복사하지 않는다', async t => {
  const mock = t.mock.method(globalThis, 'fetch', async () => new Response('{}', { headers: { 'X-Lab-Entry-Proxy': 'nginx' } }))
  await requestJson('/test', v => v)
  mock.mock.restore()
  t.mock.method(globalThis, 'fetch', async () => { throw new TypeError('network error') })
  await assert.rejects(requestJson('/test', v => v, { method: 'POST' }), (error: unknown) => error instanceof RequestError
    && error.observation?.entryProxy === null && error.observation.receivedAt === null && error.observation.server === null)
})
test('응답 계약 오류도 HTTP 수신 관측은 남기며 결제 실패를 만들어내지 않는다', async t => {
  t.mock.method(globalThis, 'fetch', async () => new Response('{}', { status: 200, headers: { 'X-App-Instance': 'app-01' } }))
  await assert.rejects(requestJson('/test', () => { throw new Error('bad') }, { method: 'POST' }, true), (error: unknown) => error instanceof RequestError && error.observation?.status === 200 && !!error.observation.receivedAt)
})
