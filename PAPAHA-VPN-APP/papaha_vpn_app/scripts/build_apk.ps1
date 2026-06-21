# Сборка Android APK → PAHA-VPN.apk на рабочий стол
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

flutter pub get
flutter build apk --release

$src = Join-Path $root "build\app\outputs\flutter-apk\app-release.apk"
$dst = Join-Path $env:USERPROFILE "Desktop\PAPAHA-VPN.apk"
Copy-Item -Force $src $dst
Write-Host "OK: $dst"
