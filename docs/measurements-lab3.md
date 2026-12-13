# Lab 3 Measurements & Verification Results

All measurements below were collected live against the `DevOps-Shahid` deployment (`westeurope`, `http://52.236.142.103`) and private Azure Storage Account `studifotoshahid` (`https://studifotoshahid.blob.core.windows.net/photos`), with every infrastructure and application change rolled out strictly via GitLab CI/CD (MRs !14–!18).

---

## 1. Database Size: Before Migration vs. After Contract + `VACUUM FULL`

Before starting the Expand phase, we seeded 5 high-entropy 2 MB PNG photos (`id=70..74`) alongside the 69 existing 100 KB PNG photos (`id=1..69`) in PostgreSQL on `db-1` (74 photos total in `photos.image_data`). During the Expand and live `k6` migration runs, 4 additional photos (`id=75..78`) were uploaded directly into Azure Blob Storage. After deploying the Contract release (MR !18, Pipeline #8898), we executed `scripts/contract_drop_image_data.sql` (`ALTER COLUMN image_key SET NOT NULL`, `DROP COLUMN image_data`, `VACUUM FULL ANALYZE photos`) on `db-1`.

| Metric | BEFORE Migration (`74` photos in DB) | AFTER Contract + `VACUUM FULL` (`78` photos, metadata only) | Change |
| :--- | :--- | :--- | :--- |
| **`photos` Total Relation Size (`pg_total_relation_size`)** | **`11 MB`** (`11,157,504` bytes) | **`96 kB`** (`98,304` bytes) | **-99.12% (113.5x smaller)** |
| **`photos` Main Fork Size (`pg_relation_size`)** | `128 kB` | `8,192 bytes` (`8 kB`) | **-93.75%** (single 8 KB page) |
| **Total PostgreSQL DB Size (`pg_database_size`)** | **`18 MB`** (`19,307,543` bytes) | **`8,063 kB`** (`8,256,535` bytes) | **-57.2% (`11.05 MB` reclaimed)** |
| **Managed Disk `/mnt/pgdata` Used (`df -h`)** | `76 MB` / `32 GB` (`1%`) | `65 MB` / `32 GB` (`1%`) | **-11 MB reclaimed to OS** |
| **`photos.image_data` Column** | `bytea NOT NULL` | **Dropped** (verified via `\d photos`) | Removed completely |
| **`photos.image_key` Column** | Not present | `character varying(255) NOT NULL` (indexed) | Enforced strictly |

> Note: A newly initialized PostgreSQL 16 database carries ~7.8 MB of built-in system catalogs. After dropping `image_data` and running `VACUUM FULL`, the entire `studifoto` database dropped back down to `8,063 kB`, proving binary photo payload storage has been completely eliminated from PostgreSQL.

---

## 2. Private Blob Storage & Zero-Key Managed Identity Audit

### Storage Account Controls (`az storage account show --name studifotoshahid`)
- `allowBlobPublicAccess`: **`false`**
- `allowSharedKeyAccess`: **`false`**
- `defaultToOAuthAuthentication`: **`true`**
- OpenTofu provider (`infra/providers.tf`): `storage_use_azuread = true`
- RBAC: User-Assigned Managed Identity `studifoto-app-identity` attached to `studifoto-app-1` and `studifoto-app-2` with role `Storage Blob Data Contributor` scoped strictly to `studifotoshahid`.
- Zero storage account keys or connection strings exist anywhere in Git, GitLab CI/CD variables, or `/opt/studifoto/.env`.

### Live Access & SAS Verification (Post-Contract, SHA `71eb68b5`)
1. `GET http://52.236.142.103/readyz` -> **`HTTP 200`** (`{"status":"ready","database":"connected","redis":"connected","blob":"connected","session_backend":"redis","instance":"app-2","git_sha":"71eb68b5"}`)
2. `GET http://52.236.142.103/photos/70/image` (migrated 2 MB photo, no redirect) -> **`HTTP 302`**, `X-Photo-Source: blob`, `Location` contains `skoid=` (5-minute read-only User Delegation SAS signed via Managed Identity)
3. Follow SAS `Location` directly to Azure Blob Storage -> **`HTTP 200`**, `Content-Type: image/png`, exact **`2,097,152` bytes** intact
4. Direct anonymous `GET https://studifotoshahid.blob.core.windows.net/photos/70.png` (without SAS query string) -> **`HTTP 409 PublicAccessNotPermitted`**
5. Post-Contract `POST /photos` upload -> **`HTTP 201`**, `id=79`, `image_key=ddc3c82c71034297892a1d97deb8a447.png` (UUID key uploaded before DB `INSERT`), readable immediately via `302` User Delegation SAS with exact byte match.

---

## 3. Parallel Change Phase 2: Live Migration Under `k6` Load

- **Tool & Script:** `k6 v2.4.0` running `loadtest/k6_migration.js` (`8 VUs`, `90s` duration) against `http://52.236.142.103` across 19 photo IDs spanning all three migration batches (`1, 5, 10, 15, 20, 25, 26, 30, 35, 40, 45, 50, 51, 55, 60, 65, 69, 70, 75`) plus periodic live uploads (`POST /photos`).
- **Concurrent Migration on `studifoto-app-1` (`scripts/migrate_photos.py`):**
  1. **Safe Partial Batch / Abort Proof (`--batch-size 25 --max-batches 1`):** Migrated `25` photos (`ids 1..25`, `2,560,000` bytes in `0.60 s`), stopped cleanly with `remaining=49`, paused `10 s` in mixed (`db` + `blob`) serving mode.
  2. **Resume to Completion (`--batch-size 25 --sleep-between-batches 8`):**
     - Batch 1: migrated `25` photos (`ids 26..50`, `2,560,000` bytes, `remaining=24`).
     - Paused `8 s`.
     - Batch 2: migrated `24` photos (`ids 51..74`, `12,431,360` bytes including all five 2 MB baseline photos, `remaining=0`).
  3. **Idempotency Re-Run (`--batch-size 25`):** Executed a third time immediately -> `migrated_this_run=0`, `remaining_unmigrated=0` (`0.03 s`).

### `k6` Load Test Summary During Live Migration

| Metric | Measured Value | Acceptance Target | Status |
| :--- | :--- | :--- | :--- |
| **Total HTTP Requests (`90s`)** | `1,270` (`13.96 req/s`) | — | — |
| **HTTP Request Failures (`http_req_failed`)** | **`0.00%`** (`0 / 1,270`) | `< 1%` | **Pass** |
| **Migration Error Rate (`studifoto_migration_errors`)** | **`0.00%`** (`0 / 723`) | `< 1%` | **Pass** |
| **All `k6` Checks Succeeded** | **`100.00%`** (`727 / 727`) | — | **Pass** |
| **Legacy DB Reads (`studifoto_reads_db`)** | `180` | Transitioned to `0` | **Pass** |
| **Blob SAS Reads (`studifoto_reads_blob`)** | `543` | Transitioned to `100%` | **Pass** |
| **Live Uploads During Migration** | `3` (all `201` with `image_key`) | `0` write failures | **Pass** |
| **Total Image Payload Verified** | `149 MB` (`1.6 MB/s`) | Full byte verification | **Pass** |
| **Unmigrated DB Rows After Run (`image_key IS NULL`)** | **`0 / 78`** | `0` | **Pass** |

### Prometheus / Grafana Transition (`sum by (source) (rate(studifoto_photo_reads_total[30s]))`)

Queried directly from Prometheus on `mon-1` (`10.0.0.31:9090`) and visualized in Grafana (`StudiFoto — Observability Overview (Lab 2 & Lab 3)`, Panels 8 & 9):

| Window Step (15s intervals) | `source="db"` (req/s) | `source="blob"` (req/s) | Migration State |
| :--- | :---: | :---: | :--- |
| `t + 15s` | `3.30` | `0.91` | Mostly DB (`id=75` already in Blob) |
| `t + 30s` | `4.76` | `2.80` | Batch 1 (`1..25`) committed -> mixed state |
| `t + 45s` | `1.44` | `6.72` | Batch 2 (`26..50`) committed -> **crossover** |
| `t + 60s` | **`0.00`** | **`8.68`** | Batch 3 (`51..74`) committed -> **100% Blob** |
| `t + 75s` | **`0.00`** | **`8.20`** | 100% Blob (zero DB binary reads) |
| `t + 90s` | **`0.00`** | **`6.92`** | 100% Blob (cumulative: `db=180`, `blob=543`) |

---

## 4. Bonus Feature: Redis Cache-Aside Feed Caching (`v3.1.0`)

Following Day 1's back-of-the-envelope estimate (`500:1` read-to-write ratio — *"Caching is the biggest lever"*), we implemented per-user feed caching in shared Redis (`app/cache.py`, MR !20–!21) using an O(1) atomic generation counter (`studifoto:feed:ver`) invalidated on every write mutation (`signup`, `upload`, `follow`, `unfollow`, `like`, `comment`) to guarantee read-your-own-writes consistency across `app-1` and `app-2`.

- **Tool & Script:** `k6 v2.4.0` running `loadtest/k6_feed_cache.js` (`10 VUs`, `20s` duration, authenticated `GET /` for user `alan` with 10 photos in feed) — run identically before (`v3.0.0`, uncached PostgreSQL queries on every request) and after (`v3.1.0`, shared Redis feed cache).
- **Measured Comparison:**

| Metric | Uncached Feed (`v3.0.0`, PostgreSQL) | Redis Cached Feed (`v3.1.0`, `redis-1`) | Improvement |
| :--- | :---: | :---: | :---: |
| **Total Requests (`20s`, `10 VUs`)** | `886` (`43.47 req/s`) | **`1,600` (`78.94 req/s`)** | **+81.6% throughput** |
| **HTTP Error Rate** | `0.00%` (`0 / 886`) | `0.00%` (`0 / 1,600`) | Both 0.00% |
| **Redis Feed Cache Hits** | `0` (uncached) | **`1,599 / 1,599`** | **100% steady-state hit ratio** |
| **Feed Latency — Avg** | `175.66 ms` | **`74.55 ms`** | **-57.6% faster** |
| **Feed Latency — Median (`p50`)** | `140.69 ms` | **`68.86 ms`** | **-51.1% faster** |
| **Feed Latency — `p90`** | `196.30 ms` | **`98.96 ms`** | **-49.6% faster** |
| **Feed Latency — `p95`** | `312.98 ms` | **`106.67 ms`** | **-65.9% faster** |
| **Feed Latency — Max Spike** | `2.55 s` | **`341.44 ms`** | **-86.6% lower spike** |

- **Observability:** Exposed `X-Feed-Cache: hit|miss|bypass` response headers and Prometheus `studifoto_feed_cache_total{result, app_instance}` counters, visualized in Grafana Panels 10 & 11 (`Feed Cache Hits vs Misses / sec` and `Feed Cache Hit Ratio (%)`).
- **Live Verification Catch:** Post-deploy verification on MR !20 caught a cold-start edge case where `_current_version()` defaulted to `"1"` before `studifoto:feed:ver` existed in Redis, causing the very first `INCR` to also return `"1"`. Fixed in Issue #21 / MR !21 by defaulting to `"0"` with a dedicated cold-start regression test, and verified live across `app-1` and `app-2`.
