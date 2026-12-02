import type { PaymentRequest } from '../types/payment'
import type { BatchRun } from './batch.ts'
import { validBatch } from './batch.ts'

const key = 'payment-lab.unconfirmed-request.v1'
export function readPendingRequest(storage: Pick<Storage, 'getItem'>): PaymentRequest | null {
  try {
    const value: unknown = JSON.parse(storage.getItem(key) || 'null')
    if (!value || typeof value !== 'object') return null
    const item = value as Record<string, unknown>
    if (typeof item.requestKey !== 'string' || !item.requestKey || typeof item.buyerWalletId !== 'string' || typeof item.merchantWalletId !== 'string' || typeof item.amount !== 'number' || !Number.isSafeInteger(item.amount) || item.amount <= 0 || (item.experiment !== 'NORMAL' && item.experiment !== 'FAIL_AFTER_DEBIT')) return null
    return { requestKey: item.requestKey, buyerWalletId: item.buyerWalletId, merchantWalletId: item.merchantWalletId, amount: item.amount, experiment: item.experiment }
  } catch { return null }
}
export function savePendingRequest(storage: Pick<Storage, 'setItem' | 'removeItem'>, request: PaymentRequest | null): void {
  // 저장소 제한 환경에서도 현재 탭의 메모리 상태는 유지한다.
  try {
    if (request) storage.setItem(key, JSON.stringify(request))
    else storage.removeItem(key)
  } catch { /* 브라우저 저장소 사용 불가 */ }
}

// HTTP 요청별로 저장해 동일 키의 여러 시도도 보존한다.
const batchKey = 'payment-lab.batch.v1'
export function clearBatch(storage: Pick<Storage, 'removeItem'>): void {
  try { storage.removeItem(batchKey) } catch { /* 현재 화면에서는 기존 실험을 폐기한다. */ }
}
export function saveBatch(storage: Pick<Storage, 'setItem'>, run: BatchRun): boolean {
  try { storage.setItem(batchKey, JSON.stringify(run)); return true } catch { return false }
}
export function readBatch(storage: Pick<Storage, 'getItem'>): BatchRun | null {
  try {
    const run = JSON.parse(storage.getItem(batchKey) || 'null') as BatchRun | null
    if (!run || typeof run.id !== 'string' || !run.config || !validBatch(run.config) || !Array.isArray(run.rows) || run.rows.length !== run.config.total) return null
    for (const row of run.rows) {
      if (!row || typeof row.id !== 'string' || !['queued', 'sending', 'finished', 'unknown', 'stopped'].includes(row.state)) return null
      // 기존 단건 검증과 같은 금액·옵션·원 요청 내용 검증을 사용한다.
      const request = readPendingRequest({ getItem: () => JSON.stringify(row.request) })
      if (!request || request.amount > 1e9 || !/^[A-Za-z0-9_-]{8,128}$/.test(request.requestKey)) return null
      row.request = request
      for (const result of [row.result, row.resolution]) if (result && (
        !['CONFIRMED', 'PENDING', 'REQUIRED'].includes(result.confirmation) || typeof result.message !== 'string' ||
        result.paymentId !== null && typeof result.paymentId !== 'string' ||
        result.status !== undefined && !['PROCESSING', 'SUCCEEDED', 'REJECTED', 'ROLLED_BACK', 'FAILED'].includes(result.status))) return null
      if (row.observation && (typeof row.observation.clientRequestId !== 'string' ||
        row.observation.server !== null && !/^[A-Za-z0-9_-]{1,32}$/.test(row.observation.server) ||
        row.observation.receivedAt !== null && !Number.isFinite(Date.parse(row.observation.receivedAt)) ||
        typeof row.observation.durationMs !== 'number' || !Number.isFinite(row.observation.durationMs))) return null
      if (row.state === 'sending') row.state = 'unknown'
      if (row.state === 'queued') row.state = 'stopped'
    }
    return run
  } catch { return null }
}
