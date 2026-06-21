#!/usr/bin/env python3
"""Пополняет пул VK-ссылок для ULTRA. Запускается по cron каждые ~3 минуты.

Использует config.VK_ACCESS_TOKEN. Если токен пуст — тихо выходит.

Пример cron (на VPS, путь к проекту /root/papaha-vpn/papaha-vpn):
    */3 * * * * cd /root/papaha-vpn/papaha-vpn && /usr/bin/python3 scripts/ultra_link_refresh.py >> /var/log/ultra_link_refresh.log 2>&1
"""

import os
import sys
import sqlite3

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.config import config  # noqa: E402
from services.ultra_vk_generator import ensure_pool  # noqa: E402


def _ensure_table(conn):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ultra_vk_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            link TEXT UNIQUE NOT NULL,
            active INTEGER DEFAULT 1,
            fail_count INTEGER DEFAULT 0,
            last_used TEXT,
            created_at TEXT
        )
        """
    )
    conn.commit()


def main():
    token = config.get('VK_ACCESS_TOKEN', '')
    if not token:
        print('VK_ACCESS_TOKEN пуст — авто-генерация выключена.')
        return 0

    db_path = config.get('DATABASE_PATH', 'papaha_vpn.db')
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        _ensure_table(conn)
        added = ensure_pool(
            conn,
            token,
            target=int(config.get('ULTRA_POOL_TARGET', 5)),
            version=config.get('VK_API_VERSION', '5.199'),
        )
        print(f'Добавлено ссылок: {added}')
    finally:
        conn.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
