import http from 'k6/http';
import exec from 'k6/execution';
import { sleep } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

const rate = Number(__ENV.RATE);
if (![5, 50].includes(rate) || !__ENV.BASE_URL || !/^s2_[A-Za-z0-9_-]+$/.test(__ENV.RUN_ID || '')) {
  throw new Error('Use tests/s2-load.py with an explicit rate and unique run ID');
}
const success = new Rate('normal_success');
const errors = new Rate('system_errors');
const confirmed = new Rate('payment_confirmed');
const readTime = new Trend('read_wall_ms', true);
const payTime = new Trend('payment_wall_ms', true);
const finalTime = new Trend('payment_confirmation_ms', true);
const reads = new Counter('read_count');
const payments = new Counter('payment_count');
export const options = {
  scenarios: {
    warmup: { executor: 'constant-arrival-rate', exec: 'work', rate, timeUnit: '1s', duration: '30s', preAllocatedVUs: 60, maxVUs: 100, gracefulStop: '5s' },
    measured: { executor: 'constant-arrival-rate', exec: 'work', startTime: '35s', rate, timeUnit: '1s', duration: '180s', preAllocatedVUs: 100, maxVUs: 150, gracefulStop: '35s' },
  },
  systemTags: ['method', 'name', 'status', 'scenario', 'expected_response', 'error_code'],
  summaryTrendStats: ['min', 'avg', 'med', 'p(95)', 'p(99)', 'max'],
  thresholds: {
    normal_success: ['rate>=0.99'], system_errors: ['rate<0.01'], payment_confirmed: ['rate>=0.99'],
    dropped_iterations: ['count==0'], read_wall_ms: ['p(95)<=500'], payment_wall_ms: ['p(95)<=1000'],
  },
  userAgent: 'payment-lab-k6-s2/1.8.3',
};

export function work() {
  const stage = exec.scenario.name;
  const n = exec.scenario.iterationInTest;
  const post = n % 10 === 0;
  const probe = `${__ENV.RUN_ID}_${stage}_${n}`;
  const key = post ? probe : null;
  const params = { timeout: '15s', redirects: 0, tags: { name: post ? 'payment' : 'dashboard' },
    headers: { 'X-Lab-Probe-Id': probe, ...(post ? { 'Content-Type': 'application/json', 'Idempotency-Key': key } : {}) } };
  const started = Date.now();
  const res = post ? http.post(`${__ENV.BASE_URL}/api/payments`, JSON.stringify({
    buyerWalletId: __ENV.BUYER_ID, merchantWalletId: __ENV.MERCHANT_ID, amount: 1, faultMode: 'NONE',
  }), params) : http.get(`${__ENV.BASE_URL}/api/dashboard`, params);
  const duration = Date.now() - started;
  let body = {};
  try { body = res.json(); } catch (_) { /* Retain the HTTP error without inventing a result. */ }
  const app = res.headers['X-App-Instance'] || null;
  const ok = res.status >= 200 && res.status < 300 && ['app-01', 'app-02'].includes(app)
    && (post ? !!body.payment : body.validation?.valid === true);
  if (!post && body.validation?.valid === false) exec.test.abort('Database validation violation');
  let final = post && body.confirmation === 'CONFIRMED' && body.payment?.status === 'SUCCEEDED';
  let polls = 0;
  let finalStatus = body.payment?.status || null;
  while (post && !final && Date.now() - started < 30000) {
    // Never repeat POST after an uncertain response. Query the ORIGINAL key only.
    sleep(0.25);
    const remaining = 30000 - (Date.now() - started);
    if (remaining <= 0) break;
    const lookup = http.get(`${__ENV.BASE_URL}/api/payments/by-key/${key}`, {
      timeout: `${Math.min(5000, remaining)}ms`, redirects: 0,
      tags: { name: 'confirmation' }, headers: { 'X-Lab-Probe-Id': `${probe}_confirm_${polls++}` },
    });
    let found = {};
    try { found = lookup.json(); } catch (_) { /* Continue within the original deadline. */ }
    finalStatus = found.payment?.status || finalStatus;
    final = found.confirmation === 'CONFIRMED' && finalStatus === 'SUCCEEDED' && Date.now() - started <= 30000;
    if (found.confirmation === 'CONFIRMED' && finalStatus !== 'SUCCEEDED') break;
  }
  const completion = Date.now() - started;
  if (stage === 'measured') {
    success.add(ok); errors.add(!ok);
    if (post) { payments.add(1); payTime.add(duration); confirmed.add(final); finalTime.add(completion); }
    else { reads.add(1); readTime.add(duration); }
  }
  console.log(JSON.stringify({ probe_id: probe, stage, sequence: n, method: post ? 'POST' : 'GET',
    started_at_utc: new Date(started).toISOString(), status: res.status, server: app,
    request_id: res.headers['X-Request-Id'] || null, success: ok, duration_ms: duration,
    waiting_ms: res.timings.waiting, connecting_ms: res.timings.connecting, blocked_ms: res.timings.blocked,
    request_key: key, payment_id: body.payment?.id || null, payment_status: finalStatus,
    payment_confirmed: post ? final : null, confirmation_ms: post ? completion : null, confirmation_polls: polls,
    error_code: body.error?.code || res.error_code || null,
  }));
}

export function handleSummary(data) {
  return { [__ENV.SUMMARY_FILE]: JSON.stringify(data, null, 2) + '\n' };
}
