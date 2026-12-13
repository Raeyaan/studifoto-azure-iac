import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Rate } from 'k6/metrics';

const BASE_URL = __ENV.BASE_URL || 'http://52.236.142.103';
const MIGRATION_USER = __ENV.MIGRATION_USER || 'alan';
const MIGRATION_PASS = __ENV.MIGRATION_PASS || 'password123';
const UPLOAD_EVERY_N = Number(__ENV.UPLOAD_EVERY_N || 25);

// Minimal valid 1x1 PNG plus harmless trailing padding (~8 KB) to exercise live writes
// during migration without saturating client uplink bandwidth.
const TINY_PNG_BYTES = new Uint8Array([
  0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a,
  0x00, 0x00, 0x00, 0x0d, 0x49, 0x48, 0x44, 0x52,
  0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
  0x08, 0x02, 0x00, 0x00, 0x00, 0x90, 0x77, 0x53,
  0xde, 0x00, 0x00, 0x00, 0x0c, 0x49, 0x44, 0x41,
  0x54, 0x08, 0xd7, 0x63, 0xf8, 0xcf, 0xc0, 0x00,
  0x00, 0x03, 0x01, 0x01, 0x00, 0x18, 0xdd, 0x8d,
  0xb0, 0x00, 0x00, 0x00, 0x00, 0x49, 0x45, 0x4e,
  0x44, 0xae, 0x42, 0x60, 0x82,
]);

export const readsDb = new Counter('studifoto_reads_db');
export const readsBlob = new Counter('studifoto_reads_blob');
export const uploadsDuringMigration = new Counter('studifoto_uploads_during_migration');
export const migrationErrors = new Rate('studifoto_migration_errors');

export const options = {
  vus: Number(__ENV.VUS || 8),
  duration: __ENV.DURATION || '65s',
  thresholds: {
    http_req_failed: ['rate<0.01'],
    studifoto_migration_errors: ['rate<0.01'],
  },
};

export function setup() {
  const headers = { Accept: 'application/json' };
  let res = http.post(
    `${BASE_URL}/login`,
    { username: MIGRATION_USER, password: MIGRATION_PASS },
    { headers }
  );
  if (res.status !== 200) {
    res = http.post(
      `${BASE_URL}/signup`,
      { username: MIGRATION_USER, password: MIGRATION_PASS },
      { headers }
    );
  }
  check(res, { 'migration setup authenticated': (r) => r.status === 200 || r.status === 201 });
  const cookie = res.cookies['studifoto_session'] && res.cookies['studifoto_session'][0];
  if (!cookie) {
    throw new Error(`No session cookie returned (status=${res.status})`);
  }

  let photoIds = [];
  if (__ENV.PHOTO_IDS) {
    photoIds = __ENV.PHOTO_IDS.split(',')
      .map((s) => Number(s.trim()))
      .filter((n) => Number.isFinite(n) && n > 0);
  } else {
    const feedRes = http.get(`${BASE_URL}/`, {
      headers: {
        Accept: 'application/json',
        Cookie: `studifoto_session=${cookie.value}`,
      },
    });
    if (feedRes.status === 200) {
      const parsed = feedRes.json();
      if (parsed && Array.isArray(parsed.photos)) {
        photoIds = parsed.photos.map((p) => p.id);
      }
    }
  }

  if (photoIds.length === 0) {
    throw new Error('No photo IDs discovered for migration load test');
  }

  return {
    sessionCookie: cookie.value,
    photoIds,
  };
}

export default function (data) {
  const idx = (__VU * 997 + __ITER) % data.photoIds.length;
  const photoId = data.photoIds[idx];

  // Step 1: Request photo image with redirects=0 so we inspect X-Photo-Source (db vs blob)
  const imgRes = http.get(`${BASE_URL}/photos/${photoId}/image`, {
    redirects: 0,
    timeout: '15s',
    tags: { name: 'GET /photos/:id/image' },
  });

  const source = imgRes.headers['X-Photo-Source'] || 'unknown';
  let ok = false;

  if (imgRes.status === 200 && source === 'db') {
    readsDb.add(1);
    ok = check(imgRes, {
      'db image served with body': (r) => r.status === 200 && r.body && r.body.length > 0,
    });
  } else if (imgRes.status === 302 && source === 'blob') {
    readsBlob.add(1);
    const sasUrl = imgRes.headers['Location'];
    if (sasUrl) {
      // Step 2: Follow the short-lived User Delegation SAS redirect straight to Azure Blob Storage
      const blobRes = http.get(sasUrl, {
        timeout: '15s',
        tags: { name: 'GET AzureBlob SAS' },
      });
      ok = check(blobRes, {
        'blob SAS returned 200 with bytes': (r) => r.status === 200 && r.body && r.body.length > 0,
      });
    } else {
      ok = false;
    }
  } else {
    ok = false;
  }

  migrationErrors.add(!ok);

  // Periodic live upload during migration (proves Expand writes to Blob cleanly under load)
  if (__VU === 1 && __ITER > 0 && __ITER % UPLOAD_EVERY_N === 0) {
    const upRes = http.post(
      `${BASE_URL}/photos`,
      {
        caption: `k6 live migration upload iter=${__ITER}`,
        file: http.file(TINY_PNG_BYTES.buffer, `live_${__ITER}.png`, 'image/png'),
      },
      {
        headers: {
          Accept: 'application/json',
          Cookie: `studifoto_session=${data.sessionCookie}`,
        },
        timeout: '15s',
        tags: { name: 'POST /photos' },
      }
    );
    const upOk = check(upRes, {
      'live upload returns 201 with image_key': (r) => {
        if (r.status !== 201) return false;
        const body = r.json();
        return Boolean(body && body.image_key);
      },
    });
    if (upOk) {
      uploadsDuringMigration.add(1);
    } else {
      migrationErrors.add(true);
    }
  }

  sleep(0.25);
}
