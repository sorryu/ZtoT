#!/bin/sh
# 내부 모듈(symbolic → compute)을 차례로 띄우고 각각 준비될 때까지 기다린 뒤 Rust 서버를 띄운다.
set -e

wait_for() {
  for _ in $(seq 1 60); do
    python -c "import urllib.request; urllib.request.urlopen('$1')" 2>/dev/null && return 0
    sleep 0.5
  done
  echo "준비되지 않음: $1" >&2
}

SYMBOLIC_ADDR="${SYMBOLIC_ADDR:-127.0.0.1:8002}" ztot-symbolic &
wait_for "http://${SYMBOLIC_ADDR:-127.0.0.1:8002}/internal/health"

cd /app/compute
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001 &
wait_for "http://127.0.0.1:8001/internal/health"

exec ztot-backend
