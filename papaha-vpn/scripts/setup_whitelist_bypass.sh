#!/usr/bin/env bash
# Setup whitelist-bypass headless creator on PAPAHA VPS (213.108.20.151 or abroad).
# Requires: curl, unzip. Run as root.
#
# Usage:
#   curl -fsSL .../setup_whitelist_bypass.sh | bash
#   # then copy cookies.json from WhitelistBypass Creator app
#   systemctl enable --now papaha-wb-creator@1
#
# One creator instance = one active join link. Scale with @1 @2 @3 ...

set -euo pipefail

WB_VERSION="${WB_VERSION:-v0.3.6}"
INSTALL_DIR="${INSTALL_DIR:-/opt/whitelist-bypass}"
COOKIES="${COOKIES:-/etc/papaha/cookies.json}"

mkdir -p "$INSTALL_DIR" /etc/papaha /var/run/whitelist-bypass

if [[ ! -f "$INSTALL_DIR/headless-vk-creator" ]]; then
  tmp=$(mktemp -d)
  curl -fsSL "https://github.com/kulikov0/whitelist-bypass/releases/download/${WB_VERSION}/whitelist-bypass-cli-linux-x64.zip" -o "$tmp/wb.zip"
  unzip -q "$tmp/wb.zip" -d "$tmp"
  install -m 755 "$tmp/headless-vk-creator" "$INSTALL_DIR/"
  install -m 755 "$tmp/headless-wbstream-creator" "$INSTALL_DIR/" 2>/dev/null || true
  rm -rf "$tmp"
fi

cat > /etc/systemd/system/papaha-wb-creator@.service <<EOF
[Unit]
Description=PAPAHA whitelist-bypass creator %i
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=${INSTALL_DIR}/headless-vk-creator \\
  --cookies ${COOKIES} \\
  --write-file /var/run/whitelist-bypass/call-%i.txt \\
  --resources moderate
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/papaha-wb-link-refresh.service <<'EOF'
[Unit]
Description=Push whitelist-bypass join links into PAPAHA pool
After=papaha-wb-creator@.service

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /root/papaha-vpn/papaha-vpn/scripts/whitelist_link_refresh.py
EOF

cat > /etc/systemd/system/papaha-wb-link-refresh.timer <<'EOF'
[Unit]
Description=Refresh whitelist-bypass link pool every 2 min

[Timer]
OnBootSec=30
OnUnitActiveSec=120

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
echo "Installed to $INSTALL_DIR"
echo "1. Place VK cookies at $COOKIES (export from WhitelistBypass Creator)"
echo "2. systemctl enable --now papaha-wb-creator@1"
echo "3. systemctl enable --now papaha-wb-link-refresh.timer"
echo "4. Set BYPASS_PLATFORM=vk in papaha-vpn config (or wb for WB Stream)"
