import test from 'node:test'
import assert from 'node:assert/strict'
import { matchesPayment } from '../src/lib/search.ts'
import type { Payment } from '../src/types/payment.ts'

const payment: Payment = {
  id: 'payment-EXAMPLE-001', requestKey: 'Original_Key_2026',
  buyerWalletId: 'buyer', merchantWalletId: 'merchant', amount: 12000,
  experiment: 'NORMAL', status: 'SUCCEEDED', createdAt: '2026-12-01T12:00:00Z',
  attemptCount: null, resultMessage: null,
}
test('불러온 결제의 ID·키·금액을 대소문자와 주변 공백에 무관하게 검색한다', () => {
  for (const query of ['example-001', ' ORIGINAL_key ', '12000']) assert.equal(matchesPayment(payment, query), true)
  assert.equal(matchesPayment(payment, 'unknown-key'), false)
})
test('빈 검색은 목록을 유지하고 요청 내용과 모르는 시도 횟수를 바꾸지 않는다', () => {
  const before = structuredClone(payment)
  assert.equal(matchesPayment(payment, '  '), true)
  assert.equal(payment.attemptCount, null)
  assert.deepEqual(payment, before)
})
