// Existing Chrome + native CDP, no added browser dependency. Mac, VPN required.
// Default is read-only. --seed-empty runs write scenarios ONLY on an empty DB.
// --entry-proxy-check replays ONE existing successful payment; no reset/new payment.
import { spawn } from 'node:child_process'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import assert from 'node:assert/strict'

const root = process.cwd()
const inventory = JSON.parse(await readFile(resolve(root, '.tools/terraform/instances.private.json'), 'utf8'))
const base = 'http://' + inventory['web-01'].ip
const stamp = new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d+Z/, 'Z')
const profile = resolve(root, '.tools', 'cloud-chrome-' + stamp)
await mkdir(profile, { recursive: true, mode: 0o700 })
const out = resolve(root, 'evidence/functional')
const writeScenarios = process.argv.includes('--seed-empty')
const entryProxyCheck = process.argv.includes('--entry-proxy-check')
assert.ok(!(writeScenarios && entryProxyCheck), 'Choose one write scenario')
const chrome = spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', ['--headless', '--disable-gpu', '--hide-scrollbars', '--no-first-run', '--disable-background-networking', '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'], { stdio: 'ignore' })
const checks = [], requestLog = [], errors = [], shots = []
let socket, final, features, batchResults = {}, firstNormal, rollback
try {
  let port
  for (let n = 0; n < 100; n++) { try { port = Number((await readFile(resolve(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0]); break } catch { await new Promise(r => setTimeout(r, 100)) } }
  assert.ok(port, 'Chrome startup')
  const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()
  socket = new WebSocket(targets.find(t => t.type === 'page').webSocketDebuggerUrl)
  await new Promise((r, j) => { socket.onopen = r; socket.onerror = j })
  let sequence = 0
  const callbacks = new Map(), posts = new Map()
  socket.onmessage = e => {
    const v = JSON.parse(e.data)
    if (v.id && callbacks.has(v.id)) { const callback = callbacks.get(v.id); callbacks.delete(v.id); v.error ? callback.reject(Error(v.error.message)) : callback.resolve(v.result) }
    if (v.method === 'Network.requestWillBeSent' && v.params.request.method === 'POST' && v.params.request.url.endsWith('/api/payments')) {
      const r = { key: Object.entries(v.params.request.headers).find(([k]) => k.toLowerCase() === 'idempotency-key')?.[1], body: JSON.parse(v.params.request.postData) }
      requestLog.push(r); posts.set(v.params.requestId, r)
    }
    if (v.method === 'Network.responseReceived' && posts.has(v.params.requestId)) {
      const h = Object.fromEntries(Object.entries(v.params.response.headers).map(([k, x]) => [k.toLowerCase(), x]))
      Object.assign(posts.get(v.params.requestId), { status: v.params.response.status, server: h['x-app-instance'], requestId: h['x-request-id'], entryProxy: h['x-lab-entry-proxy'] })
    }
    if (v.method === 'Runtime.exceptionThrown') errors.push(v.params.exceptionDetails.text + ': ' + v.params.exceptionDetails.exception?.description)
  }
  const send = (method, params = {}) => new Promise((resolve, reject) => { const id = ++sequence; callbacks.set(id, { resolve, reject }); socket.send(JSON.stringify({ id, method, params })) })
  const evaluate = async expression => { const result = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true, userGesture: true }); if (result.exceptionDetails) throw Error(result.exceptionDetails.exception?.description ?? result.exceptionDetails.text); return result.result.value }
  const wait = async expression => { for (let n = 0; n < 300; n++) { if (await evaluate(`Boolean(${expression})`)) return; await new Promise(r => setTimeout(r, 80)) } throw Error('Timeout: ' + expression) }
  const click = selector => evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`)
  const input = (selector, value) => evaluate(`(()=>{const i=document.querySelector(${JSON.stringify(selector)});Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(i,${JSON.stringify(value)});i.dispatchEvent(new Event('input',{bubbles:true}))})()`)
  const select = (selector, value) => evaluate(`(()=>{const i=document.querySelector(${JSON.stringify(selector)});i.value=${JSON.stringify(value)};i.dispatchEvent(new Event('change',{bubbles:true}))})()`)
  const text = selector => evaluate(`document.querySelector(${JSON.stringify(selector)})?.innerText`)
  const screenshot = async name => { const image = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false }); const file = `cloud-${name}-${stamp}.png`; await writeFile(resolve(out, file), Buffer.from(image.data, 'base64')); shots.push('evidence/functional/' + file) }
  const json = async path => { const response = await fetch(base + '/api' + path); assert.ok(response.ok, 'GET ' + path); return response.json() }
  const settled = () => wait(`!document.querySelector('.dashboard-content[aria-busy="true"]')&&!document.querySelector('.comparison-panel[aria-busy="true"]')&&!document.querySelector('.batch-panel .button.primary').disabled`)
  await send('Page.enable'); await send('Runtime.enable'); await send('Network.enable')
  await send('Emulation.setFocusEmulationEnabled', { enabled: true })
  await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false })
  await send('Page.navigate', { url: base + '/' })
  await wait(`document.querySelector('.connection-success')&&document.querySelector('.batch-panel')`)
  features = await evaluate(`({secureContext:isSecureContext,randomUUID:typeof crypto.randomUUID,getRandomValues:typeof crypto.getRandomValues})`)
  assert.equal(features.secureContext, false); assert.equal(features.randomUUID, 'undefined'); assert.equal(features.getRandomValues, 'function')
  assert.match(await text('.source-banner'), /실제 API 모드/)
  checks.push('private-IP HTTP without native randomUUID: real API dashboard rendered')
  const initial = await json('/dashboard')
  if (entryProxyCheck) {
    await settled()
    assert.match(await text('.entry-tier'), /경유 정보 없음/)
    checks.push('historical selection: GET responses do not imply an observed POST proxy')
    let listed = await json('/payments?limit=20')
    let existing = listed.items.find(p => p.status === 'SUCCEEDED' && p.faultMode === 'NONE')
    while (!existing && listed.nextCursor) {
      listed = await json('/payments?limit=20&cursor=' + encodeURIComponent(listed.nextCursor))
      existing = listed.items.find(p => p.status === 'SUCCEEDED' && p.faultMode === 'NONE')
      await wait(`!document.querySelector('.payment-list .load-more button')?.disabled`)
      await click('.payment-list .load-more button')
    }
    assert.ok(existing, 'Require an existing successful normal payment; never seed or reset')
    const button = `.row-select[aria-label="결제 ${existing.id} 선택"]`
    await click(button); await settled()
    const before = await json('/payments/' + existing.id)
    const beforeDashboard = await json('/dashboard')
    await click('.selected-payment > button')
    await wait(`document.querySelector('.entry-tier')?.innerText.includes('Nginx 경유 확인')`)
    await settled()
    assert.equal(requestLog.length, 1)
    const post = requestLog[0]
    assert.equal(post.key, existing.requestKey)
    assert.equal(post.entryProxy, 'nginx')
    assert.ok(['app-01', 'app-02'].includes(post.server))
    assert.match(await text('.entry-destination'), new RegExp(post.server))
    assert.equal(await evaluate(`document.querySelector('.entry-help').open`), false)
    checks.push('one actual replay: Nginx header / final response app shown, help collapsed')
    const after = await json('/payments/' + existing.id)
    const afterDashboard = await json('/dashboard')
    assert.deepEqual(afterDashboard.wallets, beforeDashboard.wallets)
    assert.deepEqual(afterDashboard.paymentCounts, beforeDashboard.paymentCounts)
    assert.deepEqual(after.transfer, before.transfer)
    assert.equal(afterDashboard.attemptCounts.total, beforeDashboard.attemptCounts.total + 1)
    const attempts = await json('/payments/' + existing.id + '/attempts?limit=20')
    assert.ok(attempts.items.some(a => a.requestId === post.requestId && a.outcome === 'REPLAYED' && a.instanceId === post.server))
    checks.push('replay preserves wallet balances / payment counts / transfer; one REPLAYED attempt')
    for (const [width, height] of [[1440, 1000], [390, 844]]) {
      await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false })
      await evaluate(`document.querySelector('.entry-tier').scrollIntoView({block:'center'})`)
      assert.ok(await evaluate(`document.documentElement.scrollWidth<=innerWidth+1`))
      if (width === 1440) assert.ok(await evaluate(`document.querySelector('.entry-tier').offsetHeight<document.querySelector('.server-tier').offsetHeight`))
      await screenshot('entry-proxy-' + width)
    }
    checks.push('compact entry card desktop / mobile without horizontal overflow')
    await send('Page.reload', { ignoreCache: true })
    await wait(`document.querySelector('.connection-success')&&document.querySelector('.entry-tier')`)
    await settled()
    assert.match(await text('.entry-tier'), /경유 정보 없음/)
    assert.doesNotMatch(await text('.entry-tier'), /Nginx 경유 확인/)
    checks.push('reload clears tab observation; stored payment does not inherit proxy evidence')
  }
  if (writeScenarios) {
    assert.deepEqual(initial.wallets, [], 'Refuse to reset any existing wallet')
    assert.ok(Object.values(initial.paymentCounts).every(x => x === 0) && initial.attemptCounts.total === 0, 'Refuse to reset nonempty DB')
    await click('.admin-toggle'); await click('.reset-link'); await wait(`document.querySelector('dialog[open]')`)
    await click('dialog .button.danger'); await wait(`document.querySelectorAll('.wallet-card').length===2||document.querySelector('.wallets-heading')?.innerText.includes('2개 지갑')`)
    await settled()
    assert.equal((await json('/dashboard')).validation.currentTotal, 100000)
    checks.push('empty DB only: first virtual wallets initialized, total 100000')
    console.log('Browser: HTTP UUID fallback and initial virtual wallets passed')

    await input('#amount', '1000'); await click('#experiment button[type="submit"]'); await settled()
    assert.match(await text('.flow-final'), /커밋된 결과 확인/)
    const original = requestLog.at(-1)
    firstNormal = await json('/payments/by-key/' + original.key)
    assert.equal(firstNormal.payment.status, 'SUCCEEDED')
    const attempts = await json('/payments/' + firstNormal.payment.id + '/attempts?limit=20')
    assert.ok(attempts.items.some(x => x.requestId === original.requestId && x.instanceId === original.server))
    checks.push('browser normal payment: POST response linked to stored request / attempt / server')

    const beforeReplay = await json('/dashboard')
    await input('#amount', '777'); await click('.selected-payment > button'); await settled()
    assert.equal(requestLog.at(-1).key, original.key); assert.deepEqual(requestLog.at(-1).body, original.body)
    const replay = await json('/payments/by-key/' + original.key)
    assert.equal(replay.payment.id, firstNormal.payment.id)
    assert.deepEqual((await json('/dashboard')).wallets, beforeReplay.wallets)
    checks.push('browser replay preserves key / payload and creates no additional debit')

    await input('#amount', '100'); await click('input[name="experiment"]:not(:checked)')
    const beforeRollback = await json('/dashboard')
    await click('#experiment button[type="submit"]'); await settled()
    assert.match(await text('.flow-final'), /롤백 확인/); assert.match(await text('.t3-result'), /별도 결과 기록 \(T3\) 확인/)
    rollback = await json('/payments/by-key/' + requestLog.at(-1).key)
    assert.equal(rollback.payment.status, 'ROLLED_BACK'); assert.equal(rollback.transfer, null)
    assert.deepEqual((await json('/dashboard')).wallets, beforeRollback.wallets)
    await evaluate(`document.querySelector('.comparison-panel').scrollIntoView()`); await screenshot('rollback-flow')
    checks.push('browser injected rollback: T2 rollback / T3 record, unchanged balances, no transfer')

    await click('input[name="experiment"]:not(:checked)'); await input('#amount', '100000')
    await click('#experiment button[type="submit"]'); await settled()
    assert.equal((await json('/payments/by-key/' + requestLog.at(-1).key)).payment.status, 'REJECTED')
    checks.push('browser insufficient balance: REJECTED, not system failure')

    async function batch(kind) {
      await select('[aria-label="일괄 실험 유형"]', kind)
      const before = await json('/dashboard'), count = requestLog.length
      await click('.batch-panel .button.primary'); await wait(`document.querySelectorAll('.batch-table tbody tr').length===20`)
      await wait(`!document.querySelector('.dashboard-content[aria-busy="true"]')&&JSON.parse(sessionStorage.getItem('payment-lab.batch.v1')).rows.every(r=>r.state==='finished'||r.state==='unknown')`)
      if (await evaluate(`Boolean(document.querySelector('.batch-query'))`)) {
        await wait(`!document.querySelector('.batch-query').disabled`); await click('.batch-query')
      }
      await settled()
      const after = await json('/dashboard')
      const stored = await evaluate(`JSON.parse(sessionStorage.getItem('payment-lab.batch.v1'))`)
      const post = requestLog.slice(count)
      assert.equal(post.length, 20); assert.equal(stored.config.concurrency, 5)
      assert.ok(post.every(x => ['app-01', 'app-02'].includes(x.server) && x.entryProxy === 'nginx'))
      const distribution = Object.fromEntries(['app-01','app-02'].map(server => [server, post.filter(x => x.server === server).length]))
      return { before, after, stored, distribution }
    }
    let result = await batch('NORMAL')
    assert.equal(result.after.paymentCounts.SUCCEEDED - result.before.paymentCounts.SUCCEEDED, 20)
    assert.ok(Object.values(result.distribution).every(x => x > 0))
    batchResults.normal = { requests: 20, concurrency: 5, successfulPayments: 20, postResponseDistribution: result.distribution }
    checks.push('browser normal batch 20 / concurrency 5: both real backend servers respond')
    console.log('Browser: normal batch 20 / concurrency 5 passed')
    result = await batch('DUPLICATE')
    assert.equal(result.after.paymentCounts.SUCCEEDED - result.before.paymentCounts.SUCCEEDED, 1)
    assert.equal(new Set(result.stored.rows.map(row => row.request.requestKey)).size, 1)
    batchResults.duplicate = { requests: 20, concurrency: 5, successfulPayments: 1, postResponseDistribution: result.distribution }
    checks.push('browser duplicate batch 20: one successful payment / one key, no automatic POST retry')
    result = await batch('FAIL_AFTER_DEBIT')
    assert.equal(result.after.paymentCounts.ROLLED_BACK - result.before.paymentCounts.ROLLED_BACK, 20)
    assert.deepEqual(result.after.wallets, result.before.wallets)
    batchResults.rollback = { requests: 20, concurrency: 5, rolledBackPayments: 20, postResponseDistribution: result.distribution }
    checks.push('browser rollback batch 20: no balance changes / no committed transfers')
    await click('.batch-table tbody tr:first-child button')
    await wait(`document.querySelector('.flow-attempt-meta')?.innerText.includes(${JSON.stringify(result.stored.rows[0].result.attemptId)})`)
    assert.match(await text('.comparison-panel'), /현재 실험/)
    checks.push('selected browser batch row linked to its stored processing attempt')
    console.log('Browser: duplicate and rollback batches passed')
  }
  for (const [width,height] of [[1440,1000],[1280,900],[390,844]]) {
    await send('Emulation.setDeviceMetricsOverride', { width,height,deviceScaleFactor:1,mobile:false })
    await evaluate(`scrollTo(0,0)`)
    assert.ok(await evaluate(`document.documentElement.scrollWidth<=innerWidth+1`), 'no page horizontal overflow '+width)
    await screenshot('dashboard-'+width)
  }
  checks.push('actual cloud UI at 1440 / 1280 / 390: no document horizontal overflow')
  assert.equal(errors.length,0)
  checks.push('no browser Runtime exceptions after HTTP fix')
  final=await json('/dashboard')
  assert.equal(final.validation.valid,true)
  if (writeScenarios) {
    assert.equal(requestLog.length,64)
    assert.deepEqual(final.paymentCounts,{PROCESSING:0,SUCCEEDED:22,REJECTED:1,ROLLED_BACK:21,FAILED:0})
    assert.equal(final.validation.currentTotal,100000);assert.equal(final.attemptCounts.paymentRequests,64)
    assert.ok(requestLog.every(x => x.requestId && ['app-01','app-02'].includes(x.server) && x.entryProxy==='nginx'))
    checks.push('64 browser POST attempts / final states / conserved total 100000')
  }
  const report={checkedAtUtc:new Date().toISOString(),entry:'web-01 via VPN HTTP',writeScenarios,entryProxyCheck,features,checks,batchResults,
    finalDashboard:final,browserPosts:requestLog,runtimeExceptions:errors,screenshots:shots,allPassed:true}
  const file=resolve(out,'cloud-browser-'+stamp+'.json');await writeFile(file,JSON.stringify(report,null,2)+'\n')
  console.log(JSON.stringify({evidence:'evidence/functional/cloud-browser-'+stamp+'.json',checks:checks.length,allPassed:true}))
} catch(error) {
  const privateError=String(error.stack??error)
  await writeFile(resolve(profile,'failure.private.log'),privateError,{mode:0o600})
  await writeFile(resolve(out,'cloud-browser-failed-'+stamp+'.json'),JSON.stringify({checkedAtUtc:new Date().toISOString(),checks,browserPostCount:requestLog.length,runtimeExceptions:errors.map(()=> 'Runtime exception: see private log'),allPassed:false,error:'Browser check failed; see isolated private profile log'},null,2)+'\n')
  console.error('Browser verification failed; inspect private profile log, do not reset existing data')
  process.exitCode=1
} finally { socket?.close();chrome.kill() }
