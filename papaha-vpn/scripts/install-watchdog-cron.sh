#!/usr/bin/env bash
# Install papaha watchdog cron (every 5 min) + optional systemd timer
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
WATCHDOG="$SCRIPT_DIR/watchdog.sh"
CRON_FILE="/etc/cron.d/papaha-watchdog"

if [ "$(id -u)" -ne 0 ]; then
  echo "Run as root: sudo $0"
  exit 1
fi

chmod +x "$WATCHDOG"
mkdir -p /var/log/papaha-watchdog /var/lib/papaha-watchdog

cat > "$CRON_FILE" <<EOF
# PAPAHA VPN watchdog — auto-heal Flask/Bot/Marzban
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/sbin:/bin:/usr/sbin:/usr/bin
*/5 * * * * root $WATCHDOG >> /var/log/papaha-watchdog/cron.log 2>&1
EOF
chmod 644 "$CRON_FILE"

# Optional env template for Telegram alerts (edit with real values)
if [ ! -f /etc/papaha-watchdog.env ]; then
  cat > /etc/papaha-watchdog.env <<'EOF'
# Telegram alerts on repeated watchdog failures (optional)
# TELEGRAM_BOT_TOKEN=
# TELEGRAM_ADMIN_CHAT_ID=
EOF
  chmod 600 /etc/papaha-watchdog.env
fi

echo "Installed cron: $CRON_FILE"
echo "Logs: /var/log/papaha-watchdog/"
echo "Optional alerts: edit /etc/papaha-watchdog.env"
crontab -l 2>/dev/null | grep -q papaha-watchdog || true
echo "Done. Test manually: $WATCHDOG"
