# StudiFoto — Requirements, Estimation & Lab 1 Architecture

## 1. Starting Point: The Founder's Request

> *"We are showing StudiFoto to investors next week. It has to be online, people must be able to upload photos and follow each other. No rocket science, please – but it must not fall over at the first rush either."*

Before choosing infrastructure components, we define the functional requirements, non-functional requirements, and a back-of-the-envelope load estimate.

---

## 2. Requirements

### 2.1 Functional Requirements (What Users Can Do)
- **Sign up and log in:** Users can register an account and log in with username and password.
- **Upload a photo:** Users can upload JPEG or PNG images up to 10 MB.
- **Follow and unfollow:** Users can follow and unfollow other users.
- **Feed:** Users view a chronological feed of photos from users they follow (including their own uploads).
- **Like and comment:** Users can like photos and write comments on them.

### 2.2 Non-Functional Requirements (How Well It Must Work)

| Category | Requirement | Target / Verification |
| :--- | :--- | :--- |
| **Consistency** | Own uploads visible immediately | Read-your-own-writes consistency after photo upload |
| **Security** | Only the entry point is public | NSG opens only port 80 (HTTP) to the internet and port 22 (SSH) to allowlisted admin CIDRs; no secrets in the Git repo |
| **Operations** | Reproducible infrastructure | Full rebuild via `tofu destroy && tofu apply` in under 15–20 minutes |
| **Delivery** | Automated deployments only | Every change reaches production exclusively through the GitLab CI/CD pipeline in under 15 minutes |
| **Cost** | Budget-friendly resources | VM size restricted to `Standard_B2s`; no Azure Bastion; deallocate VM after work (`az vm deallocate`) |

---

## 3. Back-of-the-Envelope Estimation

**Assumptions:**
- 1,000,000 daily active users (DAU)
- 10% of users upload 1 photo per day -> 100,000 photos/day
- Each user views 50 images per day -> 50,000,000 image views/day
- Average photo size: 3.3 MB (JPEG/PNG, max 10 MB)
- Metadata per photo: ~1 KB

| Metric | Calculation | Result |
| :--- | :--- | :--- |
| **Uploads (Write rate)** | 100,000 / 86,400 s | ~1.2 uploads/s average, ~6 uploads/s peak |
| **Photo storage** | 100,000 * 3.3 MB | 330 GB/day (~120 TB/year) |
| **Reads (View rate)** | 50,000,000 / 86,400 s | ~580 reads/s average, ~3,000 reads/s peak |
| **Read : Write ratio** | 50,000,000 : 100,000 | 500 : 1 |
| **Metadata storage** | 100,000 * 1 KB | 100 MB/day (~36 GB/year) |

**Conclusions from the estimate:**
1. **Metadata fits on a single PostgreSQL instance:** 36 GB/year of relational metadata does not require database sharding.
2. **Read path dominates (500:1):** Caching and scaling stateless web workers will have the largest impact as traffic grows.
3. **Photo storage growth (120 TB/year):** For the Lab 1 demo, storing images directly in PostgreSQL (`BYTEA`) keeps the setup simple on a single VM, though at scale binary blobs belong in object storage.

---

## 4. High-Level Design (HLD) — Lab 1

For the initial milestone, StudiFoto runs as a **monolith on a single Azure VM** (`Standard_B2s`, Debian 13) inside the `DevOps-Shahid` resource group (`westeurope`).

```mermaid
flowchart LR
    Users["Users (Browser)"] -->|HTTP :80| PIP["Public IP"]
    PIP --> NSG["NSG Firewall<br/>80: open<br/>22: admin CIDR only<br/>all else: closed"]
    subgraph RG["Azure Resource Group: DevOps-Shahid"]
        NSG --> VNet["VNet / Subnet 10.0.0.0/24"]
        subgraph VM["VM: app-1 (Standard_B2s, Debian 13)"]
            App["StudiFoto App Container"]
            DB["PostgreSQL Container"]
            App --> DB
        end
        VNet --> VM
    end
```

### Trade-offs in Lab 1
- **Single Point of Failure (SPOF):** Both the web application and PostgreSQL run in Docker Compose on `app-1`. If the VM fails or is recreated, local database data on the VM is lost. We accept this deliberately for Lab 1.
- **Reproducible Provisioning:** Network, firewall rules, Public IP, and the VM are provisioned via OpenTofu (`infra/*.tf`), while `cloud-init/app.yaml` installs Docker and Docker Compose automatically on boot.
- **Pipeline from Day 1:** Every commit merged to `main` runs tests, builds the container image, runs `tofu apply`, deploys via `docker compose`, and verifies the deployment with a smoke test against `/healthz`.

---

## 5. Lab 2 Architecture — Load Balancer, Stateless App Servers, Redis & Monitoring

To remove the app-tier single point of failure and handle traffic spikes without random logouts, Lab 2 splits the monolith into a 6-VM layered topology inside `DevOps-Shahid` (`westeurope`), all running `Standard_B2s` (Debian 13) with no Azure Bastion.

```mermaid
flowchart LR
    Users["Users / k6 (Internet)"] -->|"HTTP :80"| PIP["Public IP (lb-1-pip)"]
    PIP --> LB["lb-1 (HAProxy)<br/>asg-edge | 10.0.0.10<br/>Public IP + SSH Jump Host"]

    subgraph VNet["Azure VNet 10.0.0.0/16 — Subnet 10.0.0.0/24 (DevOps-Shahid)"]
        LB -->|"HTTP :8080 (check /readyz)"| APP1["studifoto-app-1<br/>asg-app | 10.0.0.11:8080"]
        LB -->|"HTTP :8080 (check /readyz)"| APP2["studifoto-app-2<br/>asg-app | 10.0.0.12:8080"]

        APP1 & APP2 -->|"TCP :5432"| DB["db-1 (PostgreSQL 16)<br/>asg-data | 10.0.0.21"]
        DB --- DISK[("Managed Disk 32 GB<br/>db-1-datadisk -> /mnt/pgdata")]

        APP1 & APP2 -->|"TCP :6379"| REDIS["redis-1 (Redis 7)<br/>asg-data | 10.0.0.22"]

        MON["mon-1 (Prometheus + Grafana)<br/>asg-mon | 10.0.0.31"] -->|"Scrape :8080/metrics"| APP1 & APP2
        MON -->|"Scrape :8404/metrics"| LB
    end

    ADMIN["Admin Network / CI Runner"] -->|"SSH :22"| LB
    LB -.->|"ssh -J (TCP :22)"| APP1 & APP2 & DB & REDIS & MON
```

### Layer Isolation & Security Rules
- **Single public entry point:** Only `lb-1` (`asg-edge`) has a Public IP (`lb-1-pip`). `studifoto-app-1`, `studifoto-app-2`, `db-1`, `redis-1`, and `mon-1` have private IPs only.
- **ASG-based NSG (`studifoto-nsg`):**
  - Internet -> `asg-edge` on TCP `80`
  - Admin network (`var.allowed_ssh_cidrs`) + CI runner -> `asg-edge` on TCP `22`
  - `asg-edge` -> `asg-app`, `asg-data`, `asg-mon` on TCP `22` (jump-host access via `ssh -J`)
  - `asg-edge` -> `asg-app` on TCP `8080`
  - `asg-app` -> `asg-data` on TCP `5432` (PostgreSQL) and TCP `6379` (Redis)
  - `asg-mon` -> `asg-app` (`8080`) and `asg-edge` (`8404`) for Prometheus scraping
  - `asg-edge` -> `asg-mon` (`3000`, `9090`) for SSH port-forwarding to Grafana/Prometheus
  - Default deny (`4096`) blocks all other inbound flows.
- **Database persistence:** PostgreSQL stores its data directory on an external 32 GB `StandardSSD_LRS` Managed Disk (`db-1-datadisk`) mounted idempotently at `/mnt/pgdata/postgres`, so database data survives recreating `db-1`.
- **Stateless sessions & load balancing:** Sessions live in Redis (`redis-1`), sticky sessions are disabled, and HAProxy uses `balance leastconn` with `/readyz` health checks. See [ADR 001](adr/001-sticky-sessions-vs-session-store.md) and [Lab 2 Measurements](measurements-lab2.md).

---

## 6. Lab 3 Architecture — Private Azure Blob Storage, Managed Identity & Parallel Change

Lab 3 separates binary photo storage from relational metadata by offloading all JPEG/PNG payloads to a private Azure Storage Account (`studifotoshahid`, container `photos`) while keeping PostgreSQL on `db-1` strictly for metadata (`photos.image_key VARCHAR(255) NOT NULL`).

```mermaid
flowchart LR
    Users["Users / k6 (Internet)"] -->|"1. HTTP :80 (API, Feed, /photos/:id/image -> 302 SAS)"| LB["lb-1 (HAProxy)<br/>asg-edge | 10.0.0.10"]
    Users -->|"2. HTTPS :443 (5-min Read-Only User Delegation SAS)"| BLOB[("Azure Blob Storage<br/>studifotoshahid / photos<br/>Public Access: OFF<br/>Shared Keys: OFF")]

    subgraph VNet["Azure VNet 10.0.0.0/16 — Subnet 10.0.0.0/24 (DevOps-Shahid)"]
        LB -->|"HTTP :8080 (check /readyz)"| APP1["studifoto-app-1<br/>asg-app | 10.0.0.11<br/>MI: studifoto-app-identity"]
        LB -->|"HTTP :8080 (check /readyz)"| APP2["studifoto-app-2<br/>asg-app | 10.0.0.12<br/>MI: studifoto-app-identity"]

        APP1 & APP2 -->|"TCP :5432 (metadata only)"| DB["db-1 (PostgreSQL 16)<br/>asg-data | 10.0.0.21<br/>Managed Disk /mnt/pgdata"]
        APP1 & APP2 -->|"TCP :6379 (sessions)"| REDIS["redis-1 (Redis 7)<br/>asg-data | 10.0.0.22"]

        MON["mon-1 (Prometheus + Grafana)<br/>asg-mon | 10.0.0.31"] -->|"Scrape :8080/metrics<br/>(studifoto_photo_reads_total)"| APP1 & APP2
        MON -->|"Scrape :8404/metrics"| LB
    end

    APP1 & APP2 -->|"HTTPS :443 (Entra ID MI — Upload & User Delegation Key)"| BLOB
```

### Key Lab 3 Design Properties
- **Zero static storage secrets:** `studifotoshahid` enforces `allow_nested_items_to_be_public = false`, `shared_access_key_enabled = false`, and `default_to_oauth_authentication = true`. Both app VMs use a User-Assigned Managed Identity (`studifoto-app-identity`) with least-privilege RBAC (`Storage Blob Data Contributor`).
- **Direct client downloads via User Delegation SAS:** `GET /photos/{id}/image` returns `HTTP 302` to a 5-minute read-only SAS URL signed with a cached Entra ID User Delegation Key, taking multi-megabyte image transfers completely off PostgreSQL, `studifoto-app-1/2`, and HAProxy.
- **Zero-downtime Parallel Change (Expand -> Migrate -> Contract):** Completed across separate CI/CD deployments (MRs !15, !17, !18) with `0.00%` errors under live `k6` load, followed by `DROP COLUMN image_data` and `VACUUM FULL` reducing the `photos` table by **99.12%** (`11 MB` -> `96 kB`). See [ADR 002](adr/002-photos-in-postgresql-vs-object-storage.md) and [Lab 3 Measurements](measurements-lab3.md).
