#!/usr/bin/env sh
# Run every test (see test.ps1). Pass --docker to also start the Docker build and smoke-test it.
set -u
root=$(cd "$(dirname "$0")/.." && pwd); cd "$root"
py=${PYTHON:-python3}
export LLM_PROVIDER=fake
failed=""
step() { name=$1; shift; printf '\n=== %s ===\n' "$name"; "$@" || failed="$failed $name"; }
step root "$py" -m pytest
step mystery sh -c "cd services/mystery && $py -m pytest"
step kitchen sh -c "cd services/kitchen && .venv/bin/python -m pytest"
step quiz sh -c "cd services/quiz && .venv/bin/python -m pytest"
step live env ARCADE_INTEGRATION=1 "$py" -m pytest gateway/tests/test_integration.py reporting/tests evals/tests
step evals "$py" evals/run.py --model fake --no-save
step frontend sh -c "cd frontend && npm test"
if [ "${1:-}" = "--docker" ]; then
  step docker-start ./scripts/start.sh
  step docker-smoke "$py" scripts/docker_smoke.py
fi
[ -z "$failed" ] || { echo "FAILED:$failed"; exit 1; }
echo "All test steps passed."
