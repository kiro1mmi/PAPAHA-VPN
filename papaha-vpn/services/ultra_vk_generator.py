"""Авто-генерация VK-ссылок на звонки для ULTRA (VK TURN).

VK-ссылка вида https://vk.com/call/join/... создаётся методом VK API
messages.startCall (или calls.start), который возвращает join_link.
Для этого нужен access-токен VK-аккаунта с правами на звонки.

Токен берётся из config.VK_ACCESS_TOKEN. Если он пуст — генерация
пропускается, ULTRA в приложении откатывается на прямой VLESS.
"""

import logging
import urllib.parse
import urllib.request
import json
from datetime import datetime

logger = logging.getLogger(__name__)

VK_API = 'https://api.vk.com/method/'


def _vk_call(method, token, version, **params):
    params.update({'access_token': token, 'v': version})
    url = VK_API + method + '?' + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={'User-Agent': 'PapahaVPN/1.0'})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode())


def generate_link(token, version='5.199'):
    """Создаёт один VK-звонок и возвращает join_link или None."""
    if not token:
        return None
    for method in ('messages.startCall', 'calls.start'):
        try:
            data = _vk_call(method, token, version)
        except Exception as e:
            logger.warning(f"ultra_vk_generator: {method} request failed: {e}")
            continue
        if 'error' in data:
            err = data['error']
            logger.warning(
                f"ultra_vk_generator: {method} error "
                f"{err.get('error_code')}: {err.get('error_msg')}"
            )
            continue
        resp = data.get('response') or {}
        link = resp.get('join_link') or resp.get('joinLink')
        if link:
            return link
    return None


def ensure_pool(conn, token, target=5, version='5.199'):
    """Доводит пул активных VK-ссылок до target штук.

    Возвращает кол-во добавленных ссылок.
    """
    if not token:
        return 0
    active = conn.execute(
        "SELECT COUNT(*) AS c FROM ultra_vk_links WHERE active = 1 AND fail_count < 5"
    ).fetchone()
    have = active['c'] if active else 0
    need = max(0, int(target) - int(have))
    added = 0
    now = datetime.utcnow().isoformat()
    for _ in range(need):
        link = generate_link(token, version)
        if not link:
            break
        cur = conn.execute(
            "INSERT OR IGNORE INTO ultra_vk_links (link, active, fail_count, created_at) "
            "VALUES (?, 1, 0, ?)",
            (link, now),
        )
        if cur.rowcount:
            added += 1
    if added:
        conn.commit()
        logger.info(f"ultra_vk_generator: added {added} VK link(s) to pool")
    return added
