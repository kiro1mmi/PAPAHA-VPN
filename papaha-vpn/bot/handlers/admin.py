"""
Обработчик команды /admin
"""
import asyncio
from aiogram import Router, types, F
from aiogram.filters import Command, StateFilter
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from datetime import datetime
from utils.config import config
from utils.logger import logger
import sys
import os

# Добавляем корневую директорию в путь для импорта
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

from database.manager import DatabaseManager
from database.repositories.user import UserRepository
from database.repositories.payment import PaymentRepository
from database.repositories.promocode import PromocodeRepository
import re

router = Router()

PROMO_PATTERN = re.compile(r'^[A-Z0-9]{7}$')

# Инициализация репозиториев
db_manager = DatabaseManager(config['DATABASE_PATH'])
user_repo = UserRepository(db_manager)
payment_repo = PaymentRepository(db_manager)
promocode_repo = PromocodeRepository(db_manager)


def is_admin(telegram_id: int) -> bool:
    """Проверка прав администратора"""
    return telegram_id in config['ADMIN_IDS']


@router.message(Command('stats'))
async def cmd_stats(message: types.Message):
    """Быстрая статистика без кнопок"""
    if not is_admin(message.from_user.id):
        await message.answer('❌ У вас нет доступа')
        return
    
    users_count = user_repo.get_users_count()
    revenue = payment_repo.get_total_revenue()
    
    # Подсчет активных устройств и рефералов
    conn = db_manager.get_connection()
    cursor = conn.execute("SELECT COUNT(*) FROM users WHERE referred_by IS NOT NULL")
    referral_count = cursor.fetchone()[0]
    
    stats_text = f"""
📊 <b>Статистика PAPAHA VPN</b>

👥 <b>Пользователи:</b>
  • Всего: {users_count['total']}
  • Активных: {users_count['active']}
  • По рефералке: {referral_count}

💰 <b>Финансы:</b>
  • Общий доход: {revenue:.2f}₽
  • В среднем на пользователя: {(revenue / users_count['total'] if users_count['total'] > 0 else 0):.2f}₽

📅 <b>Дата отчета:</b> {datetime.now().strftime('%d.%m.%Y %H:%M')}
"""
    
    await message.answer(stats_text, parse_mode='HTML')


@router.message(Command('vpn_health'))
async def cmd_vpn_health(message: types.Message):
    """Проверка инфраструктуры VPN: API, ULTRA, TURN, Flask."""
    if not is_admin(message.from_user.id):
        await message.answer('❌ У вас нет доступа')
        return

    import json
    import socket
    import urllib.error
    import urllib.request

    api_url = 'https://papaha.site:8443/api/app/version'
    ultra_url = 'https://papaha.site:8443/api/app/ultra-config'
    turn_host, turn_port = '213.108.20.151', 56000
    flask_host, flask_port = '147.45.43.252', 5000

    lines = []

    def check_http(url, method='GET', body=None):
        try:
            req = urllib.request.Request(url, data=body, method=method)
            if body:
                req.add_header('Content-Type', 'application/json')
            with urllib.request.urlopen(req, timeout=12) as r:
                return r.status == 200, f'HTTP {r.status}'
        except urllib.error.HTTPError as e:
            return False, f'HTTP {e.code}'
        except Exception as e:
            return False, str(e)

    def check_tcp(host, port):
        try:
            s = socket.create_connection((host, port), timeout=5)
            s.close()
            return True, 'OK'
        except Exception as e:
            return False, str(e)

    ok, det = check_http(api_url)
    lines.append(f"{'✅' if ok else '❌'} API version: {det}")

    body = json.dumps({'device_id': 'bot-health'}).encode()
    ok, det = check_http(ultra_url, method='POST', body=body)
    lines.append(f"{'✅' if ok else '❌'} ULTRA API: {det}")

    ok, det = check_tcp(turn_host, turn_port)
    lines.append(f"{'✅' if ok else '❌'} TURN {turn_host}:{turn_port}: {det}")

    ok, det = check_tcp(flask_host, flask_port)
    lines.append(f"{'✅' if ok else '❌'} Flask {flask_host}:{flask_port}: {det}")

    all_ok = all('✅' in l for l in lines)
    header = '✅ VPN health OK' if all_ok else '⚠️ VPN health — есть проблемы'
    await message.answer(f'{header}\n\n' + '\n'.join(lines))


@router.message(Command('ultra_add'))
async def cmd_ultra_add(message: types.Message):
    """Добавить VK-ссылку в пул ULTRA: /ultra_add https://vk.com/call/..."""
    if not is_admin(message.from_user.id):
        await message.answer('❌ У вас нет доступа')
        return
    parts = (message.text or '').split(maxsplit=1)
    if len(parts) < 2 or not parts[1].startswith('http'):
        await message.answer('Использование: /ultra_add https://vk.com/call/...')
        return
    link = parts[1].strip()
    try:
        conn = db_manager.get_connection()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS ultra_vk_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                link TEXT NOT NULL UNIQUE,
                active INTEGER DEFAULT 1,
                fail_count INTEGER DEFAULT 0,
                last_used TEXT,
                created_at TEXT
            );
        """)
        conn.execute(
            "INSERT OR IGNORE INTO ultra_vk_links (link, active, created_at) VALUES (?, 1, ?)",
            (link, datetime.utcnow().isoformat()),
        )
        conn.commit()
        count = conn.execute(
            "SELECT COUNT(*) AS c FROM ultra_vk_links WHERE active = 1"
        ).fetchone()['c']
        conn.close()
        await message.answer(f'✅ ULTRA ссылка добавлена. Активных: {count}')
    except Exception as e:
        await message.answer(f'❌ Ошибка: {e}')


@router.message(Command('ultra_gen'))
async def cmd_ultra_gen(message: types.Message):
    """Сгенерировать свежие VK-ссылки через VK API: /ultra_gen [кол-во]"""
    if not is_admin(message.from_user.id):
        await message.answer('❌ У вас нет доступа')
        return
    token = config.get('VK_ACCESS_TOKEN', '')
    if not token:
        await message.answer(
            '⚠️ VK_ACCESS_TOKEN не задан в config.py.\n'
            'Авто-генерация выключена. Добавьте токен VK-аккаунта '
            '(права messages/calls), затем /ultra_gen.'
        )
        return
    parts = (message.text or '').split(maxsplit=1)
    try:
        target = int(parts[1]) if len(parts) > 1 else int(config.get('ULTRA_POOL_TARGET', 5))
    except ValueError:
        target = int(config.get('ULTRA_POOL_TARGET', 5))
    try:
        from services.ultra_vk_generator import ensure_pool
        conn = db_manager.get_connection()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS ultra_vk_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                link TEXT NOT NULL UNIQUE,
                active INTEGER DEFAULT 1,
                fail_count INTEGER DEFAULT 0,
                last_used TEXT,
                created_at TEXT
            );
        """)
        added = ensure_pool(conn, token, target=target,
                            version=config.get('VK_API_VERSION', '5.199'))
        count = conn.execute(
            "SELECT COUNT(*) AS c FROM ultra_vk_links WHERE active = 1"
        ).fetchone()['c']
        conn.close()
        if added:
            await message.answer(f'✅ Сгенерировано {added}. Активных в пуле: {count}')
        else:
            await message.answer(
                f'⚠️ Новых ссылок не создано (пул={count}). '
                'Проверьте права токена VK на звонки.'
            )
    except Exception as e:
        await message.answer(f'❌ Ошибка генерации: {e}')


@router.message(Command('ultra_list'))
async def cmd_ultra_list(message: types.Message):
    """Список VK-ссылок ULTRA."""
    if not is_admin(message.from_user.id):
        await message.answer('❌ У вас нет доступа')
        return
    try:
        conn = db_manager.get_connection()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS ultra_vk_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                link TEXT NOT NULL UNIQUE,
                active INTEGER DEFAULT 1,
                fail_count INTEGER DEFAULT 0,
                last_used TEXT,
                created_at TEXT
            );
        """)
        rows = conn.execute(
            "SELECT id, link, active, fail_count FROM ultra_vk_links ORDER BY id DESC LIMIT 20"
        ).fetchall()
        conn.close()
        if not rows:
            await message.answer('Пул ULTRA пуст. /ultra_add <ссылка>')
            return
        lines = ['📡 ULTRA VK-ссылки:\n']
        for r in rows:
            st = '✅' if r['active'] else '❌'
            lines.append(f"{st} #{r['id']} fails={r['fail_count']}\n{r['link'][:60]}...")
        await message.answer('\n'.join(lines))
    except Exception as e:
        await message.answer(f'❌ {e}')


@router.message(Command('ban'))
async def cmd_ban(message: types.Message):
    """Блокировка пользователя"""
    if not is_admin(message.from_user.id):
        await message.answer('❌ У вас нет доступа')
        return
    
    args = message.text.split()
    if len(args) != 2:
        await message.answer(
            '❌ Неверный формат\n\n'
            'Используйте: /ban <telegram_id>\n'
            'Пример: /ban 1705192896'
        )
        return
    
    try:
        telegram_id = int(args[1])
        user = user_repo.get_user(telegram_id)
        
        if not user:
            await message.answer(f'❌ Пользователь {telegram_id} не найден')
            return
        
        # Деактивируем пользователя
        conn = db_manager.get_connection()
        conn.execute("UPDATE users SET is_active = 0 WHERE telegram_id = ?", (telegram_id,))
        conn.commit()
        
        username = f"@{user['username']}" if user['username'] else user['first_name']
        
        await message.answer(
            f'🚫 <b>Пользователь заблокирован</b>\n\n'
            f'ID: {telegram_id}\n'
            f'Имя: {username}'
        )
        
        # Уведомляем пользователя
        try:
            await message.bot.send_message(
                telegram_id,
                '🚫 <b>Ваш аккаунт заблокирован</b>\n\n'
                'По вопросам разблокировки обратитесь в поддержку: @mgkurbanov'
            )
        except:
            pass
        
        logger.info(f"User {telegram_id} banned by admin {message.from_user.id}")
        
    except ValueError:
        await message.answer('❌ Неверный формат ID')
    except Exception as e:
        logger.error(f"Error in ban command: {e}")
        await message.answer(f'❌ Ошибка: {str(e)}')


@router.message(Command('unban'))
async def cmd_unban(message: types.Message):
    """Разблокировка пользователя"""
    if not is_admin(message.from_user.id):
        await message.answer('❌ У вас нет доступа')
        return
    
    args = message.text.split()
    if len(args) != 2:
        await message.answer(
            '❌ Неверный формат\n\n'
            'Используйте: /unban <telegram_id>\n'
            'Пример: /unban 1705192896'
        )
        return
    
    try:
        telegram_id = int(args[1])
        user = user_repo.get_user(telegram_id)
        
        if not user:
            await message.answer(f'❌ Пользователь {telegram_id} не найден')
            return
        
        # Активируем пользователя
        user_repo.activate_user(telegram_id)
        
        username = f"@{user['username']}" if user['username'] else user['first_name']
        
        await message.answer(
            f'✅ <b>Пользователь разблокирован</b>\n\n'
            f'ID: {telegram_id}\n'
            f'Имя: {username}'
        )
        
        # Уведомляем пользователя
        try:
            await message.bot.send_message(
                telegram_id,
                '✅ <b>Ваш аккаунт разблокирован</b>\n\n'
                'Можете продолжать пользоваться сервисом!'
            )
        except:
            pass
        
        logger.info(f"User {telegram_id} unbanned by admin {message.from_user.id}")
        
    except ValueError:
        await message.answer('❌ Неверный формат ID')
    except Exception as e:
        logger.error(f"Error in unban command: {e}")
        await message.answer(f'❌ Ошибка: {str(e)}')


@router.message(Command('promo'))
async def cmd_promo(message: types.Message):
    """Генерация промокодов"""
    if not is_admin(message.from_user.id):
        await message.answer('❌ У вас нет доступа')
        return
    
    args = message.text.split()
    if len(args) != 3:
        await message.answer(
            '❌ Неверный формат\n\n'
            'Используйте: /promo <количество> <сумма>\n'
            'Пример: /promo 100 300'
        )
        return
    
    try:
        count = int(args[1])
        amount = float(args[2])
        
        if count <= 0 or count > 1000:
            await message.answer('❌ Количество должно быть от 1 до 1000')
            return
        
        if amount <= 0:
            await message.answer('❌ Сумма должна быть больше 0')
            return
        
        # Генерируем промокоды
        generated = promocode_repo.generate_batch(count, amount)
        
        # Сохраняем в файл
        filename = f'promocodes_{datetime.now().strftime("%Y%m%d_%H%M%S")}.txt'
        with open(filename, 'w', encoding='utf-8') as f:
            f.write(f'ПРОМОКОДЫ PAPAHA VPN\n')
            f.write(f'Сгенерировано: {datetime.now().strftime("%d.%m.%Y %H:%M")}\n')
            f.write(f'Количество: {len(generated)}\n')
            f.write(f'Сумма: {amount}₽\n')
            f.write('=' * 50 + '\n\n')
            for code in generated:
                f.write(f'{code}\n')
        
        # Отправляем файл
        await message.answer_document(
            types.FSInputFile(filename),
            caption=f'✅ <b>Промокоды сгенерированы</b>\n\n'
                    f'Количество: {len(generated)}\n'
                    f'Номинал: {amount}₽\n'
                    f'Общая сумма: {len(generated) * amount}₽'
        )
        
        os.remove(filename)
        logger.info(f"Generated {len(generated)} promocodes by admin {message.from_user.id}")
        
    except ValueError:
        await message.answer('❌ Неверный формат чисел')
    except Exception as e:
        logger.error(f"Error in promo command: {e}")
        await message.answer(f'❌ Ошибка: {str(e)}')


@router.message(Command('users'))
async def cmd_users_search(message: types.Message):
    """Поиск пользователей"""
    if not is_admin(message.from_user.id):
        await message.answer('❌ У вас нет доступа')
        return
    
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer(
            '❌ Неверный формат\n\n'
            'Используйте: /users <поиск>\n'
            'Примеры:\n'
            '  /users 1705192896  (поиск по ID)\n'
            '  /users @username  (поиск по username)\n'
            '  /users Иван  (поиск по имени)'
        )
        return
    
    search = args[1].strip()
    
    try:
        conn = db_manager.get_connection()
        
        # Определяем тип поиска
        if search.isdigit():
            # Поиск по telegram_id
            cursor = conn.execute(
                "SELECT * FROM users WHERE telegram_id = ?",
                (int(search),)
            )
        elif search.startswith('@'):
            # Поиск по username
            cursor = conn.execute(
                "SELECT * FROM users WHERE username = ?",
                (search[1:],)
            )
        else:
            # Поиск по имени
            cursor = conn.execute(
                "SELECT * FROM users WHERE first_name LIKE ? OR username LIKE ?",
                (f'%{search}%', f'%{search}%')
            )
        
        results = cursor.fetchall()
        
        if not results:
            await message.answer('❌ Пользователи не найдены')
            return
        
        results_text = f'🔍 <b>Найдено пользователей: {len(results)}</b>\n\n'
        
        for row in results[:10]:  # Показываем первых 10
            user_dict = dict(row)
            username = f"@{user_dict['username']}" if user_dict['username'] else 'нет'
            status = '✅' if user_dict['is_active'] else '❌'
            
            results_text += f"{status} <b>{user_dict['first_name']}</b>\n"
            results_text += f"   ID: <code>{user_dict['telegram_id']}</code>\n"
            results_text += f"   Username: {username}\n"
            results_text += f"   Баланс: {user_dict['balance']:.2f}₽\n\n"
        
        if len(results) > 10:
            results_text += f'\n... и еще {len(results) - 10} пользователей'
        
        await message.answer(results_text, parse_mode='HTML')
        
    except Exception as e:
        logger.error(f"Error in users search: {e}")
        await message.answer(f'❌ Ошибка: {str(e)}')


@router.message(Command('export'))
async def cmd_export(message: types.Message):
    """Экспорт БД в CSV"""
    if not is_admin(message.from_user.id):
        await message.answer('❌ У вас нет доступа')
        return
    
    try:
        import csv
        
        filename = f'export_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv'
        
        conn = db_manager.get_connection()
        cursor = conn.execute("SELECT * FROM users")
        users = cursor.fetchall()
        
        with open(filename, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.writer(f, delimiter=';')
            writer.writerow(['ID', 'Имя', 'Username', 'Telegram ID', 'Баланс', 'Активен', 'Marzban', 'Дата регистрации'])
            
            for user in users:
                writer.writerow([
                    user['id'],
                    user['first_name'],
                    user['username'] or '',
                    user['telegram_id'],
                    f"{user['balance']:.2f}",
                    'Да' if user['is_active'] else 'Нет',
                    user['marzban_username'],
                    user['created_at']
                ])
        
        await message.answer_document(
            types.FSInputFile(filename),
            caption=f'📊 <b>Экспорт пользователей</b>\n\nВсего: {len(users)} пользователей'
        )
        
        os.remove(filename)
        logger.info(f"Database exported by admin {message.from_user.id}")
        
    except Exception as e:
        logger.error(f"Error in export command: {e}")
        await message.answer(f'❌ Ошибка: {str(e)}')


@router.message(Command('log'))
async def cmd_log(message: types.Message):
    """Последние строки лога"""
    if not is_admin(message.from_user.id):
        await message.answer('❌ У вас нет доступа')
        return
    
    try:
        log_file = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), '..', 'bot.log')
        
        if not os.path.exists(log_file):
            await message.answer('❌ Лог-файл не найден')
            return
        
        # Читаем последние 50 строк
        with open(log_file, 'r', encoding='utf-8') as f:
            lines = f.readlines()[-50:]
        
        log_text = ''.join(lines)
        
        # Если текст слишком длинный, отправляем файлом
        if len(log_text) > 4000:
            filename = f'log_{datetime.now().strftime("%Y%m%d_%H%M%S")}.txt'
            with open(filename, 'w', encoding='utf-8') as f:
                f.write(log_text)
            
            await message.answer_document(
                types.FSInputFile(filename),
                caption='📋 Последние 50 строк лога'
            )
            os.remove(filename)
        else:
            await message.answer(f'<pre>{log_text}</pre>', parse_mode='HTML')
        
    except Exception as e:
        logger.error(f"Error in log command: {e}")
        await message.answer(f'❌ Ошибка: {str(e)}')


@router.message(Command('admin'))
async def cmd_admin(message: types.Message):
    """Обработчик команды /admin"""
    if not is_admin(message.from_user.id):
        await message.answer('❌ У вас нет доступа к админ панели')
        return
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='📊 Статистика', callback_data='admin_stats')],
        [InlineKeyboardButton(text='👥 Список пользователей', callback_data='admin_users')],
        [InlineKeyboardButton(text='📄 Отчет TXT', callback_data='admin_report')]
    ])
    
    await message.answer('🏔 <b>Админ панель PapahaVPN</b>', reply_markup=keyboard)


@router.message(Command('confirm'))
async def cmd_confirm(message: types.Message):
    """
    Ручное подтверждение платежа
    Формат: /confirm <telegram_id> <amount>
    Пример: /confirm 1705192896 300
    """
    if not is_admin(message.from_user.id):
        await message.answer('❌ У вас нет доступа')
        return
    
    try:
        # Парсинг аргументов
        args = message.text.split()
        if len(args) != 3:
            await message.answer(
                '❌ Неверный формат\n\n'
                'Используйте: /confirm <telegram_id> <amount>\n'
                'Пример: /confirm 1705192896 300'
            )
            return
        
        telegram_id = int(args[1])
        amount = float(args[2])
        
        # Проверка пользователя
        user = user_repo.get_user(telegram_id)
        if not user:
            await message.answer(f'❌ Пользователь {telegram_id} не найден')
            return
        
        # Пополнение баланса
        old_balance = user['balance']
        user_repo.increase_balance(telegram_id, amount)
        new_balance = old_balance + amount
        
        # Активация пользователя если был деактивирован
        if not user['is_active']:
            user_repo.activate_user(telegram_id)
        
        # Создание записи о платеже
        payment_repo.create_payment(
            telegram_id=telegram_id,
            amount=amount,
            tariff='Ручное пополнение',
            status='confirmed'
        )
        
        # Уведомление пользователя
        try:
            username = f"@{user['username']}" if user['username'] else user['first_name']
            
            await message.bot.send_message(
                telegram_id,
                f"✅ <b>Баланс пополнен!</b>\n\n"
                f"Сумма: {amount:.2f}₽\n"
                f"Новый баланс: {new_balance:.2f}₽\n\n"
                f"Теперь вы можете добавлять устройства и пользоваться VPN!"
            )
            
            await message.answer(
                f'✅ <b>Платеж подтвержден</b>\n\n'
                f'Пользователь: {username}\n'
                f'ID: {telegram_id}\n'
                f'Сумма: {amount:.2f}₽\n'
                f'Старый баланс: {old_balance:.2f}₽\n'
                f'Новый баланс: {new_balance:.2f}₽'
            )
        except Exception as e:
            logger.error(f"Error sending confirmation: {e}")
            await message.answer(
                f'✅ Баланс пополнен, но не удалось уведомить пользователя\n\n'
                f'ID: {telegram_id}\n'
                f'Сумма: {amount:.2f}₽\n'
                f'Новый баланс: {new_balance:.2f}₽'
            )
        
        logger.info(f"Manual payment confirmed by admin {message.from_user.id}: {telegram_id} +{amount}")
        
    except ValueError:
        await message.answer('❌ Неверный формат чисел')
    except Exception as e:
        logger.error(f"Error in confirm command: {e}")
        await message.answer(f'❌ Ошибка: {str(e)}')


# Словарь для хранения состояний ожидания ввода для /addbalance
addbalance_state = {}

# Словарь для хранения состояний broadcast
broadcast_state = {}


@router.message(Command('addbalance'))
async def cmd_addbalance(message: types.Message):
    """
    Пополнение баланса пользователю (интерактивный режим)
    Формат: /addbalance <telegram_id или @username>
    Пример: /addbalance 1705192896 или /addbalance @username
    """
    if not is_admin(message.from_user.id):
        await message.answer('❌ У вас нет доступа')
        return
    
    try:
        # Парсинг аргументов
        args = message.text.split()
        if len(args) != 2:
            await message.answer(
                '❌ Неверный формат\n\n'
                'Используйте: /addbalance <telegram_id или @username>\n'
                'Примеры:\n'
                '  /addbalance 1705192896\n'
                '  /addbalance @username'
            )
            return
        
        user_identifier = args[1]
        
        # Определяем, это ID или username
        if user_identifier.startswith('@'):
            # Это username
            username = user_identifier[1:]  # Убираем @
            user = user_repo.get_user_by_username(username)
            if not user:
                await message.answer(f'❌ Пользователь {user_identifier} не найден')
                return
            telegram_id = user['telegram_id']
        else:
            # Это telegram_id
            telegram_id = int(user_identifier)
            user = user_repo.get_user(telegram_id)
            if not user:
                await message.answer(f'❌ Пользователь {telegram_id} не найден')
                return
        
        # Сохраняем состояние ожидания ввода суммы
        addbalance_state[message.from_user.id] = telegram_id
        
        username_display = f"@{user['username']}" if user['username'] else user['first_name']
        
        await message.answer(
            f"💰 <b>Пополнение баланса</b>\n\n"
            f"👤 Пользователь: {username_display}\n"
            f"🆔 ID: {telegram_id}\n"
            f"📊 Текущий баланс: {user['balance']:.2f}₽\n\n"
            f"✏️ <b>Введите сумму пополнения:</b>\n"
            f"Например: 300"
        )
        
    except ValueError:
        await message.answer('❌ Неверный формат ID')
    except Exception as e:
        logger.error(f"Error in addbalance command: {e}")
        await message.answer(f'❌ Ошибка: {str(e)}')


@router.callback_query(F.data == 'admin_stats')
async def admin_stats(callback: types.CallbackQuery):
    """Отображение статистики"""
    if not is_admin(callback.from_user.id):
        await callback.answer('❌ Нет доступа', show_alert=True)
        return
    
    # Получение статистики
    users_count = user_repo.get_users_count()
    revenue = payment_repo.get_total_revenue()
    
    stats_text = f"""
📊 <b>Статистика PapahaVPN</b>

👥 Всего пользователей: {users_count['total']}
✅ Активных подписок: {users_count['active']}
💰 Общий доход: {revenue:.2f}₽
"""
    
    await callback.message.answer(stats_text)
    await callback.answer()


@router.callback_query(F.data == 'admin_users')
async def admin_users(callback: types.CallbackQuery):
    """Список пользователей"""
    if not is_admin(callback.from_user.id):
        await callback.answer('❌ Нет доступа', show_alert=True)
        return
    
    users = user_repo.get_all_users()
    
    if not users:
        await callback.message.answer('Нет пользователей')
        await callback.answer()
        return
    
    users_text = '👥 <b>Пользователи:</b>\n\n'
    
    for user in users[:20]:  # Первые 20 пользователей
        username = f"@{user['username']}" if user['username'] else 'без username'
        status = '✅' if user['is_active'] else '❌'
        users_text += f"{status} {user['first_name']} ({username})\n"
        users_text += f"   ID: {user['telegram_id']}\n"
        users_text += f"   Баланс: {user['balance']:.2f}₽\n\n"
    
    await callback.message.answer(users_text)
    await callback.answer()


@router.callback_query(F.data == 'admin_report')
async def admin_report(callback: types.CallbackQuery):
    """Генерация отчета в TXT"""
    if not is_admin(callback.from_user.id):
        await callback.answer('❌ Нет доступа', show_alert=True)
        return
    
    report = '=' * 50 + '\n'
    report += 'ОТЧЕТ PAPAHAVPN\n'
    report += f'Дата: {datetime.now().strftime("%d.%m.%Y %H:%M")}\n'
    report += '=' * 50 + '\n\n'
    
    # Статистика
    users_count = user_repo.get_users_count()
    revenue = payment_repo.get_total_revenue()
    
    report += 'СТАТИСТИКА\n'
    report += '-' * 50 + '\n'
    report += f'Всего пользователей: {users_count["total"]}\n'
    report += f'Активных подписок: {users_count["active"]}\n'
    report += f'Общий доход: {revenue:.2f}₽\n\n'
    
    # Пользователи
    report += 'ПОЛЬЗОВАТЕЛИ\n'
    report += '-' * 50 + '\n'
    users = user_repo.get_all_users()
    
    for user in users:
        username = f"@{user['username']}" if user['username'] else 'без username'
        status = 'Активен' if user['is_active'] else 'Неактивен'
        report += f"\n{user['first_name']} ({username})\n"
        report += f"  ID: {user['telegram_id']}\n"
        report += f"  Marzban: {user['marzban_username']}\n"
        report += f"  Статус: {status}\n"
        report += f"  Баланс: {user['balance']:.2f}₽\n"
        report += f"  Регистрация: {user['created_at']}\n"
    
    # Платежи
    report += '\n\nПЛАТЕЖИ\n'
    report += '-' * 50 + '\n'
    payments = payment_repo.get_all_payments()
    
    for payment in payments:
        username = f"@{payment['username']}" if payment.get('username') else 'без username'
        status_map = {'pending': 'Ожидает', 'confirmed': 'Подтвержден', 'rejected': 'Отклонен'}
        status = status_map.get(payment['status'], payment['status'])
        
        report += f"\nПлатеж #{payment['id']}\n"
        report += f"  От: {payment.get('first_name', 'N/A')} ({username})\n"
        report += f"  ID: {payment['telegram_id']}\n"
        report += f"  Тариф: {payment['tariff']}\n"
        report += f"  Сумма: {payment['amount']:.2f}₽\n"
        report += f"  Статус: {status}\n"
        report += f"  Создан: {payment['created_at']}\n"
        if payment['confirmed_at']:
            report += f"  Подтвержден: {payment['confirmed_at']}\n"
    
    report += '\n' + '=' * 50 + '\n'
    report += 'КОНЕЦ ОТЧЕТА\n'
    report += '=' * 50 + '\n'
    
    # Сохранение в файл
    filename = f'report_{datetime.now().strftime("%Y%m%d_%H%M%S")}.txt'
    with open(filename, 'w', encoding='utf-8') as f:
        f.write(report)
    
    # Отправка файла
    await callback.message.answer_document(
        types.FSInputFile(filename),
        caption='📄 Отчет PapahaVPN'
    )
    
    # Удаление файла
    os.remove(filename)
    
    await callback.answer()


# Словарь для хранения состояний ожидания ввода суммы
waiting_for_amount = {}


@router.message(Command('broadcast'))
async def cmd_broadcast(message: types.Message):
    """
    Рассылка сообщения всем пользователям.
    Сообщения автоматически удаляются через 48 часов (лимит Telegram API).
    Формат: /broadcast <текст>
    """
    if not is_admin(message.from_user.id):
        await message.answer('❌ У вас нет доступа')
        return

    text = message.text.removeprefix('/broadcast').strip()
    if not text:
        await message.answer(
            '❌ Укажите текст\n\n'
            'Пример: /broadcast Привет! Сервер обновлён.'
        )
        return

    users = user_repo.get_all_users()
    sent = 0
    failed = 0
    sent_messages = []  # (chat_id, message_id)

    for user in users:
        try:
            sent_msg = await message.bot.send_message(user['telegram_id'], text, parse_mode='HTML')
            sent += 1
            sent_messages.append((user['telegram_id'], sent_msg.message_id))
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)

    await message.answer(
        f"✅ <b>Рассылка завершена</b>\n\n"
        f"📨 Отправлено: {sent}\n"
        f"❌ Не доставлено: {failed}\n"
        f"🗑 Сообщения удалятся через 47 часов"
    )
    logger.info(f"Broadcast by admin {message.from_user.id}: sent={sent}, failed={failed}")

    # Удаляем сообщения через 47 часов (чуть меньше лимита 48ч)
    async def delete_broadcast():
        await asyncio.sleep(47 * 3600)
        deleted = 0
        for chat_id, msg_id in sent_messages:
            try:
                await message.bot.delete_message(chat_id, msg_id)
                deleted += 1
            except Exception:
                pass
            await asyncio.sleep(0.05)
        logger.info(f"Broadcast cleanup: deleted {deleted}/{len(sent_messages)} messages")

    asyncio.create_task(delete_broadcast())


@router.callback_query(F.data.startswith('payment_confirm_'))
async def payment_confirm(callback: types.CallbackQuery):
    """Подтверждение платежа - запрос суммы"""
    if not is_admin(callback.from_user.id):
        await callback.answer('❌ Нет доступа', show_alert=True)
        return
    
    try:
        payment_id = int(callback.data.split('_')[2])
        
        # Получаем данные платежа
        payment = payment_repo.get_payment(payment_id)
        if not payment:
            await callback.answer('❌ Платеж не найден', show_alert=True)
            return
        
        # Проверяем статус
        if payment['status'] != 'pending':
            await callback.answer('❌ Платеж уже обработан', show_alert=True)
            return
        
        # Получаем данные пользователя
        user = user_repo.get_user(payment['telegram_id'])
        username = f"@{user['username']}" if user['username'] else user['first_name']
        
        # Сохраняем состояние ожидания ввода суммы
        waiting_for_amount[callback.from_user.id] = payment_id
        
        # Редактируем сообщение
        await callback.message.edit_text(
            f"💳 <b>Подтверждение платежа #{payment_id}</b>\n\n"
            f"👤 Пользователь: {username}\n"
            f"🆔 ID: {payment['telegram_id']}\n\n"
            f"✏️ <b>Введите сумму пополнения:</b>\n"
            f"Например: 300"
        )
        
        await callback.answer('Введите сумму пополнения')
        
    except Exception as e:
        logger.error(f"Error in payment_confirm: {e}")
        await callback.answer('❌ Ошибка обработки', show_alert=True)


@router.callback_query(F.data.startswith('payment_reject_'))
async def payment_reject(callback: types.CallbackQuery):
    """Отказ в платеже"""
    if not is_admin(callback.from_user.id):
        await callback.answer('❌ Нет доступа', show_alert=True)
        return
    
    try:
        payment_id = int(callback.data.split('_')[2])
        
        # Получаем данные платежа
        payment = payment_repo.get_payment(payment_id)
        if not payment:
            await callback.answer('❌ Платеж не найден', show_alert=True)
            return
        
        # Проверяем статус
        if payment['status'] != 'pending':
            await callback.answer('❌ Платеж уже обработан', show_alert=True)
            return
        
        # Обновляем статус платежа
        payment_repo.update_payment_status(payment_id, 'rejected')
        
        # Получаем данные пользователя
        user = user_repo.get_user(payment['telegram_id'])
        username = f"@{user['username']}" if user['username'] else user['first_name']
        
        # Уведомляем пользователя
        try:
            await callback.bot.send_message(
                payment['telegram_id'],
                f"❌ <b>Платеж отклонен</b>\n\n"
                f"К сожалению, ваш платеж не был подтвержден.\n"
                f"Если вы считаете это ошибкой, обратитесь в поддержку: @mgkurbanov"
            )
        except Exception as e:
            logger.error(f"Error sending rejection notification: {e}")
        
        # Удаляем сообщение с уведомлением
        try:
            await callback.message.delete()
        except Exception as e:
            logger.error(f"Error deleting message: {e}")
        
        await callback.answer('✅ Платеж отклонен')
        logger.info(f"Payment {payment_id} rejected by admin {callback.from_user.id}")
        
    except Exception as e:
        logger.error(f"Error in payment_reject: {e}")
        await callback.answer('❌ Ошибка обработки', show_alert=True)


@router.message(Command('cancel'))
async def cmd_cancel(message: types.Message):
    """Отмена текущего действия"""
    if not is_admin(message.from_user.id):
        return
    cancelled = False
    if message.from_user.id in broadcast_state:
        del broadcast_state[message.from_user.id]
        cancelled = True
    if message.from_user.id in addbalance_state:
        del addbalance_state[message.from_user.id]
        cancelled = True
    if message.from_user.id in waiting_for_amount:
        del waiting_for_amount[message.from_user.id]
        cancelled = True
    if cancelled:
        await message.answer('✅ Действие отменено')
    else:
        await message.answer('Нечего отменять')


@router.message(F.text, StateFilter(None))
async def handle_amount_input(message: types.Message):
    """Обработка ввода суммы пополнения"""
    # Проверяем, ожидается ли ввод суммы от этого админа для /addbalance
    if message.from_user.id in addbalance_state:
        if not is_admin(message.from_user.id):
            return
        
        try:
            # Получаем telegram_id пользователя
            telegram_id = addbalance_state[message.from_user.id]
            
            # Парсим сумму
            amount = float(message.text.strip())
            
            if amount <= 0:
                await message.answer('❌ Сумма должна быть больше 0')
                return
            
            # Получаем данные пользователя
            user = user_repo.get_user(telegram_id)
            if not user:
                await message.answer('❌ Пользователь не найден')
                del addbalance_state[message.from_user.id]
                return
            
            username_display = f"@{user['username']}" if user['username'] else user['first_name']
            
            # Пополняем баланс
            old_balance = user['balance']
            user_repo.increase_balance(telegram_id, amount)
            new_balance = old_balance + amount
            
            # Активируем пользователя если был деактивирован
            if not user['is_active']:
                user_repo.activate_user(telegram_id)
            
            # Создаем запись о платеже
            payment_repo.create_payment(
                telegram_id=telegram_id,
                amount=amount,
                tariff='Подарок от администратора',
                status='confirmed'
            )
            
            # Уведомляем пользователя
            try:
                await message.bot.send_message(
                    telegram_id,
                    f"🎁 <b>Ваш баланс пополнен!</b>\n\n"
                    f"💰 Сумма: {amount:.2f}₽\n"
                    f"📊 Новый баланс: {new_balance:.2f}₽\n\n"
                    f"Теперь вы можете добавлять устройства и пользоваться VPN!"
                )
            except Exception as e:
                logger.error(f"Error sending notification to user: {e}")
            
            # Подтверждаем админу
            await message.answer(
                f"✅ <b>Баланс успешно пополнен!</b>\n\n"
                f"👤 Пользователь: {username_display}\n"
                f"🆔 ID: {telegram_id}\n"
                f"💰 Сумма: {amount:.2f}₽\n"
                f"📊 Старый баланс: {old_balance:.2f}₽\n"
                f"📊 Новый баланс: {new_balance:.2f}₽\n"
                f"⏰ Время: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
            )
            
            # Удаляем состояние ожидания
            del addbalance_state[message.from_user.id]
            
            logger.info(f"Balance added by admin {message.from_user.id}: user {telegram_id} +{amount}₽")
            
        except ValueError:
            await message.answer('❌ Неверный формат суммы. Введите число, например: 300')
        except Exception as e:
            logger.error(f"Error processing addbalance amount: {e}")
            await message.answer(f'❌ Ошибка: {str(e)}')
            if message.from_user.id in addbalance_state:
                del addbalance_state[message.from_user.id]
        
        return
    
    # Проверяем, ожидается ли ввод суммы от этого админа для payment_confirm
    if message.from_user.id not in waiting_for_amount:
        # Не в состоянии ожидания — проверяем на промокод
        code = message.text.strip().upper()
        if PROMO_PATTERN.match(code):
            telegram_id = message.from_user.id
            logger.info(f"User {telegram_id} trying promocode: {code}")
            try:
                success, amount, msg = promocode_repo.use_promocode(code, telegram_id)
                if success:
                    user_repo.increase_balance(telegram_id, amount)
                    user = user_repo.get_user(telegram_id)
                    new_balance = user['balance'] if user else amount
                    days = int(new_balance / 4.97)
                    await message.answer(
                        f"✅ <b>Промокод активирован!</b>\n\n"
                        f"💰 На баланс зачислено: <b>{amount:.0f}₽</b>\n"
                        f"💳 Ваш баланс: {new_balance:.2f}₽\n"
                        f"📅 Хватит на {days} дней",
                        parse_mode='HTML'
                    )
                    logger.info(f"User {telegram_id} activated promocode {code}, amount: {amount}₽")

                    # Проверяем остаток промокодов и уведомляем админа
                    stats = promocode_repo.get_stats()
                    if stats and stats['available'] == 100:
                        try:
                            await message.bot.send_message(
                                1705192896,
                                f"⚠️ <b>Осталось 100 промокодов!</b>\n\n"
                                f"Использовано: {stats['used']}\n"
                                f"Доступно: {stats['available']}\n\n"
                                f"Пора генерировать новые промокоды.",
                                parse_mode='HTML'
                            )
                        except Exception as e:
                            logger.error(f"Error sending promo alert to admin: {e}")
                else:
                    await message.answer(f"❌ {msg}", parse_mode='HTML')
            except Exception as e:
                logger.error(f"Error processing promocode {code}: {e}")
                await message.answer("❌ Ошибка при активации промокода.", parse_mode='HTML')
        return
    
    if not is_admin(message.from_user.id):
        return
    
    try:
        # Получаем payment_id
        payment_id = waiting_for_amount[message.from_user.id]
        
        # Парсим сумму
        amount = float(message.text.strip())
        
        if amount <= 0:
            await message.answer('❌ Сумма должна быть больше 0')
            return
        
        # Получаем данные платежа
        payment = payment_repo.get_payment(payment_id)
        if not payment:
            await message.answer('❌ Платеж не найден')
            del waiting_for_amount[message.from_user.id]
            return
        
        # Получаем данные пользователя
        user = user_repo.get_user(payment['telegram_id'])
        username = f"@{user['username']}" if user['username'] else user['first_name']
        
        # Пополняем баланс
        old_balance = user['balance']
        user_repo.increase_balance(payment['telegram_id'], amount)
        new_balance = old_balance + amount
        
        # Активируем пользователя если был деактивирован
        if not user['is_active']:
            user_repo.activate_user(payment['telegram_id'])
        
        # Обновляем платеж
        payment_repo.update_payment_status(
            payment_id,
            'confirmed',
            datetime.now().isoformat()
        )
        
        # Обновляем сумму в платеже
        conn = db_manager.get_connection()
        conn.execute(
            "UPDATE payments SET amount = ? WHERE id = ?",
            (amount, payment_id)
        )
        conn.commit()
        
        # Уведомляем пользователя
        try:
            await message.bot.send_message(
                payment['telegram_id'],
                f"✅ <b>Баланс пополнен!</b>\n\n"
                f"💰 Сумма: {amount:.2f}₽\n"
                f"📊 Новый баланс: {new_balance:.2f}₽\n\n"
                f"Теперь вы можете добавлять устройства и пользоваться VPN!"
            )
        except Exception as e:
            logger.error(f"Error sending confirmation to user: {e}")
        
        # Подтверждаем админу
        confirmation_msg = await message.answer(
            f"✅ <b>Платеж #{payment_id} подтвержден</b>\n\n"
            f"👤 Пользователь: {username}\n"
            f"🆔 ID: {payment['telegram_id']}\n"
            f"💰 Сумма: {amount:.2f}₽\n"
            f"📊 Старый баланс: {old_balance:.2f}₽\n"
            f"📊 Новый баланс: {new_balance:.2f}₽\n"
            f"⏰ Время: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
        )
        
        # Удаляем сообщение с вводом суммы и подтверждение через 5 секунд
        import asyncio
        await asyncio.sleep(5)
        try:
            await message.delete()
            await confirmation_msg.delete()
        except Exception as e:
            logger.error(f"Error deleting messages: {e}")
        
        # Удаляем состояние ожидания
        del waiting_for_amount[message.from_user.id]
        
        logger.info(f"Payment {payment_id} confirmed by admin {message.from_user.id}: +{amount}₽")
        
    except ValueError:
        await message.answer('❌ Неверный формат суммы. Введите число, например: 300')
    except Exception as e:
        logger.error(f"Error processing amount input: {e}")
        await message.answer(f'❌ Ошибка: {str(e)}')
        if message.from_user.id in waiting_for_amount:
            del waiting_for_amount[message.from_user.id]
