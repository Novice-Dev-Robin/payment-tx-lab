import type { PaymentStatus } from '../types/payment'

export const won = (value: number) => `${value.toLocaleString('ko-KR')}원`
export const dateTime = (value: string) => new Intl.DateTimeFormat('ko-KR', {
  month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
}).format(new Date(value))
export const statusLabels: Record<PaymentStatus, string> = {
  SUCCEEDED: '성공', REJECTED: '업무 거부', ROLLED_BACK: '롤백', FAILED: '시스템 실패', PROCESSING: '처리 중',
}
export function parseAmount(input: string): number | null {
  if (!/^[1-9]\d*$/.test(input)) return null
  const value = Number(input)
  return Number.isSafeInteger(value) && value <= 1_000_000_000 ? value : null
}
