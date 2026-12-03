import type { HttpObservation } from '../types/payment.ts'
import { createUuid } from '../lib/uuid.ts'

export class RequestError extends Error {
  readonly status: number | null
  readonly observation?: HttpObservation
  constructor(message: string, status: number | null = null, observation?: HttpObservation) {
    super(message)
    this.name = 'RequestError'
    this.status = status
    this.observation = observation
  }
}
let observations: HttpObservation[] = []
const listeners = new Set<() => void>()
export const getHttpObservations = () => observations
export function subscribeHttpObservations(listener: () => void) { listeners.add(listener); return () => { listeners.delete(listener) } }
export function logicalInstance(value: string | null | undefined): string | null {
  return value && /^[A-Za-z0-9_-]{1,32}$/.test(value) ? value : null
}
const uuid = /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i

// 반환 DTO는 유지하며 선택적 콜백으로 이 HTTP 요청의 관측만 연결한다.
export async function requestJson<T>(path: string, decode: (value: unknown) => T, options: RequestInit = {}, acceptErrorEnvelope = false, observe?: (value: HttpObservation) => void): Promise<T> {
  const started = performance.now()
  const observation: HttpObservation = { clientRequestId: createUuid(), requestId: null, server: null, entryProxy: null, method: options.method ?? 'GET', receivedAt: null, status: null, durationMs: 0 }
  try {
    let response: Response
    try {
      response = await fetch(path, {
        ...options,
        headers: { Accept: 'application/json', ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...options.headers },
        signal: options.signal ? AbortSignal.any([options.signal, AbortSignal.timeout(15_000)]) : AbortSignal.timeout(15_000),
      })
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') throw error
      throw new RequestError('서버 응답을 확인하지 못했습니다. 결제 결과는 요청 키로 다시 확인해야 합니다.', null, observation)
    }
    observation.status = response.status
    observation.receivedAt = new Date().toISOString()
    observation.server = logicalInstance(response.headers.get('X-App-Instance'))
    observation.entryProxy = response.headers.get('X-Lab-Entry-Proxy') === 'nginx' ? 'nginx' : null
    const headerId = response.headers.get('X-Request-Id')
    observation.requestId = headerId && uuid.test(headerId) ? headerId : null
    if (!response.ok && !acceptErrorEnvelope) throw new RequestError(`요청을 확인하지 못했습니다. HTTP ${response.status}`, response.status, observation)
    try {
      const result = decode(await response.json() as unknown)
      if (result && typeof result === 'object' && 'requestId' in result && observation.requestId && result.requestId !== observation.requestId) throw new Error('요청 ID 불일치')
      return result
    } catch {
      throw new RequestError('응답이 API 계약과 일치하지 않습니다. 결과를 재조회하고 계약을 확인해 주세요.', response.status, observation)
    }
  } finally {
    observation.durationMs = Math.round((performance.now() - started) * 10) / 10
    observations = [...observations.slice(-299), observation]
    observe?.(observation)
    listeners.forEach(listener => listener())
  }
}
