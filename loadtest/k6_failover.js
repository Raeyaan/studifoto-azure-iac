import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Rate } from 'k6/metrics';

const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:8000';
const POST_FAILOVER_OFFSET_MS = Number(__ENV.POST_FAILOVER_OFFSET_MS || 30000);

export const authLogouts = new Counter('studifoto_auth_logouts');
export const hitsApp1 = new Counter('studifoto_hits_app1');
export const hitsApp2 = new Counter('studifoto_hits_app2');
export const errorsAll = new Rate('studifoto_errors_all');
export const errorsAfterHealthCheck = new Rate('studifoto_errors_after_health_check');

export const options = {
  vus: 10,
  duration: '75s',
  thresholds: {
    studifoto_auth_logouts: ['count==0'],
    studifoto_errors_after_health_check: ['rate<0.01'],
  },
};

export function setup() {
  const headers = { Accept: 'application/json' };
  let res = http.post(
    `${BASE_URL}/signup`,
    { username: 'k6failover', password: 'password123' },
    { headers }
  );
  if (res.status === 409) {
    res = http.post(
      `${BASE_URL}/login`,
      { username: 'k6failover', password: 'password123' },
      { headers }
    );
  }
  check(res, { 'setup authenticated': (r) => r.status === 200 || r.status === 201 });
  const cookie = res.cookies['studifoto_session'] && res.cookies['studifoto_session'][0];
  if (!cookie) {
    throw new Error(`No studifoto_session cookie returned (status=${res.status})`);
  }
  return {
    sessionCookie: cookie.value,
    startTimeMs: Date.now(),
  };
}

export default function (data) {
  const res = http.get(`${BASE_URL}/`, {
    headers: {
      Accept: 'application/json',
      Cookie: `studifoto_session=${data.sessionCookie}`,
    },
    timeout: '5s',
  });

  const inst = res.headers['X-App-Instance'] || 'unknown';
  if (inst === 'app-1') hitsApp1.add(1);
  if (inst === 'app-2') hitsApp2.add(1);

  if (res.status === 401) {
    authLogouts.add(1);
  }

  const ok = check(res, {
    'status is 200 (authenticated)': (r) => r.status === 200,
    'not logged out (no 401)': (r) => r.status !== 401,
  });

  errorsAll.add(!ok);
  if (Date.now() - data.startTimeMs >= POST_FAILOVER_OFFSET_MS) {
    errorsAfterHealthCheck.add(!ok);
  }

  sleep(0.15);
}
