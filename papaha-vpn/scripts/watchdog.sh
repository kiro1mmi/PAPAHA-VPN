#!/usr/bin/env bash
# PAPAHA VPN — watchdog: single-instance guard + auto-restart
# Install: scripts/install-watchdog-cron.sh
set -euo pipefail

BASE="${PAPAHA_BASE:-/root/papaha-vpn/papaha-vpn}"
LOG_DIR="${PAPAHA_LOG_DIR:-/var/log/papaha-watchdog}"
STATE_DIR="${PAPAHA_STATE_DIR:-/var/lib/papaha-watchdog}"
ENV_FILE="${PAPAHA_WATCHDOG_ENV:-/etc/papaha-watchdog.env}"
FLASK_PORT="${PAPAHA_FLASK_PORT:-5000}"
FAIL_THRESHOLD="${PAPAHA_FAIL_THRESHOLD:-3}"

mkdir -p "$LOG_DIR" "$STATE_DIR"
LOG_FILE="$LOG_DIR/watchdog.log"
FAIL_FILE="$STATE_DIR/fail_count"
TS="$(date '+%Y-%m-%d %H:%M:%S')"

log() { echo "[$TS] $*" | tee -a "$LOG_FILE"; }

# Optional Telegram alert (token + chat_id in /etc/papaha-watchdog.env)
send_alert() {
  local msg="$1"
  if [ -f "$ENV_FILE" ]; then
    # shellcheck disable=SC1090
    source "$ENV_FILE"
  fi
  if [ -n "${TELEGRAM_BOT_TOKEN:-}" ] && [ -n "${TELEGRAM_ADMIN_CHAT_ID:-}" ]; then
    curl -fsS -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
      -d "chat_id=${TELEGRAM_ADMIN_CHAT_ID}" \
      --data-urlencode "text=${msg}" >/dev/null 2>&1 || true
  fi
}

count_pids() {
  local pattern="$1"
  pgrep -f "$pattern" 2>/dev/null | wc -l | tr -d ' '
}

restart_service() {
  local svc="$1"
  log "Restarting systemd service: $svc"
  systemctl restart "$svc" || log "WARN: systemctl restart $svc failed"
}

kill_extra() {
  local pattern="$1"
  local keep_systemd="${2:-true}"
  local pids
  pids=$(pgrep -f "$pattern" 2>/dev/null || true)
  [ -z "$pids" ] && return 0
  local count
  count=$(echo "$pids" | wc -l | tr -d ' ')
  if [ "$count" -le 1 ]; then
    return 0
  fi
  log "Found $count processes matching '$pattern' — cleaning duplicates"
  if [ "$keep_systemd" = "true" ]; then
    # Keep the newest PID (likely systemd child), kill the rest
    local newest
    newest=$(echo "$pids" | tail -1)
    for pid in $pids; do
      if [ "$pid" != "$newest" ]; then
        log "Killing duplicate PID $pid"
        kill -9 "$pid" 2>/dev/null || true
      fi
    done
  else
    pkill -9 -f "$pattern" 2>/dev/null || true
  fi
}

check_flask() {
  local url="http://127.0.0.1:${FLASK_PORT}/api/app/version"
  local code
  code=$(curl -fsS --connect-timeout 5 --max-time 10 -o /dev/null -w "%{http_code}" "$url" 2>/dev/null || echo "000")
  if [ "$code" = "200" ]; then
    log "Flask OK ($url -> $code)"
    return 0
  fi
  log "Flask FAIL ($url -> $code)"
  kill_extra "webapp/app.py" false
  kill_extra "flask" false
  restart_service papaha-flask
  sleep 3
  code=$(curl -fsS --connect-timeout 5 --max-time 10 -o /dev/null -w "%{http_code}" "$url" 2>/dev/null || echo "000")
  [ "$code" = "200" ]
}

check_bot() {
  local count
  count=$(count_pids "bot/main.py")
  if [ "$count" -eq 0 ]; then
    log "Bot not running — starting papaha-bot"
    restart_service papaha-bot
    sleep 4
    count=$(count_pids "bot/main.py")
    [ "$count" -ge 1 ]
  elif [ "$count" -gt 1 ]; then
    log "Bot duplicate detected ($count instances) — fixing"
    systemctl stop papaha-bot 2>/dev/null || true
    sleep 2
    pkill -9 -f "bot/main.py" 2>/dev/null || true
    sleep 2
    restart_service papaha-bot
    sleep 4
    count=$(count_pids "bot/main.py")
    [ "$count" -eq 1 ]
  else
    log "Bot OK (1 instance)"
    return 0
  fi
}

check_marzban() {
  if command -v docker >/dev/null 2>&1; then
    if docker ps --format '{{.Names}}' 2>/dev/null | grep -qi marzban; then
      log "Marzban container OK"
      return 0
    fi
    log "Marzban container not running — attempting docker compose up"
    if [ -d /opt/marzban ] && [ -f /opt/marzban/docker-compose.yml ]; then
      (cd /opt/marzban && docker compose up -d) 2>>"$LOG_FILE" || true
    fi
  fi
  return 0
}

FAILED=0
check_flask || FAILED=1
check_bot || FAILED=1
check_marzban || true

if [ "$FAILED" -eq 0 ]; then
  echo 0 > "$FAIL_FILE"
  exit 0
fi

PREV=$(cat "$FAIL_FILE" 2>/dev/null || echo 0)
NEXT=$((PREV + 1))
echo "$NEXT" > "$FAIL_FILE"
log "Watchdog failure streak: $NEXT/$FAIL_THRESHOLD"

if [ "$NEXT" -ge "$FAIL_THRESHOLD" ]; then
  send_alert "⚠️ PAPAHA watchdog: $NEXT failures in a row on $(hostname). Check Flask/Bot on VPS."
  echo 0 > "$FAIL_FILE"
fi

exit 1
