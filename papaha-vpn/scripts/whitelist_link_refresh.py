"""Push active whitelist-bypass join links from creator write-files into ultra_vk_links pool.

Requires headless-vk-creator running with --write-file /var/run/whitelist-bypass/call-N.txt
"""
from __future__ import annotations

import glob
import os
import sqlite3
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from utils.config import load_config  # noqa: E402

LINK_GLOB = os.environ.get(
    'WB_LINK_GLOB', '/var/run/whitelist-bypass/call-*.txt'
)


def main() -> int:
    config = load_config()
    db_path = config.get('DB_PATH', os.path.join(ROOT, 'data', 'papaha.db'))
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ultra_vk_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            link TEXT UNIQUE,
            active INTEGER DEFAULT 1,
            fail_count INTEGER DEFAULT 0,
            last_used TEXT,
            created_at TEXT
        )
        """
    )
    now = datetime.utcnow().isoformat()
    added = 0
    for path in sorted(glob.glob(LINK_GLOB)):
        try:
            with open(path, encoding='utf-8') as f:
                link = f.read().strip()
        except OSError:
            continue
        if not link or len(link) < 10:
            continue
        cur = conn.execute(
            'INSERT OR IGNORE INTO ultra_vk_links (link, active, created_at) VALUES (?, 1, ?)',
            (link, now),
        )
        if cur.rowcount:
            added += 1
    conn.commit()
    conn.close()
    print(f'whitelist_link_refresh: added {added} link(s)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
