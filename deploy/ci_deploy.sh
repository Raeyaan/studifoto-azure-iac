#!/bin/sh
set -eu

# Load Lab 2 architecture toggles (SESSION_BACKEND, BALANCE_ALGO, STICKY_SESSIONS)
if [ -f deploy/lab2.env ]; then
  # shellcheck disable=SC1091
  . ./deploy/lab2.env
fi

SESSION_BACKEND="${SESSION_BACKEND:-memory}"
BALANCE_ALGO="${BALANCE_ALGO:-roundrobin}"
STICKY_SESSIONS="${STICKY_SESSIONS:-off}"

LB_IP="${LB_PUBLIC_IP:-$PUBLIC_IP}"
DB_IP="${DB_PRIVATE_IP:-10.0.0.21}"
REDIS_IP="${REDIS_PRIVATE_IP:-10.0.0.22}"
MON_IP="${MON_PRIVATE_IP:-10.0.0.31}"
APP_IPS="${APP_PRIVATE_IPS:-10.0.0.11,10.0.0.12}"
BLOB_URL="${STORAGE_ACCOUNT_URL:-}"
BLOB_CONTAINER="${STORAGE_CONTAINER_NAME:-photos}"
BLOB_MODE="${BLOB_SERVE_MODE:-sas}"
IDENTITY_CID="${APP_IDENTITY_CLIENT_ID:-}"

PG_USER="${POSTGRES_USER:-studi}"
PG_PASS="${POSTGRES_PASSWORD:-studi}"
PG_DB="${POSTGRES_DB:-studifoto}"
SESS_SECRET="${SESSION_SECRET:-studifoto-prod-secret}"
GRAFANA_PASS="${GRAFANA_PASSWORD:-studifoto2026}"

echo "=== Lab 2 Deployment Target ==="
echo "  LB (jump host):  ${LB_IP}"
echo "  DB:              ${DB_IP}"
echo "  Redis:           ${REDIS_IP}"
echo "  App instances:   ${APP_IPS}"
echo "  Monitoring:      ${MON_IP}"
echo "  Settings:        SESSION_BACKEND=${SESSION_BACKEND} BALANCE_ALGO=${BALANCE_ALGO} STICKY_SESSIONS=${STICKY_SESSIONS}"

run_ssh() {
  host="$1"
  use_jump="$2"
  shift 2
  if [ "$use_jump" = "1" ]; then
    ssh -o ConnectTimeout=8 -o ProxyJump="studi@${LB_IP}" "studi@${host}" "$@"
  else
    ssh -o ConnectTimeout=8 "studi@${host}" "$@"
  fi
}

run_scp() {
  use_jump="$1"
  shift
  if [ "$use_jump" = "1" ]; then
    scp -o ConnectTimeout=8 -o ProxyJump="studi@${LB_IP}" "$@"
  else
    scp -o ConnectTimeout=8 "$@"
  fi
}

wait_host_and_docker() {
  host="$1"
  use_jump="$2"
  label="$3"

  echo "--- Waiting for SSH on ${label} (${host}, jump=${use_jump}) ---"
  SSH_OK=0
  for i in $(seq 1 30); do
    if run_ssh "$host" "$use_jump" "echo ok" >/dev/null 2>&1; then
      SSH_OK=1
      break
    fi
    echo "Waiting for SSH on ${label} ($i/30)..."
    sleep 10
  done
  if [ "$SSH_OK" -ne 1 ]; then
    echo "ERROR: SSH unreachable on ${label} (${host})" >&2
    exit 1
  fi

  READY=0
  for i in $(seq 1 15); do
    if run_ssh "$host" "$use_jump" "sudo which docker && sudo docker compose version" >/dev/null 2>&1; then
      READY=1
      break
    fi
    echo "Waiting for cloud-init Docker on ${label} ($i/15)..."
    sleep 10
  done

  if [ "$READY" -ne 1 ]; then
    echo "Running fallback Docker/Compose install on ${label}..."
    run_ssh "$host" "$use_jump" "
      sudo apt-get update &&
      sudo apt-get install -y docker.io curl ca-certificates &&
      sudo mkdir -p /usr/local/lib/docker/cli-plugins /usr/libexec/docker/cli-plugins &&
      sudo curl -fsSL https://github.com/docker/compose/releases/download/v2.29.7/docker-compose-linux-x86_64 -o /usr/local/lib/docker/cli-plugins/docker-compose &&
      sudo chmod +x /usr/local/lib/docker/cli-plugins/docker-compose &&
      sudo cp /usr/local/lib/docker/cli-plugins/docker-compose /usr/libexec/docker/cli-plugins/docker-compose &&
      sudo systemctl enable --now docker
    "
  fi
  run_ssh "$host" "$use_jump" "sudo mkdir -p /opt/studifoto && sudo chown -R studi:studi /opt/studifoto"
}

# 1. Wait for jump host (lb-1) first
wait_host_and_docker "$LB_IP" 0 "lb-1"

# 2. Deploy PostgreSQL on db-1 (with persistent Managed Disk)
wait_host_and_docker "$DB_IP" 1 "db-1"
run_scp 1 deploy/db/docker-compose.yml deploy/db/mount-disk.sh "studi@${DB_IP}:/opt/studifoto/"
run_ssh "$DB_IP" 1 "
  chmod +x /opt/studifoto/mount-disk.sh
  /opt/studifoto/mount-disk.sh
  printf '%s\n' \
    'POSTGRES_USER=${PG_USER}' \
    'POSTGRES_PASSWORD=${PG_PASS}' \
    'POSTGRES_DB=${PG_DB}' > /opt/studifoto/.env
  chmod 600 /opt/studifoto/.env
  cd /opt/studifoto
  sudo docker compose --env-file .env up -d --remove-orphans
  for w in \$(seq 1 20); do
    if sudo docker compose --env-file .env exec -T db pg_isready -U '${PG_USER}' -d '${PG_DB}' >/dev/null 2>&1; then
      echo 'PostgreSQL is ready on db-1!'
      break
    fi
    sleep 2
  done
"

# 3. Deploy Redis on redis-1
wait_host_and_docker "$REDIS_IP" 1 "redis-1"
run_scp 1 deploy/redis/docker-compose.yml "studi@${REDIS_IP}:/opt/studifoto/"
run_ssh "$REDIS_IP" 1 "
  cd /opt/studifoto
  sudo docker compose up -d --remove-orphans
  for w in \$(seq 1 15); do
    if sudo docker compose exec -T redis redis-cli ping 2>/dev/null | grep -q PONG; then
      echo 'Redis is ready on redis-1!'
      break
    fi
    sleep 2
  done
"

# 4. Rolling deploy StudiFoto app servers (app-1, app-2) on port 8080
idx=1
OLD_IFS="$IFS"
IFS=","
for app_ip in $APP_IPS; do
  inst="app-${idx}"
  wait_host_and_docker "$app_ip" 1 "$inst"
  run_scp 1 Dockerfile requirements.txt deploy/app/docker-compose.yml "studi@${app_ip}:/opt/studifoto/"
  run_scp 1 -r app scripts "studi@${app_ip}:/opt/studifoto/"
  run_ssh "$app_ip" 1 "
    printf '%s\n' \
      'APP_IMAGE=studifoto:${CI_COMMIT_SHORT_SHA}' \
      'GIT_SHA=${CI_COMMIT_SHORT_SHA}' \
      'APP_PORT=8080' \
      'INSTANCE_ID=${inst}' \
      'SESSION_BACKEND=${SESSION_BACKEND}' \
      'DATABASE_URL=postgresql+psycopg://${PG_USER}:${PG_PASS}@${DB_IP}:5432/${PG_DB}' \
      'REDIS_URL=redis://${REDIS_IP}:6379/0' \
      'SESSION_SECRET=${SESS_SECRET}' \
      'STORAGE_ACCOUNT_URL=${BLOB_URL}' \
      'STORAGE_CONTAINER_NAME=${BLOB_CONTAINER}' \
      'BLOB_SERVE_MODE=${BLOB_MODE}' \
      'AZURE_CLIENT_ID=${IDENTITY_CID}' > /opt/studifoto/.env
    chmod 600 /opt/studifoto/.env
    cd /opt/studifoto
    sudo DOCKER_BUILDKIT=0 docker build --build-arg GIT_SHA=${CI_COMMIT_SHORT_SHA} -t studifoto:${CI_COMMIT_SHORT_SHA} .
    sudo docker compose --env-file .env up -d --no-build --remove-orphans
    for w in \$(seq 1 20); do
      if curl -fsS http://127.0.0.1:8080/readyz >/dev/null 2>&1; then
        echo '${inst} is ready!'
        break
      fi
      sleep 2
    done
    curl -fsS http://127.0.0.1:8080/readyz
  "
  idx=$((idx + 1))
done
IFS="$OLD_IFS"

# 5. Render HAProxy config and deploy on lb-1
run_scp 0 deploy/lb/docker-compose.yml deploy/lb/render_haproxy.sh "studi@${LB_IP}:/opt/studifoto/"
run_ssh "$LB_IP" 0 "
  chmod +x /opt/studifoto/render_haproxy.sh
  /opt/studifoto/render_haproxy.sh '${BALANCE_ALGO}' '${STICKY_SESSIONS}' '${APP_IPS}' /opt/studifoto/haproxy.cfg
  sudo docker run --rm -v /opt/studifoto/haproxy.cfg:/usr/local/etc/haproxy/haproxy.cfg:ro haproxy:3.0-alpine haproxy -c -f /usr/local/etc/haproxy/haproxy.cfg
  cd /opt/studifoto
  sudo docker compose up -d --force-recreate --remove-orphans
"

# 6. Deploy Prometheus + Grafana on mon-1
wait_host_and_docker "$MON_IP" 1 "mon-1"
run_ssh "$MON_IP" 1 "mkdir -p /opt/studifoto/provisioning/datasources /opt/studifoto/provisioning/dashboards /opt/studifoto/dashboards"
run_scp 1 deploy/monitoring/docker-compose.yml deploy/monitoring/prometheus.yml "studi@${MON_IP}:/opt/studifoto/"
run_scp 1 deploy/monitoring/provisioning/datasources/prometheus.yml "studi@${MON_IP}:/opt/studifoto/provisioning/datasources/"
run_scp 1 deploy/monitoring/provisioning/dashboards/dashboards.yml "studi@${MON_IP}:/opt/studifoto/provisioning/dashboards/"
run_scp 1 deploy/monitoring/dashboards/studifoto-lab2.json "studi@${MON_IP}:/opt/studifoto/dashboards/"
run_ssh "$MON_IP" 1 "
  printf '%s\n' 'GRAFANA_PASSWORD=${GRAFANA_PASS}' > /opt/studifoto/.env
  chmod 600 /opt/studifoto/.env
  cd /opt/studifoto
  sudo docker compose --env-file .env up -d --force-recreate --remove-orphans
"

echo "=== Multi-VM Lab 2 deployment completed cleanly ==="
