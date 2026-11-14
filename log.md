# Work Log

## 2026-11-12 21:45 -- Issue #1: Requirements, capacity estimation and Lab 1 HLD
- Goal:     Define functional/non-functional requirements, back-of-the-envelope estimation, and Lab 1 high-level design in docs/architecture.md
- AI:       Gemini -- "Format my requirements notes and back-of-the-envelope calculations into a clean Markdown document with a Mermaid diagram"
- Result:   docs/architecture.md, README.md, and .gitignore created
- Review:   Checked upload/read QPS math (1.2 writes/s, 580 reads/s, 500:1 ratio) and simplified README.md
- Decision: Start with a monolith (App + PostgreSQL in Docker Compose) on one Standard_B2s VM for Lab 1; accept single point of failure for now
- Problem:  Git on Windows warned about CRLF line endings -> added .gitattributes to enforce LF for scripts and config files
- MR:       !1

## 2026-11-12 22:20 -- Issue #2: OpenTofu infrastructure and cloud-init bootstrap
- Goal:     Provision VNet, subnet (10.0.0.0/24), NSG (80 public, 22 FH network), Public IP, and Standard_B2s Debian 13 VM (app-1) via OpenTofu and cloud-init
- AI:       Gemini -- "Write OpenTofu resources for Azure VNet, NSG, Public IP, and a Standard_B2s Debian 13 Linux VM with cloud-init installing Docker"
- Result:   infra/*.tf, infra/.terraform.lock.hcl, and cloud-init/app.yaml generated
- Review:   Verified VM size is Standard_B2s, admin_username is studi, NSG blocks all inbound ports except 80 and 22, and ran tofu init & tofu plan locally (7 resources to add)
- Decision: Use GitLab-managed HTTP state backend (backend "http" {}) so local and CI runs share the same state file
- Problem:  Azure for Students policy blocked resources in austriaeast -> set var.location to germanywestcentral and verified with tofu plan
- MR:       !2

## 2026-11-12 23:10 -- Issue #3: CI/CD pipeline, Docker Compose and /healthz endpoint
- Goal:     Set up the 5-stage GitLab pipeline (test, build, provision, deploy, verify) and /healthz endpoint returning the Git commit SHA (needed by the smoke test)
- AI:       Gemini -- "Add a /healthz endpoint that returns the Git commit SHA and configure .gitlab-ci.yml with test, build, provision, deploy, and smoke stages"
- Result:   .gitlab-ci.yml, Dockerfile, docker-compose.yml, app/main.py (/healthz), and tests/test_app.py generated
- Review:   Removed hard-coded port, now read from APP_PORT; verified smoke stage runs curl -fsS "$URL/healthz" | grep "$CI_COMMIT_SHORT_SHA"
- Decision: Pass SHA via Docker build arg GIT_SHA and authenticate CI to Azure via Managed Identity OIDC (ARM_USE_OIDC=true)
- Problem:  Pipeline red (pytest ModuleNotFoundError for app) -> fixed in the same MR by invoking python -m pytest -v
- MR:       !3

## 2026-11-12 23:55 -- Issue #4: Generate StudiFoto app following the App Contract
- Goal:     Generate the StudiFoto application (sign up/login, photo upload in PostgreSQL, follow/unfollow, feed, likes, comments) following the App Contract (/readyz, /metrics, JSON logs, env config)
- AI:       Gemini -- "Generate the StudiFoto FastAPI app with PostgreSQL models, /readyz, /metrics, JSON logging, HTML templates, and pytest tests"
- Result:   app/models.py, app/database.py, full app/main.py, app/templates/, and expanded tests/test_app.py generated
- Review:   Checked that photo uploads enforce JPEG/PNG and max 10 MB limit, and verified all configuration comes from environment variables with no local disk state
- Decision: Store uploaded image binaries in PostgreSQL BYTEA for the single-VM monolith
- Problem:  SQLAlchemy 2.0 requires postgresql+psycopg:// for psycopg v3 -> normalized DATABASE_URL prefix in app/config.py
- MR:       !4



