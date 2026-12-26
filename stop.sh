#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"

if pkill -f "python3 ${APP_DIR}/server\\.py" 2>/dev/null; then
  echo "PS4 PKG Sender detenido."
else
  echo "PS4 PKG Sender no estaba corriendo."
fi
