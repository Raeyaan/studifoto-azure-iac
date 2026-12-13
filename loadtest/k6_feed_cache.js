import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Trend } from 'k6/metrics';

const BASE_URL = __ENV.BASE_URL || 'http://52.236.142.103';
const USER = __ENV.CACHE_USER || 'alan';
const PASS = __ENV.CACHE_PASS || 'password123';

export const cacheHits = new Counter('studifoto_cache_hits');
export const cacheMisses = new Counter('studifoto_cache_misses');
export const feedDuration = new Trend('studifoto_feed_duration_ms', true);

export const options = {
  vus: Number(__ENV.VUS || 10),
  duration: __ENV.DURATION || '20s',
  thresholds: {
    http_req_failed: ['rate<0.01'],
  },
};

export function setup() {
  const headers = { Accept: 'application/json' };
  const res = http.post(`${BASE_URL}/login`, { username: USER, password: PASS }, { headers });
  check(res, { 'feed benchmark login 200': (r) => r.status === 200 });
  const cookie = res.cookies['studifoto_session'] && res.cookies['studifoto_session'][0];
  if (!cookie) {
    throw new Error(`No session cookie returned (status=${res.status})`);
  }
  return { sessionCookie: cookie.value };
}

export default function (data) {
  const res = http.get(`${BASE_URL}/`, {
    headers: {
      Accept: 'application/json',
      Cookie: `studifoto_session=${data.sessionCookie}`,
    },
    timeout: '10s',
  });

  const status = res.headers['X-Feed-Cache'] || 'none';
  if (status === 'hit') cacheHits.add(1);
  if (status === 'miss') cacheMisses.add(1);
  feedDuration.add(res.timings.duration);

  check(res, {
    'feed status 200': (r) => r.status === 200,
    'feed returns photos array': (r) => {
      const body = r.json();
      return Boolean(body && Array.isArray(body.photos));
    },
  });

  sleep(0.05);
}
