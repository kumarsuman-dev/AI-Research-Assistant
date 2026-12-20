#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Ensure backend/.env exists
if [ ! -f "$ROOT_DIR/backend/.env" ] && [ -f "$ROOT_DIR/.env.example" ]; then
  cp "$ROOT_DIR/.env.example" "$ROOT_DIR/backend/.env"
  echo "Created backend/.env from .env.example"
fi

# Start Backend
echo "Starting FastAPI backend on http://127.0.0.1:8000 ..."
(
  cd "$ROOT_DIR/backend"
  exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
) &
BACKEND_PID=$!

# Start Frontend
echo "Starting React frontend on http://127.0.0.1:5173 ..."
(
  cd "$ROOT_DIR/frontend"
  exec npm run dev -- --host 127.0.0.1 --port 5173
) &
FRONTEND_PID=$!

cleanup() {
  echo ""
  echo "Stopping servers..."
  kill "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo ""
echo "AI Research & Task Assistant is running:"
echo "  Frontend: http://127.0.0.1:5173/"
echo "  Backend:  http://127.0.0.1:8000/docs"
echo "Press Ctrl+C to stop both servers."

wait
