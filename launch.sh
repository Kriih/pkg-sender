#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
PORT="${PS4_SENDER_PORT:-8088}"
URL="http://127.0.0.1:${PORT}"
LOG_FILE="/tmp/ps4-pkg-sender.log"

is_running() {
  curl -fsS --max-time 1 "${URL}/api/status" >/dev/null 2>&1
}

if ! is_running; then
  nohup python3 "${APP_DIR}/server.py" --port "${PORT}" >> "${LOG_FILE}" 2>&1 </dev/null &
  for _ in $(seq 1 25); do
    if is_running; then
      break
    fi
    sleep 0.2
  done
fi

if command -v xdg-open >/dev/null 2>&1; then
  nohup xdg-open "${URL}" >/dev/null 2>&1 </dev/null &
else
  echo "Servidor listo en ${URL}"
fi
