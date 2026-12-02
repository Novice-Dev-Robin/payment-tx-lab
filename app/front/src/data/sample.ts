import type { Dashboard, ObservedStep, Payment, PaymentDetail } from '../types/payment'

// 고정된 화면 예시다. 실제 DB 관측·계산·결제 처리 결과가 아니다.
const payments: Payment[] = [
  { id: 'sample-004', requestKey: 'sample-pending-004', buyerWalletId: 'buyer-01', merchantWalletId: 'merchant-01', amount: 3000, experiment: 'NORMAL', status: 'PROCESSING', createdAt: '2026-12-01T11:31:00Z', attemptCount: 1, resultMessage: '처리 중인 요청 예시입니다. 시간 경과만으로 실패로 판정하지 않습니다.' },
  { id: 'sample-003', requestKey: 'sample-balance-003', buyerWalletId: 'buyer-01', merchantWalletId: 'merchant-01', amount: 100000, experiment: 'NORMAL', status: 'REJECTED', createdAt: '2026-12-01T11:30:00Z', attemptCount: 1, resultMessage: '잔액 부족으로 거부된 결제 예시입니다.' },
  { id: 'sample-002', requestKey: 'sample-rollback-002', buyerWalletId: 'buyer-01', merchantWalletId: 'merchant-01', amount: 5000, experiment: 'FAIL_AFTER_DEBIT', status: 'ROLLED_BACK', createdAt: '2026-12-01T11:29:00Z', attemptCount: 1, resultMessage: '구매자 차감 직후 오류를 주입해 롤백한 예시입니다. 커밋된 금액 이동은 없습니다.' },
  { id: 'sample-001', requestKey: 'sample-success-001', buyerWalletId: 'buyer-01', merchantWalletId: 'merchant-01', amount: 12000, experiment: 'NORMAL', status: 'SUCCEEDED', createdAt: '2026-12-01T11:28:00Z', attemptCount: 2, resultMessage: '같은 키 재요청에 기존 성공 결과를 반환한 예시입니다. 결제 1건, 처리 시도 2회입니다.' },
]
export const sampleDashboard: Dashboard = {
  observedAt: '2026-12-01T11:31:00Z',
  wallets: [
    { id: 'buyer-01', name: '구매자 지갑', role: 'BUYER', balance: 88000 },
    { id: 'merchant-01', name: '가맹점 지갑', role: 'MERCHANT', balance: 12000 },
  ],
  counts: { SUCCEEDED: 1, REJECTED: 1, ROLLED_BACK: 1, FAILED: 0, PROCESSING: 1 },
  totalPayments: 4, totalAttempts: 5, unconfirmedAttempts: 0, totalBalance: 100000, reconciliations: 0, nextPaymentCursor: null,
  validation: { valid: true, initialTotal: 100000, pendingPayments: 1, unfinishedAttempts: 1, checkedAt: '2026-12-01T11:31:00Z', walletChecks: [], violations: [] },
  checks: [
    { label: '전체 잔액 보존', status: 'PASS', description: '샘플 기준 합계 100,000원 유지' },
    { label: '성공 상태 ↔ 금액 이동', status: 'PASS', description: '성공 결제와 커밋 기록 일치 예시' },
    { label: '중복 금액 이동 없음', status: 'PASS', description: '결제별 확정 금액 이동 최대 1건 예시' },
  ],
  payments,
}
const sampleStages = (names: string[], at: string): ObservedStep[] => names.map(name => ({ name, at, scope: ['REQUEST_REGISTRATION_COMMITTED', 'PAYMENT_AND_TRANSFER_RECORDED'].includes(name) ? 'COMMITTED_RESULT' : 'EXECUTION_OBSERVATION', note: '고정 샘플 단계 · 실제 실행 증거 아님' }))
const detailEntries: PaymentDetail[] = payments.map(payment => ({
  payment,
  confirmation: payment.status === 'PROCESSING' ? 'PENDING' : 'CONFIRMED',
  observedAt: sampleDashboard.observedAt,
  transfer: payment.id === 'sample-001' ? {
    id: 'sample-transfer-001', amount: 12000, committedAt: '2026-12-01T11:28:00Z',
    buyerBefore: 100000, buyerAfter: 88000, merchantBefore: 0, merchantAfter: 12000,
  } : null,
  attempts: payment.id === 'sample-001' ? [
    { id: 'sample-attempt-001', requestId: 'sample-request-001', kind: 'EXECUTE', instanceId: 'sample-01', outcome: 'SUCCEEDED', startedAt: payment.createdAt, finishedAt: payment.createdAt, error: null, steps: sampleStages(['REQUEST_REGISTRATION_COMMITTED', 'PAYMENT_LOCK_ACQUIRED', 'WALLETS_LOCK_ACQUIRED', 'BUYER_DEBIT_EXECUTED', 'MERCHANT_CREDIT_EXECUTED', 'TRANSFER_INSERT_EXECUTED', 'SUCCESS_STATUS_UPDATED', 'PAYMENT_AND_TRANSFER_RECORDED'], payment.createdAt) },
    { id: 'sample-attempt-002', requestId: 'sample-request-002', kind: 'REPLAY', instanceId: 'sample-02', outcome: 'REPLAYED', startedAt: '2026-12-01T11:28:10Z', finishedAt: '2026-12-01T11:28:10Z', error: null, steps: sampleStages(['REQUEST_REGISTERED'], '2026-12-01T11:28:10Z') },
  ] : payment.id === 'sample-002' ? [
    { id: 'sample-attempt-003', kind: 'EXECUTE', instanceId: 'sample-01', outcome: 'ROLLED_BACK', startedAt: payment.createdAt, finishedAt: payment.createdAt, error: '테스트 오류 주입 예시', steps: sampleStages(['REQUEST_REGISTRATION_COMMITTED', 'PAYMENT_LOCK_ACQUIRED', 'WALLETS_LOCK_ACQUIRED', 'BUYER_DEBIT_EXECUTED', 'EXECUTION_ROLLBACK_CONFIRMED'], payment.createdAt) },
  ] : payment.id === 'sample-003' ? [
    { id: 'sample-attempt-004', kind: 'EXECUTE', instanceId: 'sample-01', outcome: 'REJECTED', startedAt: payment.createdAt, finishedAt: payment.createdAt, error: '잔액 부족', steps: sampleStages(['REQUEST_REGISTRATION_COMMITTED', 'PAYMENT_LOCK_ACQUIRED', 'WALLETS_LOCK_ACQUIRED', 'EXECUTION_ROLLBACK_CONFIRMED'], payment.createdAt) },
  ] : [
    { id: 'sample-attempt-005', kind: 'EXECUTE', instanceId: 'sample-01', outcome: 'STARTED', startedAt: payment.createdAt, finishedAt: null, error: null, steps: [] },
  ],
}))
export const sampleDetails = Object.fromEntries(detailEntries.map(detail => [detail.payment.id, detail]))
