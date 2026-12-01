import type { PaymentRequest } from '../types/payment'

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
