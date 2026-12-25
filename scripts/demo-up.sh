#!/usr/bin/env bash
# Поднимает демо «Киновектора» одним запуском: Python API :8000 + Nuxt :3000.
#
#   bash scripts/demo-up.sh                          # демо-режим (по умолчанию local)
#   KINOVECTOR_MODE=full bash scripts/demo-up.sh    # с TMDB и полным таймаутом модели
#
# Ждёт именно готовности (HTTP 200 на /health и на главной), печатает адреса,
# по Ctrl-C гасит только те процессы, которые поднял сам.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

API_PORT="${API_PORT:-8000}"
WEB_PORT="${WEB_PORT:-3000}"
export KINOVECTOR_MODE="${KINOVECTOR_MODE:-local}"
# Ollama Cloud напрямую: прокси из окружения (xray) рвёт часть запросов
export NO_PROXY="${NO_PROXY:+$NO_PROXY,}localhost,127.0.0.1,::1,ollama.com"
export PORT="$WEB_PORT"   # Nuxt dev читает PORT оттуда же

say() { printf '\033[1m%s\033[0m\n' "$*"; }
die() { printf '\033[31m%s\033[0m\n' "$*" >&2; exit 1; }

# 000 — никто не слушает; иначе печатает код ответа
http_code() { curl -s -o /dev/null -m 3 -w '%{http_code}' "$1" 2>/dev/null || echo 000; }
api_ready() { [ "$(http_code "http://127.0.0.1:$API_PORT/health")" = "200" ]; }
web_ready() { [ "$(http_code "http://127.0.0.1:$WEB_PORT/")" = "200" ]; }

say "Киновектор: KINOVECTOR_MODE=$KINOVECTOR_MODE, API :$API_PORT, фронт :$WEB_PORT"

# Прогрев базы: демо-юзер demo/demo с библиотекой и историей (идемпотентно)
if command -v node > /dev/null && [ -f scripts/seed-demo.mjs ]; then
  node scripts/seed-demo.mjs > /dev/null 2>&1 && say "демо-юзер demo/demo в базе" || say "прогрев базы не удался — профиль будет пустым"
fi

if api_ready; then
  say "API :$API_PORT уже готов — переиспользую"
  API_PID=""
else
  [ "$(http_code "http://127.0.0.1:$API_PORT/")" = "000" ] \
    || die "порт $API_PORT занят чужим сервисом (не /health 200) — освободите его или задайте API_PORT"
  [ -x .venv/bin/python ] || die "нет .venv/bin/python — создайте venv в $ROOT и поставьте зависимости"
  PYTHONPATH=src MOVIE_REC_DB=data/movie_rec.db \
    .venv/bin/python -m uvicorn api.app:create_app --factory --port "$API_PORT" \
    > /tmp/kinovektor-api.log 2>&1 &
  API_PID=$!
  say "API стартует (pid $API_PID) → /tmp/kinovektor-api.log"
fi

if web_ready; then
  say "Фронт :$WEB_PORT уже готов — переиспользую"
  WEB_PID=""
else
  [ "$(http_code "http://127.0.0.1:$WEB_PORT/")" = "000" ] \
    || die "порт $WEB_PORT занят чужим сервисом (главная не 200) — освободите его или задайте WEB_PORT"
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

wait_for() { # проверка, лимит в секундах, подпись
  local check="$1" limit="$2" label="$3" i=0
  until "$check"; do
    i=$((i + 2))
    [ "$i" -ge "$limit" ] && die "$label не готов за ${limit}с — смотри /tmp/kinovektor-*.log"
    sleep 2
  done
}

wait_for api_ready 60 "API"
say "API готов: http://127.0.0.1:$API_PORT/docs"
wait_for web_ready 150 "фронт"
say "Демо готово: http://localhost:$WEB_PORT"

if [ -f scripts/demo-smoke.mjs ]; then
  node scripts/demo-smoke.mjs || say "Смоук нашёл проблемы — см. вывод выше"
fi

# держим скрипт живым, чтобы Ctrl-C гасил процессы
while true; do sleep 30; done
