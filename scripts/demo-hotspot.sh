#!/usr/bin/env bash
# Демо «Киновектор» с хотспотом: ноутбук раздаёт Wi-Fi, гости открывают витрину
# по фиксированному адресу. Не зависит от сети университета и изоляции клиентов.
#
# Запуск:  bash scripts/demo-hotspot.sh            # собрать при необходимости и поднять
#          bash scripts/demo-hotspot.sh --no-build # без пересборки фронта
#          bash scripts/demo-hotspot.sh --stop     # погасить сервер и хотспот
#
# Пароль точки доступа меняется переменными HOTSPOT_SSID / HOTSPOT_PASS.

set -euo pipefail

SSID="${HOTSPOT_SSID:-KinoVector}"
PASS="${HOTSPOT_PASS:-kinovector2026}"
IFACE="${HOTSPOT_IFACE:-wlan0}"
CON_NAME="kinovektor-hotspot"
PORT="${PORT:-3000}"
DO_BUILD=1
if [[ "${1:-}" == "--no-build" ]]; then DO_BUILD=0; fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WEB="$ROOT/web"
PIDFILE="/tmp/kinovektor-hotspot-server.pid"

stop_all() {
  if [[ -f "$PIDFILE" ]]; then
    local pid; pid="$(cat "$PIDFILE")"
    kill "$pid" 2>/dev/null && echo "сервер остановлен (pid $pid)"
    rm -f "$PIDFILE"
  fi
  if nmcli -t -f NAME con show --active 2>/dev/null | grep -qx "$CON_NAME"; then
    nmcli con down "$CON_NAME" >/dev/null && echo "хотспот выключен"
  fi
}

if [[ "${1:-}" == "--stop" ]]; then
  stop_all; exit 0
fi

# 1. Хотспот
if nmcli -t -f NAME con show --active 2>/dev/null | grep -qx "$CON_NAME"; then
  echo "хотспот уже поднят — переиспользую"
elif nmcli -t -f NAME con show 2>/dev/null | grep -qx "$CON_NAME"; then
  nmcli con up "$CON_NAME" >/dev/null && echo "хотспот поднят из сохранённого профиля"
else
  nmcli device wifi hotspot ifname "$IFACE" con-name "$CON_NAME" ssid "$SSID" password "$PASS" >/dev/null
  echo "хотспот создан: SSID «$SSID»"
fi

IP="$(ip -4 -o addr show "$IFACE" 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -1)"
if [[ -z "$IP" ]]; then echo "не смог определить адрес на $IFACE"; exit 1; fi

# 2. Сборка фронта (production, без HMR — стабильнее на десяток зрителей)
if [[ "$DO_BUILD" -eq 1 ]]; then
  echo "собираю фронт..."
  ( cd "$WEB" && npx nuxt build >/tmp/kinovektor-build.log 2>&1 ) || { echo "сборка упала, лог /tmp/kinovektor-build.log"; exit 1; }
fi
if [[ ! -f "$WEB/.output/server/index.mjs" ]]; then echo "нет production-сборки: запусти без --no-build"; exit 1; fi

# 3. Сервер
if ss -lnt 2>/dev/null | awk '{print $4}' | grep -qE "(0\.0\.0\.0|\*|\[::\]):$PORT$"; then
  echo "порт $PORT уже слушает кто-то на всех интерфейсах — переиспользую"
elif ss -lnt 2>/dev/null | awk '{print $4}' | grep -qE "127\.0\.0\.1:$PORT$"; then
  echo "порт $PORT занят локальным сервером (127.0.0.1) — гостям он не виден."
  echo "останови его или запусти с другим портом: PORT=3001 bash scripts/demo-hotspot.sh"
  exit 1
else
  ( cd "$WEB" && KINOVECTOR_MODE=local NITRO_HOST=0.0.0.0 NITRO_PORT="$PORT" \
      node .output/server/index.mjs >/tmp/kinovektor-web.log 2>&1 & echo $! >"$PIDFILE" )
  for _ in $(seq 1 60); do
    curl -s -o /dev/null -m 2 "http://127.0.0.1:$PORT/" && break
    sleep 0.5
  done
  echo "сервер поднят (pid $(cat "$PIDFILE"))"
fi

# 4. Демо-данные
node "$ROOT/scripts/seed-demo.mjs" 2>/dev/null | tail -1 || echo "сид пропущен"

# 5. Проверка, что гости увидят именно этот адрес
if ! curl -s -o /dev/null -m 5 "http://$IP:$PORT/"; then
  echo "внимание: по адресу $IP:$PORT сервер не отвечает — проверь файрвол"
fi

# 6. Приглашение
URL="http://$IP:$PORT"
clear
echo "┌──────────────────────────────────────────────┐"
echo "│  Киновектор — демо для зрителей              │"
printf "│  сеть:  %-36s│\n" "$SSID"
printf "│  пароль:%-36s│\n" "$PASS"
printf "│  адрес: %-36s│\n" "$URL"
echo "└──────────────────────────────────────────────┘"
qrencode -t ANSIUTF8 -m 1 "$URL" 2>/dev/null || echo "(QR не сгенерирован)"
echo
echo "Вход для зрителей не нужен: подбор и витрина работают без профиля."
echo "Ctrl+C — остановить сервер (хотспот оставит включённым), --stop — погасить всё."
echo

trap 'stop_all; exit 0' INT TERM
while true; do sleep 30; done
