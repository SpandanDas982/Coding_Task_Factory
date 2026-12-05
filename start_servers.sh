#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_DIR="$ROOT_DIR/logs"
mkdir -p "$LOG_DIR"

BACKEND_LOG="$LOG_DIR/backend.log"
FRONTEND_LOG="$LOG_DIR/frontend.log"

cleanup() {
  echo ""
  echo "Stopping servers..."
  for pid in "${TAIL_PID:-}" "${BACKEND_PID:-}" "${FRONTEND_PID:-}"; do
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
    fi
  done
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

echo "Starting Coding Task Factory backend on http://127.0.0.1:8000 ..."
(
  cd "$ROOT_DIR/backend"
  exec env CTF_ARTIFACTS_DIR="$ROOT_DIR/artifacts" \
    .venv/bin/uvicorn factory.api.app:create_app \
    --factory --host 127.0.0.1 --port 8000 --workers 1 --log-level info
) >"$BACKEND_LOG" 2>&1 &
BACKEND_PID=$!

echo "Starting Coding Task Factory frontend on http://127.0.0.1:5173 ..."
(
  cd "$ROOT_DIR/frontend"
  exec pnpm run dev -- --host 127.0.0.1 --port 5173
) >"$FRONTEND_LOG" 2>&1 &
FRONTEND_PID=$!

echo ""
echo "Servers started:"
echo "  Backend : http://127.0.0.1:8000 (PID $BACKEND_PID) -> $BACKEND_LOG"
echo "  Frontend: http://127.0.0.1:5173 (PID $FRONTEND_PID) -> $FRONTEND_LOG"
echo "  Issue-PR: http://127.0.0.1:5173/dashboard/issue-pr"
echo ""
echo "Tailing logs (Ctrl+C to stop both servers)..."
tail -n 20 -F "$BACKEND_LOG" "$FRONTEND_LOG" &
TAIL_PID=$!

wait -n "$BACKEND_PID" "$FRONTEND_PID"
cleanup
