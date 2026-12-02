import type { ApiPaymentResponse } from './contract.ts'
import type { SubmitResult } from '../types/payment.ts'

export function submissionResult(response: ApiPaymentResponse): SubmitResult {
  return {
    paymentId: response.payment?.id ?? null,
    confirmation: response.confirmation,
    message: response.error ? `${response.error.code}: ${response.error.message}` : response.payment ? `${response.payment.status}${response.replayed ? ' · 기존 결과 반환' : ''}` : '결과 확인 필요',
    requestId: response.requestId,
    attemptId: response.attemptId,
    status: response.payment?.status,
    errorCode: response.error?.code ?? null,
  }
}
export function queryResult(response: ApiPaymentResponse): SubmitResult {
  // 조회 시점에 없다는 사실은 이전 요청이 비커밋되었다는 증명이 아니다.
  return { ...submissionResult(response), confirmation: response.payment ? response.confirmation : 'REQUIRED' }
}
