# PAPAHA VPN — сборка iOS (на Mac)

## Что в архиве

Готовый Flutter-проект с папкой `ios/` (Packet Tunnel, entitlements, Podfile).

## Требования

- Mac с macOS 13+
- Xcode 15+
- Flutter 3.x stable
- Apple Developer Account ($99/год)
- CocoaPods: `sudo gem install cocoapods`

## Шаги

```bash
cd papaha_vpn_app
flutter pub get
cd ios && pod install && cd ..
open ios/Runner.xcworkspace
```

В Xcode:
1. Team → ваш Apple Developer
2. Bundle ID: `com.papaha.vpn` (заменить `com.example.papahaVpn`)
3. Signing для **Runner** и **PacketTunnel**
4. Capabilities: Network Extensions → Packet Tunnel, App Groups `group.com.papaha.vpn`

```bash
flutter build ipa --release
```

Файл `.ipa` → загрузить в **Transporter** или App Store Connect.

## App Store

См. `IOS_APPSTORE.md` — тексты, чеклист, что не писать в описании.

## Важно

- С Windows `.ipa` **не собрать** — только Mac или CI (GitHub Actions macos).
- На iOS нет VK TURN — только VLESS через Network Extension.
- Оплата через сайт возможна, но Apple может запросить IAP.

## Версия

2.12.2+20
