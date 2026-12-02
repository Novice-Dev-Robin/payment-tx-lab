import type { PaymentAttempt, PaymentDetail } from '../types/payment.ts'

export const stageLabels: Record<string, string> = {
  REQUEST_REGISTERED: '요청 등록 관측',
  REQUEST_REGISTRATION_COMMITTED: '요청 등록 결과 확인 (T1)',
  PAYMENT_LOCK_ACQUIRED: '결제 행 잠금 획득',
  WALLETS_LOCK_ACQUIRED: '지갑 행 잠금 획득',
  BUYER_DEBIT_EXECUTED: '구매자 차감 SQL 실행',
  MERCHANT_CREDIT_EXECUTED: '가맹점 증가 SQL 실행',
  TRANSFER_INSERT_EXECUTED: '금액 이동 기록 SQL 실행',
  SUCCESS_STATUS_UPDATED: '성공 상태 변경 SQL 실행',
  PAYMENT_AND_TRANSFER_RECORDED: '결제·금액 이동 결과 기록',
  EXECUTION_ERROR_OBSERVED: '실행 오류 관측',
  EXECUTION_ROLLBACK_CONFIRMED: '결제 실행 전체 롤백 확인 (T2)',
  EXECUTION_OWNERSHIP_TERMINATED: '실행 소유권 종료',
  DATABASE_RESULT_CHECKED: 'DB 결과 확인',
  PAYMENT_LOCK_BUSY: '결제 잠금 사용 중',
}
export const stageLabel = (name: string) => stageLabels[name] ?? '알 수 없는 단계'
export const kindLabel = (kind?: string) => ({ EXECUTE: '최초 실행', REPLAY: '동일 키 재요청', CONFLICT: '키 충돌', RECONCILE: '운영 결과 확인' }[kind ?? ''] ?? '시도 종류 미관측')
export const outcomeLabel = (value: string) => ({ STARTED: '등록됨 · 실행 결과 미확정', SUCCEEDED: '성공', REJECTED: '업무 거부', ROLLED_BACK: '롤백', FAILED: '확인된 실패', REPLAYED: '기존 결과 반환', IN_PROGRESS: '처리 중', KEY_CONFLICT: '키 충돌 거부', UNCONFIRMED: '결과 확인 필요', RECONCILED: '운영 결과 확인' }[value] ?? value)
export type EvidenceState = 'observed' | 'committed' | 'rolledback' | 'unknown' | 'absent' | 'inconsistent'
export const evidenceLabels: Record<EvidenceState, string> = { observed: '◉ 실행 관측 있음', committed: '✓ 커밋된 결과 확인', rolledback: '↶ 롤백 확인', unknown: '? 결과 확인 필요', absent: '○ 관측 기록 없음', inconsistent: '⚠ 계약·결과 불일치' }
export interface FlowNode { title: string; state: EvidenceState; note: string }
// undefined: 저장된 결제 범위, null: 선택 HTTP 요청의 시도 ID가 미확인이다.
export function chooseAttemptId(detail: PaymentDetail | null, remembered: string | null, httpAttemptId?: string | null): string | null {
  return httpAttemptId !== undefined ? httpAttemptId : remembered ?? detail?.attempts[0]?.id ?? null
}
const executionNames = ['PAYMENT_LOCK_ACQUIRED', 'WALLETS_LOCK_ACQUIRED', 'BUYER_DEBIT_EXECUTED', 'MERCHANT_CREDIT_EXECUTED', 'TRANSFER_INSERT_EXECUTED', 'SUCCESS_STATUS_UPDATED', 'EXECUTION_ROLLBACK_CONFIRMED', 'EXECUTION_ERROR_OBSERVED']
export function deriveFlow(detail: PaymentDetail, attempt: PaymentAttempt | null) {
  const { payment, transfer } = detail
  const confirmed = detail.confirmation === 'CONFIRMED'
  const validTransfer = !!transfer && transfer.amount === payment.amount &&
    transfer.buyerBefore - transfer.buyerAfter === payment.amount && transfer.merchantAfter - transfer.merchantBefore === payment.amount &&
    Math.min(transfer.buyerBefore, transfer.buyerAfter, transfer.merchantBefore, transfer.merchantAfter) >= 0 &&
    transfer.buyerBefore + transfer.merchantBefore === transfer.buyerAfter + transfer.merchantAfter
  const execution = attempt?.kind === 'EXECUTE'
  const rollbackStep = attempt?.steps.some(s => s.name === 'EXECUTION_ROLLBACK_CONFIRMED' && s.scope === 'EXECUTION_OBSERVATION') ?? false
  const failedStatus = ['REJECTED', 'ROLLED_BACK', 'FAILED'].includes(payment.status)
  const rollback = execution && rollbackStep && confirmed && failedStatus && !transfer && !!attempt?.finishedAt && attempt.outcome === payment.status
  const success = confirmed && payment.status === 'SUCCEEDED' && validTransfer
  const scopeMismatch = attempt?.steps.some(s =>
    (executionNames.includes(s.name) || s.name === 'REQUEST_REGISTERED') && s.scope !== 'EXECUTION_OBSERVATION' ||
    ['REQUEST_REGISTRATION_COMMITTED', 'PAYMENT_AND_TRANSFER_RECORDED'].includes(s.name) && s.scope !== 'COMMITTED_RESULT') ?? false
  const mismatch = !!transfer && (payment.status !== 'SUCCEEDED' || !validTransfer) ||
    confirmed && payment.status === 'SUCCEEDED' && !transfer || scopeMismatch ||
    !!attempt && (attempt.outcome === 'SUCCEEDED' && !success && confirmed ||
      attempt.outcome === 'ROLLED_BACK' && confirmed && payment.status !== 'ROLLED_BACK' ||
      attempt.outcome === 'SUCCEEDED' && rollbackStep ||
      attempt.kind !== 'EXECUTE' && attempt.steps.some(s => executionNames.includes(s.name) || s.name === 'PAYMENT_AND_TRANSFER_RECORDED') ||
      execution && confirmed && ['SUCCEEDED', 'REJECTED', 'ROLLED_BACK', 'FAILED'].includes(attempt.outcome) && attempt.outcome !== payment.status)
  const finalState: EvidenceState = mismatch ? 'inconsistent' : success ? 'committed' : rollback ? 'rolledback' : !confirmed || payment.status === 'PROCESSING' ? 'unknown' : 'absent'
  const node = (title: string, names: string[]): FlowNode => {
    const seenCount = execution ? names.filter(name => attempt.steps.some(s => s.name === name && s.scope === 'EXECUTION_OBSERVATION')).length : 0
    return { title, state: mismatch ? 'inconsistent' : seenCount ? rollback ? 'rolledback' : 'observed' : 'absent', note: seenCount ? `관측 ${seenCount}/${names.length}단계 · ${rollback ? 'SQL/잠금 실행 관측 · T2 최종 반영 취소' : '이 관측만으로 커밋 확정 불가'}` : '선택 시도에 저장 관측 없음' }
  }
  const t1 = attempt?.steps.find(s => s.name === 'REQUEST_REGISTRATION_COMMITTED' && s.scope === 'COMMITTED_RESULT')
  const registered = attempt?.steps.some(s => s.name === 'REQUEST_REGISTERED')
  const nodes: FlowNode[] = [
    { title: '요청 등록 (T1)', state: mismatch ? 'inconsistent' : t1 ? 'committed' : registered ? 'observed' : 'absent', note: 'T2와 분리된 요청·시도 등록 트랜잭션' },
    node('결제 잠금 → 지갑 잠금', ['PAYMENT_LOCK_ACQUIRED', 'WALLETS_LOCK_ACQUIRED']),
    node('구매자 차감', ['BUYER_DEBIT_EXECUTED']),
    node('가맹점 증가', ['MERCHANT_CREDIT_EXECUTED']),
    node('금액 이동 기록 · 성공 상태', ['TRANSFER_INSERT_EXECUTED', 'SUCCESS_STATUS_UPDATED']),
    { title: '결제 실행 결과 (T2)', state: execution ? finalState : 'absent', note: execution ? success ? '성공 상태와 커밋된 금액 이동 일치' : rollback ? 'T2 전체 롤백 · 역방향 결제 아님' : '저장 기록만으로 커밋·롤백 추가 추정 불가' : '이 시도는 결제 실행을 수행하지 않음' },
  ]
  return { nodes, finalState, rollback, success, mismatch, execution,
    t3: rollback ? '✓ 별도 결과 기록 (T3) 확인 · T2 종료 후 실패 상태·시도 저장' : '○ 별도 결과 기록 (T3) 확인 근거 없음',
    note: !attempt && detail.attempts.length ? '선택 요청과 연결된 시도 ID가 확인되지 않았습니다. 시도를 직접 선택하면 별도 관측 범위로 확인합니다.' : !attempt || !attempt.steps.length ? '마지막 저장 관측 이후 진행 상태 확인 불가' : !execution ? '재요청·운영 확인의 서버는 최초 결제 실행 서버와 다를 수 있습니다. 아래 실행 경로는 재현하지 않습니다.' : '단계 기록은 주로 처리 종료 시 저장됩니다. 단계 시각은 commit 완료 시각이나 정확한 SQL 소요시간이 아닙니다.' }
}
