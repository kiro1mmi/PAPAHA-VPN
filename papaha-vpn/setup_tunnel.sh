#!/bin/bash

# Скрипт установки и настройки Cloudflare Tunnel для Free Kassa webhook

set -e

echo "🚀 Настройка Cloudflare Tunnel для Free Kassa webhook..."

# Проверка наличия cloudflared
if ! command -v cloudflared &> /dev/null; then
    echo "📥 Установка cloudflared..."
    
    # Определяем архитектуру
    ARCH=$(uname -m)
    if [ "$ARCH" = "x86_64" ]; then
        ARCH="amd64"
    elif [ "$ARCH" = "aarch64" ]; then
        ARCH="arm64"
    fi
    
    # Скачиваем cloudflared
    wget -q https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$ARCH -O /usr/local/bin/cloudflared
    chmod +x /usr/local/bin/cloudflared
    
    echo "✅ cloudflared установлен"
else
    echo "✅ cloudflared уже установлен"
fi

# Создаем systemd service
echo "📝 Создание systemd service..."

cat > /etc/systemd/system/cloudflared-webhook.service << 'EOF'
[Unit]
Description=Cloudflare Tunnel for Free Kassa Webhook
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/root/papaha-vpn/papaha-vpn
ExecStart=/usr/local/bin/cloudflared tunnel --url http://localhost:5001 --no-autoupdate
Restart=always
RestartSec=10
StandardOutput=append:/var/log/cloudflared-webhook.log
StandardError=append:/var/log/cloudflared-webhook.log

[Install]
WantedBy=multi-user.target
EOF

# Перезагружаем systemd
systemctl daemon-reload

# Включаем автозапуск
systemctl enable cloudflared-webhook

echo "✅ Systemd service создан"

# Запускаем туннель
echo "🚀 Запуск туннеля..."
systemctl start cloudflared-webhook

# Ждем пока туннель запустится
echo "⏳ Ожидание запуска туннеля..."
sleep 5

# Получаем URL туннеля из логов
TUNNEL_URL=$(journalctl -u cloudflared-webhook -n 50 --no-pager | grep -oP 'https://[a-z0-9-]+\.trycloudflare\.com' | head -1)

if [ -z "$TUNNEL_URL" ]; then
    echo "⚠️  Не удалось получить URL туннеля из логов"
    echo "Проверьте логи: journalctl -u cloudflared-webhook -f"
    exit 1
fi

# Сохраняем URL в файл
echo "$TUNNEL_URL" > tunnel_url.txt

echo ""
echo "✅ Cloudflare Tunnel настроен!"
echo ""
echo "📋 Информация:"
echo "   Локальный порт: 5001"
echo "   Публичный URL: $TUNNEL_URL"
echo "   Webhook URL: $TUNNEL_URL/freekassa/webhook"
echo ""
echo "📝 Настройте в Free Kassa:"
echo "   1. Зайдите в настройки магазина"
echo "   2. Укажите Notification URL: $TUNNEL_URL/freekassa/webhook"
echo "   3. Укажите Success URL: $TUNNEL_URL/freekassa/success"
echo "   4. Укажите Fail URL: $TUNNEL_URL/freekassa/fail"
echo ""
echo "🔍 Проверка статуса:"
echo "   systemctl status cloudflared-webhook"
echo ""
echo "📊 Просмотр логов:"
echo "   journalctl -u cloudflared-webhook -f"
echo ""
