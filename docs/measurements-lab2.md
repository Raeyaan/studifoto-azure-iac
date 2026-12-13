# Lab 2 Measurements & Experiment Results

All experiments below were executed live against the 6-VM Lab 2 deployment in Azure Resource Group `DevOps-Shahid` (`westeurope`) behind HAProxy (`http://52.236.142.103`), with every configuration change rolled out exclusively through GitLab CI/CD (`deploy/lab2.env`).

---

## Experiment 1 (Step 3): In-RAM Sessions Without Sticky Sessions — Random Logout

- **Configuration:** `SESSION_BACKEND=memory`, `BALANCE_ALGO=roundrobin`, `STICKY_SESSIONS=off` (MR !9, Pipeline #8818)
- **Method:** Signed up user `alan` (`POST /signup`), then sent 10 consecutive authenticated `GET /` requests with `Accept: application/json` using the returned `studifoto_session` cookie.
- **Observed Results:**
  - `POST /signup` was handled by **`app-2`** (`HTTP 201`), storing Alan's session only in `app-2`'s RAM.
  - Consecutive requests alternated between `app-1` and `app-2`:
    - **5 / 10 requests** routed to `app-2` succeeded (`HTTP 200 OK`).
    - **5 / 10 requests** routed to `app-1` failed with **`HTTP 401 Unauthorized` (random logout)**.
  - Prometheus on `mon-1` recorded `studifoto_session_misses_total{app_instance="app-1", backend="memory"} = 5` and equal request counts (`app-1 = 9`, `app-2 = 9`, `haproxy_backend_active_servers = 2`).

---

## Experiment 2 (Step 4): HAProxy Sticky Sessions + Stopping `studifoto-app-1`

- **Configuration:** `SESSION_BACKEND=memory`, `BALANCE_ALGO=roundrobin`, `STICKY_SESSIONS=on` (`cookie SRVID insert indirect nocache`, MR !10, Pipeline #8824)
- **Method:** Logged in as `alan` and confirmed affinity cookie `SRVID=app1`, sent 5 steady-state requests, then powered off `studifoto-app-1` (`az vm stop`) while continuing to send authenticated `GET /` requests every 2 seconds.
- **Observed Results:**
  - **Steady state (before stop):** All **5 / 5** requests stayed pinned to `app-1` (`HTTP 200 OK`, 0 logouts).
  - **After stopping `studifoto-app-1`:**
    - `t+2s` to `t+10s`: `app-1` responded until guest shutdown completed.
    - `t+12s`: 1 transient timeout as `app-1` dropped off.
    - `t+14s`: HAProxy health check (`GET /readyz`, `inter 2s fall 3`) failed over to **`app-2`**, which immediately returned **`HTTP 401 Unauthorized` (user logged out)** because Alan's RAM session was lost with `app-1`.
  - Restarted `studifoto-app-1` (`az vm start`) before proceeding to Step 5.

---

## Experiment 3 (Step 5): Redis Session Store — Failover Under Live `k6` Load

- **Configuration:** `SESSION_BACKEND=redis`, `BALANCE_ALGO=roundrobin`, `STICKY_SESSIONS=off` (MR !11, Pipeline #8829)
- **Tool & Script:** `k6 v2.4.0` running `loadtest/k6_failover.js` (`10 VUs`, `75s` duration, authenticated user `k6failover` hitting `GET /` with `POST_FAILOVER_OFFSET_MS=32000`).
- **Action Under Load:** Executed `az vm stop --resource-group DevOps-Shahid --name studifoto-app-1 --no-wait` at **`t+15s`** mid-test; restarted `studifoto-app-1` after the run.
- **Observed Results:**

| Metric | Measured Value | Acceptance Target | Status |
| :--- | :--- | :--- | :--- |
| **Total Authenticated Requests** | `2,686` (`35.65 req/s`) | — | — |
| **Checks Succeeded** | `100.00%` (`5,373 / 5,373`) | — | Pass |
| **Unexpected Logouts (`studifoto_auth_logouts`)** | **`0`** | `0` | **Pass** |
| **Prometheus `studifoto_session_misses_total` (Redis)** | **`0`** (empty vector) | `0` | **Pass** |
| **Error Rate After Health Check (`t >= 32s`)** | **`0.00%`** (`0 / 1,547`) | `< 1%` | **Pass** |
| **Overall Error Rate (Entire 75s Run)** | **`0.00%`** (`0 / 2,686`) | — | **Pass** |
| **Requests Served by `app-1` (before stop)** | `555` | — | — |
| **Requests Served by `app-2` (before + after stop)** | `2,131` | — | — |
| **HTTP Latency (`med` / `p95` / `max`)** | `72.41 ms` / `131.44 ms` / `4.61 s` | — | Failover redispatch peak `4.61 s` |

- **Recovery:** After `az vm start`, HAProxy's `/readyz` health check (`rise 2`) automatically placed `app-1` back into rotation (`haproxy_backend_active_servers = 2`) with alternating responses from `app-1` and `app-2`.

---

## Experiment 4 (Step 6): `k6` Benchmark — `balance roundrobin` vs. `balance leastconn`

- **Tool & Script:** `k6 v2.4.0` running `loadtest/k6_lb_compare.js` (`45s`, `20 VUs` total):
  - `heavy_uploads`: 4 VUs uploading 100 KB valid PNG photos (`POST /photos`, ~4.5–6s each)
  - `fast_reads`: 16 VUs reading the authenticated feed (`GET /`, ~180–300ms each)
- **Fair Baseline Control:** Both runs used a fresh user starting from 0 uploaded photos (`k6bench` for `roundrobin`, `k6_lc` for `leastconn`) with `SESSION_BACKEND=redis` and `STICKY_SESSIONS=off`.
- **Measured Comparison:**

| Metric | `balance roundrobin` (MR !11) | `balance leastconn` (MR !12) | Difference (`leastconn` vs `roundrobin`) |
| :--- | :--- | :--- | :--- |
| **Total Requests (`45s`)** | `1,834` (`38.07 req/s`) | **`2,065` (`42.80 req/s`)** | **+12.4% throughput** |
| **Checks Succeeded** | `100.00%` (`1,833 / 1,833`) | `100.00%` (`2,065 / 2,065`) | Both 100% |
| **Unexpected Logouts** | `0` | `0` | Both 0 |
| **Instance Distribution (`app-1` / `app-2`)** | `916` / `916` (`50.0%` / `50.0%`) | `1,141` / `923` (`55.3%` / `44.7%`) | Dynamic steering away from busy worker |
| **Fast Read Latency — Avg** | `303.73 ms` | **`255.88 ms`** | **-15.8% faster** |
| **Fast Read Latency — Median (`p50`)** | `189.61 ms` | **`177.79 ms`** | **-6.2% faster** |
| **Fast Read Latency — `p90`** | `711.17 ms` | **`531.97 ms`** | **-25.2% faster** |
| **Fast Read Latency — `p95`** | `870.29 ms` | **`683.03 ms`** | **-21.5% faster** |
| **Overall HTTP Latency — Avg** | `395.87 ms` | **`341.55 ms`** | **-13.7% faster** |
| **Overall HTTP Latency — `p95`** | `1.03 s` (`1,030 ms`) | **`714.31 ms`** | **-30.6% faster** |

- **Conclusion:** Because StudiFoto combines slow write requests (photo uploads to PostgreSQL) with fast read requests (feed views), `balance roundrobin` blindly assigns fast reads behind in-flight uploads (`916` / `916`), inflating tail latency (`p95 = 1.03 s`). Switching HAProxy to `balance leastconn` lets fast reads flow to the less-loaded app server, cutting overall `p95` latency by **30.6%** and increasing throughput by **12.4%**.
