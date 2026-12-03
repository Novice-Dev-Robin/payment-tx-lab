import test from 'node:test'
import assert from 'node:assert/strict'
import { createUuid } from '../src/lib/uuid.ts'
import { createBatch } from '../src/lib/batch.ts'
import { requestJson } from '../src/api/client.ts'

const uuidV4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/
test('기존 native UUID 생성 경로를 유지한다', () => {
  const expected = '00000000-0000-4000-8000-000000000001'
  assert.equal(createUuid({ randomUUID: () => expected, getRandomValues: crypto.getRandomValues.bind(crypto) }), expected)
})
test('HTTP 환경의 안전한 난수로 서로 다른 v4 UUID를 생성한다', () => {
  const source = { getRandomValues: crypto.getRandomValues.bind(crypto) }
  const ids = Array.from({ length: 100 }, () => createUuid(source))
  assert.equal(new Set(ids).size, 100)
  for (const id of ids) assert.match(id, uuidV4)
})
test('randomUUID 없는 HTTP 환경에서도 조회와 정상·중복 일괄 요청 키가 동작한다', async t => {
  const descriptor = Object.getOwnPropertyDescriptor(globalThis, 'crypto')!
  const source = { getRandomValues: crypto.getRandomValues.bind(crypto) }
  Object.defineProperty(globalThis, 'crypto', { configurable: true, value: source })
  t.after(() => Object.defineProperty(globalThis, 'crypto', descriptor))
  t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({ status: 'UP' })))
  const result = await requestJson('/api/health/ready', value => value)
  assert.deepEqual(result, { status: 'UP' })
  const config = { total: 20, concurrency: 5, amount: 100, kind: 'NORMAL' as const }
  const normal = createBatch(config, 'buyer', 'merchant')
  assert.equal(new Set(normal.rows.map(row => row.request.requestKey)).size, 20)
  const duplicate = createBatch({ ...config, kind: 'DUPLICATE' }, 'buyer', 'merchant')
  assert.equal(new Set(duplicate.rows.map(row => row.request.requestKey)).size, 1)
  for (const row of [...normal.rows, ...duplicate.rows]) assert.match(row.request.requestKey, uuidV4)
})
