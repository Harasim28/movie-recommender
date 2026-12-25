#!/usr/bin/env bash
# Поднимает демо «Киновектора» одним запуском: Python API :8000 + Nuxt :3000.
#
#   bash scripts/demo-up.sh            # обычный запуск
#   KINOVECTOR_MODE=local bash scripts/demo-up.sh   # демо-режим без сети
#
# Ждёт /health и :3000, печатает адреса. Ctrl-C гасит оба процесса.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

API_PORT="${API_PORT:-8000}"
WEB_PORT="${WEB_PORT:-3000}"
export KINOVECTOR_MODE="${KINOVECTOR_MODE:-local}"

say() { printf '\033[1m%s\033[0m\n' "$*"; }
die() { printf '\033[31m%s\033[0m\n' "$*" >&2; exit 1; }

port_busy() { curl -s -o /dev/null -m 2 "http://127.0.0.1:$1/" ; }

say "Киновектор: режим KINOVECTOR_MODE=$KINOVECTOR_MODE"

if port_busy "$API_PORT"; then
  say "API :$API_PORT уже отвечает — переиспользую"
  API_PID=""
else
  [ -x .venv/bin/python ] || die "нет .venv/bin/python — создайте venv в $ROOT"
  PYTHONPATH=src MOVIE_REC_DB=data/movie_rec.db \
    .venv/bin/python -m uvicorn api.app:create_app --factory --port "$API_PORT" \
    > /tmp/kinovektor-api.log 2>&1 &
  API_PID=$!
  say "API стартует (pid $API_PID) → /tmp/kinovektor-api.log"
fi

if port_busy "$WEB_PORT"; then
  say "Фронт :$WEB_PORT уже отвечает — переиспользую"
  WEB_PID=""
else
  ( cd web && npm run dev > /tmp/kinovektor-web.log 2>&1 ) &
  WEB_PID=$!
  say "Фронт стартует (pid $WEB_PID) → /tmp/kinovektor-web.log"
fi

cleanup() {
  say "Останавливаю демо"
  [ -n "${API_PID:-}" ] && kill "$API_PID" 2>/dev/null || true
  [ -n "${WEB_PID:-}" ] && kill "-$WEB_PID" 2>/dev/null || kill "$WEB_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

wait_for() { # url, секунды, подпись
  local url="$1" limit="$2" label="$3" i=0
  until curl -s -o /dev/null -m 2 "$url"; do
    i=$((i + 2))
    [ "$i" -ge "$limit" ] && die "$label не поднялся за ${limit}с — смотри /tmp/kinovektor-*.log"
    sleep 2
  done
}

wait_for "http://127.0.0.1:$API_PORT/health" 60 "API"
say "API готов: http://127.0.0.1:$API_PORT/docs"
wait_for "http://127.0.0.1:$WEB_PORT/" 120 "фронт"
say "Демо готово: http://localhost:$WEB_PORT"

# держим скрипт живым, чтобы Ctrl-C гасил процессы
while true; do sleep 30; done
