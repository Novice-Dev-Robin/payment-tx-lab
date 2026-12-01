export class RequestError extends Error {
  readonly status: number | null
  constructor(message: string, status: number | null = null) {
    super(message)
    this.name = 'RequestError'
    this.status = status
  }
}

// 응답 검증기를 필수로 받아 TypeScript 단언만으로 서버 응답을 신뢰하지 않는다.
// API 계약에 따른 경로·DTO는 어댑터에서 제공한다.
export async function requestJson<T>(path: string, decode: (value: unknown) => T, options: RequestInit = {}, acceptErrorEnvelope = false): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, {
      ...options,
      headers: { Accept: 'application/json', ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...options.headers },
      signal: options.signal ? AbortSignal.any([options.signal, AbortSignal.timeout(15_000)]) : AbortSignal.timeout(15_000),
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new RequestError('서버 응답을 확인하지 못했습니다. 결제 결과는 요청 키로 다시 확인해야 합니다.')
  }
  if (!response.ok && !acceptErrorEnvelope) throw new RequestError(`요청을 확인하지 못했습니다. HTTP ${response.status}`, response.status)
  try {
    return decode(await response.json() as unknown)
  } catch {
    throw new RequestError('응답이 API 계약과 일치하지 않습니다. 결과를 재조회하고 계약을 확인해 주세요.', response.status)
  }
}
