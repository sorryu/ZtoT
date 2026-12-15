#!/bin/sh
# compute 모듈을 내부 주소로 띄우고 준비될 때까지 기다린 뒤 Rust 서버를 띄운다.
set -e
cd /app/compute
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001 &
for _ in $(seq 1 60); do
  python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/internal/health')" 2>/dev/null && break
  sleep 0.5
done
exec ztot-backend
