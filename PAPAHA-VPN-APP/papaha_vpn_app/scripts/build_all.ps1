# Сборка APK + iOS ZIP + GitHub deploy v2.12.2
$ErrorActionPreference = "Stop"
$root = "C:\Users\_MGK_\Desktop\PAPAHAVPN1\PAPAHA-VPN-APP\papaha_vpn_app"
Set-Location $root

flutter pub get
flutter build apk --release

$apkSrc = Join-Path $root "build\app\outputs\flutter-apk\app-release.apk"
$apkDst = Join-Path $env:USERPROFILE "Desktop\PAPAHA-VPN.apk"
Copy-Item -Force $apkSrc $apkDst
Write-Host "APK: $apkDst"

$zipOut = Join-Path $env:USERPROFILE "Desktop\PAPAHA-VPN-iOS.zip"
if (Test-Path $zipOut) { Remove-Item $zipOut -Force }

$staging = Join-Path $env:TEMP "papaha-ios-pack"
if (Test-Path $staging) { Remove-Item $staging -Recurse -Force }
New-Item -ItemType Directory -Path $staging | Out-Null

$exclude = @('build', '.dart_tool', '.gradle', 'android\.gradle', 'android\app\build')
robocopy $root $staging /E /XD build .dart_tool .gradle /XF *.apk /NFL /NDL /NJH /NJS /nc /ns /np | Out-Null

Compress-Archive -Path (Join-Path $staging '*') -DestinationPath $zipOut -Force
Remove-Item $staging -Recurse -Force
Write-Host "iOS ZIP: $zipOut"
