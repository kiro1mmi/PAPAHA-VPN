"""
Flask Web Server для Mini App
"""
from flask import Flask, jsonify, request, render_template
from flask_cors import CORS
import requests
import json
from datetime import datetime
from utils.config import config
from utils.logger import logger
from database.manager import DatabaseManager
from database.repositories.user import UserRepository
from database.repositories.device import DeviceRepository
from database.repositories.payment import PaymentRepository

app = Flask(__name__)
CORS(app)  # Разрешаем CORS для Telegram Web App

# Инициализация БД
db_manager = DatabaseManager(config['DATABASE_PATH'])
user_repo = UserRepository(db_manager)
device_repo = DeviceRepository(db_manager)
payment_repo = PaymentRepository(db_manager)

# ── Создаём Flutter-таблицы если их ещё нет (миграция) ──────────────────────
def _ensure_app_tables():
    try:
        conn = db_manager.get_connection()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS app_users (
                device_id TEXT PRIMARY KEY,
                short_id TEXT,
                balance REAL DEFAULT 0.0,
                is_active INTEGER DEFAULT 0,
                created_at TEXT,
                last_charge_date TEXT
            );
            CREATE TABLE IF NOT EXISTS app_devices (
                device_id TEXT PRIMARY KEY,
                marzban_username TEXT,
                vless_key TEXT,
                xhttp_key TEXT,
                lte1_key TEXT,
                lte2_key TEXT,
                youtube_key TEXT,
                hysteria2_key TEXT,
                subscription_url TEXT
            );
            CREATE TABLE IF NOT EXISTS app_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                balance_paid REAL DEFAULT 0.0,
                tariff TEXT,
                yukassa_id TEXT,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS app_used_promocodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                code TEXT NOT NULL,
                used_at TEXT,
                UNIQUE(device_id, code)
            );
            CREATE TABLE IF NOT EXISTS app_family (
                owner_device_id TEXT NOT NULL,
                member_device_id TEXT NOT NULL,
                joined_at TEXT,
                UNIQUE(owner_device_id, member_device_id)
            );
            CREATE TABLE IF NOT EXISTS app_tv_devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_device_id TEXT NOT NULL,
                tv_code TEXT,
                joined_at TEXT
            );
            CREATE TABLE IF NOT EXISTS ultra_vk_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                link TEXT NOT NULL UNIQUE,
                active INTEGER DEFAULT 1,
                fail_count INTEGER DEFAULT 0,
                last_used TEXT,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS ultra_wg_peers (
                device_id TEXT PRIMARY KEY,
                private_key TEXT NOT NULL,
                public_key TEXT NOT NULL,
                client_ip TEXT NOT NULL,
                created_at TEXT
            );
        """)
        conn.commit()
        conn.close()
        logger.info("App tables ensured")
    except Exception as e:
        logger.error(f"Failed to ensure app tables: {e}")

_ensure_app_tables()
# ─────────────────────────────────────────────────────────────────────────────

# Marzban API credentials
MARZBAN_API_URL = config['MARZBAN_API_URL']
MARZBAN_USERNAME = config['MARZBAN_USERNAME']
MARZBAN_PASSWORD = config['MARZBAN_PASSWORD']

# ── Реферальная программа ─────────────────────────────────────────────────────
REF_PERCENT = 0.20                       # 20% с каждой оплаты приглашённого
REF_BOT_USERNAME = "papaha_vpn_bot"
REF_ADMIN_KEY = "PAPAHAadmin2026key"     # ключ для админ-панели рефералов
MIN_PAYOUT = 100.0
REF_WELCOME_BONUS = 50.0                 # бонус приглашённому при первой оплате (если пришёл по рефералке)


def _ensure_referral():
    """Схема реферальной программы (идемпотентно)."""
    try:
        conn = db_manager.get_connection()
        for ddl in [
            "ALTER TABLE users ADD COLUMN referred_by INTEGER",
            "ALTER TABLE users ADD COLUMN referral_activated INTEGER DEFAULT 0",
        ]:
            try:
                conn.execute(ddl)
            except Exception:
                pass  # колонка уже есть
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS referral_earnings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referrer_id INTEGER NOT NULL,
                referral_id INTEGER NOT NULL,
                amount_paid REAL DEFAULT 0,
                reward REAL DEFAULT 0,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS payout_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER NOT NULL,
                amount REAL DEFAULT 0,
                status TEXT DEFAULT 'pending',
                created_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_ref_earn_referrer ON referral_earnings(referrer_id);
        """)
        conn.commit()
        conn.close()
        logger.info("Referral schema ensured")
    except Exception as e:
        logger.error(f"ensure referral: {e}")


_ensure_referral()


def _numeric_short_id(device_id):
    """Единый числовой ID (9 цифр), стабильно выводится из device_id."""
    import hashlib
    h = int(hashlib.sha1((device_id or '').encode()).hexdigest(), 16)
    return str(h % 1000000000).zfill(9)


def _bot_send(chat_id, text):
    """Сообщение пользователю через основного бота (best-effort)."""
    try:
        requests.post(
            f"https://api.telegram.org/bot{config['TELEGRAM_BOT_TOKEN']}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
            timeout=10,
        )
    except Exception as e:
        logger.error(f"bot_send {chat_id}: {e}")


def _credit_referral(payer_telegram_id, amount):
    """Начисляем рефереру 20% от оплаты приглашённого пользователя."""
    try:
        conn = db_manager.get_connection()
        row = conn.execute(
            "SELECT referred_by FROM users WHERE telegram_id = ?", (payer_telegram_id,)
        ).fetchone()
        ref_by = row["referred_by"] if row and row["referred_by"] else None
        if not ref_by or int(ref_by) == int(payer_telegram_id):
            conn.close()
            return
        reward = round(float(amount) * REF_PERCENT, 2)
        conn.execute("UPDATE users SET balance = balance + ? WHERE telegram_id = ?", (reward, ref_by))
        conn.execute(
            "INSERT INTO referral_earnings (referrer_id, referral_id, amount_paid, reward, created_at) VALUES (?,?,?,?,?)",
            (ref_by, payer_telegram_id, float(amount), reward, datetime.now().isoformat()),
        )
        conn.commit()
        conn.close()
        _bot_send(
            ref_by,
            f"💰 <b>Реферальное начисление</b>\n\nВаш приглашённый пополнил баланс на {float(amount):.2f}₽.\n"
            f"Вам начислено <b>+{reward:.2f}₽</b> (20%).",
        )
        logger.info(f"Referral reward {reward} to {ref_by} from {payer_telegram_id}")
    except Exception as e:
        logger.error(f"credit_referral: {e}")


# ── Реферальная программа ПРИЛОЖЕНИЙ (отдельная экосистема, по device_id) ──────
def _ensure_app_referral():
    """Схема реферальной программы для приложений (идемпотентно)."""
    try:
        conn = db_manager.get_connection()
        for ddl in [
            "ALTER TABLE app_users ADD COLUMN referred_by TEXT",
            "ALTER TABLE app_users ADD COLUMN referral_activated INTEGER DEFAULT 0",
            "ALTER TABLE app_users ADD COLUMN referral_bonus_given INTEGER DEFAULT 0",
        ]:
            try:
                conn.execute(ddl)
            except Exception:
                pass  # колонка уже есть
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS app_referral_earnings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referrer_device TEXT NOT NULL,
                referral_device TEXT NOT NULL,
                amount_paid REAL DEFAULT 0,
                reward REAL DEFAULT 0,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS app_payout_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                short_id TEXT,
                amount REAL DEFAULT 0,
                status TEXT DEFAULT 'pending',
                created_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_app_ref_earn ON app_referral_earnings(referrer_device);
        """)
        conn.commit()
        conn.close()
        logger.info("App referral schema ensured")
    except Exception as e:
        logger.error(f"ensure app referral: {e}")


def _credit_app_referral(payer_device_id, amount):
    """Начисляем рефереру приложения 20% от оплаты приглашённого + приветственный
    бонус самому приглашённому при его первой оплате."""
    try:
        conn = db_manager.get_connection()
        row = conn.execute(
            "SELECT referred_by, referral_bonus_given FROM app_users WHERE device_id = ?", (payer_device_id,)
        ).fetchone()
        ref_by = row["referred_by"] if row and row["referred_by"] else None
        bonus_given = bool(row["referral_bonus_given"]) if row and row["referral_bonus_given"] else False
        if not ref_by or ref_by == payer_device_id:
            conn.close()
            return
        # реферер существует?
        ref_user = conn.execute(
            "SELECT device_id FROM app_users WHERE device_id = ?", (ref_by,)
        ).fetchone()
        if not ref_user:
            conn.close()
            return
        reward = round(float(amount) * REF_PERCENT, 2)
        conn.execute("UPDATE app_users SET balance = balance + ? WHERE device_id = ?", (reward, ref_by))
        conn.execute(
            "INSERT INTO app_referral_earnings (referrer_device, referral_device, amount_paid, reward, created_at) VALUES (?,?,?,?,?)",
            (ref_by, payer_device_id, float(amount), reward, datetime.now().isoformat()),
        )
        # Приветственный бонус приглашённому при ПЕРВОЙ оплате
        if not bonus_given and REF_WELCOME_BONUS > 0:
            conn.execute(
                "UPDATE app_users SET balance = balance + ?, referral_bonus_given = 1 WHERE device_id = ?",
                (REF_WELCOME_BONUS, payer_device_id),
            )
            logger.info(f"App referral welcome bonus {REF_WELCOME_BONUS} to {payer_device_id}")
        conn.commit()
        conn.close()
        logger.info(f"App referral reward {reward} to {ref_by} from {payer_device_id}")
    except Exception as e:
        logger.error(f"credit_app_referral: {e}")


_ensure_app_referral()


# Marzban token cache
_marzban_token = None


def get_marzban_token():
    """Получение токена доступа к Marzban API"""
    global _marzban_token
    
    if _marzban_token:
        return _marzban_token
    
    try:
        response = requests.post(
            f"{MARZBAN_API_URL}/api/admin/token",
            data={
                'username': MARZBAN_USERNAME,
                'password': MARZBAN_PASSWORD
            },
            timeout=10
        )
        response.raise_for_status()
        data = response.json()
        _marzban_token = data['access_token']
        logger.info("Marzban token obtained successfully")
        return _marzban_token
    except Exception as e:
        logger.error(f"Failed to get Marzban token: {e}")
        raise Exception(f"Marzban authentication failed: {str(e)}")


def marzban_request(method, endpoint, data=None):
    """
    Синхронный запрос к Marzban API
    
    Args:
        method: HTTP метод (GET, POST, PUT, DELETE)
        endpoint: API endpoint
        data: Данные для отправки
        
    Returns:
        dict: Ответ от API
    """
    token = get_marzban_token()
    url = f"{MARZBAN_API_URL}{endpoint}"
    headers = {
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json'
    }
    
    try:
        if method == 'GET':
            response = requests.get(url, headers=headers, timeout=10)
        elif method == 'POST':
            response = requests.post(url, headers=headers, json=data, timeout=10)
        elif method == 'PUT':
            response = requests.put(url, headers=headers, json=data, timeout=10)
        elif method == 'DELETE':
            response = requests.delete(url, headers=headers, timeout=10)
        else:
            raise ValueError(f"Unsupported method: {method}")
        
        # Если 401, сбрасываем токен и пробуем еще раз
        if response.status_code == 401:
            global _marzban_token
            _marzban_token = None
            token = get_marzban_token()
            headers['Authorization'] = f'Bearer {token}'
            
            if method == 'GET':
                response = requests.get(url, headers=headers, timeout=10)
            elif method == 'POST':
                response = requests.post(url, headers=headers, json=data, timeout=10)
            elif method == 'PUT':
                response = requests.put(url, headers=headers, json=data, timeout=10)
            elif method == 'DELETE':
                response = requests.delete(url, headers=headers, timeout=10)
        
        response.raise_for_status()
        return response.json() if response.text else {}
        
    except requests.exceptions.RequestException as e:
        logger.error(f"Marzban API request failed: {e}")
        raise Exception(f"Marzban API error: {str(e)}")


@app.route('/api/config', methods=['GET'])
def get_config():
    """Получение конфигурации для фронтенда"""
    return jsonify({
        'api_url': request.host_url.rstrip('/')
    })


@app.route('/')
def index():
    """Главная страница Mini App"""
    # Проверка что запрос идет из Telegram WebApp
    user_agent = request.headers.get('User-Agent', '')
    referer = request.headers.get('Referer', '')
    
    # Разрешаем доступ только из Telegram или для тестирования
    if 'Telegram' not in user_agent and 'web.telegram.org' not in referer:
        return '''
        <html>
        <head><title>PapahaVPN</title></head>
        <body style="font-family: Arial; text-align: center; padding: 50px;">
            <h1>🏔 PapahaVPN</h1>
            <p>Этот сервис доступен только через Telegram Mini App</p>
            <p>Откройте бота: <a href="https://t.me/YOUR_BOT_USERNAME">@YOUR_BOT_USERNAME</a></p>
        </body>
        </html>
        ''', 403
    
    return render_template('index.html')


@app.route('/api/user/<int:telegram_id>', methods=['GET'])
def get_user(telegram_id):
    """
    Получение данных пользователя
    Автоматическая регистрация при первом запросе
    """
    try:
        # Проверка существования пользователя
        user = user_repo.get_user(telegram_id)
        
        # Проверка на админа
        is_admin = telegram_id in config['ADMIN_IDS']
        
        if not user:
            # Автоматическая регистрация
            username = request.args.get('username', '')
            first_name = request.args.get('first_name', 'User')
            
            marzban_username = f"papaha_{telegram_id}"
            
            # Создание пользователя в БД с начальным балансом
            initial_balance = 9999.0 if is_admin else 0.0
            user_repo.create_user(telegram_id, username, first_name, marzban_username)
            
            # Устанавливаем баланс для админа
            if is_admin:
                user_repo.update_balance(telegram_id, initial_balance)
            
            # Получаем созданного пользователя
            user = user_repo.get_user(telegram_id)
        else:
            # Для админа всегда устанавливаем баланс 9999
            if is_admin and user['balance'] != 9999.0:
                user_repo.update_balance(telegram_id, 9999.0)
                user = user_repo.get_user(telegram_id)
        
        # Получение устройств
        devices = device_repo.get_user_devices(telegram_id)
        
        # Определяем максимальное количество устройств
        max_devices = 5 if is_admin else 3
        
        # Добавление ключей доступа к устройствам и удаление префикса "VLESS:"
        for device in devices:
            if device.get('vless_key'):
                # Убираем префикс "VLESS:" если есть
                clean_key = device['vless_key'].replace('VLESS:', '').strip()
                device['vless_key'] = clean_key
                device['access_key'] = clean_key
            else:
                device['access_key'] = f"vless://test-key-{device['id']}"
            
            # Убираем префикс "VLESS:" из LTE ключа если есть
            if device.get('lte_key'):
                device['lte_key'] = device['lte_key'].replace('VLESS:', '').strip()
        
        return jsonify({
            'user': user,
            'devices': devices,
            'max_devices': max_devices
        })
        
    except Exception as e:
        logger.error(f"Error in get_user: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/device', methods=['POST'])
def create_device():
    """Создание нового устройства"""
    try:
        data = request.json
        telegram_id = data.get('telegram_id')
        device_name = data.get('device_name')
        username = data.get('username', '')  # Получаем username из запроса
        
        if not telegram_id or not device_name:
            return jsonify({'error': 'Missing required fields'}), 400
        
        # Проверка пользователя
        user = user_repo.get_user(telegram_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        # Проверка баланса
        if user['balance'] <= 0:
            return jsonify({'error': 'Insufficient balance. Please top up your account first.'}), 400
        
        # Проверка лимита устройств
        device_count = device_repo.count_user_devices(telegram_id)
        is_admin = telegram_id in config['ADMIN_IDS']
        max_devices = 5 if is_admin else 3
        
        if device_count >= max_devices:
            return jsonify({'error': f'Device limit reached: {max_devices}'}), 400
        
        # Генерация уникального имени пользователя в Marzban
        import time
        import re as _re
        timestamp = int(time.time())

        # Marzban требует имя из [a-zA-Z0-9_], максимум 32 символа.
        # Очищаем username от недопустимых символов (точки, дефисы, кириллица и т.п.).
        clean_username = ''
        if username and username.strip():
            clean_username = _re.sub(r'[^a-zA-Z0-9]', '', username.strip().lstrip('@'))
            # Ограничиваем длину, чтобы итоговое имя влезло в 32 символа
            clean_username = clean_username[:12]

        if clean_username:
            marzban_username = f"papaha_{clean_username}_{timestamp}"
        else:
            marzban_username = f"papaha_{telegram_id}_{timestamp}"
        # Финальная страховка: только разрешённые символы и лимит 32
        marzban_username = _re.sub(r'[^a-zA-Z0-9_]', '', marzban_username)[:32]

        logger.info(f"Creating device with marzban_username: {marzban_username}")
        
        # Создание устройства в Marzban с VLESS протоколом
        try:
            # Получаем список всех VLESS инбаундов
            inbounds_data = marzban_request('GET', '/api/inbounds')
            all_vless_tags = [i["tag"] for i in inbounds_data.get("vless", [])]
            logger.info(f"Available VLESS inbounds: {all_vless_tags}")
            
            marzban_payload = {
                "username": marzban_username,
                "proxies": {
                    "vless": {
                        "flow": ""  # flow пустой — Marzban сам применяет vision к TCP Reality
                    }
                },
                "inbounds": {"vless": all_vless_tags},  # Добавляем ВСЕ инбаунды
                "expire": 0,
                "data_limit": 0,
                "data_limit_reset_strategy": "no_reset",
                "status": "active",
                "note": "",
                "on_hold_timeout": "2023-11-03T20:30:00",
                "on_hold_expire_duration": 0
            }
            
            marzban_data = marzban_request('POST', '/api/user', marzban_payload)
            
            # Получаем subscription токен
            subscription_url = marzban_data.get('subscription_url', '')
            subscription_token = subscription_url.split('/')[-1] if subscription_url else None
            
            # Парсим ключи из links - Marzban возвращает массив ключей
            links = marzban_data.get('links', [])
            
            # Ищем ключи по названию инбаунда (в конце ключа после #)
            vless_reality_key = None   # PAPAHA VPN (Reality)
            vless_xhttp_key = None     # PAPAHA VPN (XHTTP)
            lte1_key = None            # PAPAHA-VPN (LTE#1)
            lte2_key = None            # PAPAHA-VPN (LTE#2)
            youtube_key = None         # PAPAHA-VPN (YouTube без рекламы)
            
            for link in links:
                if not link.startswith('vless://'):
                    continue
                # Получаем название из фрагмента (#...)
                name = ''
                if '#' in link:
                    import urllib.parse
                    name = urllib.parse.unquote(link.split('#', 1)[1]).lower()
                
                if 'lte#1' in name or 'lte #1' in name or 'lte1' in name:
                    lte1_key = link
                elif 'lte#2' in name or 'lte #2' in name or 'lte2' in name:
                    lte2_key = link
                elif 'youtube' in name or 'ютуб' in name or 'smartstream' in name:
                    youtube_key = link
                elif 'xhttp' in name or 'xhttp' in link.lower() or 'splithttp' in link.lower():
                    vless_xhttp_key = link
                elif 'reality' in link.lower() or 'type=tcp' in link.lower():
                    vless_reality_key = link
                else:
                    if not vless_reality_key:
                        vless_reality_key = link
                    elif not vless_xhttp_key:
                        vless_xhttp_key = link
            
            logger.info(f"Device keys: reality={bool(vless_reality_key)} xhttp={bool(vless_xhttp_key)} lte1={bool(lte1_key)} lte2={bool(lte2_key)} yt={bool(youtube_key)}")
            
        except Exception as e:
            logger.error(f"Failed to create device in Marzban: {e}")
            return jsonify({'error': 'Failed to create device in VPN system'}), 500
        
        
        # Формируем subscription URL через sub2.papaha.site (Cloudflare Flexible SSL)
        if subscription_token:
            subscription_link = f"https://sub2.papaha.site/sub/{subscription_token}"
        else:
            subscription_link = None
        
        # Логируем для отладки
        logger.info(f"Subscription URL formed: '{subscription_link}' (length: {len(subscription_link) if subscription_link else 0})")
        if subscription_link:
            logger.info(f"Subscription token: '{subscription_token}' (length: {len(subscription_token)})")
            logger.info(f"Has trailing/leading spaces: {subscription_link != subscription_link.strip()}")
        
        # Создание устройства в БД
        device_id = device_repo.create_device(telegram_id, device_name, marzban_username)
        
        # Сохраняем ключи и subscription в БД
        device_repo.update_device_keys(
            device_id,
            vless_key=vless_reality_key,
            lte_key=vless_xhttp_key,  # Используем поле lte_key для xHTTP ключа
            subscription_url=subscription_link
        )
        
        # Убираем префикс "VLESS:" из ключей перед отправкой
        clean_reality_key = vless_reality_key.replace('VLESS:', '').strip() if vless_reality_key else None
        clean_xhttp_key = vless_xhttp_key.replace('VLESS:', '').strip() if vless_xhttp_key else None
        
        return jsonify({
            'id': device_id,
            'device_name': device_name,
            'vless_key': clean_reality_key,
            'lte_key': clean_xhttp_key,
            'subscription_url': subscription_link,
            'marzban_username': marzban_username
        })
        
    except Exception as e:
        logger.error(f"Error in create_device: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/device/<int:device_id>', methods=['DELETE'])
def delete_device(device_id):
    """Удаление устройства"""
    try:
        logger.info(f"Deleting device {device_id}")
        
        # Удаляем устройство и получаем marzban_username
        marzban_username = device_repo.delete_device(device_id)
        
        if marzban_username:
            # Удаляем пользователя из Marzban
            try:
                marzban_request('DELETE', f"/api/user/{marzban_username}")
                logger.info(f"Device deleted from Marzban: {marzban_username}")
            except Exception as e:
                logger.error(f"Failed to delete device from Marzban: {e}")
                # Продолжаем, так как устройство уже удалено из БД
            
            return jsonify({'success': True})
        else:
            logger.error(f"Device {device_id} not found")
            return jsonify({'error': 'Device not found'}), 404
        
    except Exception as e:
        logger.error(f"Error in delete_device: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/tariffs', methods=['GET'])
def get_tariffs():
    """Получение списка тарифов"""
    tariffs = [
        {
            'name': '1 месяц',
            'period_days': 30,
            'amount': 149.0,
            'description': '30 дней VPN'
        },
        {
            'name': '3 месяца',
            'period_days': 90,
            'amount': 399.0,
            'description': '90 дней VPN (скидка 10%)'
        },
        {
            'name': '6 месяцев',
            'period_days': 180,
            'amount': 749.0,
            'description': '180 дней VPN (скидка 15%)'
        }
    ]
    
    return jsonify(tariffs)


@app.route('/api/payment/notify', methods=['POST'])
def notify_payment():
    """Уведомление о платеже (отправка админу при открытии Tribute)"""
    try:
        data = request.json
        telegram_id = data.get('telegram_id')
        
        if not telegram_id:
            return jsonify({'error': 'Missing telegram_id'}), 400
        
        # Получение данных пользователя
        user = user_repo.get_user(telegram_id)
        
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        # Создание записи о платеже со статусом pending
        payment_id = payment_repo.create_payment(
            telegram_id=telegram_id,
            amount=0.0,  # Сумма будет указана админом
            tariff='Ожидает подтверждения',
            status='pending'
        )
        
        # Отправка уведомления админу через бота
        try:
            import asyncio
            import threading
            from aiogram import Bot
            from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
            
            # Формируем username для отображения
            display_name = user['first_name']
            username_tag = f"@{user['username']}" if user['username'] else "нет username"
            
            # Формируем сообщение для админа
            admin_message = (
                f"💳 <b>Новый запрос на пополнение!</b>\n\n"
                f"👤 Пользователь: {display_name}\n"
                f"📱 Username: {username_tag}\n"
                f"🆔 Telegram ID: <code>{telegram_id}</code>\n"
                f"📅 Время: {datetime.now().strftime('%d.%m.%Y %H:%M')}\n\n"
                f"Пользователь открыл Tribute для оплаты.\n"
                f"Подтвердите платеж и укажите сумму."
            )
            
            # Создаем клавиатуру с кнопками
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(text='✅ Подтвердить', callback_data=f'payment_confirm_{payment_id}'),
                    InlineKeyboardButton(text='❌ Отказать', callback_data=f'payment_reject_{payment_id}')
                ]
            ])
            
            # Функция для отправки уведомления в отдельном потоке
            def send_notification():
                try:
                    # Создаем новый event loop для этого потока
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
                    
                    # Создаем отдельный экземпляр бота для этого потока
                    notification_bot = Bot(token=config['TELEGRAM_BOT_TOKEN'])
                    
                    # Отправляем уведомление всем админам
                    for admin_id in config['ADMIN_IDS']:
                        try:
                            loop.run_until_complete(
                                notification_bot.send_message(admin_id, admin_message, reply_markup=keyboard, parse_mode='HTML')
                            )
                            logger.info(f"Notification sent to admin {admin_id}")
                        except Exception as e:
                            logger.error(f"Failed to send notification to admin {admin_id}: {e}")
                    
                    # Закрываем сессию бота
                    loop.run_until_complete(notification_bot.session.close())
                    
                except Exception as e:
                    logger.error(f"Error in notification thread: {e}")
                finally:
                    try:
                        loop.close()
                    except:
                        pass
            
            # Запускаем отправку в отдельном потоке
            thread = threading.Thread(target=send_notification, daemon=True)
            thread.start()
            
        except Exception as e:
            logger.error(f"Error sending admin notification: {e}")
        
        # Логируем успешное создание платежа
        logger.info(f"Payment notification created: payment_id={payment_id}, telegram_id={telegram_id}")
        
        # Возвращаем успех
        return jsonify({
            'success': True, 
            'payment_id': payment_id,
            'message': 'Уведомление отправлено администратору'
        })
        
    except Exception as e:
        logger.error(f"Error in notify_payment: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/payment/create-invoice', methods=['POST'])
def create_invoice():
    """Создание invoice для оплаты через ЮКассу"""
    try:
        data = request.json
        telegram_id = data.get('telegram_id')
        amount = data.get('amount')
        tariff_name = data.get('tariff_name', 'Пополнение баланса')
        
        if not telegram_id or not amount:
            return jsonify({'error': 'Missing required fields'}), 400
        
        # Проверка пользователя
        user = user_repo.get_user(telegram_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        # Создаем invoice через Bot API
        import asyncio
        import threading
        from aiogram import Bot
        from aiogram.types import LabeledPrice
        
        invoice_url = None
        error_message = None
        
        def create_invoice_sync():
            nonlocal invoice_url, error_message
            try:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                
                bot = Bot(token=config['TELEGRAM_BOT_TOKEN'])
                
                # Создаем invoice
                prices = [LabeledPrice(label=tariff_name, amount=int(amount * 100))]  # В копейках
                
                invoice_link = loop.run_until_complete(
                    bot.create_invoice_link(
                        title="Пополнение PAPAHA VPN",
                        description=f"{tariff_name} - {amount}₽",
                        payload=f"papaha_{telegram_id}_{tariff_name}",
                        provider_token=config['YUKASSA_PROVIDER_TOKEN'],
                        currency='RUB',
                        prices=prices,
                        need_name=False,
                        need_phone_number=False,
                        need_email=False,
                        need_shipping_address=False,
                        is_flexible=False
                    )
                )
                
                invoice_url = invoice_link
                loop.run_until_complete(bot.session.close())
                
            except Exception as e:
                logger.error(f"Error creating invoice: {e}")
                error_message = str(e)
            finally:
                try:
                    loop.close()
                except:
                    pass
        
        # Запускаем в отдельном потоке
        thread = threading.Thread(target=create_invoice_sync)
        thread.start()
        thread.join(timeout=10)  # Ждем максимум 10 секунд
        
        if error_message:
            return jsonify({'error': error_message}), 500
        
        if not invoice_url:
            return jsonify({'error': 'Failed to create invoice'}), 500
        
        logger.info(f"Invoice created for user {telegram_id}, amount: {amount}₽")
        
        return jsonify({
            'success': True,
            'invoice_url': invoice_url
        })
        
    except Exception as e:
        logger.error(f"Error in create_invoice: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/yukassa/create-payment', methods=['POST'])
def create_yukassa_payment():
    """Создание платежа через API ЮКассы"""
    try:
        import requests
        import uuid
        
        data = request.json
        telegram_id = data.get('telegram_id')
        amount = data.get('amount')
        tariff_name = data.get('tariff_name', 'Пополнение баланса')
        
        if not telegram_id or not amount:
            return jsonify({'error': 'Missing required fields'}), 400
        
        # Проверка пользователя
        user = user_repo.get_user(telegram_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        # Создаем платеж через API ЮКассы
        idempotence_key = str(uuid.uuid4())
        
        payment_data = {
            'amount': {
                'value': f'{amount:.2f}',
                'currency': 'RUB'
            },
            'confirmation': {
                'type': 'redirect',
                'return_url': config['MINI_APP_URL']
            },
            'capture': True,
            'description': f'PAPAHA VPN - {tariff_name}',
            'metadata': {
                'telegram_id': str(telegram_id),
                'tariff_name': tariff_name
            }
        }
        
        headers = {
            'Idempotence-Key': idempotence_key,
            'Content-Type': 'application/json'
        }
        
        auth = (config['YUKASSA_SHOP_ID'], config['YUKASSA_SECRET_KEY'])
        
        response = requests.post(
            'https://api.yookassa.ru/v3/payments',
            json=payment_data,
            headers=headers,
            auth=auth,
            timeout=10
        )
        
        if not response.ok:
            logger.error(f"ЮКасса API error: {response.status_code} - {response.text}")
            return jsonify({'error': 'Failed to create payment'}), 500
        
        payment_response = response.json()
        payment_id = payment_response.get('id')
        payment_url = payment_response.get('confirmation', {}).get('confirmation_url')
        
        if not payment_url:
            return jsonify({'error': 'Payment URL not received'}), 500
        
        logger.info(f"Payment created: id={payment_id}, telegram_id={telegram_id}, amount={amount}₽")
        
        # Создаем запись о платеже со статусом pending
        payment_repo.create_payment(
            telegram_id=telegram_id,
            amount=amount,
            tariff=f'ЮКасса {tariff_name}',
            status='pending'
        )
        
        return jsonify({
            'success': True,
            'payment_id': payment_id,
            'payment_url': payment_url
        })
        
    except Exception as e:
        logger.error(f"Error in create_yukassa_payment: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/yukassa/webhook', methods=['POST'])
def yukassa_webhook():
    """Webhook для обработки уведомлений от ЮКассы"""
    try:
        import hashlib
        import hmac
        import json as json_module
        
        # Получаем данные из POST запроса
        event_json = request.get_data(as_text=True)
        event_data = request.json
        
        logger.info(f"ЮКасса webhook received: {event_data.get('event')}")
        
        # Проверка подписи (если настроена в ЮКассе)
        # Получаем IP адрес отправителя
        ip_address = request.headers.get('X-Forwarded-For', request.remote_addr)
        logger.info(f"Request from IP: {ip_address}")
        
        # Обрабатываем только успешные платежи
        if event_data.get('event') != 'payment.succeeded':
            logger.info(f"Ignoring event: {event_data.get('event')}")
            return jsonify({'status': 'ok'}), 200
        
        # Получаем данные платежа
        payment_object = event_data.get('object', {})
        payment_id = payment_object.get('id')
        amount_value = float(payment_object.get('amount', {}).get('value', 0))
        description = payment_object.get('description', '')
        metadata = payment_object.get('metadata', {})
        
        logger.info(f"Payment succeeded: id={payment_id}, amount={amount_value}₽")
        
        # Извлекаем telegram_id из metadata или description
        telegram_id = metadata.get('telegram_id')
        
        # ── Flutter App платёж ────────────────────────────────────────────────
        if metadata.get('source') == 'flutter_app':
            device_id = metadata.get('device_id', '').strip()
            if device_id:
                conn = db_manager.get_connection()
                try:
                    conn.execute(
                        "UPDATE app_users SET balance = balance + ? WHERE device_id = ?",
                        (amount_value, device_id)
                    )
                    conn.execute(
                        "INSERT INTO app_payments (device_id, balance_paid, tariff, yukassa_id, created_at) VALUES (?, ?, ?, ?, ?)",
                        (device_id, amount_value, metadata.get('tariff_name', ''), payment_id, datetime.now().isoformat())
                    )
                    conn.commit()
                    logger.info(f"Flutter app payment: device_id={device_id}, amount={amount_value}")

                    # Реферальное начисление пригласившему (20%)
                    try:
                        _credit_app_referral(device_id, amount_value)
                    except Exception as _re:
                        logger.error(f"app referral credit (webhook) failed: {_re}")

                    # Сразу создаём VPN-ключи если их ещё нет
                    vpn = _get_app_vpn_keys(conn, device_id)
                    if not vpn.get('marzban_username'):
                        try:
                            marzban_username = f"app_{device_id[-12:]}_{int(_time.time())}"
                            inbounds_data = marzban_request('GET', '/api/inbounds')
                            all_vless_tags = [i["tag"] for i in inbounds_data.get("vless", [])]
                            marzban_data = marzban_request('POST', '/api/user', {
                                "username": marzban_username,
                                "proxies": {"vless": {"flow": ""}},
                                "inbounds": {"vless": all_vless_tags},
                                "expire": 0, "data_limit": 0,
                                "data_limit_reset_strategy": "no_reset",
                                "status": "active",
                            })
                            links = marzban_data.get('links', [])
                            all_vless = [l for l in links if l.startswith('vless://')]
                            import urllib.parse as _up
                            vless_key = xhttp_key = lte1_key = lte2_key = youtube_key = None
                            for lnk in all_vless:
                                name = _up.unquote(lnk.split('#',1)[1]).lower() if '#' in lnk else ''
                                if 'lte#1' in name or 'lte1' in name: lte1_key = lnk
                                elif 'lte#2' in name or 'lte2' in name: lte2_key = lnk
                                elif 'youtube' in name or 'smartstream' in name: youtube_key = lnk
                                elif 'xhttp' in name or 'splithttp' in name or 'xhttp' in lnk.lower(): xhttp_key = lnk
                                elif not vless_key: vless_key = lnk
                            sub_url = marzban_data.get('subscription_url', '')
                            sub_token = sub_url.split('/')[-1] if sub_url else None
                            subscription_url = f"https://sub2.papaha.site/sub/{sub_token}" if sub_token else None
                            conn.execute(
                                """INSERT OR REPLACE INTO app_devices
                                   (device_id, marzban_username, vless_key, xhttp_key, lte1_key, lte2_key, youtube_key, subscription_url, json.dumps(all_vless_keys if "all_vless_keys" in vars() else all_vless if "all_vless" in vars() else []))
                                   VALUES (?,?,?,?,?,?,?,?)""",
                                (device_id, marzban_username, vless_key, xhttp_key, lte1_key, lte2_key, youtube_key, subscription_url, json.dumps(all_vless_keys if "all_vless_keys" in vars() else all_vless if "all_vless" in vars() else []))
                            )
                            conn.commit()
                            logger.info(f"Payment webhook: auto-created {len(all_vless)} VPN keys for {device_id}")
                        except Exception as e:
                            logger.error(f"Payment webhook: failed to create VPN keys for {device_id}: {e}")
                finally:
                    conn.close()
            return jsonify({'status': 'ok'}), 200
        # ─────────────────────────────────────────────────────────────────────
        
        if not telegram_id:
            # Пробуем извлечь из description (если пользователь указал в комментарии)
            # Формат: "ID: 1705192896" или просто "1705192896"
            import re
            match = re.search(r'(?:ID:\s*)?(\d{7,12})', description)
            if match:
                telegram_id = int(match.group(1))
            else:
                logger.error(f"Cannot extract telegram_id from payment {payment_id}")
                return jsonify({'error': 'telegram_id not found'}), 400
        else:
            telegram_id = int(telegram_id)
        
        # Получаем пользователя
        user = user_repo.get_user(telegram_id)
        if not user:
            # Создаем пользователя если не существует
            user_repo.create_user(telegram_id, '', 'User', f'papaha_{telegram_id}')
            user = user_repo.get_user(telegram_id)
        
        # Пополняем баланс
        old_balance = user['balance']
        user_repo.increase_balance(telegram_id, amount_value)
        new_balance = old_balance + amount_value
        
        # Активируем пользователя если был деактивирован
        if not user['is_active']:
            user_repo.activate_user(telegram_id)

        # Реферальное начисление пригласившему (20%)
        try:
            _credit_referral(telegram_id, amount_value)
        except Exception as e:
            logger.error(f"referral credit (webhook) failed: {e}")

        # Создаем запись о платеже
        payment_repo.create_payment(
            telegram_id=telegram_id,
            amount=amount_value,
            tariff=f'ЮКасса #{payment_id}',
            status='confirmed'
        )
        
        # Отправляем уведомление пользователю
        try:
            import asyncio
            import threading
            from aiogram import Bot
            
            def send_notification():
                try:
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
                    
                    # Бот для уведомления пользователя
                    user_bot = Bot(token=config['TELEGRAM_BOT_TOKEN'])
                    
                    message = (
                        f"✅ <b>Баланс пополнен!</b>\n\n"
                        f"💰 Сумма: {amount_value:.2f}₽\n"
                        f"📊 Новый баланс: {new_balance:.2f}₽\n"
                        f"📅 Хватит на {int(new_balance / 4.97)} дней\n\n"
                        f"Теперь вы можете добавлять устройства и пользоваться VPN!"
                    )
                    
                    loop.run_until_complete(
                        user_bot.send_message(telegram_id, message, parse_mode='HTML')
                    )
                    loop.run_until_complete(user_bot.session.close())
                    
                    # Бот для уведомления админа
                    admin_bot = Bot(token=config['ADMIN_BOT_TOKEN'])
                    
                    for admin_id in config['ADMIN_IDS']:
                        admin_message = (
                            f"💰 <b>Новое пополнение</b>\n\n"
                            f"👤 Пользователь: {telegram_id}\n"
                            f"💵 Сумма: {amount_value:.2f}₽\n"
                            f"📊 Новый баланс: {new_balance:.2f}₽\n"
                            f"🆔 Платеж: {payment_id}"
                        )
                        try:
                            loop.run_until_complete(
                                admin_bot.send_message(admin_id, admin_message, parse_mode='HTML')
                            )
                        except:
                            pass
                    
                    loop.run_until_complete(admin_bot.session.close())
                    logger.info(f"Payment notification sent to user {telegram_id}")
                    
                except Exception as e:
                    logger.error(f"Error sending notification: {e}")
                finally:
                    try:
                        loop.close()
                    except:
                        pass
            
            thread = threading.Thread(target=send_notification, daemon=True)
            thread.start()
            
        except Exception as e:
            logger.error(f"Error creating notification thread: {e}")
        
        logger.info(f"Payment processed: telegram_id={telegram_id}, amount={amount_value}, new_balance={new_balance}")
        
        return jsonify({'status': 'ok'}), 200
        
    except Exception as e:
        logger.error(f"Error in yukassa_webhook: {e}")
        return jsonify({'error': str(e)}), 500
def freekassa_webhook():
    """Webhook для обработки платежей от Free Kassa"""
    try:
        import hashlib
        
        # Получаем данные из POST запроса
        merchant_id = request.form.get('MERCHANT_ID')
        amount = request.form.get('AMOUNT')
        intid = request.form.get('intid')
        merchant_order_id = request.form.get('MERCHANT_ORDER_ID')
        p_email = request.form.get('P_EMAIL', '')
        p_phone = request.form.get('P_PHONE', '')
        cur_id = request.form.get('CUR_ID')
        sign = request.form.get('SIGN')
        
        logger.info(f"Free Kassa webhook received: merchant_id={merchant_id}, amount={amount}, order_id={merchant_order_id}")
        
        # Проверка подписи
        sign_string = f"{merchant_id}:{amount}:{config['FREEKASSA_SECRET_KEY_2']}:{merchant_order_id}"
        expected_sign = hashlib.md5(sign_string.encode()).hexdigest()
        
        if sign != expected_sign:
            logger.error(f"Invalid signature: expected={expected_sign}, got={sign}")
            return 'BAD SIGN', 400
        
        # merchant_order_id содержит telegram_id
        telegram_id = int(merchant_order_id)
        amount_float = float(amount)
        
        # Получаем пользователя
        user = user_repo.get_user(telegram_id)
        if not user:
            logger.error(f"User not found: {telegram_id}")
            return 'USER NOT FOUND', 404
        
        # Пополняем баланс
        old_balance = user['balance']
        user_repo.increase_balance(telegram_id, amount_float)
        new_balance = old_balance + amount_float
        
        # Активируем пользователя если был деактивирован
        if not user['is_active']:
            user_repo.activate_user(telegram_id)
        
        # Создаем запись о платеже
        payment_repo.create_payment(
            telegram_id=telegram_id,
            amount=amount_float,
            tariff=f'Free Kassa #{intid}',
            status='confirmed'
        )
        
        # Отправляем уведомление пользователю
        try:
            import asyncio
            import threading
            from aiogram import Bot
            
            def send_notification():
                try:
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
                    
                    notification_bot = Bot(token=config['TELEGRAM_BOT_TOKEN'])
                    
                    message = (
                        f"✅ <b>Баланс пополнен!</b>\n\n"
                        f"💰 Сумма: {amount_float:.2f}₽\n"
                        f"📊 Новый баланс: {new_balance:.2f}₽\n\n"
                        f"Теперь вы можете добавлять устройства и пользоваться VPN!"
                    )
                    
                    loop.run_until_complete(
                        notification_bot.send_message(telegram_id, message, parse_mode='HTML')
                    )
                    
                    loop.run_until_complete(notification_bot.session.close())
                    logger.info(f"Payment notification sent to user {telegram_id}")
                    
                except Exception as e:
                    logger.error(f"Error sending notification: {e}")
                finally:
                    try:
                        loop.close()
                    except:
                        pass
            
            thread = threading.Thread(target=send_notification, daemon=True)
            thread.start()
            
        except Exception as e:
            logger.error(f"Error creating notification thread: {e}")
        
        logger.info(f"Payment processed: telegram_id={telegram_id}, amount={amount_float}, new_balance={new_balance}")
        
        return 'YES', 200
        
    except Exception as e:
        logger.error(f"Error in freekassa_webhook: {e}")
        return 'ERROR', 500


# ═══════════════════════════════════════════════════════════════════════════════
# Flutter App API Routes
# ═══════════════════════════════════════════════════════════════════════════════

import uuid as _uuid
import time as _time


def _apply_daily_charge_app(conn, device_id):
    try:
        cursor = conn.execute(
            "SELECT balance, last_charge_date FROM app_users WHERE device_id = ?", (device_id,)
        )
        row = cursor.fetchone()
        if not row or row['balance'] <= 0:
            return
        last = row['last_charge_date']
        if last:
            from datetime import datetime as _dt
            if (_dt.now() - _dt.fromisoformat(last)).total_seconds() < 86400:
                return
        new_balance = max(0.0, row['balance'] - 4.97)
        conn.execute(
            "UPDATE app_users SET balance = ?, last_charge_date = ? WHERE device_id = ?",
            (new_balance, datetime.now().isoformat(), device_id)
        )
        conn.commit()
    except Exception as e:
        logger.error(f"App daily charge error: {e}")


def _get_app_vpn_keys(conn, device_id):
    try:
        cursor = conn.execute(
            "SELECT marzban_username, vless_key, xhttp_key, hysteria2_key, subscription_url, lte1_key, lte2_key, youtube_key, all_keys_json FROM app_devices WHERE device_id = ? LIMIT 1",
            (device_id,)
        )
        row = cursor.fetchone()
        return dict(row) if row else {}
    except Exception:
        return {}


@app.route('/api/app/user', methods=['POST'])
def app_get_or_create_user():
    try:
        # Гарантируем существование таблиц (на случай если сервер не перезапускался)
        _ensure_app_tables()

        data = request.get_json(force=True, silent=True) or {}
        device_id = data.get('device_id', '').strip()
        if not device_id:
            device_id = request.headers.get('X-Device-ID', '').strip()
        if not device_id:
            return jsonify({'error': 'Missing device_id'}), 400

        conn = db_manager.get_connection()
        try:
            cursor = conn.execute("SELECT * FROM app_users WHERE device_id = ?", (device_id,))
            user = cursor.fetchone()

            if not user:
                short_id = _numeric_short_id(device_id)
                # Пробный период: 5 бесплатных дней новым пользователям приложений
                trial_balance = round(4.97 * 5, 2)
                conn.execute(
                    "INSERT INTO app_users (device_id, short_id, balance, is_active, created_at, last_charge_date) VALUES (?, ?, ?, 1, ?, ?)",
                    (device_id, short_id, trial_balance, datetime.now().isoformat(), datetime.now().isoformat())
                )
                conn.commit()
                cursor = conn.execute("SELECT * FROM app_users WHERE device_id = ?", (device_id,))
                user = cursor.fetchone()

            # Списание баланса теперь ТОЛЬКО фоном в 00:00 МСК (services/papaha_daily_charge.py).
            # При заходе в приложение НЕ списываем.

            vpn = _get_app_vpn_keys(conn, device_id)
            all_keys = []

            if user['balance'] > 0 and not vpn.get('marzban_username'):
                # Создаём пользователя в Marzban со ВСЕМИ инбаундами
                marzban_username = f"app_{device_id[-12:]}_{int(_time.time())}"
                try:
                    inbounds_data = marzban_request('GET', '/api/inbounds')
                    all_vless_tags = [i["tag"] for i in inbounds_data.get("vless", [])]
                    logger.info(f"Available VLESS inbounds for auto-creation: {all_vless_tags}")
                    
                    marzban_payload = {
                        "username": marzban_username,
                        "proxies": {"vless": {"flow": ""}},
                        "inbounds": {"vless": all_vless_tags},
                        "expire": 0,
                        "data_limit": 0,
                        "data_limit_reset_strategy": "no_reset",
                        "status": "active",
                    }
                    marzban_data = marzban_request('POST', '/api/user', marzban_payload)

                    links = marzban_data.get('links', [])
                    logger.info(f"Marzban returned {len(links)} links for {marzban_username}")
                    
                    all_vless_keys = [link for link in links if link.startswith('vless://')]
                    all_keys = all_vless_keys
                    
                    sub_url = marzban_data.get('subscription_url', '')
                    sub_token = sub_url.split('/')[-1] if sub_url else None
                    subscription_url = f"https://sub2.papaha.site/sub/{sub_token}" if sub_token else None

                    # Разбираем ключи по типам и сохраняем все колонки
                    import urllib.parse as _urlparse_ac
                    vless_key = xhttp_key = lte1_key = lte2_key = youtube_key = None
                    for lnk in all_vless_keys:
                        name = _urlparse_ac.unquote(lnk.split('#', 1)[1]).lower() if '#' in lnk else ''
                        if 'lte#1' in name or 'lte1' in name:
                            lte1_key = lnk
                        elif 'lte#2' in name or 'lte2' in name:
                            lte2_key = lnk
                        elif 'youtube' in name or 'smartstream' in name:
                            youtube_key = lnk
                        elif 'xhttp' in name or 'splithttp' in name or 'xhttp' in lnk.lower():
                            xhttp_key = lnk
                        elif not vless_key:
                            vless_key = lnk

                    conn.execute(
                        """INSERT OR REPLACE INTO app_devices
                           (device_id, marzban_username, vless_key, xhttp_key, lte1_key, lte2_key, youtube_key, subscription_url, all_keys_json)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (device_id, marzban_username, vless_key, xhttp_key, lte1_key, lte2_key, youtube_key, subscription_url, json.dumps(all_vless_keys if "all_vless_keys" in vars() else all_vless if "all_vless" in vars() else []))
                    )
                    conn.commit()
                    logger.info(f"Auto-created {len(all_vless_keys)} VLESS keys for {device_id}")

                    vpn = _get_app_vpn_keys(conn, device_id)
                except Exception as e:
                    logger.error(f"Failed to auto-create VPN keys: {e}")
                    # Fallback: если есть ключи в БД — используем их
                    vpn = _get_app_vpn_keys(conn, device_id)
                    all_keys = [v for v in [
                        vpn.get('vless_key'), vpn.get('xhttp_key'),
                        vpn.get('lte1_key'), vpn.get('lte2_key'), vpn.get('youtube_key')
                    ] if v]

            elif user['balance'] > 0 and vpn.get('marzban_username'):
                # Ключи уже есть в БД — просто отдаём их (без запроса к Marzban)
                # Если есть all_keys_json — используем его (полный список)
                if vpn.get('all_keys_json'):
                    import json as _json_keys
                    try:
                        all_keys = _json_keys.loads(vpn['all_keys_json'])
                    except:
                        all_keys = [v for v in [
                            vpn.get('vless_key'), vpn.get('xhttp_key'),
                            vpn.get('lte1_key'), vpn.get('lte2_key'), vpn.get('youtube_key')
                        ] if v]
                else:
                    all_keys = [v for v in [
                        vpn.get('vless_key'), vpn.get('xhttp_key'),
                        vpn.get('lte1_key'), vpn.get('lte2_key'), vpn.get('youtube_key')
                    ] if v]

            # Считаем сколько друзей подключено к этому пользователю (0..3)
            try:
                _fc = conn.execute(
                    "SELECT COUNT(*) as cnt FROM app_family WHERE owner_device_id = ?",
                    (user['device_id'],)
                ).fetchone()
                family_used = _fc['cnt'] if _fc else 0
            except Exception:
                family_used = 0

            return jsonify({
                'device_id': user['device_id'],
                'short_id': user['short_id'],
                'balance': user['balance'],
                'is_active': user['balance'] > 0,
                'all_keys': all_keys,
                'subscription_url': vpn.get('subscription_url'),
                'marzban_username': vpn.get('marzban_username'),
                'family_used': family_used,
            })
        finally:
            conn.close()
    except Exception as e:
        logger.error(f"app_get_or_create_user error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/app/vpn-keys/<string:device_id>', methods=['GET'])
def app_get_vpn_keys(device_id):
    try:
        conn = db_manager.get_connection()
        try:
            cursor = conn.execute("SELECT balance FROM app_users WHERE device_id = ?", (device_id,))
            user = cursor.fetchone()
            if not user or user['balance'] <= 0:
                return jsonify({'error': 'Insufficient balance'}), 402

            vpn = _get_app_vpn_keys(conn, device_id)
            if vpn.get('vless_key'):
                return jsonify(vpn)

            # Создаём пользователя в Marzban
            marzban_username = f"app_{device_id[-12:]}_{int(_time.time())}"
            inbounds_data = marzban_request('GET', '/api/inbounds')
            all_vless_tags = [i["tag"] for i in inbounds_data.get("vless", [])]
            marzban_payload = {
                "username": marzban_username,
                "proxies": {"vless": {"flow": ""}},
                "inbounds": {"vless": all_vless_tags},
                "expire": 0,
                "data_limit": 0,
                "data_limit_reset_strategy": "no_reset",
                "status": "active",
            }
            marzban_data = marzban_request('POST', '/api/user', marzban_payload)

            links = marzban_data.get('links', [])
            vless_key = xhttp_key = hysteria2_key = None
            for link in links:
                if link.startswith('vless://'):
                    if 'reality' in link.lower() or 'type=tcp' in link.lower():
                        if not vless_key:
                            vless_key = link
                    elif 'xhttp' in link.lower() or 'splithttp' in link.lower():
                        xhttp_key = link
                    elif not vless_key:
                        vless_key = link
                elif link.startswith('hysteria2://') or link.startswith('hy2://'):
                    hysteria2_key = link

            sub_url = marzban_data.get('subscription_url', '')
            sub_token = sub_url.split('/')[-1] if sub_url else None
            subscription_url = f"https://sub2.papaha.site/sub/{sub_token}" if sub_token else None

            conn.execute(
                "INSERT OR REPLACE INTO app_devices (device_id, marzban_username, vless_key, xhttp_key, hysteria2_key, subscription_url) VALUES (?, ?, ?, ?, ?, ?)",
                (device_id, marzban_username, vless_key, xhttp_key, hysteria2_key, subscription_url)
            )
            conn.commit()

            return jsonify({
                'marzban_username': marzban_username,
                'vless_key': vless_key,
                'xhttp_key': xhttp_key,
                'hysteria2_key': hysteria2_key,
                'subscription_url': subscription_url,
            })
        finally:
            conn.close()
    except Exception as e:
        logger.error(f"app_get_vpn_keys error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/app/payment', methods=['POST'])
def app_create_payment():
    try:
        import requests as _req
        data = request.json or {}
        device_id = data.get('device_id', '').strip()
        amount = float(data.get('amount', 0))
        tariff_name = data.get('tariff_name', 'Пополнение баланса')

        if not device_id or amount <= 0:
            return jsonify({'error': 'Invalid params'}), 400

        idempotence_key = str(_uuid.uuid4())
        payment_data = {
            'amount': {'value': f'{amount:.2f}', 'currency': 'RUB'},
            'confirmation': {'type': 'redirect', 'return_url': 'https://papaha.site/app-return'},
            'capture': True,
            'description': f'PAPAHA VPN - {tariff_name}',
            'metadata': {'device_id': device_id, 'tariff_name': tariff_name, 'source': 'flutter_app', 'platform': data.get('platform', 'android')}
        }

        resp = _req.post(
            'https://api.yookassa.ru/v3/payments',
            json=payment_data,
            headers={'Idempotence-Key': idempotence_key, 'Content-Type': 'application/json'},
            auth=(config['YUKASSA_SHOP_ID'], config['YUKASSA_SECRET_KEY']),
            timeout=10
        )
        if not resp.ok:
            logger.error(f"YuKassa error: {resp.status_code} {resp.text}")
            return jsonify({'error': 'Payment creation failed'}), 500

        payment_url = resp.json().get('confirmation', {}).get('confirmation_url')
        return jsonify({'success': True, 'payment_url': payment_url})
    except Exception as e:
        logger.error(f"app_create_payment error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/app/family/join', methods=['POST'])
def app_family_join():
    try:
        data = request.json or {}
        my_device_id = data.get('device_id', '').strip()
        friend_short_id = data.get('friend_id', '').strip().upper()

        if not my_device_id or not friend_short_id:
            return jsonify({'error': 'Missing params'}), 400

        conn = db_manager.get_connection()
        try:
            cursor = conn.execute("SELECT device_id, balance FROM app_users WHERE short_id = ?", (friend_short_id,))
            owner = cursor.fetchone()
            if not owner:
                return jsonify({'error': 'ID не найден'}), 404
            if owner['balance'] <= 0:
                return jsonify({'error': 'У этого пользователя нет активной подписки'}), 400
            if owner['device_id'] == my_device_id:
                return jsonify({'error': 'Нельзя подключиться к самому себе'}), 400

            cursor = conn.execute("SELECT COUNT(*) as cnt FROM app_family WHERE owner_device_id = ?", (owner['device_id'],))
            if cursor.fetchone()['cnt'] >= 3:
                return jsonify({'error': 'Достигнут лимит устройств (3)'}), 400

            conn.execute(
                "INSERT OR IGNORE INTO app_family (owner_device_id, member_device_id, joined_at) VALUES (?, ?, ?)",
                (owner['device_id'], my_device_id, datetime.now().isoformat())
            )
            conn.commit()

            vpn = _get_app_vpn_keys(conn, owner['device_id'])
            return jsonify({'success': True, **vpn})
        finally:
            conn.close()
    except Exception as e:
        logger.error(f"family_join error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/app/tv/connect', methods=['POST'])
def app_tv_connect():
    """Подключение ТВ/ПК/MacOS по коду пользователя.

    ТВ/ПК НЕ входят в лимит из 3 друзей — ограничений нет.
    Возвращает подписку (subscription_url) и ключи владельца кода.
    """
    try:
        _ensure_app_tables()
        data = request.json or {}
        tv_code = (data.get('tv_code') or data.get('friend_id') or '').strip().upper()
        if not tv_code:
            return jsonify({'error': 'Не указан код'}), 400

        conn = db_manager.get_connection()
        try:
            cursor = conn.execute(
                "SELECT device_id, balance FROM app_users WHERE short_id = ?",
                (tv_code,)
            )
            owner = cursor.fetchone()
            if not owner:
                return jsonify({'error': 'Код не найден'}), 404
            if owner['balance'] <= 0:
                return jsonify({'error': 'Нет активной подписки'}), 400

            # Регистрируем ТВ-устройство (без лимита)
            conn.execute(
                "INSERT INTO app_tv_devices (owner_device_id, tv_code, joined_at) VALUES (?, ?, ?)",
                (owner['device_id'], tv_code, datetime.now().isoformat())
            )
            conn.commit()

            vpn = _get_app_vpn_keys(conn, owner['device_id'])
            return jsonify({'success': True, **vpn})
        finally:
            conn.close()
    except Exception as e:
        logger.error(f"tv_connect error: {e}")
        return jsonify({'error': str(e)}), 500


def _keys_for_marzban_user(marzban_username):
    """Читает VLESS-ключи из Marzban для пользователя (ТОЛЬКО чтение, GET).

    ВАЖНО: никаких PUT/изменений — чтобы не повредить аккаунты,
    созданные через TG-бот (отдельная экосистема).
    """
    try:
        marzban_data = marzban_request('GET', f'/api/user/{marzban_username}')
        links = marzban_data.get('links', [])
        return [l for l in links if l.startswith('vless://')]
    except Exception as e:
        logger.error(f"_keys_for_marzban_user error: {e}")
        return []


@app.route('/api/app/desktop/import', methods=['POST'])
def app_desktop_import():
    """Копирует баланс из стороннего ID (приложение/ТГ) на ЭТОТ ПК (device_id).

    После копирования у ПК появляется собственный баланс — ключи создаются
    автоматически на его device_id, а пополнение идёт на этот же ПК.
    """
    try:
        _ensure_app_tables()
        data = request.get_json(force=True, silent=True) or {}
        device_id = str(data.get('device_id') or '').strip()
        raw_id = str(data.get('id') or '').strip()
        if not device_id or not raw_id:
            return jsonify({'error': 'Missing params'}), 400

        rid = raw_id.upper()
        conn = db_manager.get_connection()
        try:
            # Гарантируем что ПК есть в app_users
            row = conn.execute("SELECT device_id FROM app_users WHERE device_id = ?", (device_id,)).fetchone()
            if not row:
                short_id = _numeric_short_id(device_id)
                conn.execute(
                    "INSERT INTO app_users (device_id, short_id, balance, is_active, created_at, last_charge_date) VALUES (?, ?, 0.0, 0, ?, ?)",
                    (device_id, short_id, datetime.now().isoformat(), datetime.now().isoformat())
                )
                conn.commit()

            src_balance = 0.0

            # 1) Источник — app short_id (гибко по суффиксу device_id)
            owner = conn.execute("SELECT device_id, balance FROM app_users WHERE short_id = ?", (rid,)).fetchone()
            if not owner:
                norm = ''.join(ch for ch in rid if ch.isalnum())
                for c in conn.execute("SELECT device_id, balance, short_id FROM app_users").fetchall():
                    dev_norm = ''.join(ch for ch in (c['device_id'] or '').upper() if ch.isalnum())
                    sid_norm = ''.join(ch for ch in (c['short_id'] or '').upper() if ch.isalnum())
                    if norm and ((sid_norm and sid_norm == norm) or (dev_norm and dev_norm.endswith(norm)) or (len(norm) >= 6 and norm in dev_norm)):
                        owner = c
                        break
            if owner and owner['device_id'] != device_id:
                src_balance = owner['balance'] or 0.0

            # 2) Источник — TG telegram_id
            if src_balance <= 0 and rid.isdigit():
                tg = conn.execute("SELECT balance FROM users WHERE telegram_id = ?", (int(rid),)).fetchone()
                if tg:
                    src_balance = tg['balance'] or 0.0

            if src_balance <= 0:
                return jsonify({'error': 'ID не найден или нет баланса'}), 404

            # Копируем баланс на ПК (источник не трогаем)
            conn.execute("UPDATE app_users SET balance = balance + ? WHERE device_id = ?", (src_balance, device_id))
            conn.commit()
            new_bal = conn.execute("SELECT balance FROM app_users WHERE device_id = ?", (device_id,)).fetchone()['balance']
            logger.info(f"Desktop import: {rid} -> {device_id}, +{src_balance}")
            return jsonify({'success': True, 'transferred': src_balance, 'new_balance': new_bal})
        finally:
            conn.close()
    except Exception as e:
        logger.error(f"desktop_import error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/app/desktop/login', methods=['POST'])
def app_desktop_login():
    """Вход на ПК/MacOS/ТВ по ID.

    Принимает ЛЮБОЙ ID:
      - short_id из приложения (app_users.short_id)
      - telegram_id из личного кабинета в TG боте (users.telegram_id)
    Возвращает баланс и список VLESS-ключей.
    """
    try:
        _ensure_app_tables()
        data = request.get_json(force=True, silent=True) or {}
        raw_id = str(data.get('id') or data.get('short_id') or '').strip()
        if not raw_id:
            return jsonify({'error': 'Не указан ID'}), 400

        rid = raw_id.upper()
        conn = db_manager.get_connection()
        try:
            def _app_keys(owner_row):
                vpn = _get_app_vpn_keys(conn, owner_row['device_id'])
                all_keys = []
                if vpn.get('all_keys_json'):
                    try:
                        all_keys = json.loads(vpn['all_keys_json'])
                    except Exception:
                        all_keys = []
                if not all_keys and vpn.get('marzban_username'):
                    all_keys = _keys_for_marzban_user(vpn['marzban_username'])
                return all_keys, vpn.get('subscription_url')

            # ── 1) Поиск в app_users (ID из приложения) ──
            # Сначала точное совпадение short_id, затем гибко по СУФФИКСУ device_id
            # (приложение показывает последние 10 символов, сервер хранит 8).
            owner = conn.execute(
                "SELECT device_id, balance FROM app_users WHERE short_id = ?",
                (rid,)
            ).fetchone()

            if not owner:
                # Гибкое сопоставление: убираем не-буквенно-цифровые и сравниваем суффиксы
                norm = ''.join(ch for ch in rid if ch.isalnum())
                candidates = conn.execute(
                    "SELECT device_id, balance, short_id FROM app_users"
                ).fetchall()
                for c in candidates:
                    dev_norm = ''.join(ch for ch in (c['device_id'] or '').upper() if ch.isalnum())
                    sid_norm = ''.join(ch for ch in (c['short_id'] or '').upper() if ch.isalnum())
                    if not norm:
                        break
                    matched = (
                        (sid_norm and sid_norm == norm)
                        or (dev_norm and dev_norm.endswith(norm))
                        or (sid_norm and norm.endswith(sid_norm))
                        or (len(norm) >= 6 and norm in dev_norm)
                    )
                    if matched:
                        owner = c
                        break

            if owner:
                if owner['balance'] <= 0:
                    return jsonify({'error': 'Нет активной подписки на этом ID'}), 400
                all_keys, sub = _app_keys(owner)
                return jsonify({
                    'success': True, 'source': 'app',
                    'balance': owner['balance'],
                    'all_keys': all_keys, 'subscription_url': sub,
                })

            # ── 2) Поиск в TG users (telegram_id) ──
            if rid.isdigit():
                tg_id = int(rid)
                tg_user = conn.execute(
                    "SELECT telegram_id, balance, marzban_username FROM users WHERE telegram_id = ?",
                    (tg_id,)
                ).fetchone()
                if tg_user:
                    bal = tg_user['balance']
                    if bal <= 0:
                        # Фолбэк на app_users по marzban_username
                        mz0 = tg_user['marzban_username'] or f"papaha_{tg_id}"
                        app_row = conn.execute(
                            "SELECT device_id, balance FROM app_users WHERE device_id = ?",
                            (mz0,)
                        ).fetchone()
                        if app_row and app_row['balance'] > 0:
                            all_keys, sub = _app_keys(app_row)
                            return jsonify({
                                'success': True, 'source': 'app',
                                'balance': app_row['balance'],
                                'all_keys': all_keys, 'subscription_url': sub,
                            })
                        return jsonify({'error': 'На этом TG аккаунте нет активной подписки'}), 400

                    # Ключи TG-пользователя лежат в таблице devices (по устройствам)
                    devices = conn.execute(
                        "SELECT marzban_username, vless_key, subscription_url FROM devices WHERE telegram_id = ?",
                        (tg_id,)
                    ).fetchall()

                    all_keys = []
                    sub_url = None
                    for d in devices:
                        # Берём свежие ключи из Marzban по имени устройства
                        mz_keys = _keys_for_marzban_user(d['marzban_username'])
                        if mz_keys:
                            all_keys.extend(mz_keys)
                        elif d['vless_key']:
                            all_keys.append(d['vless_key'])
                        if not sub_url and d['subscription_url']:
                            sub_url = d['subscription_url']

                    # Фолбэк: пробуем старое имя papaha_<telegram_id>
                    if not all_keys:
                        mz_keys = _keys_for_marzban_user(tg_user['marzban_username'] or f"papaha_{tg_id}")
                        all_keys.extend(mz_keys)

                    # Убираем дубликаты, сохраняя порядок
                    seen = set()
                    uniq = []
                    for k in all_keys:
                        if k not in seen:
                            seen.add(k)
                            uniq.append(k)

                    if not uniq:
                        return jsonify({'error': 'У этого TG аккаунта пока нет устройств. Создайте устройство в боте.'}), 400

                    return jsonify({
                        'success': True, 'source': 'tg',
                        'balance': bal,
                        'all_keys': uniq, 'subscription_url': sub_url,
                    })

            return jsonify({'error': 'ID не найден'}), 404
        finally:
            conn.close()
    except Exception as e:
        logger.error(f"desktop_login error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/charity/feed', methods=['GET'])
def charity_feed():
    """Лента благотворительности - только реальные платежи из app_payments"""
    try:
        conn = db_manager.get_connection()
        try:
            # Берем только реальные платежи из app_payments (Flutter app)
            cursor = conn.execute(
                """
                SELECT 
                    balance_paid * 0.20 as donated, 
                    created_at as date 
                FROM app_payments 
                WHERE balance_paid > 0
                ORDER BY created_at DESC 
                LIMIT 100
                """
            )
            rows = cursor.fetchall()
            
            feed = []
            for r in rows:
                if r['donated'] > 0:
                    # Форматируем дату
                    date_str = r['date'][:10] if r['date'] else ''
                    feed.append({
                        'amount': round(r['donated'], 2),
                        'date': date_str
                    })
            
            return jsonify(feed)
        finally:
            conn.close()
    except Exception as e:
        logger.error(f"charity_feed error: {e}")
        return jsonify([])


@app.route('/api/charity/user/<string:device_id>', methods=['GET'])
def charity_user(device_id):
    """Личный вклад пользователя в благотворительность"""
    try:
        conn = db_manager.get_connection()
        try:
            cursor = conn.execute(
                "SELECT COALESCE(SUM(balance_paid) * 0.20, 0) as total FROM app_payments WHERE device_id = ?", (device_id,)
            )
            row = cursor.fetchone()
            return jsonify({'total_donated': round(row['total'] if row else 0, 2)})
        finally:
            conn.close()
    except Exception as e:
        return jsonify({'total_donated': 0.0})


@app.route('/api/charity/stats', methods=['GET'])
def charity_stats():
    """Общая статистика благотворительности за месяц"""
    try:
        from datetime import datetime, timedelta
        conn = db_manager.get_connection()
        try:
            # За последние 30 дней
            month_ago = (datetime.now() - timedelta(days=30)).isoformat()
            
            cursor = conn.execute(
                """
                SELECT 
                    COALESCE(SUM(balance_paid) * 0.20, 0) as total_month,
                    COUNT(*) as payments_count
                FROM app_payments 
                WHERE created_at >= ? AND balance_paid > 0
                """,
                (month_ago,)
            )
            row = cursor.fetchone()
            
            # Всего за все время
            cursor_all = conn.execute(
                "SELECT COALESCE(SUM(balance_paid) * 0.20, 0) as total_all FROM app_payments WHERE balance_paid > 0"
            )
            row_all = cursor_all.fetchone()
            
            return jsonify({
                'total_month': round(row['total_month'] if row else 0, 2),
                'total_all': round(row_all['total_all'] if row_all else 0, 2),
                'payments_count': row['payments_count'] if row else 0
            })
        finally:
            conn.close()
    except Exception as e:
        logger.error(f"charity_stats error: {e}")
        return jsonify({'total_month': 0.0, 'total_all': 0.0, 'payments_count': 0})


@app.route('/api/ping', methods=['GET'])
def app_ping():
    return jsonify({'status': 'ok', 'ts': datetime.utcnow().isoformat()})


@app.route('/api/app/refresh-config', methods=['POST'])
def app_refresh_config():
    """
    Обновляет список ключей через subscription URL — как в Happ.
    Не пересоздаёт пользователя, просто тянет свежие ключи из Marzban.
    """
    try:
        data = request.get_json(force=True, silent=True) or {}
        device_id = data.get('device_id') or request.headers.get('X-Device-ID', '').strip()
        if not device_id:
            return jsonify({'error': 'device_id required'}), 400

        conn = db_manager.get_connection()
        try:
            # Проверяем баланс
            cursor = conn.execute("SELECT balance FROM app_users WHERE device_id=?", (device_id,))
            row = cursor.fetchone()
            if not row or row['balance'] <= 0:
                return jsonify({'error': 'Insufficient balance'}), 402

            vpn = _get_app_vpn_keys(conn, device_id)
            marzban_username = vpn.get('marzban_username')

            if not marzban_username:
                # Пользователя ещё нет — создаём (первый вход с балансом)
                return jsonify({'error': 'No VPN account yet, please wait for auto-creation'}), 404

            # Список всех актуальных VLESS инбаундов
            all_vless_tags = []
            try:
                inbounds_data = marzban_request('GET', '/api/inbounds')
                all_vless_tags = [i["tag"] for i in inbounds_data.get("vless", [])]
            except Exception as e:
                logger.warning(f"Could not fetch inbounds: {e}")

            # Проверяем, существует ли пользователь в Marzban
            user_exists = True
            try:
                marzban_request('GET', f'/api/user/{marzban_username}')
            except Exception as e:
                if '404' in str(e):
                    user_exists = False
                else:
                    raise

            if user_exists:
                # Шаг 1: обновляем набор инбаундов (PUT)
                try:
                    marzban_request('PUT', f'/api/user/{marzban_username}', {
                        "proxies": {"vless": {"flow": ""}},
                        "inbounds": {"vless": all_vless_tags},
                        "expire": 0,
                        "data_limit": 0,
                        "data_limit_reset_strategy": "no_reset",
                        "status": "active",
                    })
                    logger.info(f"Updated inbounds for {marzban_username}: {all_vless_tags}")
                except Exception as e:
                    logger.warning(f"Could not update inbounds for {marzban_username}: {e}")
            else:
                # Пользователь был удалён в Marzban — пересоздаём с тем же именем
                logger.info(f"Marzban user {marzban_username} missing — recreating")
                marzban_request('POST', '/api/user', {
                    "username": marzban_username,
                    "proxies": {"vless": {"flow": ""}},
                    "inbounds": {"vless": all_vless_tags},
                    "expire": 0,
                    "data_limit": 0,
                    "data_limit_reset_strategy": "no_reset",
                    "status": "active",
                    "note": "",
                    "on_hold_timeout": "2023-11-03T20:30:00",
                    "on_hold_expire_duration": 0,
                })

            # Шаг 2: получаем свежие ключи через GET /api/user/{username}
            marzban_data = marzban_request('GET', f'/api/user/{marzban_username}')
            links = marzban_data.get('links', [])
            all_keys = [link for link in links if link.startswith('vless://')]

            logger.info(f"Refresh-config for {device_id}: got {len(all_keys)} keys from Marzban")

            # Сохраняем ключи по колонкам в БД
            import urllib.parse as _urlparse_rc
            vless_key = xhttp_key = lte1_key = lte2_key = youtube_key = None
            for lnk in all_keys:
                name = _urlparse_rc.unquote(lnk.split('#', 1)[1]).lower() if '#' in lnk else ''
                if 'lte#1' in name or 'lte1' in name:
                    lte1_key = lnk
                elif 'lte#2' in name or 'lte2' in name:
                    lte2_key = lnk
                elif 'youtube' in name or 'smartstream' in name:
                    youtube_key = lnk
                elif 'xhttp' in name or 'splithttp' in name or 'xhttp' in lnk.lower():
                    xhttp_key = lnk
                elif not vless_key:
                    vless_key = lnk

            conn.execute(
                """UPDATE app_devices SET vless_key=?, xhttp_key=?, lte1_key=?, lte2_key=?, youtube_key=?, all_keys_json=?
                   WHERE device_id=?""",
                (vless_key, xhttp_key, lte1_key, lte2_key, youtube_key, json.dumps(all_keys), device_id)
            )
            conn.commit()

            return jsonify({
                'success': True,
                'marzban_username': marzban_username,
                'all_keys': all_keys,
                'subscription_url': vpn.get('subscription_url'),
                'total_keys': len(all_keys),
            })

        finally:
            conn.close()

    except Exception as e:
        logger.error(f"refresh-config error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/app/promocode', methods=['POST'])
def app_apply_promocode():
    """Активация промокода для Flutter App"""
    try:
        _ensure_app_tables()
        data = request.json or {}
        device_id = data.get('device_id', '').strip()
        code = data.get('code', '').strip()

        if not device_id or not code:
            return jsonify({'error': 'Missing params'}), 400

        conn = db_manager.get_connection()
        try:
            # Сначала ищем промокод в таблице app_promocodes (БД)
            cursor = conn.execute(
                "SELECT amount, max_uses, used_count FROM app_promocodes WHERE code = ?",
                (code,)
            )
            promo_row = cursor.fetchone()
            if promo_row:
                amount = promo_row['amount']
                max_uses = promo_row['max_uses']
                used_count = promo_row['used_count']
                if used_count >= max_uses:
                    return jsonify({'error': 'Промокод уже использован'}), 400
            else:
                # Fallback: старые хардкод промокоды (для обратной совместимости)
                LEGACY_CODES = {
                    'XAJI0Y6': 149.0, 'DPBHSAH': 149.0, 'XTHV3A3': 149.0, 'ZMF8MDD': 149.0,
                    '4V30T9N': 149.0, 'T3W5UZB': 149.0, 'IKCIDKW': 149.0, 'NNHJ7XV': 149.0,
                    'G0FN9XU': 149.0, 'Y41IBLJ': 149.0, 'H75LXO6': 149.0, 'QJIUJV6': 149.0,
                    'J2QP89U': 399.0, 'ZFK8UT0': 399.0, 'CVS4F8C': 399.0, 'GVYIE6I': 399.0,
                    'OWGZRIX': 749.0, 'A11DPG8': 749.0, 'SBI4Q2Y': 749.0, '9V86WZS': 749.0,
                }
                amount = LEGACY_CODES.get(code)
                if amount is None:
                    return jsonify({'error': 'Неверный промокод'}), 404

            # Проверяем не использован ли уже промокод этим устройством
            cursor = conn.execute(
                "SELECT id FROM app_used_promocodes WHERE device_id = ? AND code = ?",
                (device_id, code)
            )
            if cursor.fetchone():
                return jsonify({'error': 'Промокод уже использован'}), 400

            # Пополняем баланс
            conn.execute(
                "UPDATE app_users SET balance = balance + ? WHERE device_id = ?",
                (amount, device_id)
            )

            # Записываем использование
            conn.execute(
                "INSERT OR IGNORE INTO app_used_promocodes (device_id, code, used_at) VALUES (?, ?, ?)",
                (device_id, code, datetime.now().isoformat())
            )
            # Увеличиваем счётчик использования в таблице промокодов
            conn.execute(
                "UPDATE app_promocodes SET used_count = used_count + 1 WHERE code = ?",
                (code,)
            )
            conn.commit()

            # Получаем новый баланс
            cursor = conn.execute(
                "SELECT balance FROM app_users WHERE device_id = ?", (device_id,)
            )
            row = cursor.fetchone()
            new_balance = row['balance'] if row else amount

            # Если VPN-ключей ещё нет — создаём пользователя в Marzban сразу
            vpn = _get_app_vpn_keys(conn, device_id)
            all_keys = []
            if not vpn.get('marzban_username'):
                try:
                    import time as _time2
                    marzban_username = f"app_{device_id[-12:]}_{int(_time2.time())}"
                    inbounds_data = marzban_request('GET', '/api/inbounds')
                    all_vless_tags = [i["tag"] for i in inbounds_data.get("vless", [])]
                    marzban_data = marzban_request('POST', '/api/user', {
                        "username": marzban_username,
                        "proxies": {"vless": {"flow": ""}},
                        "inbounds": {"vless": all_vless_tags},
                        "expire": 0,
                        "data_limit": 0,
                        "data_limit_reset_strategy": "no_reset",
                        "status": "active",
                    })
                    links = marzban_data.get('links', [])
                    all_keys = [l for l in links if l.startswith('vless://')]

                    # Разбираем ключи по типам
                    import urllib.parse as _urlparse
                    vless_key = xhttp_key = lte1_key = lte2_key = youtube_key = None
                    for lnk in all_keys:
                        name = _urlparse.unquote(lnk.split('#', 1)[1]).lower() if '#' in lnk else ''
                        if 'lte#1' in name or 'lte1' in name:
                            lte1_key = lnk
                        elif 'lte#2' in name or 'lte2' in name:
                            lte2_key = lnk
                        elif 'youtube' in name or 'smartstream' in name:
                            youtube_key = lnk
                        elif 'xhttp' in name or 'splithttp' in name or 'xhttp' in lnk.lower():
                            xhttp_key = lnk
                        elif not vless_key:
                            vless_key = lnk

                    sub_url = marzban_data.get('subscription_url', '')
                    sub_token = sub_url.split('/')[-1] if sub_url else None
                    subscription_url = f"https://sub2.papaha.site/sub/{sub_token}" if sub_token else None

                    conn.execute(
                        """INSERT OR REPLACE INTO app_devices
                           (device_id, marzban_username, vless_key, xhttp_key, lte1_key, lte2_key, youtube_key, subscription_url, all_keys_json)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (device_id, marzban_username, vless_key, xhttp_key, lte1_key, lte2_key, youtube_key, subscription_url, json.dumps(all_vless_keys if "all_vless_keys" in vars() else all_vless if "all_vless" in vars() else []))
                    )
                    conn.commit()
                    logger.info(f"Promocode: auto-created {len(all_keys)} VPN keys for {device_id}")
                except Exception as e:
                    logger.error(f"Promocode: failed to create VPN keys: {e}")
            else:
                # Ключи уже есть — собираем их
                all_keys = [v for v in [
                    vpn.get('vless_key'), vpn.get('xhttp_key'),
                    vpn.get('lte1_key'), vpn.get('lte2_key'), vpn.get('youtube_key')
                ] if v]

            logger.info(f"Promocode {code} applied for {device_id}, +{amount}₽")
            return jsonify({
                'success': True,
                'amount': amount,
                'new_balance': new_balance,
                'all_keys': all_keys,
            })
        finally:
            conn.close()
    except Exception as e:
        logger.error(f"app_apply_promocode error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/demo', methods=['POST'])
def create_demo():
    """
    Создание демо-доступа на 3 часа.
    Ограничение: один запрос с одного IP раз в 24 часа.
    """
    import time
    import threading

    # Получаем IP клиента
    client_ip = request.headers.get('X-Forwarded-For', request.remote_addr)
    if client_ip and ',' in client_ip:
        client_ip = client_ip.split(',')[0].strip()

    try:
        conn = db_manager.get_connection()
        try:
            # Создаём таблицу если нет
            conn.execute("""
                CREATE TABLE IF NOT EXISTS demo_access (
                    ip TEXT PRIMARY KEY,
                    created_at INTEGER NOT NULL,
                    marzban_username TEXT
                )
            """)
            conn.commit()

            now = int(time.time())
            cooldown = 24 * 3600  # 24 часа

            # Проверяем есть ли активная запись для этого IP
            row = conn.execute(
                "SELECT created_at, marzban_username FROM demo_access WHERE ip = ?",
                (client_ip,)
            ).fetchone()

            if row:
                elapsed = now - row['created_at']
                if elapsed < cooldown:
                    remaining = cooldown - elapsed
                    h = remaining // 3600
                    m = (remaining % 3600) // 60
                    return jsonify({
                        'error': f'Демо-доступ уже был использован. Повторная попытка через {h}ч {m}м.'
                    }), 429
                else:
                    # Кулдаун истёк — удаляем старую запись
                    conn.execute("DELETE FROM demo_access WHERE ip = ?", (client_ip,))
                    conn.commit()

            # Создаём пользователя в Marzban
            ts = now
            marzban_username = f"demo_{ts}_{client_ip.replace('.', '_').replace(':', '_')[-8:]}"
            expire_ts = ts + 3 * 3600

            payload = {
                "username": marzban_username,
                "proxies": {"vless": {"flow": "xtls-rprx-vision"}},
                "inbounds": {},
                "expire": expire_ts,
                "data_limit": 0,
                "data_limit_reset_strategy": "no_reset",
                "status": "active",
                "note": f"demo 3h ip={client_ip}",
                "on_hold_timeout": "2023-11-03T20:30:00",
                "on_hold_expire_duration": 0
            }

            marzban_data = marzban_request('POST', '/api/user', payload)

            subscription_url = marzban_data.get('subscription_url', '')
            subscription_token = subscription_url.split('/')[-1] if subscription_url else None
            sub_link = f"https://sub2.papaha.site/sub/{subscription_token}" if subscription_token else subscription_url

            # Сохраняем запись
            conn.execute(
                "INSERT INTO demo_access (ip, created_at, marzban_username) VALUES (?, ?, ?)",
                (client_ip, now, marzban_username)
            )
            conn.commit()

            logger.info(f"Demo user created: {marzban_username}, ip={client_ip}, expires={expire_ts}")

            # Автоудаление через 3 часа
            def delete_later():
                time.sleep(3 * 3600 + 60)
                try:
                    marzban_request('DELETE', f'/api/user/{marzban_username}')
                    logger.info(f"Demo user deleted: {marzban_username}")
                except Exception as e:
                    logger.error(f"Failed to delete demo user {marzban_username}: {e}")

            threading.Thread(target=delete_later, daemon=True).start()

            return jsonify({
                'success': True,
                'subscription_url': sub_link,
                'expires_in': 10800
            })

        finally:
            conn.close()

    except Exception as e:
        logger.error(f"Error in create_demo: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/murad/device', methods=['POST'])
def murad_create_device():
    """Создание устройства для Мурада — без привязки к пользователю, лимит 10"""
    import time

    try:
        # Считаем сколько уже создано MURADVIP устройств
        existing = []
        for i in range(1, 11):
            try:
                marzban_request('GET', f'/api/user/MURADVIP{i}')
                existing.append(i)
            except Exception:
                pass

        if len(existing) >= 10:
            return jsonify({'error': 'Достигнут лимит устройств (10)'}), 400

        # Находим первый свободный номер
        slot = next(i for i in range(1, 11) if i not in existing)
        marzban_username = f'MURADVIP{slot}'

        payload = {
            "username": marzban_username,
            "proxies": {"vless": {"flow": "xtls-rprx-vision"}},
            "inbounds": {},
            "expire": 0,
            "data_limit": 0,
            "data_limit_reset_strategy": "no_reset",
            "status": "active",
            "note": "Murad VIP",
            "on_hold_timeout": "2023-11-03T20:30:00",
            "on_hold_expire_duration": 0
        }

        marzban_data = marzban_request('POST', '/api/user', payload)

        subscription_url = marzban_data.get('subscription_url', '')
        subscription_token = subscription_url.split('/')[-1] if subscription_url else None
        sub_link = f"https://sub2.papaha.site/sub/{subscription_token}" if subscription_token else subscription_url

        device_name = request.json.get('device_name', f'Устройство {slot}')

        logger.info(f"Murad device created: {marzban_username}")

        return jsonify({
            'success': True,
            'id': slot,
            'device_name': device_name,
            'marzban_username': marzban_username,
            'subscription_url': sub_link,
            'created_at': datetime.now().isoformat()
        })

    except Exception as e:
        logger.error(f"Error in murad_create_device: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/murad/device/<marzban_username>', methods=['DELETE'])
def murad_delete_device(marzban_username):
    """Удаление устройства Мурада из Marzban"""
    try:
        if not marzban_username.startswith('MURADVIP'):
            return jsonify({'error': 'Invalid device'}), 400

        marzban_request('DELETE', f'/api/user/{marzban_username}')
        logger.info(f"Murad device deleted: {marzban_username}")
        return jsonify({'success': True})

    except Exception as e:
        logger.error(f"Error in murad_delete_device: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/murad/devices', methods=['GET'])
def murad_get_devices():
    """Получение списка активных устройств Мурада"""
    devices = []
    for i in range(1, 11):
        try:
            data = marzban_request('GET', f'/api/user/MURADVIP{i}')
            sub_url = data.get('subscription_url', '')
            token = sub_url.split('/')[-1] if sub_url else None
            sub_link = f"https://sub2.papaha.site/sub/{token}" if token else sub_url
            devices.append({
                'id': i,
                'marzban_username': f'MURADVIP{i}',
                'device_name': f'Устройство {i}',
                'subscription_url': sub_link,
                'created_at': data.get('created_at', '')
            })
        except Exception:
            pass
    return jsonify({'devices': devices, 'max_devices': 10})



# ── Реферальная программа: API ───────────────────────────────────────────────
def _ref_link(tid):
    return f"https://t.me/{REF_BOT_USERNAME}?start=ref_{tid}"


@app.route('/api/referral/activate', methods=['POST'])
def referral_activate():
    """Первое нажатие 'Заработать' — выдаём реферальную ссылку и помечаем активацию."""
    try:
        data = request.get_json(force=True, silent=True) or {}
        tid = int(data.get('telegram_id'))
        conn = db_manager.get_connection()
        u = conn.execute("SELECT telegram_id FROM users WHERE telegram_id = ?", (tid,)).fetchone()
        if not u:
            conn.execute(
                "INSERT OR IGNORE INTO users (telegram_id, username, first_name, marzban_username, created_at) VALUES (?,?,?,?,?)",
                (tid, '', 'User', f'papaha_{tid}', datetime.now().isoformat()),
            )
        conn.execute("UPDATE users SET referral_activated = 1 WHERE telegram_id = ?", (tid,))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'link': _ref_link(tid)})
    except Exception as e:
        logger.error(f"referral_activate: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/referral/info', methods=['GET', 'POST'])
def referral_info():
    """Статистика рефералов пользователя для личного кабинета."""
    try:
        tid = request.args.get('telegram_id') or (request.get_json(silent=True) or {}).get('telegram_id')
        tid = int(tid)
        conn = db_manager.get_connection()
        u = conn.execute("SELECT referral_activated FROM users WHERE telegram_id = ?", (tid,)).fetchone()
        activated = bool(u['referral_activated']) if u and u['referral_activated'] is not None else False

        # все приглашённые
        invited = conn.execute(
            "SELECT telegram_id, first_name, username FROM users WHERE referred_by = ?", (tid,)
        ).fetchall()
        # суммы по каждому приглашённому
        earned_rows = conn.execute(
            "SELECT referral_id, SUM(amount_paid) paid, SUM(reward) earned, COUNT(*) cnt "
            "FROM referral_earnings WHERE referrer_id = ? GROUP BY referral_id", (tid,)
        ).fetchall()
        earned_map = {r['referral_id']: r for r in earned_rows}

        referrals = []
        total_earned = 0.0
        for inv in invited:
            e = earned_map.get(inv['telegram_id'])
            paid = float(e['paid']) if e else 0.0
            earned = float(e['earned']) if e else 0.0
            total_earned += earned
            name = inv['first_name'] or (('@' + inv['username']) if inv['username'] else str(inv['telegram_id']))
            referrals.append({
                'id': inv['telegram_id'],
                'name': name,
                'paid': round(paid, 2),
                'earned': round(earned, 2),
                'active': paid > 0,
            })
        # начисления от тех, кто уже не в invited (на всякий) — пропускаем
        referrals.sort(key=lambda x: x['earned'], reverse=True)
        conn.close()
        return jsonify({
            'success': True,
            'activated': activated,
            'link': _ref_link(tid),
            'percent': int(REF_PERCENT * 100),
            'total_invited': len(invited),
            'total_earned': round(total_earned, 2),
            'min_payout': MIN_PAYOUT,
            'referrals': referrals,
        })
    except Exception as e:
        logger.error(f"referral_info: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/referral/payout', methods=['POST'])
def referral_payout():
    """Заявка на выплату реферального заработка."""
    try:
        data = request.get_json(force=True, silent=True) or {}
        tid = int(data.get('telegram_id'))
        conn = db_manager.get_connection()
        row = conn.execute(
            "SELECT COALESCE(SUM(reward),0) earned FROM referral_earnings WHERE referrer_id = ?", (tid,)
        ).fetchone()
        earned = float(row['earned']) if row else 0.0
        conn.execute(
            "INSERT INTO payout_requests (telegram_id, amount, status, created_at) VALUES (?,?,?,?)",
            (tid, earned, 'pending', datetime.now().isoformat()),
        )
        conn.commit()
        conn.close()
        # уведомляем админов
        for admin_id in config['ADMIN_IDS']:
            _bot_send(admin_id, f"💸 <b>Заявка на выплату рефералов</b>\n\nID: <code>{tid}</code>\nСумма заработка: {earned:.2f}₽")
        return jsonify({'success': True, 'amount': round(earned, 2)})
    except Exception as e:
        logger.error(f"referral_payout: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/referral/admin', methods=['GET'])
def referral_admin():
    """Админ-панель: все рефереры, кого пригласили и сколько заплатили."""
    if request.args.get('key') != REF_ADMIN_KEY:
        return jsonify({'error': 'forbidden'}), 403
    try:
        conn = db_manager.get_connection()
        # все, у кого есть приглашённые
        referrers = conn.execute(
            "SELECT u.telegram_id, u.first_name, u.username, "
            "(SELECT COUNT(*) FROM users x WHERE x.referred_by = u.telegram_id) invited, "
            "(SELECT COALESCE(SUM(amount_paid),0) FROM referral_earnings e WHERE e.referrer_id = u.telegram_id) paid, "
            "(SELECT COALESCE(SUM(reward),0) FROM referral_earnings e WHERE e.referrer_id = u.telegram_id) reward "
            "FROM users u WHERE (SELECT COUNT(*) FROM users x WHERE x.referred_by = u.telegram_id) > 0 "
            "ORDER BY reward DESC"
        ).fetchall()
        result = []
        for r in referrers:
            invitees = conn.execute(
                "SELECT iu.telegram_id, iu.first_name, iu.username, "
                "(SELECT COALESCE(SUM(amount_paid),0) FROM referral_earnings e WHERE e.referrer_id = ? AND e.referral_id = iu.telegram_id) paid "
                "FROM users iu WHERE iu.referred_by = ?",
                (r['telegram_id'], r['telegram_id'])
            ).fetchall()
            result.append({
                'id': r['telegram_id'],
                'name': r['first_name'] or (('@' + r['username']) if r['username'] else str(r['telegram_id'])),
                'invited': r['invited'],
                'paid': round(float(r['paid']), 2),
                'reward': round(float(r['reward']), 2),
                'invitees': [{
                    'id': i['telegram_id'],
                    'name': i['first_name'] or (('@' + i['username']) if i['username'] else str(i['telegram_id'])),
                    'paid': round(float(i['paid']), 2),
                } for i in invitees],
            })
        payouts = conn.execute(
            "SELECT id, telegram_id, amount, status, created_at FROM payout_requests WHERE status='pending' ORDER BY id DESC"
        ).fetchall()
        totals = conn.execute(
            "SELECT COALESCE(SUM(amount_paid),0) paid, COALESCE(SUM(reward),0) reward FROM referral_earnings"
        ).fetchone()
        conn.close()
        return jsonify({
            'success': True,
            'referrers': result,
            'payouts': [dict(p) for p in payouts],
            'total_paid': round(float(totals['paid']), 2),
            'total_reward': round(float(totals['reward']), 2),
        })
    except Exception as e:
        logger.error(f"referral_admin: {e}")
        return jsonify({'error': str(e)}), 500


# ── Реферальная программа ПРИЛОЖЕНИЙ: API (по device_id) ─────────────────────
@app.route('/api/app/referral/info', methods=['POST'])
def app_referral_info():
    """Статистика рефералов пользователя приложения. Код = его числовой short_id."""
    try:
        _ensure_app_tables()
        _ensure_app_referral()
        data = request.get_json(force=True, silent=True) or {}
        device_id = str(data.get('device_id') or request.headers.get('X-Device-ID', '')).strip()
        if not device_id:
            return jsonify({'error': 'Не указан device_id'}), 400
        conn = db_manager.get_connection()
        try:
            me = conn.execute(
                "SELECT short_id, referral_activated FROM app_users WHERE device_id = ?",
                (device_id,)
            ).fetchone()
            if not me:
                short_id = _numeric_short_id(device_id)
                conn.execute(
                    "INSERT OR IGNORE INTO app_users (device_id, short_id, balance, is_active, created_at, last_charge_date) VALUES (?, ?, 0.0, 0, ?, ?)",
                    (device_id, short_id, datetime.now().isoformat(), datetime.now().isoformat())
                )
                conn.commit()
                activated = False
            else:
                short_id = me['short_id'] or _numeric_short_id(device_id)
                activated = bool(me['referral_activated']) if me['referral_activated'] is not None else False

            invited = conn.execute(
                "SELECT device_id, short_id FROM app_users WHERE referred_by = ?",
                (device_id,)
            ).fetchall()
            earned_rows = conn.execute(
                "SELECT referral_device, SUM(amount_paid) paid, SUM(reward) earned "
                "FROM app_referral_earnings WHERE referrer_device = ? GROUP BY referral_device",
                (device_id,)
            ).fetchall()
            earned_map = {r['referral_device']: r for r in earned_rows}

            referrals = []
            total_earned = 0.0
            for inv in invited:
                e = earned_map.get(inv['device_id'])
                paid = float(e['paid']) if e else 0.0
                earned = float(e['earned']) if e else 0.0
                total_earned += earned
                referrals.append({
                    'id': inv['short_id'] or _numeric_short_id(inv['device_id']),
                    'paid': round(paid, 2),
                    'earned': round(earned, 2),
                    'active': paid > 0,
                })
            referrals.sort(key=lambda x: x['earned'], reverse=True)
            return jsonify({
                'success': True,
                'activated': activated,
                'code': short_id,
                'percent': int(REF_PERCENT * 100),
                'total_invited': len(invited),
                'total_earned': round(total_earned, 2),
                'min_payout': MIN_PAYOUT,
                'welcome_bonus': REF_WELCOME_BONUS,
                'referrals': referrals,
            })
        finally:
            conn.close()
    except Exception as e:
        logger.error(f"app_referral_info: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/app/referral/activate', methods=['POST'])
def app_referral_activate():
    """Первое нажатие 'Заработать' — помечаем активацию, отдаём код (short_id)."""
    try:
        _ensure_app_tables()
        _ensure_app_referral()
        data = request.get_json(force=True, silent=True) or {}
        device_id = str(data.get('device_id') or request.headers.get('X-Device-ID', '')).strip()
        if not device_id:
            return jsonify({'error': 'Не указан device_id'}), 400
        conn = db_manager.get_connection()
        try:
            row = conn.execute("SELECT short_id FROM app_users WHERE device_id = ?", (device_id,)).fetchone()
            short_id = (row['short_id'] if row and row['short_id'] else None) or _numeric_short_id(device_id)
            if not row:
                conn.execute(
                    "INSERT OR IGNORE INTO app_users (device_id, short_id, balance, is_active, created_at, last_charge_date) VALUES (?, ?, 0.0, 0, ?, ?)",
                    (device_id, short_id, datetime.now().isoformat(), datetime.now().isoformat())
                )
            conn.execute("UPDATE app_users SET referral_activated = 1 WHERE device_id = ?", (device_id,))
            conn.commit()
            return jsonify({'success': True, 'code': short_id})
        finally:
            conn.close()
    except Exception as e:
        logger.error(f"app_referral_activate: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/app/referral/apply', methods=['POST'])
def app_referral_apply():
    """Новый пользователь вводит код пригласившего (его short_id)."""
    try:
        _ensure_app_tables()
        _ensure_app_referral()
        data = request.get_json(force=True, silent=True) or {}
        device_id = str(data.get('device_id') or request.headers.get('X-Device-ID', '')).strip()
        code = str(data.get('code') or '').strip()
        code = ''.join(ch for ch in code if ch.isdigit())
        if not device_id or not code:
            return jsonify({'error': 'Укажите код'}), 400
        conn = db_manager.get_connection()
        try:
            me = conn.execute("SELECT short_id, referred_by FROM app_users WHERE device_id = ?", (device_id,)).fetchone()
            if me and me['referred_by']:
                return jsonify({'error': 'Реферальный код уже применён'}), 400
            if me and (me['short_id'] or '') == code:
                return jsonify({'error': 'Нельзя пригласить самого себя'}), 400
            ref = conn.execute("SELECT device_id FROM app_users WHERE short_id = ?", (code,)).fetchone()
            if not ref:
                return jsonify({'error': 'Код не найден'}), 404
            if ref['device_id'] == device_id:
                return jsonify({'error': 'Нельзя пригласить самого себя'}), 400
            conn.execute("UPDATE app_users SET referred_by = ? WHERE device_id = ?", (ref['device_id'], device_id))
            conn.commit()
            return jsonify({'success': True, 'welcome_bonus': REF_WELCOME_BONUS})
        finally:
            conn.close()
    except Exception as e:
        logger.error(f"app_referral_apply: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/app/referral/payout', methods=['POST'])
def app_referral_payout():
    """Заявка на выплату реферального заработка из приложения."""
    try:
        _ensure_app_tables()
        _ensure_app_referral()
        data = request.get_json(force=True, silent=True) or {}
        device_id = str(data.get('device_id') or request.headers.get('X-Device-ID', '')).strip()
        if not device_id:
            return jsonify({'error': 'Не указан device_id'}), 400
        conn = db_manager.get_connection()
        try:
            row = conn.execute(
                "SELECT COALESCE(SUM(reward),0) earned FROM app_referral_earnings WHERE referrer_device = ?",
                (device_id,)
            ).fetchone()
            earned = float(row['earned']) if row else 0.0
            sid_row = conn.execute("SELECT short_id FROM app_users WHERE device_id = ?", (device_id,)).fetchone()
            short_id = sid_row['short_id'] if sid_row else _numeric_short_id(device_id)
            conn.execute(
                "INSERT INTO app_payout_requests (device_id, short_id, amount, status, created_at) VALUES (?,?,?,?,?)",
                (device_id, short_id, earned, 'pending', datetime.now().isoformat()),
            )
            conn.commit()
        finally:
            conn.close()
        for admin_id in config['ADMIN_IDS']:
            _bot_send(admin_id, f"💸 <b>Заявка на выплату рефералов (приложение)</b>\n\nID: <code>{short_id}</code>\nСумма заработка: {earned:.2f}₽")
        return jsonify({'success': True, 'amount': round(earned, 2)})
    except Exception as e:
        logger.error(f"app_referral_payout: {e}")
        return jsonify({'error': str(e)}), 500


# ── Версия приложения и ссылка на скачивание ─────────────────────────────────

def _ultra_pick_vk_link(conn, exclude_id=0):
    """Выбирает VK-ссылку из пула (LRU)."""
    now = datetime.utcnow().isoformat()
    if exclude_id:
        conn.execute(
            "UPDATE ultra_vk_links SET fail_count = fail_count + 1 WHERE id = ?",
            (exclude_id,),
        )
    row = conn.execute(
        """
        SELECT id, link FROM ultra_vk_links
        WHERE active = 1 AND id != ?
        ORDER BY COALESCE(last_used, '1970-01-01') ASC, fail_count ASC
        LIMIT 1
        """,
        (exclude_id or 0,),
    ).fetchone()
    if row:
        conn.execute(
            "UPDATE ultra_vk_links SET last_used = ? WHERE id = ?",
            (now, row['id']),
        )
        return row['id'], row['link']
    return None, ''


def _ultra_get_or_create_wg_peer(device_id, conn):
    """Per-device WireGuard ключ для ULTRA (или fallback с TURN-сервера)."""
    import shutil
    import subprocess

    fallback = (
        config.get('ULTRA_WG_FALLBACK_PRIVATE_KEY', ''),
        config.get('ULTRA_WG_SERVER_PUBLIC_KEY', ''),
        config.get('ULTRA_WG_FALLBACK_CLIENT_IP', '10.66.66.3/32'),
    )

    if not shutil.which('wg'):
        return fallback

    row = conn.execute(
        "SELECT private_key, public_key, client_ip FROM ultra_wg_peers WHERE device_id = ?",
        (device_id,),
    ).fetchone()
    if row:
        return row['private_key'], row['public_key'], row['client_ip']

    priv = subprocess.check_output(['wg', 'genkey'], text=True).strip()
    pub = subprocess.check_output(['wg', 'pubkey'], input=priv, text=True).strip()

    used = {
        r['client_ip']
        for r in conn.execute("SELECT client_ip FROM ultra_wg_peers").fetchall()
    }
    client_ip = None
    for i in range(3, 250):
        ip = f'10.66.66.{i}/32'
        if ip not in used:
            client_ip = ip
            break
    if not client_ip:
        client_ip = config.get('ULTRA_WG_FALLBACK_CLIENT_IP', '10.66.66.3/32')

    try:
        subprocess.run(
            ['wg', 'set', 'wg0', 'peer', pub, 'allowed-ips', client_ip],
            check=True,
            timeout=10,
        )
        with open('/etc/wireguard/wg0.conf', 'a', encoding='utf-8') as f:
            f.write(f'\n[Peer]\nPublicKey = {pub}\nAllowedIPs = {client_ip}\n')
    except Exception as e:
        logger.warning(f"ultra wg peer add failed, using fallback: {e}")
        return (
            config.get('ULTRA_WG_FALLBACK_PRIVATE_KEY', ''),
            config.get('ULTRA_WG_SERVER_PUBLIC_KEY', ''),
            config.get('ULTRA_WG_FALLBACK_CLIENT_IP', '10.66.66.3/32'),
        )

    now = datetime.utcnow().isoformat()
    conn.execute(
        "INSERT INTO ultra_wg_peers (device_id, private_key, public_key, client_ip, created_at) VALUES (?,?,?,?,?)",
        (device_id, priv, pub, client_ip, now),
    )
    return priv, pub, client_ip


@app.route('/api/app/ultra-config', methods=['POST'])
def app_ultra_config():
    """Автоконфиг обхода whitelist-bypass: join-ссылка VK/WB + platform."""
    try:
        data = request.get_json(force=True, silent=True) or {}
        device_id = (data.get('device_id') or request.headers.get('X-Device-ID', '')).strip()
        exclude_id = int(data.get('exclude_link_id') or 0)
        if not device_id:
            return jsonify({'error': 'Missing device_id'}), 400

        conn = db_manager.get_connection()
        link_id, join_link = _ultra_pick_vk_link(conn, exclude_id)

        if not join_link and config.get('VK_ACCESS_TOKEN'):
            try:
                from services.ultra_vk_generator import ensure_pool
                ensure_pool(
                    conn,
                    config.get('VK_ACCESS_TOKEN', ''),
                    target=int(config.get('ULTRA_POOL_TARGET', 5)),
                    version=config.get('VK_API_VERSION', '5.199'),
                )
                link_id, join_link = _ultra_pick_vk_link(conn, exclude_id)
            except Exception as e:
                logger.warning(f"ultra-config: inline VK generate failed: {e}")

        conn.commit()

        if not join_link:
            join_link = config.get('ULTRA_VK_LINK_FALLBACK', '')

        if not join_link:
            conn.close()
            return jsonify({'error': 'Нет доступных ссылок для обхода'}), 503

        priv, pub, client_ip = _ultra_get_or_create_wg_peer(device_id, conn)
        conn.commit()
        conn.close()
        platform = _ultra_detect_platform(join_link)

        return jsonify({
            'link_id': link_id,
            'join_link': join_link,
            'vk_link': join_link,
            'platform': platform,
            'turn_peer': config.get('ULTRA_TURN_PEER', '213.108.20.151:56000'),
            'wg_client_private_key': priv,
            'wg_server_public_key': config.get('ULTRA_WG_SERVER_PUBLIC_KEY', ''),
            'wg_client_ip': client_ip,
            'threads': int(config.get('ULTRA_THREADS', 1)),
            'use_udp': bool(config.get('ULTRA_USE_UDP', True)),
            'bypass_engine': 'whitelist-bypass',
        })
    except Exception as e:
        logger.error(f"ultra-config: {e}")
        return jsonify({'error': str(e)}), 500


def _ultra_detect_platform(link):
    """Определяет платформу whitelist-bypass по формату ссылки."""
    low = (link or '').lower()
    if 'wbstream://' in low:
        return 'wb'
    if 'telemost.yandex' in low:
        return 'telemost'
    if 'dion://' in low or 'dion.vc/' in low:
        return 'dion'
    return 'vk'


@app.route('/api/app/ultra-fail', methods=['POST'])
def app_ultra_fail():
    """Сообщить о нерабочей VK-ссылке — ротация пула."""
    try:
        data = request.get_json(force=True, silent=True) or {}
        link_id = int(data.get('link_id') or 0)
        if not link_id:
            return jsonify({'ok': True})
        conn = db_manager.get_connection()
        conn.execute(
            "UPDATE ultra_vk_links SET fail_count = fail_count + 1 WHERE id = ?",
            (link_id,),
        )
        row = conn.execute(
            "SELECT fail_count FROM ultra_vk_links WHERE id = ?", (link_id,)
        ).fetchone()
        if row and row['fail_count'] >= 5:
            conn.execute(
                "UPDATE ultra_vk_links SET active = 0 WHERE id = ?", (link_id,)
            )
        conn.commit()
        conn.close()
        return jsonify({'ok': True})
    except Exception as e:
        logger.error(f"ultra-fail: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/app/version', methods=['GET'])
def app_version():
    """Текущая версия APK для автообновления."""
    return jsonify({
        'version': '2.14.0',
        'version_code': 28,
        'download_url': 'https://github.com/kiro1mmi/PAPAHA-VPN/releases/download/v2.14.0/PAPAHA-VPN.apk',
        'changelog': 'v2.14.0: обход whitelist-bypass (VK/WB WebRTC), kulikov0 v0.3.6, без Moroka8 TURN.',
        'win_version': '1.0.8',
        'win_version_code': 9,
        'win_download_url': 'https://github.com/kiro1mmi/papaha-vpn-windows/releases/latest',
        'win_changelog': 'Реферальная программа: приглашайте друзей и получайте 20% с их оплат. Единый ID, вход через Telegram, промокоды, ускоренное подключение.',
        'tv_version': '1.1.0',
        'tv_version_code': 2,
        'tv_download_url': 'https://github.com/kiro1mmi/papaha-vpn-tv/releases/download/v1.0/PAPAHA-VPN-TV.apk',
        'tv_changelog': 'Реферальная программа и единый числовой ID. Вход по ID на ТВ, перенос баланса, ускоренное подключение и стабильность.'
    })


# ── Привязка TG баланса к приложению ─────────────────────────────────────────
@app.route('/api/app/link-tg', methods=['POST'])
def app_link_tg():
    """Привязать баланс из TG бота к приложению по telegram_id."""
    try:
        data = request.get_json(force=True, silent=True) or {}
        device_id = (data.get('device_id') or request.headers.get('X-Device-ID', '')).strip()
        tg_id_str = data.get('short_id', '').strip()

        if not device_id or not tg_id_str:
            return jsonify({'error': 'Missing params'}), 400

        # Пользователь вводит свой telegram_id
        try:
            tg_id = int(tg_id_str)
        except ValueError:
            return jsonify({'error': 'ID должен быть числом'}), 400

        conn = db_manager.get_connection()
        try:
            # Ищем пользователя в TG таблице по telegram_id
            cursor = conn.execute(
                "SELECT telegram_id, balance FROM users WHERE telegram_id = ?",
                (tg_id,)
            )
            tg_user = cursor.fetchone()

            if not tg_user:
                return jsonify({'error': 'ID не найден в системе'}), 404

            if tg_user['balance'] <= 0:
                return jsonify({'error': 'На этом TG аккаунте баланс нулевой'}), 400

            # Копируем баланс из TG в приложение (НЕ обнуляя TG — это разные экосистемы)
            amount = tg_user['balance']
            conn.execute(
                "UPDATE app_users SET balance = balance + ? WHERE device_id = ?",
                (amount, device_id)
            )
            conn.commit()

            # Получаем новый баланс
            cursor = conn.execute(
                "SELECT balance FROM app_users WHERE device_id = ?", (device_id,)
            )
            new_balance = cursor.fetchone()['balance']

            logger.info(f"Linked TG {tg_id} -> {device_id}, transferred {amount}r")
            return jsonify({'success': True, 'transferred': amount, 'new_balance': new_balance})

        finally:
            conn.close()
    except Exception as e:
        logger.error(f"app_link_tg error: {e}")
        return jsonify({'error': str(e)}), 500
# ─────────────────────────────────────────────────────────────────────────────


if __name__ == '__main__':
    app.run(
        host=config['WEBAPP_HOST'],
        port=config['WEBAPP_PORT'],
        debug=False
    )
