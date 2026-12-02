import { sampleDashboard, sampleDetails } from '../data/sample'
import type { Dashboard, HttpObservation, Payment, PaymentAttempt, PaymentGateway } from '../types/payment'
import { requestJson } from './client'
import { decodeAttempt, decodeDashboard, decodeDetail, decodeEnvelope, decodePage, decodePayment, decodeReset } from './contract'
import type { ApiPaymentRequest } from './contract'
import { queryResult, submissionResult } from './results'

const mapPayment = (p: ReturnType<typeof decodePayment>): Payment => ({ ...p, experiment: p.faultMode === 'NONE' ? 'NORMAL' : 'FAIL_AFTER_DEBIT', attemptCount: null, resultMessage: p.resultCode })
const mapAttempt = (a: ReturnType<typeof decodeAttempt>): PaymentAttempt => ({ id: a.id, requestId: a.requestId, finishedAt: a.finishedAt, observedPaymentStatus: a.observedPaymentStatus, outcome: a.outcome, kind: a.kind, instanceId: a.instanceId, startedAt: a.startedAt, error: a.errorCode, steps: a.stages.map(stage => ({ name: stage.name, at: stage.observedAt, scope: stage.scope, note: stage.scope === 'COMMITTED_RESULT' ? '커밋 결과 기록' : '실행 관측 · 확정된 잔액 변경과 구분' })) })

// 실제 API/샘플 전환은 한 곳에서 수행한다. API 오류를 샘플로 대체하지 않는다.
function createGateway(): PaymentGateway {
  const mode = import.meta.env.VITE_DATA_SOURCE || 'api'
  if (mode === 'sample') {
    const readOnly = () => new Error('샘플 모드는 고정 예시 조회만 제공합니다.')
    return {
      mode, canWrite: false, testActionsAvailable: false, testActionsEnabled: false, setAdminMode() {},
      async getDashboard() { return structuredClone(sampleDashboard) },
      async getDetail(id) { const detail = sampleDetails[id]; if (!detail) throw new Error('선택한 샘플 결제가 없습니다.'); return structuredClone(detail) },
      async getPayments() { return { payments: [], nextCursor: null } },
      async getAttempts() { return { attempts: [], nextCursor: null } },
      async getByKey() { throw readOnly() }, async submit() { throw readOnly() }, async reset() { throw readOnly() },
    }
  }
  if (mode !== 'api') throw new Error('VITE_DATA_SOURCE는 sample 또는 api여야 합니다.')
  let adminMode = false
  let serverTestOperations = false
  const testActionsSetting = import.meta.env.VITE_ENABLE_TEST_ACTIONS
  const frontendTestOperations = testActionsSetting ? testActionsSetting === 'true' : import.meta.env.DEV
  return {
    mode, canWrite: true,
    get testActionsAvailable() { return frontendTestOperations && serverTestOperations },
    get testActionsEnabled() { return frontendTestOperations && serverTestOperations && adminMode },
    setAdminMode(enabled) { adminMode = enabled },
    async getDashboard(signal) {
      const [summary, page] = await Promise.all([
        requestJson('/api/dashboard', decodeDashboard, { signal, cache: 'no-store' }),
        requestJson('/api/payments?limit=20', decodePage(decodePayment), { signal, cache: 'no-store' }),
      ])
      serverTestOperations = summary.testOperationsEnabled
      const result: Dashboard = {
        observedAt: summary.observedAt, wallets: summary.wallets.map(w => ({ ...w, name: w.label })), counts: summary.paymentCounts,
        totalPayments: Object.values(summary.paymentCounts).reduce((sum, count) => sum + count, 0), totalAttempts: summary.attemptCounts.paymentRequests, unconfirmedAttempts: summary.attemptCounts.byOutcome.UNCONFIRMED, reconciliations: summary.attemptCounts.reconciliations,
        totalBalance: summary.validation.currentTotal, validation: summary.validation,
        checks: [
          { label: 'DB 불변 조건 검증', status: summary.validation.valid ? 'PASS' : 'FAIL', description: `서버 검증 위반 ${summary.validation.violations.length}건` },
          { label: `미확정 결제 ${summary.validation.pendingPayments}건`, status: summary.validation.pendingPayments ? 'UNKNOWN' : 'PASS', description: '미확정은 불변 조건 위반·결제 실패와 별개' },
          { label: `미완료 시도 ${summary.validation.unfinishedAttempts}회`, status: summary.validation.unfinishedAttempts ? 'UNKNOWN' : 'PASS', description: '기록 완료 여부 확인 필요' },
        ],
        payments: page.items.map(mapPayment), nextPaymentCursor: page.nextCursor,
      }
      return result
    },
    async getDetail(id, signal) {
      const [detail, page] = await Promise.all([
        requestJson(`/api/payments/${encodeURIComponent(id)}`, decodeDetail, { signal, cache: 'no-store' }),
        requestJson(`/api/payments/${encodeURIComponent(id)}/attempts?limit=20`, decodePage(decodeAttempt), { signal, cache: 'no-store' }),
      ])
      if (!detail.payment) throw new Error('상세 응답에 결제가 없습니다. API 계약을 확인해 주세요.')
      const t = detail.transfer
      return { payment: mapPayment(detail.payment), transfer: t ? { id: t.id, amount: t.amount, committedAt: t.createdAt, buyerBefore: t.buyerBalanceBefore, buyerAfter: t.buyerBalanceAfter, merchantBefore: t.merchantBalanceBefore, merchantAfter: t.merchantBalanceAfter } : null, attempts: page.items.map(mapAttempt), nextAttemptCursor: page.nextCursor, confirmation: detail.confirmation, observedAt: detail.observedAt }
    },
    async getPayments(cursor) { const page = await requestJson(`/api/payments?limit=20&cursor=${encodeURIComponent(cursor)}`, decodePage(decodePayment), { cache: 'no-store' }); return { payments: page.items.map(mapPayment), nextCursor: page.nextCursor } },
    async getAttempts(id, cursor) { const page = await requestJson(`/api/payments/${encodeURIComponent(id)}/attempts?limit=20&cursor=${encodeURIComponent(cursor)}`, decodePage(decodeAttempt), { cache: 'no-store' }); return { attempts: page.items.map(mapAttempt), nextCursor: page.nextCursor } },
    async getByKey(key) {
      // 404도 비커밋의 증명이 아니므로 결제 없는 응답은 REQUIRED를 유지한다.
      const raw = await requestJson(`/api/payments/by-key/${encodeURIComponent(key)}`, decodeEnvelope, { cache: 'no-store' }, true)
      return queryResult(raw)
    },
    async submit(request) {
      const faultMode = request.experiment === 'NORMAL' ? 'NONE' : 'AFTER_BUYER_DEBIT'
      if (faultMode !== 'NONE' && !this.testActionsEnabled) throw new Error('관리자 모드와 서버 테스트 허용 여부를 확인해 주세요.')
      const body: ApiPaymentRequest = { buyerWalletId: request.buyerWalletId, merchantWalletId: request.merchantWalletId, amount: request.amount, faultMode }
      let observation: HttpObservation | undefined
      const result = submissionResult(await requestJson('/api/payments', decodeEnvelope, {
        method: 'POST', headers: { 'Idempotency-Key': request.requestKey },
        body: JSON.stringify(body),
      }, true, value => { observation = value }))
      return { ...result, observation }
    },
    async reset() {
      if (!this.testActionsEnabled) throw new Error('테스트 관리 기능이 잠겨 있습니다.')
      await requestJson('/api/test-data/reset', decodeReset, { method: 'POST', body: JSON.stringify({ confirm: 'RESET_TEST_DATA' }) })
    },
  }
}
export const paymentsApi = createGateway()
