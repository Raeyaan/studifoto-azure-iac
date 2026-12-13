# ADR 001: Sticky Sessions vs. External Session Store (Redis)

- **Date:** 2026-12-13
- **Status:** Accepted
- **Scope:** StudiFoto Lab 2 (Load Balancer + Stateless App Servers)

---

## Context

In Lab 1, StudiFoto ran as a single-VM monolith (`app-1`) hosting both the web application and PostgreSQL. Under a traffic spike (30x normal load), a single `Standard_B2s` VM becomes both a performance bottleneck and a single point of failure.

To scale horizontally, we moved PostgreSQL onto its own VM (`db-1`) with a persistent 32 GB Managed Disk, deployed two application VMs (`studifoto-app-1` and `studifoto-app-2`, `count = 2`) behind an HAProxy load balancer (`lb-1`), and added Prometheus + Grafana monitoring (`mon-1`).

When sessions were kept in each app process's RAM (`SESSION_BACKEND=memory`) behind HAProxy `balance roundrobin`, authenticated users experienced immediate **random logouts**: in our live test, 5 out of 10 consecutive requests after signing up on `app-2` hit `app-1` and failed with `HTTP 401`, producing 5 session misses (`studifoto_session_misses_total`) in Prometheus.

We needed a session architecture that lets HAProxy distribute requests freely across `N` app instances without logging users out — including when an app VM crashes or is stopped for maintenance.

---

## Decision

We **move session state out of application RAM into a shared Redis instance (`redis-1`, `10.0.0.22:6379`)** using `SESSION_BACKEND=redis`, turn **HAProxy sticky sessions OFF**, and use **`balance leastconn`** with active `/readyz` health checks (`inter 2s fall 3 rise 2`).

Each browser receives an opaque session ID cookie (`studifoto_session`), while the session payload (`uid`, `username`, 7-day TTL) lives in Redis under `studifoto:session:<sid>`. Every app server becomes completely **stateless** and interchangeable (`count = N`).

---

## Alternatives Considered

### 1. Keep Sessions in Application RAM (No Sticky Sessions)
- **Why rejected:** Broken immediately with more than 1 app server. With 2 app servers, roughly 50% of requests hit a server that does not know the user's session (verified live: 5/10 requests returned `HTTP 401`).

### 2. HAProxy Sticky Sessions (`cookie SRVID insert indirect nocache`) with In-RAM Sessions
- **Why rejected:** Sticky sessions fixed steady-state random logouts (verified live: 5/5 requests stayed pinned to `app-1` with `HTTP 200`), **but failed under instance loss**:
  - When we stopped `studifoto-app-1` while a pinned user was logged in, HAProxy detected the failure via `/readyz` and failed over to `app-2` after 14 seconds — and the user was immediately logged out (`HTTP 401`) because `app-1`'s RAM session was lost.
  - Sticky sessions also cause uneven load distribution when long-lived clients stay pinned to one server, and break rolling deployments (every restart of an app VM kicks off all users pinned to it).

### 3. Store Sessions in PostgreSQL
- **Why rejected:** Every authenticated HTTP request performs a session lookup. Sending thousands of short-lived session reads and TTL updates per minute to PostgreSQL adds unnecessary write/read pressure to the primary relational database, which already handles feed queries and photo uploads. Redis serves in-memory key-value lookups in sub-millisecond time with native key expiration (`SETEX`).

### 4. Client-Only Signed Cookies (No Server-Side Store)
- **Why rejected:** Signed cookies avoid a server-side lookup, but cannot be immediately revoked server-side on logout or account compromise without adding a server-side revocation list (which reintroduces a shared store like Redis anyway). They also limit what session data can be stored cleanly without inflating every HTTP request header.

---

## Consequences

### What Gets Better
- **Zero logouts on app VM failure or rolling deploys:** In our live `k6` failover test (`10 VUs`, `75s`, `2,686` authenticated requests), stopping `studifoto-app-1` mid-test caused **0 unexpected logouts** (`studifoto_auth_logouts = 0`, Prometheus `studifoto_session_misses_total = 0`) and **0.00% errors** (`0 / 1,547` after HAProxy's health check).
- **True horizontal scaling:** App servers hold zero local state; scaling from 2 to `N` instances only requires changing `var.app_count` in OpenTofu.
- **Better load balancing under mixed workloads:** Without sticky affinity, HAProxy `balance leastconn` freely routes fast feed reads around servers busy with slower photo uploads — cutting overall `p95` latency by **30.6%** (`1.03 s` -> `714.31 ms`) and lifting throughput by **+12.4%** (`38.07` -> `42.80 req/s`) compared to `roundrobin`.

### What Gets Worse (Trade-Offs)
- **Additional infrastructure component and network hop:** Every authenticated request now makes a sub-millisecond TCP round trip to `redis-1` (`10.0.0.22:6379`) inside the VNet, and `redis-1` is currently a single VM (a new single point of failure for active sessions until Redis replication/Sentinel or managed Redis is introduced).
- **Tighter readiness coupling:** App `/readyz` now verifies both PostgreSQL and Redis connectivity; if `redis-1` goes down, `/readyz` returns `503`.
- **Higher operational footprint:** Running 6 VMs instead of 1 increases Azure compute costs when VMs are left running (mitigated by deallocating all VMs after work with `az vm deallocate`).

### How We Measure It
- **Prometheus + Grafana on `mon-1` (`10.0.0.31:3000`):** Pre-provisioned dashboard `StudiFoto — Lab 2 Load Balancer & Stateless Overview` tracks:
  - Requests/sec and 15-minute request share per instance (`studifoto_http_requests_total` by `app_instance`)
  - Unexpected logouts (`studifoto_session_misses_total`) — must remain `0` during failover
  - HTTP `5xx` and `401` error rate (%)
  - Request latency `p95` per instance (`studifoto_http_request_duration_seconds_bucket`)
  - HAProxy backend active server count (`haproxy_backend_active_servers{proxy="app"}`)
- **Automated `k6` scripts:** `loadtest/k6_failover.js` enforces `studifoto_auth_logouts == 0` and `studifoto_errors_after_health_check < 0.01`, and `loadtest/k6_lb_compare.js` compares `roundrobin` vs. `leastconn`.

---

## Bonus Comparison: Self-Managed HAProxy VM vs. Azure Load Balancer

| Criterion | Self-Managed HAProxy VM (`lb-1`) | Azure Load Balancer (Standard) |
| :--- | :--- | :--- |
| **OSI Layer** | **L7 (HTTP)** — inspects paths, HTTP status codes, headers, and cookies | **L4 (TCP/UDP)** — sees only IP addresses and ports |
| **Health Checks** | HTTP `GET /readyz` verifying HTTP `200` (and DB + Redis health) | TCP or basic HTTP probe (cannot apply L7 routing/retry rules) |
| **Load Balancing & Retries** | Supports `roundrobin`, `leastconn`, sticky cookies (`SRVID`), and `option redispatch` retries on failed connects | 5-tuple / source-IP hash distribution; no HTTP-level request retry/redispatch |
| **Observability** | Built-in Prometheus exporter (`:8404/metrics`) and live stats page | Azure Monitor metrics (less granular HTTP/backend visibility out of the box) |
| **High Availability** | **Single Point of Failure** (1 VM; requires a second LB + floating IP for HA) | **Managed HA** across Azure infrastructure (no VM patching or OS upkeep) |
| **Jump Host Role** | Doubles as `ssh -J` entry point for internal VMs without paying for Azure Bastion | Cannot act as an SSH jump host (would still need a separate jump VM or Bastion) |
| **What We Gain / Lose** | With Azure Load Balancer we **gain** managed high availability and zero LB OS maintenance, but we **lose** L7 HTTP features (cookie stickiness, `leastconn`, `option redispatch`, HAProxy Prometheus metrics) and our free `ssh -J` jump host. For Lab 2, HAProxy gives full L7 visibility and control at `Standard_B2s` cost. |
