#!/bin/sh
set -eu

BALANCE_ALGO="${1:-roundrobin}"
STICKY_SESSIONS="${2:-off}"
APP_PRIVATE_IPS="${3:-10.0.0.11,10.0.0.12}"
OUT_FILE="${4:-/opt/studifoto/haproxy.cfg}"

cat <<EOF > "$OUT_FILE"
global
    log stdout format raw local0
    maxconn 4096

defaults
    log     global
    mode    http
    option  httplog
    option  dontlognull
    option  forwardfor
    option  http-server-close
    retries 3
    option  redispatch
    timeout connect 3s
    timeout client  30s
    timeout server  30s

frontend stats
    bind *:8404
    http-request use-service prometheus-exporter if { path /metrics }
    stats enable
    stats uri /stats
    stats refresh 5s

frontend web
    bind *:80
    default_backend app

backend app
    balance ${BALANCE_ALGO}
    option httpchk GET /readyz
    http-check expect status 200
EOF

if [ "$STICKY_SESSIONS" = "on" ]; then
  echo "    cookie SRVID insert indirect nocache" >> "$OUT_FILE"
fi

idx=1
OLD_IFS="$IFS"
IFS=","
for ip in $APP_PRIVATE_IPS; do
  if [ "$STICKY_SESSIONS" = "on" ]; then
    echo "    server app${idx} ${ip}:8080 check inter 2s fall 3 rise 2 cookie app${idx}" >> "$OUT_FILE"
  else
    echo "    server app${idx} ${ip}:8080 check inter 2s fall 3 rise 2" >> "$OUT_FILE"
  fi
  idx=$((idx + 1))
done
IFS="$OLD_IFS"

echo "Rendered HAProxy config (balance=${BALANCE_ALGO}, sticky=${STICKY_SESSIONS}):"
cat "$OUT_FILE"
