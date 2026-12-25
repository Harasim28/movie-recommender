#!/usr/bin/env bash
# Киновектор: точка доступа для зрителей. Сначала пытается поднять Wi-Fi
# БЕЗ потери интернета (AP+STA на одном канале), иначе честно говорит, почему
# нельзя, и предлагает рабочие варианты.
#
#   bash scripts/hotspot.sh --check        # только диагностика, ничего не менять
#   bash scripts/hotspot.sh                # точка доступа + сервер демо (интернет сохраняется, если возможно)
#   bash scripts/hotspot.sh --drop-uplink  # разрешить потерять интернет ради точки доступа
#   bash scripts/hotspot.sh --stop         # погасить всё
#
# Переменные: HOTSPOT_SSID, HOTSPOT_PASS, PORT, AP_IP.

set -euo pipefail

SSID="${HOTSPOT_SSID:-KinoVector}"
PASS="${HOTSPOT_PASS:-kinovector2026}"
PORT="${PORT:-3000}"
AP_IF="kv-ap"
AP_IP="${AP_IP:-192.168.77.1}"
CON_NAME="kinovektor-hotspot"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WEB="$ROOT/web"
RUN_DIR="/tmp/kinovektor-ap"
PID_SRV="/tmp/kinovektor-web.pid"

say() { printf '%s\n' "$*"; }
die() { printf '%s\n' "$*" >&2; exit 1; }

cleanup_ap() {
  pkill -f "hostapd $RUN_DIR/hostapd.conf" 2>/dev/null || true
  pkill -f "dnsmasq.*$RUN_DIR/dnsmasq.conf" 2>/dev/null || true
  if ip link show "$AP_IF" >/dev/null 2>&1; then sudo ip link del "$AP_IF" 2>/dev/null || true; fi
  sudo iptables -t nat -D POSTROUTING -o "${UPLINK:-wlan0}" -j MASQUERADE 2>/dev/null || true
  sudo iptables -D FORWARD -i "$AP_IF" -o "${UPLINK:-wlan0}" -j ACCEPT 2>/dev/null || true
  sudo iptables -D FORWARD -i "${UPLINK:-wlan0}" -o "$AP_IF" -j ACCEPT 2>/dev/null || true
}

stop_all() {
  if [[ -f "$PID_SRV" ]]; then
    kill "$(cat "$PID_SRV")" 2>/dev/null || true
    rm -f "$PID_SRV"
    say "сервер остановлен"
  fi
  cleanup_ap
  if nmcli -t -f NAME con show --active 2>/dev/null | grep -qx "$CON_NAME"; then
    nmcli con down "$CON_NAME" >/dev/null || true
    say "точка доступа nmcli выключена"
  fi
  say "готово"
}

if [[ "${1:-}" == "--stop" ]]; then stop_all; exit 0; fi
MODE="${1:-}"

# --- 1. Где аплинк и что за канал -------------------------------------------------
UPLINK="$(ip route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="dev"){print $(i+1); exit}}')"
UPLINK="${UPLINK:-wlan0}"
PHY="$(basename "$(readlink -f "/sys/class/net/$UPLINK/phy80211" 2>/dev/null)" 2>/dev/null || echo phy0)"

is_wifi=0
if [[ -d "/sys/class/net/$UPLINK/wireless" ]]; then is_wifi=1; fi

CHAN_INFO="$(iw dev "$UPLINK" info 2>/dev/null | grep -E '^\s*channel' || true)"
CHANNEL="$(awk '{print $2}' <<<"$CHAN_INFO" | head -1 || true)"
FREQ="$(awk '{print $3}' <<<"$CHAN_INFO" | tr -d '(' | head -1 || true)"
BW="$(awk '{print $6}' <<<"$CHAN_INFO" | head -1 || true)"

# Канал разрешён для точки доступа? 5 ГГц у Intel помечен (no IR) при LAR.
AP_ALLOWED=1
NO_IR_REASON=""
if [[ -n "$FREQ" ]]; then
  FLAGS="$(iw phy "$PHY" info 2>/dev/null | grep -E "^\s+\* ${FREQ}\.0 MHz" | head -1 || true)"
  if grep -q 'no IR' <<<"$FLAGS"; then
    AP_ALLOWED=0
    NO_IR_REASON="канал ${CHANNEL} (${FREQ} МГц) помечен «no IR» — точка доступа на нём запрещена регуляторкой, регион не помогает: у Intel свой LAR по прошивке"
  fi
fi

# Второй Wi-Fi модуль (USB-адаптер) снимает все ограничения: точка доступа на нём,
# аплинк остаётся на встроенной карте.
SECOND_WIFI=""
for dev in /sys/class/net/*/wireless; do
  name="$(basename "$(dirname "$dev")")"
  [[ "$name" == "$UPLINK" ]] && continue
  phy2="$(basename "$(readlink -f "/sys/class/net/$name/phy80211" 2>/dev/null)")"
  [[ "$phy2" == "$PHY" ]] && continue
  SECOND_WIFI="$name"; break
done

COMBO_SUPPORTED=1
if ! iw phy "$PHY" info 2>/dev/null | grep -A3 'valid interface combinations' | grep -q 'managed'; then
  COMBO_SUPPORTED=0
fi

say "аплинк: $UPLINK  канал: ${CHANNEL:-?} (${FREQ:-?} МГц)  ширина: ${BW:-?}"
say "AP на этом канале: $([[ $AP_ALLOWED -eq 1 ]] && echo да || echo НЕТ)"

# --- 2. Режим диагностики ---------------------------------------------------------
if [[ "$MODE" == "--check" ]]; then
  if [[ -n "$SECOND_WIFI" ]]; then
    say ""
    say "Итог: найден второй Wi-Fi модуль ($SECOND_WIFI) — точка доступа поднимется на нём, интернет сохранится."
  elif [[ $is_wifi -eq 1 && $AP_ALLOWED -eq 0 ]]; then
    say ""
    say "Итог: поднять точку доступа и сохранить интернет на этой карте нельзя."
    say "Причина: $NO_IR_REASON"
    say ""
    say "Что сработает:"
    say "  1) подключить ноут к Wi-Fi на 2,4 ГГц — тогда точка доступа встанет на тот же канал, интернет сохранится;"
    say "  2) USB Wi-Fi адаптер: подключи его, и этот же скрипт поднимет точку доступа на нём;"
    say "  3) USB-модем с телефона: интернет идёт через usb0, Wi-Fi-карта свободна под точку доступа."
  elif [[ -n "$SECOND_WIFI" ]]; then
  say "поднимаю точку доступа на $SECOND_WIFI (интернет через $UPLINK остаётся)"
  if nmcli -t -f NAME con show --active 2>/dev/null | grep -qx "$CON_NAME"; then
    nmcli con down "$CON_NAME" >/dev/null || true
  fi
  nmcli device wifi hotspot ifname "$SECOND_WIFI" con-name "$CON_NAME" ssid "$SSID" password "$PASS" >/dev/null
  sleep 2
  GUEST_IP="$(ip -4 -o addr show "$SECOND_WIFI" | awk '{print $4}' | cut -d/ -f1 | head -1)"
  KEEP_INTERNET=1
elif [[ $is_wifi -eq 1 && $AP_ALLOWED -eq 1 ]]; then
    say ""
    say "Итог: AP+STA возможен, интернет сохранится — запускай без флагов."
  else
    say ""
    say "Итог: аплинк не Wi-Fi ($UPLINK) — Wi-Fi-карта свободна, точка доступа поднимется без ограничений."
  fi
  exit 0
fi

# --- 3. Точка доступа -------------------------------------------------------------
mkdir -p "$RUN_DIR"

if [[ -n "$SECOND_WIFI" ]]; then
  say "поднимаю точку доступа на $SECOND_WIFI (интернет через $UPLINK остаётся)"
  if nmcli -t -f NAME con show --active 2>/dev/null | grep -qx "$CON_NAME"; then
    nmcli con down "$CON_NAME" >/dev/null || true
  fi
  nmcli device wifi hotspot ifname "$SECOND_WIFI" con-name "$CON_NAME" ssid "$SSID" password "$PASS" >/dev/null
  sleep 2
  GUEST_IP="$(ip -4 -o addr show "$SECOND_WIFI" | awk '{print $4}' | cut -d/ -f1 | head -1)"
  KEEP_INTERNET=1
elif [[ $is_wifi -eq 1 && $AP_ALLOWED -eq 1 ]]; then
  say "поднимаю AP на $AP_IF (канал $CHANNEL, интернет через $UPLINK остаётся)"
  if sudo ip link show "$AP_IF" >/dev/null 2>&1; then sudo ip link del "$AP_IF"; fi
  sudo iw phy "$PHY" interface add "$AP_IF" type __ap
  sudo ip addr add "$AP_IP/24" dev "$AP_IF"
  sudo ip link set "$AP_IF" up
  HMODE=g
  if [[ "${FREQ:-0}" -gt 5000 ]]; then HMODE=a; fi
  cat >"$RUN_DIR/hostapd.conf" <<EOF
interface=$AP_IF
driver=nl80211
ssid=$SSID
hw_mode=$HMODE
channel=$CHANNEL
ieee80211n=1
wpa=2
wpa_passphrase=$PASS
wpa_key_mgmt=WPA-PSK
rsn_pairwise=CCMP
EOF
  sudo hostapd -B "$RUN_DIR/hostapd.conf" >"$RUN_DIR/hostapd.log" 2>&1 || true
  sleep 2
  if ! ip -4 addr show "$AP_IF" >/dev/null 2>&1 || ! grep -q 'AP-ENABLED' "$RUN_DIR/hostapd.log"; then
    say "hostapd не поднялся — смотрю причину"
    tail -3 "$RUN_DIR/hostapd.log" | sed 's/^/  /'
    cleanup_ap
    die "точка доступа не поднялась; интернет не тронут. Запусти --check для разбора."
  fi
  cat >"$RUN_DIR/dnsmasq.conf" <<EOF
interface=$AP_IF
bind-interfaces
dhcp-range=$AP_IP.10,$AP_IP.100,255.255.255.0,2h
dhcp-option=3,$AP_IP
dhcp-option=6,$AP_IP
EOF
  sudo dnsmasq -C "$RUN_DIR/dnsmasq.conf" --pid-file="$RUN_DIR/dnsmasq.pid" || die "dnsmasq не запустился"
  sudo sysctl -qw net.ipv4.ip_forward=1
  sudo iptables -t nat -A POSTROUTING -o "$UPLINK" -j MASQUERADE
  sudo iptables -A FORWARD -i "$AP_IF" -o "$UPLINK" -j ACCEPT
  sudo iptables -A FORWARD -i "$UPLINK" -o "$AP_IF" -j ACCEPT
  trap 'cleanup_ap' EXIT INT TERM
  GUEST_IP="$AP_IP"
  KEEP_INTERNET=1
else
  if [[ "$MODE" != "--drop-uplink" ]]; then
    say ""
    say "AP+STA сейчас невозможен: $NO_IR_REASON"
    say "Интернет не тронут. Варианты: bash scripts/hotspot.sh --check"
    say "Если интернет для показа не нужен: bash scripts/hotspot.sh --drop-uplink"
    exit 2
  fi
  say "поднимаю обычную точку доступа через nmcli — интернет на ноутбуке пропадёт"
  nmcli device wifi hotspot ifname "$UPLINK" con-name "$CON_NAME" ssid "$SSID" password "$PASS" >/dev/null
  GUEST_IP="$(ip -4 -o addr show "$UPLINK" | awk '{print $4}' | cut -d/ -f1 | head -1)"
  KEEP_INTERNET=0
fi

# --- 4. Сервер -------------------------------------------------------------------
if ss -lnt 2>/dev/null | awk '{print $4}' | grep -qE "(0\.0\.0\.0|\*|\[::\]):$PORT$"; then
  say "порт $PORT уже слушает — переиспользую"
else
  if ss -lnt 2>/dev/null | awk '{print $4}' | grep -qE "127\.0\.0\.1:$PORT$"; then
    die "порт $PORT занят локальным сервером — гостям он не виден. Останови его или задай PORT=3001."
  fi
  if [[ ! -f "$WEB/.output/server/index.mjs" ]]; then
    say "production-сборки нет — собираю (2-3 минуты)"
    ( cd "$WEB" && npx nuxt build >"$RUN_DIR/build.log" 2>&1 ) || die "сборка упала: $RUN_DIR/build.log"
  fi
  ( cd "$WEB" && KINOVECTOR_MODE=local NITRO_HOST=0.0.0.0 NITRO_PORT="$PORT" node .output/server/index.mjs >"$RUN_DIR/web.log" 2>&1 & echo $! >"$PID_SRV" )
  for _ in $(seq 1 60); do curl -s -o /dev/null -m 2 "http://127.0.0.1:$PORT/" && break; sleep 0.5; done
fi

node "$ROOT/scripts/seed-demo.mjs" 2>/dev/null | tail -1 || true

URL="http://$GUEST_IP:$PORT"
clear
say "┌──────────────────────────────────────────────┐"
say "│  Киновектор — демо для зрителей              │"
printf "│  сеть:  %-36s│\n" "$SSID"
printf "│  пароль:%-36s│\n" "$PASS"
printf "│  адрес: %-36s│\n" "$URL"
say "└──────────────────────────────────────────────┘"
qrencode -t ANSIUTF8 -m 1 "$URL" 2>/dev/null || true
say ""
if [[ "${KEEP_INTERNET:-0}" -eq 1 ]]; then
  say "Интернет на ноутбуке: сохранён"
else
  say "Интернет на ноутбуке: отключён (точка доступа заняла карту)"
fi
say "Стоп: bash scripts/hotspot.sh --stop"
while true; do sleep 30; done
