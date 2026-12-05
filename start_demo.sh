#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

export PYTHONPATH="${ROOT_DIR}/backend/src"
export CTF_ARTIFACTS_DIR="${CTF_ARTIFACTS_DIR:-${ROOT_DIR}/samples/runs}"
export CTF_ENABLE_RUN_SUBMISSION="0"
export VITE_DEMO_MODE="1"

BACKEND_PID=""
cleanup() {
  if [[ -n "$BACKEND_PID" ]] && kill -0 "$BACKEND_PID" 2>/dev/null; then
    kill "$BACKEND_PID" 2>/dev/null || true
    wait "$BACKEND_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "Starting SWYRITH read-only demo backend on http://127.0.0.1:8000 (CTF_ARTIFACTS_DIR=${CTF_ARTIFACTS_DIR})..."
"${ROOT_DIR}/backend/.venv/bin/uvicorn" factory.api.app:create_app --factory --host 127.0.0.1 --port 8000 &
BACKEND_PID=$!

echo "Starting SWYRITH frontend on http://127.0.0.1:5173..."
pnpm --dir "${ROOT_DIR}/frontend" dev --host 127.0.0.1 --port 5173
