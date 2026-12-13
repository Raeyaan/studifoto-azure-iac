# StudiFoto

StudiFoto is a web application for uploading photos, following other users, liking, and commenting, deployed on Microsoft Azure with OpenTofu and GitLab CI/CD.

## Project Structure

- [`docs/architecture.md`](docs/architecture.md) — Functional and non-functional requirements, back-of-the-envelope estimation, and Lab 1 HLD.
- [`infra/`](infra/) — OpenTofu configuration (`azurerm`) for VNet, subnet, NSG, Public IP, and `Standard_B2s` VM (`app-1`).
- [`cloud-init/app.yaml`](cloud-init/app.yaml) — Cloud-init script to install Docker and Docker Compose on Debian 13.
- [`app/`](app/) — StudiFoto web application (FastAPI + PostgreSQL).
- [`tests/`](tests/) — Automated unit and endpoint tests (`pytest`).
- [`.gitlab-ci.yml`](.gitlab-ci.yml) — CI/CD pipeline (`test` -> `build` -> `provision` -> `deploy` -> `verify`).
- [`log.md`](log.md) — Traceability log updated with every Merge Request.

## Stopping the VM After Work

To avoid unnecessary costs on Azure, deallocate the VM when finished working:

```bash
az vm deallocate --resource-group DevOps-Shahid --name app-1
```
