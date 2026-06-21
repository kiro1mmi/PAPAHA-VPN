#!/usr/bin/env python3
"""
Проверка реальной работоспособности PAPAHA VPN (инфраструктура + API).

Запуск:
  python papaha-vpn/scripts/vpn_health_check.py

Код выхода: 0 — всё OK, 1 — есть проблемы.
Можно повесить на cron или вызывать из Telegram-бота (/vpn_health).
"""
from __future__ import annotations

import json
import socket
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

API_URL = "https://papaha.site:8443/api/app/version"
ULTRA_URL = "https://papaha.site:8443/api/app/ultra-config"
TURN_HOST = "213.108.20.151"
TURN_PORT = 56000
FLASK_HOST = "147.45.43.252"
FLASK_PORT = 5000


def check_http(url: str, method: str = "GET", body: bytes | None = None) -> tuple[bool, str]:
    try:
        req = urllib.request.Request(url, data=body, method=method)
        if body:
            req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=12) as r:
            return r.status == 200, f"HTTP {r.status}"
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}"
    except Exception as e:
        return False, str(e)


def check_tcp(host: str, port: int, timeout: float = 5.0) -> tuple[bool, str]:
    try:
        sw = datetime.now()
        s = socket.create_connection((host, port), timeout=timeout)
        s.close()
        ms = int((datetime.now() - sw).total_seconds() * 1000)
        return True, f"{ms}ms"
    except Exception as e:
        return False, str(e)


def main() -> int:
    lines: list[str] = []
    ok_all = True

    def row(name: str, ok: bool, detail: str) -> None:
        nonlocal ok_all
        if not ok:
            ok_all = False
        mark = "OK" if ok else "FAIL"
        lines.append(f"[{mark}] {name}: {detail}")

    row("API version", *check_http(API_URL))

    ultra_body = json.dumps({"device_id": "health-check-probe"}).encode()
    ok_ultra, det_ultra = check_http(ULTRA_URL, method="POST", body=ultra_body)
    row("ULTRA config API", ok_ultra, det_ultra)

    row("TURN server TCP", *check_tcp(TURN_HOST, TURN_PORT))
    row("Flask direct", *check_tcp(FLASK_HOST, FLASK_PORT))

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    print(f"=== PAPAHA VPN health {ts} ===")
    print("\n".join(lines))
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
