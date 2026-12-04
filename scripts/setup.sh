#!/usr/bin/env sh
# Developer build, once: make sure .env exists and has what docker compose needs (see setup.ps1).
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
env_file="$root/.env"
command -v docker >/dev/null || { echo "Docker is not installed." >&2; exit 1; }
docker info >/dev/null 2>&1 || { echo "Docker is not running. Start it and run this again." >&2; exit 1; }
secret() { od -An -tx1 -N"$1" /dev/urandom | tr -d ' \n'; }
if [ ! -f "$env_file" ]; then
  jwt=$(secret 48); internal=$(secret 32); pg=$(secret 24)
  sed -e "s/^JWT_SECRET=$/JWT_SECRET=$jwt/" -e "s/^INTERNAL_SECRET=$/INTERNAL_SECRET=$internal/" \
      -e "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$pg/" -e "s/^LLM_PROVIDER=$/LLM_PROVIDER=fake/" \
      -e "s/^APP_ENV=$/APP_ENV=development/" "$root/.env.example" > "$env_file"
  chmod 600 "$env_file"
  echo "Created .env with fresh secrets and the practice model (LLM_PROVIDER=fake). Never commit it."
  exit 0
fi
val() { grep -E "^$1=" "$env_file" | tail -n1 | cut -d= -f2- | tr -d "\"'" ; }
problems=""
for k in JWT_SECRET INTERNAL_SECRET POSTGRES_PASSWORD; do [ -n "$(val $k)" ] || problems="$problems\n  - $k is empty"; done
p=$(val LLM_PROVIDER | tr 'A-Z' 'a-z')
case "$p" in ""|fake|real) ;; *) problems="$problems\n  - LLM_PROVIDER must be fake or real";; esac
if [ "$p" = real ] && { [ -z "$(val LLM_MODEL)" ] || [ -z "$(val LLM_API_KEY)" ]; }; then problems="$problems\n  - LLM_PROVIDER=real needs LLM_MODEL and LLM_API_KEY"; fi
if [ -n "$problems" ]; then printf ".env exists but needs attention (it was not changed):$problems\n"; exit 1; fi
echo ".env is ready (model: ${p:-fake (default)})."
