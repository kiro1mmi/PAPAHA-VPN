# PAPAHA VPN — AGENTS

Краткая точка входа для ИИ-агентов. Полный план: [AI_AGENTS_AUTOMATION.txt](./AI_AGENTS_AUTOMATION.txt)

## Структура
| Путь | Назначение |
|------|------------|
| `PAPAHA-VPN-APP/papaha_vpn_app/` | Flutter VPN-клиент (APK) |
| `papaha-vpn/` | Flask API, Telegram-бот, Marzban |
| `.github/workflows/` | CI: android-build, backend-check, health-check |
| `papaha-vpn/scripts/watchdog.sh` | Self-heal на VPS (cron 5 мин) |
| `.cursor/rules/papaha-automation.mdc` | Правила для Cursor Agent |

## Безопасность
- Секреты только в env / `.env.local` (gitignored)
- Не коммитить `_*.py` с паролями

## Быстрые команды
```bash
# Lint Flutter
cd PAPAHA-VPN-APP/papaha_vpn_app && flutter analyze

# Lint Python
cd papaha-vpn && ruff check bot webapp services

# Deploy watchdog (локально)
python scripts/deploy_watchdog.py
```

## Production
- API: https://papaha.site:8443/api/app/version
- VPS: 147.45.43.252 (`papaha-flask`, `papaha-bot`)
