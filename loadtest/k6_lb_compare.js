import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Trend } from 'k6/metrics';

const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:8000';
const BENCH_USER = __ENV.BENCH_USER || 'k6bench';

export const hitsApp1 = new Counter('studifoto_hits_app1');
export const hitsApp2 = new Counter('studifoto_hits_app2');
export const authLogouts = new Counter('studifoto_auth_logouts');
export const readDuration = new Trend('studifoto_read_duration', true);
export const uploadDuration = new Trend('studifoto_upload_duration', true);

// Build a ~100 KB payload starting with valid PNG magic bytes
const PNG_HEADER = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
const PAYLOAD_BYTES = new Uint8Array(100 * 1024);
PAYLOAD_BYTES.set(PNG_HEADER, 0);
for (let i = PNG_HEADER.length; i < PAYLOAD_BYTES.length; i++) {
  PAYLOAD_BYTES[i] = i & 0xff;
}
const PHOTO_BIN = PAYLOAD_BYTES.buffer;

export const options = {
  scenarios: {
    heavy_uploads: {
      executor: 'constant-vus',
      vus: 4,
      duration: '45s',
      exec: 'uploadScenario',
    },
    fast_reads: {
      executor: 'constant-vus',
      vus: 16,
      duration: '45s',
      exec: 'readScenario',
    },
  },
  thresholds: {
    studifoto_auth_logouts: ['count==0'],
    http_req_failed: ['rate<0.01'],
  },
};

export function setup() {
  const headers = { Accept: 'application/json' };
  let res = http.post(
    `${BASE_URL}/signup`,
    { username: BENCH_USER, password: 'password123' },
    { headers }
  );
  if (res.status === 409) {
    res = http.post(
      `${BASE_URL}/login`,
      { username: BENCH_USER, password: 'password123' },
      { headers }
    );
  }
  check(res, { 'benchmark setup authenticated': (r) => r.status === 200 || r.status === 201 });
  const cookie = res.cookies['studifoto_session'] && res.cookies['studifoto_session'][0];
  if (!cookie) {
    throw new Error(`No session cookie returned (status=${res.status})`);
  }
  return { sessionCookie: cookie.value };
}

function recordInstance(res) {
  const inst = res.headers['X-App-Instance'] || 'unknown';
  if (inst === 'app-1') hitsApp1.add(1);
  if (inst === 'app-2') hitsApp2.add(1);
  if (res.status === 401) authLogouts.add(1);
}

export function uploadScenario(data) {
  const res = http.post(
    `${BASE_URL}/photos`,
    {
      caption: `k6 upload ${Date.now()}`,
      file: http.file(PHOTO_BIN, 'bench.png', 'image/png'),
    },
    {
      headers: {
        Accept: 'application/json',
        Cookie: `studifoto_session=${data.sessionCookie}`,
      },
      timeout: '15s',
    }
  );
  recordInstance(res);
  uploadDuration.add(res.timings.duration);
  check(res, { 'upload succeeded (201)': (r) => r.status === 201 });
  sleep(0.2);
}

export function readScenario(data) {
  const res = http.get(`${BASE_URL}/`, {
    headers: {
      Accept: 'application/json',
      Cookie: `studifoto_session=${data.sessionCookie}`,
    },
    timeout: '10s',
  });
  recordInstance(res);
  readDuration.add(res.timings.duration);
  check(res, { 'feed read succeeded (200)': (r) => r.status === 200 });
  sleep(0.1);
}
