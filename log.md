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

