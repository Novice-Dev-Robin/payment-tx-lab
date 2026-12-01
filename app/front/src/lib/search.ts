import type { Payment } from '../types/payment.ts'

export function matchesPayment(payment: Payment, query: string): boolean {
  const term = query.trim().toLocaleLowerCase('ko-KR')
  return !term || [payment.id, payment.requestKey, String(payment.amount)].some(value => value.toLocaleLowerCase('ko-KR').includes(term))
}
