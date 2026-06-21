# PAPAHA VPN — подготовка к App Store (iOS)

## Что уже есть в проекте

- `ios/PacketTunnel/` — Network Extension (VPN-туннель)
- `ios/Runner/Runner.entitlements` — `com.apple.developer.networking.vpn.api`
- `flutter_v2ray_plus` — VLESS/Reality через Packet Tunnel
- На iOS **нет** VK TURN / ULTRA (это только Android) — для App Store это плюс

## Оплата — как на Android (без IAP)

На iPhone **тот же поток**, что и на Android:

1. Профиль → **Пополнить баланс**
2. Выбор тарифа (1 / 3 / 6 месяцев)
3. Открывается **Safari** → оплата **ЮKassa** (карта, СБП)
4. После оплаты пользователь возвращается в приложение → **баланс обновляется автоматически**

In-App Purchase (IAP) **не используется**.

### Тексты для App Store Connect (Review Notes)

```
Тестовый device_id создаётся при первом запуске.
Для проверки VPN: пополните баланс через «Профиль → Пополнить» —
откроется Safari с ЮKassa (как на Android). После оплаты вернитесь в приложение.

Оплата — на сайте papaha.site / ЮKassa, не через Apple IAP.
Приложение — клиент для существующей подписки PAPAHA VPN.
```

### Риск модерации

Apple может запросить IAP. Если отклонят — варианты: апелляция (multiplatform service) или добавить IAP позже только для iOS.

## Что видит пользователь на iPhone

- Подключение по VLESS (как обычный VPN)
- Маршрутизация RU-трафика напрямую (geoip/geosite)
- Баланс, профиль, обновления
- Без слова ULTRA, без обхода блокировок в UI

## Перед загрузкой в App Store Connect

1. **Apple Developer Account** ($99/год) — у вас на этой неделе
2. **Mac с Xcode 15+** — сборка iOS только на macOS:
   ```bash
   cd PAPAHA-VPN-APP/papaha_vpn_app
   flutter pub get
   cd ios && pod install && cd ..
   flutter build ipa --release
   ```
3. **Bundle ID** — единый для App и PacketTunnel Extension
4. **App Groups** — `group.com.papaha.vpn` (уже в entitlements)
5. **Privacy Nutrition Labels** — указать: Device ID, диагностика сети, без трекинга
6. **Описание для ревью** (Review Notes):
   - «VPN-приложение для защищённого доступа к интернету по подписке»
   - Тестовый аккаунт с балансом для ревьюера
   - Не упоминать VK TURN, обход блокировок, ULTRA

## Тексты в App Store (безопасные формулировки)

- **Название:** PAPAHA VPN
- **Подзаголовок:** Защищённое VPN-подключение
- **Описание:** Шифрование трафика, выбор сервера, семейный доступ. Не для незаконной деятельности.
- **Категория:** Utilities

## Что НЕ писать (отклонят)

- «Обход блокировок», «доступ к заблокированным сайтам»
- VK, TURN, прокси через звонки
- ULTRA, stealth, anti-censorship

## Функциональность vs Android

| Функция | Android | iOS App Store |
|---------|---------|---------------|
| VLESS VPN | ✓ | ✓ |
| Авто-выбор сервера | ✓ | ✓ |
| Split tunnel (приложения) | ✓ | ✗ (огранение iOS) |
| Quick Settings tile | ✓ | ✗ |
| VK TURN / ULTRA | ✓ (скрыто) | ✗ |

## Сборка на Windows

Полный `.ipa` **нельзя** собрать на Windows. Здесь можно только:

```bash
flutter analyze
flutter build ios --no-codesign   # проверка компиляции, если есть Mac remote
```

Для релиза: Mac / GitHub Actions `macos-latest` + сертификаты Apple.

## GitHub Actions (опционально)

Workflow `ios-build.yml` уже в репозитории — после push настроить secrets:

- `APPLE_CERTIFICATE`
- `APPLE_CERTIFICATE_PASSWORD`
- `APPLE_PROVISIONING_PROFILE`

## Чеклист перед Submit

- [ ] Иконки 1024×1024 без прозрачности
- [ ] Скриншоты iPhone 6.7" и 5.5"
- [ ] Политика конфиденциальности URL на сайте
- [ ] In-App Purchase / подписка — если есть, настроить в Connect
- [ ] `NSCameraUsageDescription` — только если QR реально используется
- [ ] VPN permission — пользователь видит системный диалог Apple (норма)

## Версия для iOS

Синхронизировать с `pubspec.yaml` — сейчас **2.12.5+23**.
