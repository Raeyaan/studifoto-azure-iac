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

## 2026-11-14 21:02 -- Issue #5: Fix CI/CD Azure authentication and private registry deployment on main
- Goal:     Fix the red main pipeline (#4184/#4185) so tofu_apply authenticates to Azure without external OIDC and deploy builds/starts the app on app-1 without requiring inbound access to the private FH GitLab registry.
- AI:       Gemini -- "Update .gitlab-ci.yml so tofu_apply authenticates via Azure CLI and deploy copies the app context to app-1 via SCP to build and start Docker Compose"
- Result:   Updated .gitlab-ci.yml (removed id_tokens OIDC, switched tofu_apply to mcr.microsoft.com/azure-cli with OpenTofu + AZURE_CLI_CACHE_B64, updated deploy to SCP build context and run docker build + docker compose up -d).
- Review:   Confirmed gitlab.itplus.fh-joanneum.at resolves to internal IP 10.221.24.21 (unreachable from Azure AD for OIDC and unreachable from the Azure VM for registry pulls). Verified DOCKER_BUILDKIT=0 works cleanly on Debian docker.io without buildx.
- Decision: Use Azure CLI token-cache authentication (use_cli = true) for OpenTofu in CI since FH JOANNEUM's student tenant restricts App Registrations (allowedToCreateApps=false) and OIDC issuer URLs are intranet-only.
- Problem:  Pipeline #4185 red (AADSTS90061: Request to External OIDC endpoint failed) -> fixed in Issue #5 / MR !5.
- MR:       !5

## 2026-11-14 21:28 -- Issue #6: Switch Azure region to denmarkeast for Standard_B2s availability
- Goal:     Resolve 409 SkuNotAvailable error for Standard_B2s during tofu_apply and ensure Docker Compose starts cleanly on Debian 13
- AI:       Gemini -- "Check which allowed Azure for Students region has Standard_B2s capacity unrestricted and update variables.tf and cloud-init"
- Result:   infra/variables.tf updated to denmarkeast; cloud-init/app.yaml and .gitlab-ci.yml deploy stage updated for Debian 13 docker-compose-v2
- Review:   Verified via az rest Compute SKUs API that denmarkeast has zero restrictions for Standard_B2s and offers Debian 13 (13-gen2)
- Decision: Deploy all Lab 1 resources in denmarkeast inside existing Resource Group Devops
- Problem:  GermanyWestCentral returned 409 SkuNotAvailable capacity restriction for Standard_B2s -> switched var.location to denmarkeast
- MR:       !6

## 2026-12-13 20:38 -- Issue #7: Migrate deployment to FH JOANNEUM Gesellschaft mbH (DevOps-Shahid)
- Goal:     Move the StudiFoto deployment from the personal Azure for Students subscription (Devops) to the course subscription FH JOANNEUM Abonnement under tenant FH JOANNEUM Gesellschaft mbH (Resource Group DevOps-Shahid in westeurope)
- AI:       Gemini -- "Update OpenTofu variables, CI/CD authentication to use a scoped Service Principal, and docs for DevOps-Shahid in westeurope"
- Result:   infra/variables.tf updated to DevOps-Shahid and westeurope; .gitlab-ci.yml switched back to ghcr.io/opentofu/opentofu:1.8 with Service Principal auth; README.md and docs/architecture.md updated
- Review:   Verified DevOps-Shahid is in westeurope with Standard_B2s and Debian 13 (13-gen2) unrestricted, tested Service Principal authentication (Contributor scoped to DevOps-Shahid), and ran local tofu plan (7 resources to add)
- Decision: Create a dedicated Service Principal (studifoto-gitlab-ci-shahid) scoped only to DevOps-Shahid instead of reusing a personal Azure CLI token cache, and reset the GitLab Terraform state so OpenTofu provisions cleanly in the new subscription
- Problem:  Initial deployment targeted the wrong directory (FH JOANNEUM / Azure for Students) -> re-provisioned cleanly via IaC in FH JOANNEUM Gesellschaft mbH / DevOps-Shahid
- MR:       !7

## 2026-12-13 21:12 -- Issue #8: Configurable memory/Redis session store and per-instance metrics
- Goal:     Prepare StudiFoto for horizontal scaling behind HAProxy by supporting both in-memory sessions (to reproduce random logouts) and shared Redis sessions, plus per-instance Prometheus metrics and Redis readiness checks
- AI:       Gemini -- "Add an app/sessions.py module with MemorySessionStore and RedisSessionStore controlled by SESSION_BACKEND and REDIS_URL, expose app_instance labels and studifoto_session_misses_total on /metrics, and add Redis check to /readyz"
- Result:   Added app/sessions.py and redis==5.2.0; updated app/config.py, app/main.py, templates, and tests/test_app.py (6 tests passing)
- Review:   Verified session misses increment studifoto_session_misses_total so unexpected logouts appear in Grafana, and confirmed /readyz returns 503 when Redis is unreachable in redis mode
- Decision: Keep SESSION_BACKEND=memory as the initial default for Step 3/4 load-balancer experiments before switching to SESSION_BACKEND=redis in Step 5
- Problem:  JSON clients hitting GET / without a valid session previously received a 303 HTML redirect -> updated GET / to return HTTP 401 for Accept: application/json requests so k6 tests detect logouts cleanly
- MR:       !8

## 2026-12-13 21:20 -- Issue #9: Provision 6-VM Lab 2 topology, HAProxy, Prometheus+Grafana, and ssh -J CI/CD
- Goal:     Move from the Day 1 single-VM monolith to the Lab 2 multi-VM architecture: HAProxy VM (asg-edge, Public IP + SSH jump host), 2 app VMs with count=2 (asg-app, port 8080), PostgreSQL VM with persistent 32 GB Managed Disk (asg-data), Redis VM (asg-data), and Prometheus+Grafana VM (asg-mon), all rolled out via GitLab CI/CD using ssh -J
- AI:       Gemini -- "Refactor infra/*.tf for 6 Standard_B2s VMs with ASG-based NSG rules and a 32 GB Managed Disk on db-1, add HAProxy and Prometheus+Grafana Docker Compose configs, and update .gitlab-ci.yml to deploy all internal VMs via ProxyJump through lb-1"
- Result:   Updated infra/*.tf, added cloud-init/db.yaml, deploy/{lab2.env,ci_deploy.sh,db/,redis/,app/,lb/,monitoring/}, and updated .gitlab-ci.yml
- Review:   Verified every VM is Standard_B2s with no Azure Bastion, only lb-1 has a Public IP, NSG rules reference ASGs with one ASG per rule destination, Managed Disk mount is idempotent (blkid check before mkfs.ext4), and ran local tofu plan cleanly
- Decision: Start Lab 2 deployment with deploy/lab2.env set to SESSION_BACKEND=memory, BALANCE_ALGO=roundrobin, STICKY_SESSIONS=off so Step 3 (random logout in RAM) can be reproduced live before enabling sticky sessions and migrating to Redis
- Problem:  Azure NSG rules reject multiple destination ASG IDs in a single rule -> split Allow-SSH-22-Edge into three per-layer rules (asg-app, asg-data, asg-mon) and named new count=2 app VMs studifoto-app-1/2 to avoid 409 conflicts while replacing the Day 1 app-1 VM
- MR:       !9

## 2026-12-13 21:33 -- Issue #10: Step 3 & Step 4 experiments (in-RAM random logout and HAProxy sticky sessions)
- Goal:     Reproduce the random logout problem with in-RAM sessions (Step 3), then enable HAProxy cookie-based sticky sessions (SRVID) via CI/CD to test what happens when app-1 stops (Step 4)
- AI:       Gemini -- "Toggle STICKY_SESSIONS=on in deploy/lab2.env to enable HAProxy SRVID cookie affinity for the Step 4 experiment"
- Result:   Updated deploy/lab2.env (STICKY_SESSIONS=on); Step 3 run against 52.236.142.103 confirmed 5/10 requests logged out with HTTP 401 when hitting the opposite instance (app-1 vs app-2)
- Review:   Verified Prometheus on mon-1 recorded the session misses (studifoto_session_misses_total) and Grafana auto-loaded the Lab 2 dashboard; next we will test stopping studifoto-app-1 under sticky sessions
- Decision: Keep SESSION_BACKEND=memory for Step 4 only to demonstrate why sticky sessions still fail on instance loss, before migrating to Redis in Issue #11
- Problem:  None during config toggle; random logouts on Step 3 occurred exactly as predicted (50% failure rate across 2 instances)
- MR:       !10

## 2026-12-13 21:45 -- Issue #11: Switch sessions to shared Redis store, disable sticky sessions, and add k6 failover test
- Goal:     Eliminate unexpected logouts on app VM failure by moving sessions to Redis (SESSION_BACKEND=redis), disabling HAProxy sticky sessions (STICKY_SESSIONS=off), and adding a k6 load test for failover verification (Slide 13 Step 5)
- AI:       Gemini -- "Switch deploy/lab2.env to SESSION_BACKEND=redis and STICKY_SESSIONS=off and write loadtest/k6_failover.js measuring unexpected logouts and post-health-check error rate (< 1%)"
- Result:   Updated deploy/lab2.env and created loadtest/k6_failover.js; Step 4 test prior to this change confirmed sticky sessions kept 5/5 steady-state requests on app-1 but logged the user out (HTTP 401 on app-2) 14s after stopping studifoto-app-1
- Review:   Verified /readyz checks both PostgreSQL and Redis connectivity in redis mode and confirmed studifoto_auth_logouts==0 and studifoto_errors_after_health_check<0.01 thresholds in k6_failover.js
- Decision: Use Redis on redis-1 (10.0.0.22:6379) as the shared session store so app-1 and app-2 are completely stateless and interchangeable
- Problem:  Step 4 proved HAProxy sticky sessions alone cannot survive an app VM outage because RAM sessions disappear with the stopped VM -> resolved by migrating sessions to Redis
- MR:       !11

## 2026-12-13 22:02 -- Issue #12: Benchmark roundrobin vs leastconn with k6 and switch HAProxy to leastconn
- Goal:     Measure HAProxy balance roundrobin vs balance leastconn under mixed-duration traffic (heavy photo uploads + fast feed reads) using k6 and roll out balance leastconn via CI/CD (Slide 13 Step 6)
- AI:       Gemini -- "Create loadtest/k6_lb_compare.js with concurrent photo uploads and feed reads and switch deploy/lab2.env to BALANCE_ALGO=leastconn"
- Result:   Added loadtest/k6_lb_compare.js and updated deploy/lab2.env (BALANCE_ALGO=leastconn); roundrobin baseline run recorded 1,832 iterations (38.07 req/s, 916 app-1 / 916 app-2, read avg 303.73 ms, p95 870.29 ms, 0 logouts)
- Review:   Verified Step 5 failover run achieved 0.00% errors (0/1,547 after health check) and 0 unexpected logouts across 2,686 requests; added BENCH_USER parameter to k6_lb_compare.js so roundrobin and leastconn runs start from identical 0-photo baselines
- Decision: Switch HAProxy backend algorithm from roundrobin to leastconn because StudiFoto mixes slow photo uploads (~4.5s) with fast feed reads (~190ms)
- Problem:  Initial 1.2 MB upload payload saturated local client uplink and caused upload timeouts -> reduced benchmark upload payload to 100 KB PNG so 100% of uploads and reads succeed cleanly
- MR:       !12

## 2026-12-13 22:14 -- Issue #13: Document Lab 2 measurements, ADR (Sticky sessions vs. session store), and updated architecture
- Goal:     Record all Lab 2 experimental results (Steps 3–6), write the Architecture Decision Record on sticky sessions vs. external Redis session store (including HAProxy vs. Azure Load Balancer bonus comparison), and update architecture and operational documentation
- AI:       Gemini -- "Draft docs/adr/001-sticky-sessions-vs-session-store.md and docs/measurements-lab2.md from our recorded Step 3–6 experiment outputs and update docs/architecture.md and README.md for the 6-VM Lab 2 topology"
- Result:   Created docs/adr/001-sticky-sessions-vs-session-store.md and docs/measurements-lab2.md; updated docs/architecture.md and README.md
- Review:   Cross-checked every table value against k6 summary outputs (roundrobin 38.07 req/s / p95 1.03s vs leastconn 42.80 req/s / p95 714.31ms; failover 0.00% errors / 0 logouts across 2,686 requests) and verified ADR covers Context, Decision, Alternatives, and Consequences
- Decision: Keep BALANCE_ALGO=leastconn, SESSION_BACKEND=redis, and STICKY_SESSIONS=off as the final Lab 2 baseline and tag release v2.0.0 after merge
- Problem:  None
- MR:       !13

## 2026-12-13 22:52 -- Issue #14: Provision Azure Blob Storage, private photos container, and app VM Managed Identities
- Goal:     Create the Azure Storage Account (studifotoshahid) and private photos container via OpenTofu, enable SystemAssigned Managed Identity on both app VMs, grant Storage Blob Data Contributor without any account keys, and export STORAGE_ACCOUNT_URL in CI
- AI:       Gemini -- "Add infra/storage.tf with azurerm_storage_account (public access and shared keys disabled), private photos container, and Storage Blob Data Contributor role assignments for app_vm SystemAssigned Managed Identities"
- Result:   Created infra/storage.tf; updated infra/app.tf, infra/variables.tf, infra/outputs.tf, .gitlab-ci.yml, deploy/app/docker-compose.yml, and deploy/ci_deploy.sh
- Review:   Verified allow_nested_items_to_be_public=false, shared_access_key_enabled=false, default_to_oauth_authentication=true, and zero storage account keys in Git, CI variables, or VM .env; validated locally with tofu plan
- Decision: Use ARM-plane storage_account_id on azurerm_storage_container so container creation works cleanly with shared_access_key_enabled=false, and grant CI SP User Access Administrator on DevOps-Shahid so OpenTofu manages role assignments
- Problem:  CI Service Principal originally only had Contributor (cannot create azurerm_role_assignment) -> granted User Access Administrator scoped strictly to DevOps-Shahid
- MR:       !14

## 2026-12-13 22:59 -- Issue #15: Parallel Change Phase 1 (Expand) — write new photos to Blob Storage, read blob-first
- Goal:     Implement the Expand phase so new photo uploads go to private Azure Blob Storage via Managed Identity (5-min read-only User Delegation SAS URLs), existing photos still serve from PostgreSQL image_data, and /metrics tracks blob vs db reads
- AI:       Gemini -- "Add app/storage.py using DefaultAzureCredential and User Delegation SAS, add nullable image_key and drop NOT NULL on image_data in Expand DDL, write new uploads to Blob Storage, fall back to image_data on reads, and add unit tests"
- Result:   Added app/storage.py, azure-identity==1.19.0, azure-storage-blob==12.24.0; updated app/config.py, app/models.py, app/main.py, and tests/test_app.py (7 tests passing)
- Review:   Verified User Delegation Keys are cached in memory (refreshed 15 min before expiry), /readyz verifies Blob container reachability, and baseline DB measurement on db-1 recorded 74 photos = 11 MB (11,157,504 bytes) in photos / 18 MB total DB
- Decision: Use 5-minute read-only User Delegation SAS 302 redirects (signed purely via Managed Identity, zero account keys) so image downloads offload directly from HAProxy and app VMs to Azure Blob Storage
- Problem:  photos.image_data originally had a NOT NULL constraint in PostgreSQL -> added idempotent Expand DDL (ALTER COLUMN image_data DROP NOT NULL) in app lifespan before writing blob-backed rows; also Pipeline #8861 failed on in-place SystemAssigned identity plan (azurerm v4 evaluates newly added identity[0].principal_id as null) -> switched to azurerm_user_assigned_identity (studifoto-app-identity) attached to both app VMs
- MR:       !15

## 2026-12-13 23:12 -- Issue #16: Enable storage_use_azuread on azurerm provider for zero-key Blob Storage
- Goal:     Fix 403 KeyBasedAuthenticationNotPermitted during tofu_apply on studifotoshahid while keeping shared_access_key_enabled = false
- AI:       Gemini -- "Add storage_use_azuread = true to provider azurerm in infra/providers.tf so OpenTofu uses Entra ID for storage data-plane readiness checks"
- Result:   Updated infra/providers.tf (storage_use_azuread = true) and granted Storage Blob Data Contributor to the CI Service Principal on DevOps-Shahid
- Review:   Confirmed studifotoshahid enforces publicBlob=false and sharedKey=false with zero account keys used by either OpenTofu or the StudiFoto app
- Decision: Keep shared_access_key_enabled = false and enable storage_use_azuread = true rather than re-enabling account keys
- Problem:  Pipeline #8873 failed polling the newly created storage account data plane with key-based auth (403 KeyBasedAuthenticationNotPermitted) -> resolved with storage_use_azuread = true
- MR:       !16

## 2026-12-13 23:32 -- Issue #17: Parallel Change Phase 2 (Migrate) — idempotent batch migration script, k6 load test, and Grafana panels
- Goal:     Add an idempotent, resumable photo migration script (PostgreSQL BYTEA -> Azure Blob Storage via Managed Identity), a k6 load test verifying < 1% errors during live migration, and Grafana panels visualizing the db -> blob read transition
- AI:       Gemini -- "Write scripts/migrate_photos.py for idempotent batch migration using DefaultAzureCredential, add loadtest/k6_migration.js to verify reads and uploads under load, package scripts/ into the Docker image, and add studifoto_photo_reads_total panels to Grafana"
- Result:   Created scripts/migrate_photos.py and loadtest/k6_migration.js; updated Dockerfile, deploy/ci_deploy.sh, and deploy/monitoring/dashboards/studifoto-lab2.json
- Review:   Verified migrate_photos.py uploads blobs with overwrite=True before updating photos.image_key per batch so aborting mid-run leaves zero broken reads, and confirmed deploy/ci_deploy.sh copies scripts/ to both app VMs before docker build
- Decision: Use batch_size=25 and support --max-batches so we can prove safe abort-and-resume during the live k6 run before finishing all remaining rows
- Problem:  deploy/ci_deploy.sh originally only SCPed app/ (not scripts/) to app VMs -> updated SCP list alongside Dockerfile COPY scripts/ so CI image builds succeed cleanly
- MR:       !17

## 2026-12-13 23:44 -- Issue #18: Parallel Change Phase 3 (Contract) — remove image_data from app and add guarded DROP COLUMN + VACUUM FULL script
- Goal:     Complete the Parallel Change Contract phase after live migration achieved 0.00% errors and 0 unmigrated rows: remove image_data from ORM/endpoints, enforce image_key NOT NULL, deploy Contract app to both VMs, then drop image_data and reclaim space with VACUUM FULL
- AI:       Gemini -- "Remove image_data from app/models.py and app/main.py, generate UUID blob keys before DB insert so image_key is strictly NOT NULL, add scripts/contract_drop_image_data.sql with an unmigrated-row guard and VACUUM FULL, and update tests/test_app.py"
- Result:   Updated app/models.py, app/main.py, tests/test_app.py (7 tests passing); added scripts/contract_drop_image_data.sql; prior Phase 2 live migration under 90s k6 load recorded 0.00% errors (727/727 checks, 0/1,270 HTTP failures, 180 db -> 543 blob reads, 78/78 rows migrated)
- Review:   Verified Contract app never references image_data so it deploys cleanly BEFORE ALTER TABLE DROP COLUMN image_data runs on db-1, and confirmed uploading the blob with a UUID key before DB INSERT avoids holding DB transactions open during network I/O
- Decision: Generate UUID-based image_key before INSERT instead of flushing a NULL image_key first so NOT NULL holds strictly in both SQLAlchemy and PostgreSQL
- Problem:  Flushing Photo(image_key=None) before blob upload would violate NOT NULL after Contract -> refactored POST /photos to upload with uuid4().hex.<ext> first and insert a complete row
- MR:       !18

## 2026-12-13 23:55 -- Issue #19: Document Lab 3 ADR (Photos in PostgreSQL vs. object storage), measurements, and updated architecture
- Goal:     Record all Lab 3 measurements (before/after DB size, anonymous access rejection, zero-key RBAC audit, k6 live migration under load, Prometheus db->blob transition), write ADR 002, update architecture and README, and tag release v3.0.0
- AI:       Gemini -- "Draft docs/adr/002-photos-in-postgresql-vs-object-storage.md and docs/measurements-lab3.md from our recorded Lab 3 outputs and update docs/architecture.md and README.md"
- Result:   Created docs/adr/002-photos-in-postgresql-vs-object-storage.md and docs/measurements-lab3.md; updated docs/architecture.md and README.md
- Review:   Cross-checked every table number against live db-1, mon-1, and k6 outputs (photos table 11 MB -> 96 kB [-99.12%], total DB 18 MB -> 8,063 kB [-57.2%], k6 migration 0.00% errors across 1,270 requests, anonymous blob GET 409 PublicAccessNotPermitted, post-Contract 6/6 live checks passing)
- Decision: Keep private Azure Blob Storage with User-Assigned Managed Identity, 5-minute User Delegation SAS redirects, and shared_access_key_enabled=false as the final Lab 3 baseline and tag release v3.0.0 after merge
- Problem:  None
- MR:       !19

## 2026-12-14 00:13 -- Issue #20: Bonus — Redis cache-aside feed caching with generation-counter invalidation and Grafana cache hit ratio panels
- Goal:     Implement Day 1's biggest read-path scaling lever (500:1 read/write ratio) by caching per-user feed payloads in shared Redis with O(1) atomic generation-counter invalidation (preserving read-your-own-writes consistency), exposing studifoto_feed_cache_total metrics and Grafana panels, and benchmarking uncached vs cached feed reads with k6
- AI:       Gemini -- "Add app/cache.py with RedisFeedCache using a shared generation counter (studifoto:feed:ver), integrate cache-aside lookup and mutation invalidation in app/main.py and feed.html, expose X-Feed-Cache and studifoto_feed_cache_total, add Grafana panels 10-11, unit tests, and loadtest/k6_feed_cache.js"
- Result:   Created app/cache.py and loadtest/k6_feed_cache.js; updated app/config.py, app/main.py, app/templates/feed.html, deploy/monitoring/dashboards/studifoto-lab2.json, and tests/test_app.py (8 tests passing)
- Review:   Verified both JSON and HTML feed views share the exact same Redis cache entry, confirmed O(1) INCR studifoto:feed:ver invalidates across both app-1 and app-2 immediately on signup/upload/follow/unfollow/like/comment, and confirmed fail-open fallback to PostgreSQL if Redis errors
- Decision: Use an atomic Redis generation counter (studifoto:feed:ver) with 60s TTL instead of KEYS/SCAN invalidation so writes stay O(1) and never risk blocking Redis
- Problem:  None
- MR:       !20

## 2026-12-14 00:25 -- Issue #21: Fix cold-start Redis feed cache version default and document bonus benchmark results
- Goal:     Fix the cold-start cache invalidation bug caught by live post-deploy verification, add a cold-start regression test, document the uncached vs cached k6 benchmark in docs/measurements-lab3.md and README.md, and tag release v3.1.0
- AI:       Gemini -- "Change RedisFeedCache._current_version() default from '1' to '0', add a cold-start invalidation regression test in tests/test_app.py, and record the k6 feed cache benchmark (+81.6% throughput, -65.9% p95 latency) in docs/measurements-lab3.md"
- Result:   Updated app/cache.py, tests/test_app.py (8 tests passing including cold-start regression), docs/measurements-lab3.md, and README.md
- Review:   Confirmed uncached k6 baseline (43.47 req/s, avg 175.66 ms, p95 312.98 ms) vs Redis cached run (78.94 req/s, avg 74.55 ms, p95 106.67 ms, 1,599/1,599 cache hits, 0.00% errors) and verified cold-start INCR transitions version 0 -> 1 immediately
- Decision: Default missing Redis generation key to '0' so the very first INCR guarantees version '1' and never collides with pre-invalidation cached entries
- Problem:  Live verification on MR !20 detected X-Feed-Cache=hit after the first POST /photos/{id}/like because Redis INCR on a non-existent key creates value '1' while _current_version() also defaulted to '1' -> fixed default to '0' and added cold-start regression test
- MR:       !21








