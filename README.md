# StudiFoto

StudiFoto is a web application for uploading photos, following other users, liking, and commenting, deployed on Microsoft Azure with OpenTofu, HAProxy, Redis, PostgreSQL, Prometheus + Grafana, and GitLab CI/CD.

## Project Structure

- [`docs/architecture.md`](docs/architecture.md) — Requirements, back-of-the-envelope estimation, Lab 1 HLD, and Lab 2 multi-VM ASG architecture.
- [`docs/adr/001-sticky-sessions-vs-session-store.md`](docs/adr/001-sticky-sessions-vs-session-store.md) — Architecture Decision Record: Sticky sessions vs. Redis session store (plus HAProxy vs. Azure Load Balancer comparison).
- [`docs/measurements-lab2.md`](docs/measurements-lab2.md) — Lab 2 live experiment results (random logout, sticky failover, Redis failover under `k6` load, and `roundrobin` vs. `leastconn` benchmark).
- [`infra/`](infra/) — OpenTofu configuration (`azurerm`) for VNet, subnet, ASGs (`asg-edge`, `asg-app`, `asg-data`, `asg-mon`), NSG, `lb-1` (Public IP + jump host), `studifoto-app-1/2` (`count = 2`), `db-1` + 32 GB Managed Disk, `redis-1`, and `mon-1` (all `Standard_B2s`, Debian 13).
- [`cloud-init/`](cloud-init/) — Cloud-init scripts for Docker/Compose (`app.yaml`) and idempotent Managed Disk mounting (`db.yaml`).
- [`deploy/`](deploy/) — Per-tier Docker Compose manifests (`db/`, `redis/`, `app/`, `lb/`, `monitoring/`), HAProxy config renderer, pre-provisioned Grafana dashboard, runtime switches (`lab2.env`), and `ssh -J` deployment script (`ci_deploy.sh`).
- [`app/`](app/) — StudiFoto web application (FastAPI + PostgreSQL + configurable `memory`/`redis` session store + Prometheus metrics).
- [`tests/`](tests/) — Automated unit and endpoint tests (`pytest`).
- [`loadtest/`](loadtest/) — Reproducible `k6` failover (`k6_failover.js`) and load-balancer comparison (`k6_lb_compare.js`) scripts.
- [`.gitlab-ci.yml`](.gitlab-ci.yml) — 5-stage CI/CD pipeline (`test` -> `build` -> `provision` -> `deploy` -> `verify`).
- [`log.md`](log.md) — Traceability log updated with every Merge Request.

## Accessing Internal VMs & Grafana Dashboard (Jump Host)

Only `lb-1` has a Public IP. Reach internal VMs exclusively via `ssh -J` from the FH network:

```bash
# SSH into an internal VM (e.g. app-1 at 10.0.0.11)
ssh -J studi@<LB_PUBLIC_IP> studi@10.0.0.11

# Port-forward Grafana (http://localhost:3000) and Prometheus (http://localhost:9090) via lb-1
ssh -J studi@<LB_PUBLIC_IP> -L 3000:10.0.0.31:3000 -L 9090:10.0.0.31:9090 studi@10.0.0.31
```

## Stopping All VMs After Work

To avoid unnecessary costs on Azure, deallocate all 6 Lab 2 VMs when finished working:

```bash
az vm deallocate --ids $(az vm list --resource-group DevOps-Shahid --query "[].id" -o tsv)
```
