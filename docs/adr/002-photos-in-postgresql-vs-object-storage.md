# ADR 002: Photos in PostgreSQL vs. Object Storage (Azure Blob Storage)

- **Date:** 2026-12-13
- **Status:** Accepted
- **Scope:** StudiFoto Lab 3 (Photos Out of the Database — Into Azure Blob Storage)

---

## Context

In Lab 1 and Lab 2, StudiFoto stored every uploaded JPEG and PNG binary directly inside PostgreSQL in `photos.image_data` (`BYTEA`). At prototype scale this simplified the initial monolith, but our back-of-the-envelope estimate shows why this design does not scale:

- At 100,000 uploads/day with an average photo size of 3.3 MB, photo binaries grow by **~330 GB/day (~120 TB/year)**, whereas relational metadata (users, captions, follows, likes, comments) grows by only **~100 MB/day (~36 GB/year)**.
- Even with just 74 photos (69 x 100 KB + 5 x 2 MB) in our Lab 3 baseline on `db-1`, the `photos` table consumed **11 MB** (`11,157,504` bytes) and drove the total database size to **18 MB** (`19,307,543` bytes).
- Storing multi-megabyte binaries inside PostgreSQL bloats `pg_dump` backups and WAL archives, evicts hot relational metadata pages from `shared_buffers`, fills the 32 GB Managed Disk on `db-1` rapidly, and forces every image download through `db-1 -> app-1/2 -> lb-1 -> client` (a 500:1 read-to-write ratio hammering the database and app VMs).

At the same time, moving existing photos out of a live database must happen **without downtime, without broken images, without making the container public, and without storing any Storage Account keys** in Git, CI variables, or VM `.env` files.

---

## Decision

We **move all photo binaries out of PostgreSQL into a private Azure Blob Storage container** (`studifotoshahid/photos`), keep only lightweight metadata and a non-null `photos.image_key` (`VARCHAR(255)`) in PostgreSQL, and execute the migration using the **Parallel Change (Expand -> Migrate -> Contract)** pattern:

1. **Private Object Storage, Zero Account Keys:**
   - Provision `studifotoshahid` via OpenTofu (`infra/storage.tf`) with `allow_nested_items_to_be_public = false`, `shared_access_key_enabled = false`, and `default_to_oauth_authentication = true` (and `storage_use_azuread = true` on the `azurerm` provider).
   - Attach a shared User-Assigned Managed Identity (`studifoto-app-identity`) to `studifoto-app-1` and `studifoto-app-2`, granting only `Storage Blob Data Contributor` scoped to `studifotoshahid`. Both the app (`app/storage.py`) and migration script (`scripts/migrate_photos.py`) authenticate via `DefaultAzureCredential()`.
2. **Short-Lived Read-Only User Delegation SAS (`302` Redirect):**
   - `GET /photos/{id}/image` mints a **5-minute read-only User Delegation SAS URL** (signed with an Entra ID User Delegation Key cached in app memory — still zero account keys) and returns `HTTP 302` with `X-Photo-Source: blob`.
   - Clients download image bytes directly from Azure Blob Storage, taking image-byte transfer load completely off PostgreSQL, `studifoto-app-1/2`, and HAProxy (`lb-1`).
3. **Zero-Downtime Parallel Change Rollout:**
   - **Expand (MR !15):** Add nullable `image_key`, relax `image_data` to nullable, write all new uploads to Blob Storage, read blob-first with `image_data` fallback, and expose `studifoto_photo_reads_total{source="blob"|"db"}` in Prometheus/Grafana.
   - **Migrate (MR !17):** Run idempotent, resumable batch migration (`scripts/migrate_photos.py --batch-size 25`) under live `k6` load (`loadtest/k6_migration.js`), verifying safe abort/resume and `< 1%` errors.
   - **Contract (MR !18):** Remove `image_data` from the ORM/app, generate UUID blob keys before DB `INSERT` so `image_key` is strictly `NOT NULL`, deploy to both app VMs first, and only then execute guarded `ALTER TABLE photos DROP COLUMN image_data; VACUUM FULL ANALYZE photos;` (`scripts/contract_drop_image_data.sql`).

---

## Alternatives Considered

### 1. Keep Photos in PostgreSQL (`BYTEA`) and Resize the Managed Disk
- **Why rejected:** Scaling disk capacity on `db-1` does not fix database backup times, WAL volume, buffer-cache pollution, or the fact that every read (580 reads/s average, 3,000 peak in our estimate) still streams megabytes through PostgreSQL, app workers, and HAProxy. Object storage is significantly cheaper per GB, scales virtually without limits, and natively separates hot relational queries from bulk binary I/O.

### 2. Shared Filesystem (Azure Files / NFS Mounted on App VMs)
- **Why rejected:** Mounting a shared file share across `studifoto-app-1` and `studifoto-app-2` introduces POSIX locking complexity, mount-point failure modes on VMs, and still requires app servers and HAProxy to proxy every image byte. Azure Blob Storage exposes an HTTP-native API, built-in redundancy (`Standard_LRS`), Entra ID RBAC, and direct client downloads via User Delegation SAS.

### 3. Authenticate to Blob Storage with Storage Account Keys (Connection String)
- **Why rejected:** Storage account keys are static, high-privilege root credentials with full account access. If leaked in Git history, logs, CI artifacts, or a compromised VM `.env`, an attacker gains unrestricted read/write/delete access until manual key rotation across every consumer. Managed Identity + `shared_access_key_enabled = false` eliminates static secrets completely and restricts the app VMs strictly to `Storage Blob Data Contributor`.

### 4. Proxy All Image Bytes Through FastAPI (`app-1`/`app-2`) Instead of User Delegation SAS Redirects
- **Why rejected:** App-proxying keeps every image download flowing through HAProxy and the two `Standard_B2s` app VMs (`Blob -> App -> HAProxy -> Browser`), wasting app worker threads and double-counting VM egress bandwidth. Returning a 5-minute read-only User Delegation SAS `302` redirect keeps the container strictly private (`HTTP 409 PublicAccessNotPermitted` without SAS) while offloading 100% of image payload transfer straight to Azure Blob Storage. (We still keep `BLOB_SERVE_MODE=proxy` as an optional toggle for environments that restrict direct client access to Azure Blob endpoints.)

### 5. "Big Bang" Migration (Maintenance Window + Direct Schema Swap)
- **Why rejected:** Switching writes and dropping `image_data` in a single deployment requires taking StudiFoto offline while copying all legacy photos — risky if migration takes hours at scale or fails partway through. Parallel Change (Expand -> Migrate -> Contract) kept StudiFoto online with **0.00% errors** under live traffic and allowed safe abort-and-resume between batches.

---

## Consequences

### What Gets Better
- **99.12% smaller `photos` table (113.5x reduction):** Moving 74 baseline photos (plus 4 live-migrated photos) out of PostgreSQL and running `VACUUM FULL` shrank `photos` from **11 MB** (`11,157,504` bytes) to **96 kB** (`98,304` bytes), total DB size from **18 MB** to **8,063 kB** (-57.2%), and `/mnt/pgdata` usage from **76 MB** to **65 MB**.
- **Zero-downtime migration verified under load:** During the 90-second `k6` load test (`8 VUs`, `1,270` HTTP requests, `149 MB` transferred), StudiFoto served `180` DB reads transitioning smoothly into `543` Blob SAS reads plus `3` live uploads with **0.00% errors** (`727 / 727` checks passed).
- **Stronger security posture:** Container public access is rejected at the storage account level (`HTTP 409 PublicAccessNotPermitted`), shared keys are disabled (`allowSharedKeyAccess: false`), and zero storage credentials exist anywhere in Git, GitLab CI variables, or VM `.env` files.
- **Offloaded read bandwidth:** After `GET /photos/{id}/image` returns a lightweight `302` redirect, clients fetch multi-megabyte image payloads directly from Azure Blob Storage instead of saturating HAProxy and the `Standard_B2s` app VMs.

### What Gets Worse (Trade-Offs)
- **New external dependency on the upload/read path:** Uploading a photo and minting SAS URLs now depend on Azure Blob Storage and the Azure Instance Metadata Service (IMDS) for Managed Identity tokens. We mitigate latency by caching the Entra ID User Delegation Key in memory (1-hour validity, refreshed 15 minutes before expiry) and monitor container health via `/readyz`.
- **Eventual orphan-blob risk on failed cleanup:** Uploading a blob before inserting the PostgreSQL row guarantees `image_key NOT NULL` and avoids holding DB transactions open during network I/O, but if a DB insert fails after a successful blob upload (or when photos are later deleted), an unreferenced blob can remain in storage until a lifecycle policy or garbage-collection job cleans it up.
- **Two-round-trip initial image fetch (`302` + `GET`):** Clients perform a fast `302` lookup to StudiFoto followed by a direct `GET` to Blob Storage. This small redirect latency is easily outweighed by offloading multi-megabyte transfers from the app VMs, and can later be fronted by a CDN.
- **Three-step release discipline:** Parallel Change requires three separate deployments (Expand, Migrate, Contract) instead of one, adding temporary dual-read code complexity during the transition window.

### How We Measure It
- **PostgreSQL storage telemetry on `db-1`:** `pg_total_relation_size('photos')`, `pg_database_size(current_database())`, `\d photos`, and `df -h /mnt/pgdata` before Expand and after Contract + `VACUUM FULL`.
- **Prometheus + Grafana on `mon-1` (`10.0.0.31:3000`):** Two panels added to `deploy/monitoring/dashboards/studifoto-lab2.json` plot `sum by (source) (rate(studifoto_photo_reads_total[30s]))` and cumulative `studifoto_photo_reads_total` (`blob` vs `db`), directly showing the live migration crossover.
- **Automated `k6` migration verification:** `loadtest/k6_migration.js` enforces `http_req_failed < 0.01` and `studifoto_migration_errors < 0.01` while verifying both `X-Photo-Source: db` (`HTTP 200`) and `X-Photo-Source: blob` (`HTTP 302` -> SAS `HTTP 200`) responses plus live uploads.
- **Security & readiness verification:** `/readyz` verifies `"blob": "connected"`, `az storage account show` confirms `allowBlobPublicAccess = false` and `allowSharedKeyAccess = false`, and an unauthenticated `GET` to a blob URL confirms `HTTP 409 PublicAccessNotPermitted`.
