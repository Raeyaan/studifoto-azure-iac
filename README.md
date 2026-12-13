# StudiFoto

StudiFoto is a web application for uploading photos, following other users, liking, and commenting, deployed on Microsoft Azure with OpenTofu, HAProxy, Redis, PostgreSQL, private Azure Blob Storage (Managed Identity, zero keys), Prometheus + Grafana, and GitLab CI/CD.

## Project Structure

- [`docs/architecture.md`](docs/architecture.md) — Requirements, back-of-the-envelope estimation, Lab 1 HLD, Lab 2 multi-VM ASG topology, and Lab 3 Azure Blob Storage + Managed Identity architecture.
- [`docs/adr/001-sticky-sessions-vs-session-store.md`](docs/adr/001-sticky-sessions-vs-session-store.md) — Architecture Decision Record: Sticky sessions vs. Redis session store (plus HAProxy vs. Azure Load Balancer comparison).
- [`docs/adr/002-photos-in-postgresql-vs-object-storage.md`](docs/adr/002-photos-in-postgresql-vs-object-storage.md) — Architecture Decision Record: Photos in PostgreSQL vs. Azure Blob Storage (Managed Identity, User Delegation SAS, and Parallel Change).
- [`docs/measurements-lab2.md`](docs/measurements-lab2.md) — Lab 2 live experiment results (random logout, sticky failover, Redis failover under `k6` load, and `roundrobin` vs. `leastconn` benchmark).
- [`docs/measurements-lab3.md`](docs/measurements-lab3.md) — Lab 3 live measurements (before/after DB size with `VACUUM FULL`, anonymous access rejection, zero-key RBAC audit, and live `k6` migration under load).
- [`infra/`](infra/) — OpenTofu configuration (`azurerm` with `storage_use_azuread = true`) for VNet, subnet, ASGs, NSG, 6 `Standard_B2s` Debian 13 VMs (`lb-1`, `studifoto-app-1/2`, `db-1` + 32 GB Managed Disk, `redis-1`, `mon-1`), User-Assigned Managed Identity (`studifoto-app-identity`), and private Azure Storage Account (`studifotoshahid`).
- [`cloud-init/`](cloud-init/) — Cloud-init scripts for Docker/Compose (`app.yaml`) and idempotent Managed Disk mounting (`db.yaml`).
- [`deploy/`](deploy/) — Per-tier Docker Compose manifests (`db/`, `redis/`, `app/`, `lb/`, `monitoring/`), HAProxy config renderer, pre-provisioned Grafana dashboard (including `blob` vs. `db` read transition panels), runtime switches (`lab2.env`), and `ssh -J` deployment script (`ci_deploy.sh`).
- [`app/`](app/) — StudiFoto web application (FastAPI + PostgreSQL metadata + Redis sessions & feed cache-aside + Azure Blob Storage with User Delegation SAS + Prometheus metrics).
- [`scripts/`](scripts/) — Parallel Change migration tooling (`migrate_photos.py` for idempotent batch migration and `contract_drop_image_data.sql` for guarded `DROP COLUMN` + `VACUUM FULL`).
- [`tests/`](tests/) — Automated unit and endpoint tests (`pytest`).
- [`loadtest/`](loadtest/) — Reproducible `k6` failover (`k6_failover.js`), load-balancer comparison (`k6_lb_compare.js`), live migration (`k6_migration.js`), and Redis feed-cache benchmark (`k6_feed_cache.js`) scripts.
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
