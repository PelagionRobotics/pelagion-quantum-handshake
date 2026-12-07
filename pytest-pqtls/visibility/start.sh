#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -e .env ]; then
  (umask 077; set -C; python3 -c 'import secrets; print("GRAFANA_ADMIN_PASSWORD="+secrets.token_urlsafe(27))' > .env)
fi
docker compose pull --policy missing grafana
docker compose up -d
printf '%s\n' 'Grafana: http://127.0.0.1:3000/d/pqtls-overview' 'User: admin. The initial local password is in visibility/.env.'
