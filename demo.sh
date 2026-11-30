#!/usr/bin/env bash
# One command to set up and run the whole platform (Docker is the only prerequisite):
#     bash demo.sh
# Safe to re-run: every step is idempotent. Prints the URLs and demo logins at the end.
set -euo pipefail
cd "$(dirname "$0")"
export MSYS_NO_PATHCONV=1
C="docker compose -f infra/docker-compose.yml"

[ -f .env ] || { cp .env.example .env; echo "created .env from .env.example"; }

case "${1:-}" in
  proof)     # the concurrency proof: writes docs/INTEGRITY_PROOF.md
    exec $C run --rm -v "$(pwd -W 2>/dev/null || pwd)/docs:/docs" api python -m scripts.integrity_proof --base-url http://api:8000 --out /docs/INTEGRITY_PROOF.md ;;
  scenario)  # the scripted scenario that ends in one escalation: writes docs/SCENARIO_RUN.md
    exec $C run --rm -v "$(pwd -W 2>/dev/null || pwd)/docs:/docs" api python -m scripts.scenario_run --base-url http://api:8000 --out /docs/SCENARIO_RUN.md ;;
esac

echo "1/6 starting PostgreSQL and Redis"
$C up -d postgres redis

echo "2/6 building the API image"
$C build api

echo "3/6 creating the schema (Alembic migrations)"
$C run --rm api alembic upgrade head

echo "4/6 loading the reference data, demo users and offline AI provider"
DATA_DIR="$(pwd -W 2>/dev/null || pwd)/data"
$C run --rm -v "${DATA_DIR}:/data:ro" api python -m scripts.seed_reference
$C run --rm api python -m scripts.seed_demo_users
$C run --rm api python -m scripts.seed_ai_demo

echo "5/6 starting the API, worker and web app"
$C up -d

echo "6/6 waiting for the services"
for _ in $(seq 1 60); do
  api=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/docs || true)
  web=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:2000/login || true)
  [ "$api" = 200 ] && [ "$web" = 200 ] && break
  sleep 4
done

cat <<'EOF'

SetuHaul is running.
  App        http://localhost:2000/login
  API docs   http://localhost:8000/docs

Demo logins (password SetuHaul-Demo-2026)
  admin@setuhaul.demo        Admin portal
  planner@setuhaul.demo      Facility portal
  coordinator@setuhaul.demo  Coordinator portal
  carrier@setuhaul.demo      Carrier portal

Prove the booking integrity:  bash demo.sh proof
Run the scripted scenario:    bash demo.sh scenario
EOF
