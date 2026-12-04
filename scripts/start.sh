#!/usr/bin/env sh
# Developer build: start everything (8 containers) and wait until all are healthy.
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
"$root/scripts/setup.sh"
cd "$root"
docker compose up -d --build --wait --wait-timeout 300 || { docker compose ps; echo "Some containers are not healthy: see docker compose logs <service>." >&2; exit 1; }
docker compose ps --format 'table {{.Service}}\t{{.Status}}\t{{.Ports}}'
printf '\nOpen http://localhost:3100   (password-reset mails: http://localhost:8025)\n'
