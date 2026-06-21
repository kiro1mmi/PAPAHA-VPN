#!/bin/bash

# Скрипт остановки всех сервисов PapahaVPN

echo "🛑 Остановка PapahaVPN сервисов..."

# Переходим в директорию проекта
cd "$(dirname "$0")"

# 1. Остановка Telegram Bot
if [ -f logs/bot.pid ]; then
    PID=$(cat logs/bot.pid)
    if kill -0 $PID 2>/dev/null; then
        kill $PID
        echo "✅ Telegram Bot остановлен"
    fi
    rm logs/bot.pid
fi

# 2. Остановка Webhook Server
if [ -f logs/webhook.pid ]; then
    PID=$(cat logs/webhook.pid)
    if kill -0 $PID 2>/dev/null; then
        kill $PID
        echo "✅ Webhook Server остановлен"
    fi
    rm logs/webhook.pid
fi

# 3. Остановка Cloudflare Tunnel
if systemctl is-active --quiet cloudflared-webhook; then
    systemctl stop cloudflared-webhook
    echo "✅ Cloudflare Tunnel остановлен"
fi

echo ""
echo "✅ Все сервисы остановлены"
echo ""
