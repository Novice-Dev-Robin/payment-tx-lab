// 화면 전용 모델이다. API DTO는 api/contract.ts에서 검증하고 어댑터에서 변환한다.
export type PaymentStatus = 'SUCCEEDED' | 'REJECTED' | 'ROLLED_BACK' | 'FAILED' | 'PROCESSING'
export type Confirmation = 'CONFIRMED' | 'PENDING' | 'REQUIRED'
export type Experiment = 'NORMAL' | 'FAIL_AFTER_DEBIT'
export type SourceMode = 'sample' | 'api'
export interface Wallet {
  id: string
  name: string
  role: 'BUYER' | 'MERCHANT'
  balance: number
}
export interface PaymentRequest {
  requestKey: string
  buyerWalletId: string
  merchantWalletId: string
  amount: number
  experiment: Experiment
}
export interface Payment extends PaymentRequest {
  id: string
  status: PaymentStatus
  createdAt: string
  attemptCount: number | null
  resultMessage: string | null
}
export interface ObservedStep {
  name: string
  at: string | null
  note: string | null
  scope?: 'EXECUTION_OBSERVATION' | 'COMMITTED_RESULT'
}
export interface PaymentAttempt {
  id: string
  outcome: string
  startedAt: string
  error: string | null
  steps: ObservedStep[]
  kind?: string
  instanceId?: string
  requestId?: string
  finishedAt?: string | null
  observedPaymentStatus?: PaymentStatus
}
export interface CommittedTransfer {
  id: string
  amount: number
  committedAt: string
  buyerBefore: number
  buyerAfter: number
  merchantBefore: number
  merchantAfter: number
}
export interface PaymentDetail {
  payment: Payment
  transfer: CommittedTransfer | null
  attempts: PaymentAttempt[]
  nextAttemptCursor?: string | null
  confirmation?: Confirmation
  observedAt?: string
}
export interface ValidationCheck {
  label: string
  status: 'PASS' | 'FAIL' | 'UNKNOWN'
  description: string
}
export interface Dashboard {
  observedAt: string
  wallets: Wallet[]
  counts: Record<PaymentStatus, number>
  totalPayments: number
  totalAttempts: number
  unconfirmedAttempts: number
  reconciliations: number
  totalBalance: number
  checks: ValidationCheck[]
  payments: Payment[]
  nextPaymentCursor: string | null
  validation: {
    valid: boolean
    initialTotal: number
    pendingPayments: number
    unfinishedAttempts: number
    checkedAt: string
    walletChecks: { walletId: string; expectedBalance: number; actualBalance: number; difference: number }[]
    violations: { code: string; paymentId: string | null; walletId: string | null }[]
  }
}
export interface SubmitResult {
  paymentId: string | null
  confirmation: Confirmation
  message: string
  requestId?: string
  attemptId?: string | null
  status?: PaymentStatus
  observation?: HttpObservation
  errorCode?: string | null
}
export interface HttpObservation {
  clientRequestId: string
  requestId: string | null
  server: string | null
  entryProxy?: 'nginx' | null
  method: string
  receivedAt: string | null
  status: number | null
  durationMs: number
}
export interface PaymentGateway {
  mode: SourceMode
  canWrite: boolean
  testActionsAvailable: boolean
  testActionsEnabled: boolean
  setAdminMode(enabled: boolean): void
  getDashboard(signal?: AbortSignal): Promise<Dashboard>
  getDetail(id: string, signal?: AbortSignal): Promise<PaymentDetail>
  getByKey(key: string): Promise<SubmitResult>
  getPayments(cursor: string): Promise<{ payments: Payment[]; nextCursor: string | null }>
  getAttempts(id: string, cursor: string): Promise<{ attempts: PaymentAttempt[]; nextCursor: string | null }>
  submit(request: PaymentRequest): Promise<SubmitResult>
  reset(): Promise<void>
}
