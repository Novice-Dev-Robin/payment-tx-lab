// docs/API.md v1의 필수 필드·enum·금액 범위를 런타임에서도 검증한다.
type Decoder<T> = (value: unknown) => T
function shape<T extends Record<string, Decoder<unknown>>>(fields: T): Decoder<{ [K in keyof T]: ReturnType<T[K]> }> {
  return value => {
    if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('객체 형식 불일치')
    const input = value as Record<string, unknown>
    return Object.fromEntries(Object.entries(fields).map(([key, decode]) => [key, decode(input[key])])) as { [K in keyof T]: ReturnType<T[K]> }
  }
}
const text: Decoder<string> = value => { if (typeof value !== 'string') throw new Error('문자열 불일치'); return value }
const bool: Decoder<boolean> = value => { if (typeof value !== 'boolean') throw new Error('boolean 불일치'); return value }
const integer = (min = 0, max = Number.MAX_SAFE_INTEGER): Decoder<number> => value => {
  if (typeof value !== 'number' || !Number.isSafeInteger(value) || value < min || value > max) throw new Error('정수 범위 불일치')
  return value
}
const nullable = <T>(decode: Decoder<T>): Decoder<T | null> => value => value === null ? null : decode(value)
const array = <T>(decode: Decoder<T>): Decoder<T[]> => value => { if (!Array.isArray(value)) throw new Error('배열 불일치'); return value.map(decode) }
const choice = <T extends string>(...values: T[]): Decoder<T> => value => {
  if (typeof value !== 'string' || !values.includes(value as T)) throw new Error('enum 불일치')
  return value as T
}
const timestamp: Decoder<string> = value => { const result = text(value); if (!result.endsWith('Z') || !Number.isFinite(Date.parse(result))) throw new Error('UTC 시각 불일치'); return result }
const instance: Decoder<string> = value => { const result = text(value); if (!/^[A-Za-z0-9_-]{1,32}$/.test(result)) throw new Error('논리 서버명 불일치'); return result }
export const paymentStatuses = ['PROCESSING', 'SUCCEEDED', 'REJECTED', 'ROLLED_BACK', 'FAILED'] as const
const outcomes = ['STARTED', 'SUCCEEDED', 'REJECTED', 'ROLLED_BACK', 'FAILED', 'REPLAYED', 'IN_PROGRESS', 'KEY_CONFLICT', 'UNCONFIRMED', 'RECONCILED'] as const
const faultMode = choice('NONE', 'AFTER_BUYER_DEBIT')
const payload = shape({ buyerWalletId: text, merchantWalletId: text, amount: integer(1, 1e9), faultMode })
export const decodeWallet = shape({ id: text, role: choice('BUYER', 'MERCHANT'), label: text, initialBalance: integer(0, 1e12), balance: integer(0, 1e12), createdAt: timestamp })
export const decodePayment = shape({ id: text, requestKey: text, buyerWalletId: text, merchantWalletId: text, amount: integer(1, 1e9), faultMode, status: choice(...paymentStatuses), resultCode: nullable(text), createdAt: timestamp, completedAt: nullable(timestamp) })
const envelopeFields = {
  requestId: text, payment: nullable(decodePayment), attemptId: nullable(text), replayed: bool,
  confirmation: choice('CONFIRMED', 'PENDING', 'REQUIRED'), observedAt: timestamp,
  error: nullable(shape({ code: text, message: text, fieldErrors: array(shape({ field: text, code: text })), retryAction: choice('FIX_INPUT', 'QUERY_SAME_KEY', 'NEW_KEY', 'NONE') })),
}
export const decodeEnvelope = shape(envelopeFields)
export const decodeDetail = shape({ ...envelopeFields, wallets: array(decodeWallet), transfer: nullable(shape({
  id: text, paymentId: text, buyerWalletId: text, merchantWalletId: text, amount: integer(1, 1e9), buyerBalanceBefore: integer(0, 1e12), buyerBalanceAfter: integer(0, 1e12), merchantBalanceBefore: integer(0, 1e12), merchantBalanceAfter: integer(0, 1e12), createdAt: timestamp,
})) })
export const decodeAttempt = shape({
  id: text, paymentId: text, requestId: text, kind: choice('EXECUTE', 'REPLAY', 'CONFLICT', 'RECONCILE'), requestPayload: payload,
  outcome: choice(...outcomes), errorCode: nullable(text), observedPaymentStatus: choice(...paymentStatuses), instanceId: instance,
  stages: array(shape({ name: text, observedAt: timestamp, scope: choice('EXECUTION_OBSERVATION', 'COMMITTED_RESULT') })),
  startedAt: timestamp, finishedAt: nullable(timestamp),
})
export const decodePage = <T>(decode: Decoder<T>) => shape({ items: array(decode), nextCursor: nullable(text) })
const countFields = <T extends string>(keys: readonly T[]) => Object.fromEntries(keys.map(key => [key, integer()])) as Record<T, Decoder<number>>
export const decodeDashboard = shape({
  wallets: array(decodeWallet), paymentCounts: shape(countFields(paymentStatuses)),
  attemptCounts: shape({ total: integer(), paymentRequests: integer(), reconciliations: integer(), byOutcome: shape(countFields(outcomes)) }),
  observedAt: timestamp, testOperationsEnabled: bool,
  validation: shape({
    valid: bool, initialTotal: integer(), currentTotal: integer(), pendingPayments: integer(), unfinishedAttempts: integer(), checkedAt: timestamp, source: choice('DATABASE'),
    walletChecks: array(shape({ walletId: text, initialBalance: integer(), incoming: integer(), outgoing: integer(), expectedBalance: integer(), actualBalance: integer(), difference: integer(-Number.MAX_SAFE_INTEGER) })),
    violations: array(shape({ code: text, paymentId: nullable(text), walletId: nullable(text) })),
  }),
})
export const decodeReset = shape({ wallets: array(decodeWallet), initialTotal: integer(), observedAt: timestamp })

export type ApiPaymentRequest = ReturnType<typeof payload>
export type ApiPayment = ReturnType<typeof decodePayment>
export type ApiPaymentResponse = ReturnType<typeof decodeEnvelope>
export type ApiPaymentDetail = ReturnType<typeof decodeDetail>
export type ApiDashboard = ReturnType<typeof decodeDashboard>
export type ApiAttempt = ReturnType<typeof decodeAttempt>
