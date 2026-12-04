#!/usr/bin/env sh
# Developer build: stop and remove the containers. Data stays in the named volumes; --wipe deletes them.
set -eu
cd "$(dirname "$0")/.."
if [ "${1:-}" = "--wipe" ]; then docker compose down --volumes; echo "Stopped and deleted all data volumes."
else docker compose down; echo "Stopped. Data kept (use --wipe to delete it)."; fi
