import type { HttpObservation, PaymentRequest, SubmitResult } from '../types/payment.ts'
import { createUuid } from './uuid.ts'
export type BatchKind = 'NORMAL' | 'DUPLICATE' | 'FAIL_AFTER_DEBIT'
export interface BatchConfig { total: number; concurrency: number; amount: number; kind: BatchKind }
export interface BatchRow {
  id: string
  request: PaymentRequest
  state: 'queued' | 'sending' | 'finished' | 'unknown' | 'stopped'
  result?: SubmitResult
  resolution?: SubmitResult
  observation?: HttpObservation
  error?: string
}
export interface BatchRun { id: string; config: BatchConfig; rows: BatchRow[] }
export function validBatch(config: BatchConfig): boolean {
  return Number.isInteger(config.total) && config.total >= 1 && config.total <= 100 &&
    Number.isInteger(config.concurrency) && config.concurrency >= 1 && config.concurrency <= 10 &&
    Number.isSafeInteger(config.amount) && config.amount >= 1 && config.amount <= 1e9 &&
    ['NORMAL', 'DUPLICATE', 'FAIL_AFTER_DEBIT'].includes(config.kind)
}
export function createBatch(config: BatchConfig, buyerWalletId: string, merchantWalletId: string): BatchRun {
  if (!validBatch(config) || !buyerWalletId || !merchantWalletId || buyerWalletId === merchantWalletId) throw new Error('일괄 실험 설정을 확인하세요.')
  const sharedKey = createUuid()
  return { id: createUuid(), config, rows: Array.from({ length: config.total }, () => ({
    id: createUuid(), state: 'queued', request: { requestKey: config.kind === 'DUPLICATE' ? sharedKey : createUuid(), buyerWalletId, merchantWalletId, amount: config.amount, experiment: config.kind === 'FAIL_AFTER_DEBIT' ? 'FAIL_AFTER_DEBIT' : 'NORMAL' },
  })) }
}
// stop은 다음 작업 획득만 막는다. 이미 발행된 POST를 취소·재시도하지 않는다.
export async function runPool<T>(items: readonly T[], concurrency: number, work: (item: T) => Promise<void>, stopped: () => boolean): Promise<void> {
  if (!Number.isInteger(concurrency) || concurrency < 1 || concurrency > 10) throw new Error('동시 요청 범위 오류')
  let index = 0
  await Promise.all(Array.from({ length: Math.min(concurrency, items.length) }, async () => {
    while (!stopped()) {
      const item = items[index++]
      if (item === undefined) return
      await work(item)
    }
  }))
}
export function rowOutcome(row: BatchRow) {
  if (row.state === 'queued') return '대기'
  if (row.state === 'stopped') return '미발행 중단'
  if (row.state === 'sending') return '응답 대기'
  const result = row.resolution ?? row.result
  if (result?.confirmation !== 'CONFIRMED') return '결과 미확정'
  if (result.errorCode === 'KEY_CONFLICT') return '거부'
  if (result.status === 'SUCCEEDED') return '성공'
  if (result.status === 'ROLLED_BACK') return '롤백'
  if (result.status === 'FAILED') return '시스템 실패'
  if (result.status === 'PROCESSING') return '결과 미확정'
  return '거부'
}
export function summarizeBatch(run: BatchRun) {
  const issued = run.rows.filter(r => r.state !== 'queued' && r.state !== 'stopped')
  const outcomes = issued.reduce<Record<string, number>>((acc, row) => { const key = rowOutcome(row); acc[key] = (acc[key] ?? 0) + 1; return acc }, {})
  const known = new Set<string>(), succeeded = new Set<string>()
  const servers: Record<string, number> = {}
  for (const row of issued) {
    const result = row.resolution ?? row.result
    if (result?.paymentId) known.add(result.paymentId)
    if (result?.paymentId && result.confirmation === 'CONFIRMED' && result.status === 'SUCCEEDED') succeeded.add(result.paymentId)
    if (row.observation?.receivedAt) { const server = row.observation.server ?? '응답 서버 미관측'; servers[server] = (servers[server] ?? 0) + 1 }
  }
  return { issued: issued.length, queued: run.rows.filter(r => r.state === 'queued').length, waiting: issued.filter(r => r.state === 'sending').length,
    received: issued.filter(r => r.observation?.receivedAt).length, stopped: run.rows.filter(r => r.state === 'stopped').length, outcomes, known: known.size, succeeded: succeeded.size, servers }
}
