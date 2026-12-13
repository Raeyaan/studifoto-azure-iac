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
| **Security** | Only the entry point is public | NSG opens only port 80 (HTTP) to the internet and port 22 (SSH) to the FH network; no secrets in the Git repo |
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
    PIP --> NSG["NSG Firewall<br/>80: open<br/>22: FH network only<br/>all else: closed"]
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
