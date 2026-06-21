#!/bin/bash

# Скрипт запуска всех сервисов PapahaVPN

set -e

echo "🚀 Запуск PapahaVPN сервисов..."

# Переходим в директорию проекта
cd "$(dirname "$0")"

# Создаем директорию для логов если не существует
mkdir -p logs

# Функция для проверки запущен ли процесс
is_running() {
    pgrep -f "$1" > /dev/null 2>&1
}

# 1. Запуск Cloudflare Tunnel
echo "📡 Запуск Cloudflare Tunnel..."
if systemctl is-active --quiet cloudflared-webhook; then
    echo "✅ Cloudflare Tunnel уже запущен"
else
    systemctl start cloudflared-webhook
    echo "✅ Cloudflare Tunnel запущен"
fi

# Ждем пока туннель запустится
sleep 3

# Получаем URL туннеля
TUNNEL_URL=$(journalctl -u cloudflared-webhook -n 50 --no-pager | grep -oP 'https://[a-z0-9-]+\.trycloudflare\.com' | head -1)
if [ -n "$TUNNEL_URL" ]; then
    echo "   Webhook URL: $TUNNEL_URL/freekassa/webhook"
    echo "$TUNNEL_URL" > tunnel_url.txt
fi

# 2. Запуск Free Kassa Webhook Server
echo "💳 Запуск Free Kassa Webhook Server..."
if is_running "freekassa_webhook.py"; then
    echo "✅ Webhook server уже запущен"
else
    nohup python3 freekassa_webhook.py > logs/webhook.log 2>&1 &
    echo $! > logs/webhook.pid
    echo "✅ Webhook server запущен (PID: $(cat logs/webhook.pid))"
fi

# 3. Запуск Telegram Bot
echo "🤖 Запуск Telegram Bot..."
if is_running "bot/main.py"; then
    echo "✅ Telegram Bot уже запущен"
else
    PYTHONPATH=/root/papaha-vpn/papaha-vpn nohup venv/bin/python3 bot/main.py > logs/bot.log 2>&1 &
    echo $! > logs/bot.pid
    echo "✅ Telegram Bot запущен (PID: $(cat logs/bot.pid))"
fi

echo ""
echo "✅ Все сервисы запущены!"
echo ""
echo "📊 Статус сервисов:"
echo "   Cloudflare Tunnel: systemctl status cloudflared-webhook"
echo "   Webhook Server: tail -f logs/webhook.log"
echo "   Telegram Bot: tail -f logs/bot.log"
echo ""
echo "🛑 Остановка сервисов:"
echo "   ./stop_all.sh"
echo ""
