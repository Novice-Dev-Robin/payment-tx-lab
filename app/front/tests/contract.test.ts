import test from 'node:test'
import assert from 'node:assert/strict'
import { decodeEnvelope, decodePage, decodePayment } from '../src/api/contract.ts'
import { requestJson, RequestError } from '../src/api/client.ts'
import { parseAmount } from '../src/lib/format.ts'
import { readPendingRequest, savePendingRequest } from '../src/lib/pending.ts'
import { queryResult, submissionResult } from '../src/api/results.ts'

const payment = {
  id: '00000000-0000-4000-8000-000000000004', requestKey: 'original-key-001',
  buyerWalletId: '00000000-0000-4000-8000-000000000001', merchantWalletId: '00000000-0000-4000-8000-000000000002',
  amount: 10000, faultMode: 'NONE', status: 'SUCCEEDED', resultCode: 'PAYMENT_SUCCEEDED',
  createdAt: '2026-12-01T12:00:00Z', completedAt: '2026-12-01T12:00:01Z',
}
const envelope = {
  requestId: '00000000-0000-4000-8000-000000000003', payment, attemptId: null,
  replayed: false, confirmation: 'CONFIRMED', observedAt: '2026-12-01T12:00:01Z', error: null,
}

test('원 단위 금액의 계약 범위를 지킨다', () => {
  for (const input of ['', '0', '-1', '1.5', '1e3', ' 100', '1,000', '1000000001']) assert.equal(parseAmount(input), null)
  assert.equal(parseAmount('1'), 1)
  assert.equal(parseAmount('1000000000'), 1000000000)
})
test('결제 상태 다섯 가지를 보존하며 알 수 없는 상태는 거부한다', () => {
  for (const status of ['PROCESSING', 'SUCCEEDED', 'REJECTED', 'ROLLED_BACK', 'FAILED']) assert.equal(decodePayment({ ...payment, status }).status, status)
  assert.throws(() => decodePayment({ ...payment, status: 'SUCCESS' }))
})
test('문자열 금액·소수·상한 초과·필수 필드 누락을 거부한다', () => {
  for (const amount of ['10000', 1.1, 0, 1e9 + 1]) assert.throws(() => decodePayment({ ...payment, amount }))
  const { completedAt: ignored, ...missing } = payment
  void ignored
  assert.throws(() => decodePayment(missing))
})
test('PROCESSING과 REQUIRED를 결제 실패로 바꾸지 않는다', () => {
  const result = decodeEnvelope({ ...envelope, payment: { ...payment, status: 'PROCESSING', resultCode: null, completedAt: null }, confirmation: 'REQUIRED' })
  assert.equal(result.confirmation, 'REQUIRED')
  assert.equal(result.payment?.status, 'PROCESSING')
})
test('커서는 불투명 문자열로 보존한다', () => {
  assert.equal(decodePage(decodePayment)({ items: [payment], nextCursor: 'opaque/+cursor==' }).nextCursor, 'opaque/+cursor==')
  assert.throws(() => decodePage(decodePayment)({ items: [] }))
})
test('미확정 요청의 키·금액·지갑·오류 옵션을 재조회까지 보존한다', () => {
  const memory = new Map<string, string>()
  const storage = { getItem: (key: string) => memory.get(key) ?? null, setItem: (key: string, value: string) => { memory.set(key, value) }, removeItem: (key: string) => { memory.delete(key) } }
  const request = { requestKey: 'same-key-001', buyerWalletId: 'buyer', merchantWalletId: 'merchant', amount: 20000, experiment: 'FAIL_AFTER_DEBIT' as const }
  savePendingRequest(storage, request)
  assert.deepEqual(readPendingRequest(storage), request)
  savePendingRequest(storage, null)
  assert.equal(readPendingRequest(storage), null)
})
test('깨진 브라우저 저장소가 화면을 중단시키지 않는다', () => {
  assert.equal(readPendingRequest({ getItem: () => '{broken' }), null)
  assert.equal(readPendingRequest({ getItem: () => JSON.stringify({ amount: -1 }) }), null)
  assert.doesNotThrow(() => savePendingRequest({ setItem() { throw new Error('blocked') }, removeItem() {} }, { requestKey: 'same-key-001', buyerWalletId: 'a', merchantWalletId: 'b', amount: 1, experiment: 'NORMAL' }))
})
test('409 롤백의 확정 응답은 HTTP 오류와 구분해서 읽는다', async t => {
  t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({ ...envelope, payment: { ...payment, status: 'ROLLED_BACK', resultCode: 'INJECTED_ROLLBACK' } }), { status: 409 }))
  const result = await requestJson('/test', decodeEnvelope, { method: 'POST' }, true)
  assert.equal(result.payment?.status, 'ROLLED_BACK')
  assert.equal(result.confirmation, 'CONFIRMED')
})
test('네트워크 단절은 결과 확인 필요 오류이며 결제 FAILED를 생성하지 않는다', async t => {
  t.mock.method(globalThis, 'fetch', async () => { throw new TypeError('connection lost') })
  await assert.rejects(requestJson('/test', decodeEnvelope), (error: unknown) => error instanceof RequestError && error.status === null && error.message.includes('요청 키'))
})
test('서버 필수 필드 누락은 계약 불일치로 보고한다', async t => {
  t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({ payment }), { status: 200 }))
  await assert.rejects(requestJson('/test', decodeEnvelope), /API 계약과 일치하지 않습니다/)
})
test('페이지 전환의 요청 취소는 오류 결과로 바꾸지 않는다', async t => {
  t.mock.method(globalThis, 'fetch', async () => { throw new DOMException('aborted', 'AbortError') })
  await assert.rejects(requestJson('/test', decodeEnvelope), { name: 'AbortError' })
})
test('503의 미확정 응답은 null payment와 REQUIRED를 보존한다', async t => {
  t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({ ...envelope, payment: null, confirmation: 'REQUIRED', error: { code: 'RESULT_UNCONFIRMED', message: '확인 필요', fieldErrors: [], retryAction: 'QUERY_SAME_KEY' } }), { status: 503 }))
  const result = submissionResult(await requestJson('/test', decodeEnvelope, { method: 'POST' }, true))
  assert.equal(result.confirmation, 'REQUIRED')
  assert.equal(result.paymentId, null)
})
test('같은 키 조회의 순간 404를 확정 실패로 취급하지 않는다', () => {
  const result = queryResult(decodeEnvelope({ ...envelope, payment: null, error: { code: 'PAYMENT_NOT_FOUND', message: '현재 조회 없음', fieldErrors: [], retryAction: 'QUERY_SAME_KEY' } }))
  assert.equal(result.confirmation, 'REQUIRED')
})
test('200 재요청의 업무 거부 상태를 성공으로 바꾸지 않는다', () => {
  const result = submissionResult(decodeEnvelope({ ...envelope, replayed: true, payment: { ...payment, status: 'REJECTED', resultCode: 'INSUFFICIENT_BALANCE' } }))
  assert.equal(result.confirmation, 'CONFIRMED')
  assert.match(result.message, /REJECTED/)
})
