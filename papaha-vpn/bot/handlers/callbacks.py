"""
Обработчики callback кнопок
"""
from aiogram import Router, types, F
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from aiogram.fsm.context import FSMContext
from aiogram.filters import StateFilter
from datetime import datetime
from utils.config import config
from utils.logger import logger
import sys
import os
import hashlib
import urllib.parse

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

from database.manager import DatabaseManager
from database.repositories.user import UserRepository
from database.repositories.payment import PaymentRepository

router = Router()

# Инициализация репозиториев
db_manager = DatabaseManager(config['DATABASE_PATH'])
user_repo = UserRepository(db_manager)
payment_repo = PaymentRepository(db_manager)

# Хранилище состояний для ожидания суммы платежа
# {admin_telegram_id: {'payment_id': int, 'message_id': int}}
payment_amount_waiting = {}


def is_admin(telegram_id: int) -> bool:
    """Проверка прав администратора"""
    return telegram_id in config['ADMIN_IDS']


@router.callback_query(F.data.startswith('payment_confirm_'))
async def confirm_payment(callback: types.CallbackQuery):
    """Подтверждение платежа администратором - запрос суммы"""
    if not is_admin(callback.from_user.id):
        await callback.answer('❌ Нет доступа', show_alert=True)
        return
    
    # Извлечение ID платежа
    payment_id = int(callback.data.split('_')[2])
    
    # Получение данных платежа
    payment = payment_repo.get_payment(payment_id)
    
    if not payment:
        await callback.answer('❌ Платеж не найден', show_alert=True)
        return
    
    if payment['status'] != 'pending':
        await callback.answer('❌ Платеж уже обработан', show_alert=True)
        return
    
    # Обновляем сообщение и просим ввести сумму
    await callback.message.edit_text(
        callback.message.text + '\n\n⏳ <b>Ожидание суммы...</b>\n\nОтправьте сумму пополнения числом (например: 149)',
        reply_markup=None
    )
    
    # Сохраняем состояние ожидания суммы в глобальном словаре
    payment_amount_waiting[callback.from_user.id] = {
        'payment_id': payment_id,
        'message_id': callback.message.message_id
    }
    
    await callback.answer('Отправьте сумму пополнения')
    
    logger.info(f"Admin {callback.from_user.id} confirming payment {payment_id}, waiting for amount")


@router.callback_query(F.data.startswith('payment_reject_'))
async def reject_payment(callback: types.CallbackQuery):
    """Отклонение платежа администратором"""
    if not is_admin(callback.from_user.id):
        await callback.answer('❌ Нет доступа', show_alert=True)
        return
    
    # Извлечение ID платежа
    payment_id = int(callback.data.split('_')[2])
    
    # Получение данных платежа
    payment = payment_repo.get_payment(payment_id)
    
    if not payment:
        await callback.answer('❌ Платеж не найден', show_alert=True)
        return
    
    if payment['status'] != 'pending':
        await callback.answer('❌ Платеж уже обработан', show_alert=True)
        return
    
    # Отклонение платежа
    payment_repo.update_payment_status(payment_id, 'rejected')
    
    # Уведомление пользователя
    try:
        from bot.main import bot
        await bot.send_message(
            payment['telegram_id'],
            f"❌ <b>Платеж отклонен</b>\n\n"
            f"Если вы уверены что оплатили, свяжитесь с поддержкой: @mgkurbanov"
        )
    except Exception as e:
        logger.error(f"Error sending rejection to user: {e}")
    
    # Обновление сообщения
    await callback.message.edit_text(
        callback.message.text + '\n\n❌ <b>Отклонено</b>',
        reply_markup=None
    )
    await callback.answer('❌ Платеж отклонен')
    
    logger.info(f"Payment {payment_id} rejected by admin {callback.from_user.id}")



@router.callback_query(F.data == 'profile')
async def show_profile(callback: types.CallbackQuery):
    """Показать личный кабинет пользователя"""
    telegram_id = callback.from_user.id
    
    # Получаем данные пользователя
    user = user_repo.get_user(telegram_id)
    
    if not user:
        # Создаем пользователя если не существует
        from database.repositories.device import DeviceRepository
        device_repo = DeviceRepository(db_manager)
        
        user_repo.create_user(
            telegram_id=telegram_id,
            username=callback.from_user.username or '',
            first_name=callback.from_user.first_name or 'User'
        )
        user = user_repo.get_user(telegram_id)
    
    # Получаем устройства
    from database.repositories.device import DeviceRepository
    device_repo = DeviceRepository(db_manager)
    devices = device_repo.get_user_devices(telegram_id)
    
    # Формируем текст
    balance = user['balance']
    days_left = int(balance / 4.97) if balance > 0 else 0
    
    profile_text = f"""
🏔 <b>Личный кабинет</b>

👤 ID: <code>{telegram_id}</code>
💰 Баланс: <b>{balance:.2f}₽</b>
📅 Хватит на: <b>{days_left} дней</b>
📱 Устройств: <b>{len(devices)}/3</b>
"""
    
    if user['is_active'] and user['subscription_end']:
        profile_text += f"✅ Подписка активна до: <b>{user['subscription_end']}</b>\n"
    elif balance > 0:
        profile_text += f"💡 Добавьте устройство для активации\n"
    else:
        profile_text += f"⚠️ Пополните баланс для использования VPN\n"
    
    # Кнопки
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='💳 Пополнить баланс', callback_data='topup')],
        [InlineKeyboardButton(text='📱 Мои устройства', callback_data='devices')],
        [InlineKeyboardButton(text='🔙 Назад', callback_data='back_to_start')]
    ])
    
    # Удаляем старое сообщение и отправляем новое
    try:
        await callback.message.delete()
    except:
        pass
    
    await callback.message.answer(profile_text, reply_markup=keyboard)
    await callback.answer()


@router.callback_query(F.data == 'topup')
async def show_topup(callback: types.CallbackQuery):
    """Показать варианты пополнения"""
    topup_text = """
💳 <b>Пополнение баланса</b>

Выберите тариф или введите свою сумму:
"""
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='1 месяц — 149₽', callback_data='pay_149')],
        [InlineKeyboardButton(text='3 месяца — 399₽', callback_data='pay_399')],
        [InlineKeyboardButton(text='6 месяцев — 749₽', callback_data='pay_749')],
        [InlineKeyboardButton(text='💰 Своя сумма', callback_data='pay_custom')],
        [InlineKeyboardButton(text='🔙 Назад', callback_data='profile')]
    ])
    
    try:
        await callback.message.edit_text(topup_text, reply_markup=keyboard)
    except:
        await callback.message.answer(topup_text, reply_markup=keyboard)
    
    await callback.answer()


@router.callback_query(F.data.startswith('pay_'))
async def process_payment(callback: types.CallbackQuery):
    """Обработка платежа через Free Kassa"""
    telegram_id = callback.from_user.id
    
    # Определяем сумму
    if callback.data == 'pay_custom':
        # TODO: Реализовать ввод своей суммы
        await callback.answer('Функция в разработке. Используйте готовые тарифы.', show_alert=True)
        return
    
    amount = int(callback.data.split('_')[1])
    
    # Генерируем уникальный order_id в формате: telegram_id_timestamp
    import time
    timestamp = int(time.time())
    order_id = f"{telegram_id}_{timestamp}"
    
    # Создаем pending платеж в БД
    try:
        payment_id = payment_repo.create_payment(
            telegram_id=telegram_id,
            amount=amount,
            tariff=f'Тариф {amount}₽',
            status='pending',
            freekassa_order_id=None  # Будет заполнено при webhook
        )
        logger.info(f"Created pending payment {payment_id} for user {telegram_id}, order_id={order_id}")
    except Exception as e:
        logger.error(f"Error creating pending payment: {e}")
        await callback.answer('❌ Ошибка создания платежа', show_alert=True)
        return
    
    # Генерируем подпись для Free Kassa
    # Формат: MD5(MERCHANT_ID:AMOUNT:SECRET_KEY_1:ORDER_ID)
    merchant_id = config['FREEKASSA_MERCHANT_ID']
    secret_key_1 = config['FREEKASSA_SECRET_KEY_1']
    
    sign_string = f"{merchant_id}:{amount}:{secret_key_1}:{order_id}"
    sign = hashlib.md5(sign_string.encode()).hexdigest()
    
    # Генерируем ссылку на оплату Free Kassa
    payment_url = f"https://pay.freekassa.com/?m={merchant_id}&oa={amount}&o={order_id}&s={sign}"
    
    payment_text = f"""
💳 <b>Оплата {amount}₽</b>

Нажмите кнопку ниже для перехода к оплате.
После оплаты баланс пополнится автоматически в течение 1-2 минут.

📝 Номер заказа: <code>{order_id}</code>
"""
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='💳 Оплатить', url=payment_url)],
        [InlineKeyboardButton(text='🔙 Назад', callback_data='topup')]
    ])
    
    try:
        await callback.message.edit_text(payment_text, reply_markup=keyboard)
    except:
        await callback.message.answer(payment_text, reply_markup=keyboard)
    
    await callback.answer()


@router.callback_query(F.data == 'devices')
async def show_devices(callback: types.CallbackQuery):
    """Показать устройства пользователя"""
    telegram_id = callback.from_user.id
    
    # Получаем устройства
    from database.repositories.device import DeviceRepository
    device_repo = DeviceRepository(db_manager)
    devices = device_repo.get_user_devices(telegram_id)
    
    # Получаем пользователя для проверки баланса
    user = user_repo.get_user(telegram_id)
    
    if not devices:
        devices_text = """
📱 <b>Мои устройства</b>

У вас пока нет подключенных устройств.
Нажмите "Добавить устройство" чтобы получить ключ.
"""
    else:
        devices_text = f"""
📱 <b>Мои устройства ({len(devices)}/3)</b>

"""
        for device in devices:
            devices_text += f"• {device['device_name']}\n"
    
    # Кнопки
    keyboard_buttons = []
    
    # Кнопка добавления устройства (если баланс > 0 и устройств < 3)
    if user['balance'] > 0 and len(devices) < 3:
        keyboard_buttons.append([InlineKeyboardButton(
            text='➕ Добавить устройство',
            callback_data='add_device'
        )])
    elif user['balance'] <= 0:
        keyboard_buttons.append([InlineKeyboardButton(
            text='⚠️ Пополните баланс',
            callback_data='topup'
        )])
    elif len(devices) >= 3:
        devices_text += "\n⚠️ Достигнут лимит устройств (3/3)"
    
    # Кнопки управления устройствами
    for device in devices:
        keyboard_buttons.append([
            InlineKeyboardButton(
                text=f"🔗 {device['device_name']}",
                callback_data=f"device_{device['id']}"
            )
        ])
    
    keyboard_buttons.append([InlineKeyboardButton(text='🔙 Назад', callback_data='profile')])
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
    
    # Отправляем видео с текстом
    video_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'Video.MP4')
    
    try:
        await callback.message.delete()
    except:
        pass
    
    if os.path.exists(video_path):
        video = FSInputFile(video_path)
        await callback.message.answer_video(
            video=video,
            caption=devices_text,
            reply_markup=keyboard
        )
    else:
        await callback.message.answer(devices_text, reply_markup=keyboard)
    
    await callback.answer()


@router.callback_query(F.data == 'add_device')
async def add_device(callback: types.CallbackQuery):
    """Добавить новое устройство — создаёт пользователя в Marzban + Blitz и отдаёт 4 протокола"""
    telegram_id = callback.from_user.id

    user = user_repo.get_user(telegram_id)
    if user['balance'] <= 0:
        await callback.answer('⚠️ Пополните баланс для добавления устройства', show_alert=True)
        return

    from database.repositories.device import DeviceRepository
    device_repo = DeviceRepository(db_manager)
    devices = device_repo.get_user_devices(telegram_id)

    if len(devices) >= 3:
        await callback.answer('⚠️ Достигнут лимит устройств (3/3)', show_alert=True)
        return

    device_number = len(devices) + 1
    device_name = f"Устройство {device_number}"

    await callback.answer('⏳ Создаём устройство...')

    try:
        # ── 1. Marzban ────────────────────────────────────────────────────────
        import aiohttp, json as _json, time as _time

        marzban_url = config['MARZBAN_API_URL'].rstrip('/')
        marzban_user = config['MARZBAN_USERNAME']
        marzban_pass = config['MARZBAN_PASSWORD']

        async with aiohttp.ClientSession() as session:
            # Получаем токен
            async with session.post(
                f"{marzban_url}/api/admin/token",
                data={'username': marzban_user, 'password': marzban_pass}
            ) as r:
                token_data = await r.json()
                token = token_data['access_token']

            headers = {'Authorization': f'Bearer {token}'}
            marzban_username = f"papaha_{telegram_id}_{int(_time.time())}"

            # Создаём пользователя в Marzban
            async with session.post(
                f"{marzban_url}/api/user",
                headers=headers,
                json={
                    "username": marzban_username,
                    "proxies": {"vless": {"flow": "xtls-rprx-vision"}},
                    "data_limit": 0,
                    "expire": None,
                    "status": "active"
                }
            ) as r:
                marzban_data = await r.json()

            links = marzban_data.get('links', [])
            vless_reality = next((l for l in links if 'reality' in l.lower() or 'type=tcp' in l.lower()), None)
            vless_xhttp   = next((l for l in links if 'xhttp' in l.lower() or 'splithttp' in l.lower()), None)
            sub_url = marzban_data.get('subscription_url', '')
            sub_token = sub_url.split('/')[-1] if sub_url else None
            subscription_url = f"https://sub2.papaha.site/sub/{sub_token}" if sub_token else None

        # ── 2. Сохраняем устройство в БД ─────────────────────────────────────
        device_id = device_repo.create_device(
            telegram_id=telegram_id,
            device_name=device_name,
            marzban_username=marzban_username
        )
        device_repo.update_device_keys(
            device_id=device_id,
            vless_key=vless_reality,
            lte_key=vless_xhttp,
            subscription_url=subscription_url
        )

        # ── 3. Формируем сообщение с протоколами ─────────────────────────────
        def deeplink(key):
            return f"https://deeplink.website/link?url_ha={urllib.parse.quote(key)}" if key else None

        lines = [f"✅ <b>{device_name} добавлено!</b>\n"]

        if vless_reality:
            dl = deeplink(vless_reality)
            lines.append(f"🔐 <b>VLESS + Reality</b>\n<code>{vless_reality}</code>\n"
                         + (f'<a href="{dl}">➕ Добавить в HAPP</a>' if dl else ''))

        if vless_xhttp:
            dl = deeplink(vless_xhttp)
            lines.append(f"\n⚡ <b>VLESS + xHTTP</b>\n<code>{vless_xhttp}</code>\n"
                         + (f'<a href="{dl}">➕ Добавить в HAPP</a>' if dl else ''))

        if subscription_url:
            lines.append(f"\n📋 <b>Подписка (все протоколы):</b>\n<code>{subscription_url}</code>")

        lines.append(f"\n📖 <a href=\"{config['INSTRUCTION_URL']}\">Инструкция</a>")

        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text='🔙 К устройствам', callback_data='devices')]
        ])

        try:
            await callback.message.delete()
        except:
            pass

        await callback.message.answer(
            '\n'.join(lines),
            reply_markup=keyboard,
            disable_web_page_preview=True
        )

    except Exception as e:
        logger.error(f"Error adding device: {e}")
        await callback.message.answer('❌ Ошибка добавления устройства. Попробуйте позже.')
    user = user_repo.get_user(telegram_id)
    if user['balance'] <= 0:
        await callback.answer('⚠️ Пополните баланс для добавления устройства', show_alert=True)
        return
    
    # Проверяем количество устройств
    from database.repositories.device import DeviceRepository
    device_repo = DeviceRepository(db_manager)
    devices = device_repo.get_user_devices(telegram_id)
    
    if len(devices) >= 3:
        await callback.answer('⚠️ Достигнут лимит устройств (3/3)', show_alert=True)
        return
    
    # Создаем устройство с автоматическим именем
    device_number = len(devices) + 1
    device_name = f"Устройство {device_number}"
    
    try:
        # Создаем устройство в Marzban
        from marzban.client import MarzbanClient
        marzban = MarzbanClient(
            base_url=config['MARZBAN_URL'],
            username=config['MARZBAN_USERNAME'],
            password=config['MARZBAN_PASSWORD']
        )
        
        # Получаем или создаем пользователя в Marzban
        marzban_username = user['marzban_username']
        vless_key = marzban.add_device_to_user(marzban_username, device_name)
        
        # Сохраняем устройство в БД
        device_id = device_repo.create_device(
            telegram_id=telegram_id,
            device_name=device_name,
            vless_key=vless_key
        )
        
        # Создаем deeplink для HAPP
        import urllib.parse
        deeplink = f"https://deeplink.website/link?url_ha={urllib.parse.quote(vless_key)}"
        
        # Отправляем ключ пользователю
        key_text = f"""
✅ <b>Устройство добавлено!</b>

📱 Название: <b>{device_name}</b>

🔑 <b>VLESS ключ:</b>
<code>{vless_key}</code>

📲 <b>Быстрая настройка:</b>
Нажмите <a href="{deeplink}">ТЫК</a> для автоматической настройки в HAPP

📖 <a href="{config['INSTRUCTION_URL']}">Инструкция по подключению</a>
"""
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text='🔙 К устройствам', callback_data='devices')]
        ])
        
        try:
            await callback.message.delete()
        except:
            pass
        
        await callback.message.answer(key_text, reply_markup=keyboard, disable_web_page_preview=True)
        await callback.answer('✅ Устройство добавлено!')
        
    except Exception as e:
        logger.error(f"Error adding device: {e}")
        await callback.answer('❌ Ошибка добавления устройства', show_alert=True)


@router.callback_query(F.data.startswith('device_'))
async def show_device(callback: types.CallbackQuery):
    """Показать информацию об устройстве"""
    device_id = int(callback.data.split('_')[1])
    telegram_id = callback.from_user.id
    
    # Получаем устройство
    from database.repositories.device import DeviceRepository
    device_repo = DeviceRepository(db_manager)
    device = device_repo.get_device(device_id)
    
    if not device or device['telegram_id'] != telegram_id:
        await callback.answer('❌ Устройство не найдено', show_alert=True)
        return
    
    # Создаем deeplink для HAPP
    import urllib.parse
    deeplink = f"https://deeplink.website/link?url_ha={urllib.parse.quote(device['vless_key'])}"
    
    device_text = f"""
📱 <b>{device['device_name']}</b>

🔑 <b>VLESS ключ:</b>
<code>{device['vless_key']}</code>

📲 <b>Быстрая настройка:</b>
Нажмите <a href="{deeplink}">ТЫК</a> для автоматической настройки в HAPP

📖 <a href="{config['INSTRUCTION_URL']}">Инструкция по подключению</a>
"""
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='🗑 Удалить устройство', callback_data=f"delete_device_{device_id}")],
        [InlineKeyboardButton(text='🔙 К устройствам', callback_data='devices')]
    ])
    
    try:
        await callback.message.edit_text(device_text, reply_markup=keyboard, disable_web_page_preview=True)
    except:
        await callback.message.answer(device_text, reply_markup=keyboard, disable_web_page_preview=True)
    
    await callback.answer()


@router.callback_query(F.data.startswith('delete_device_'))
async def delete_device(callback: types.CallbackQuery):
    """Удалить устройство"""
    device_id = int(callback.data.split('_')[2])
    telegram_id = callback.from_user.id
    
    # Получаем устройство
    from database.repositories.device import DeviceRepository
    device_repo = DeviceRepository(db_manager)
    device = device_repo.get_device(device_id)
    
    if not device or device['telegram_id'] != telegram_id:
        await callback.answer('❌ Устройство не найдено', show_alert=True)
        return
    
    try:
        # Удаляем устройство из Marzban
        from marzban.client import MarzbanClient
        marzban = MarzbanClient(
            base_url=config['MARZBAN_URL'],
            username=config['MARZBAN_USERNAME'],
            password=config['MARZBAN_PASSWORD']
        )
        
        user = user_repo.get_user(telegram_id)
        marzban.remove_device_from_user(user['marzban_username'], device['vless_key'])
        
        # Удаляем из БД
        device_repo.delete_device(device_id)
        
        await callback.answer('✅ Устройство удалено')
        
        # Возвращаемся к списку устройств
        await show_devices(callback)
        
    except Exception as e:
        logger.error(f"Error deleting device: {e}")
        await callback.answer('❌ Ошибка удаления устройства', show_alert=True)


@router.callback_query(F.data == 'back_to_start')
async def back_to_start(callback: types.CallbackQuery):
    """Вернуться к стартовому сообщению"""
    from bot.handlers.start import cmd_start
    
    try:
        await callback.message.delete()
    except:
        pass
    
    fake_message = callback.message
    fake_message.from_user = callback.from_user
    
    await cmd_start(fake_message)
    await callback.answer()


@router.callback_query(F.data == 'earn_ref')
async def earn_ref(callback: types.CallbackQuery):
    """Кнопка 'Заработать' — выдаёт реферальную ссылку и активирует реферальную программу."""
    telegram_id = callback.from_user.id
    await callback.answer()

    user = user_repo.get_user(telegram_id)
    if not user:
        user_repo.create_user(
            telegram_id,
            callback.from_user.username or '',
            callback.from_user.first_name or 'User',
            f'papaha_{telegram_id}'
        )
    user_repo.set_referral_activated(telegram_id)

    link = f"https://t.me/papaha_vpn_bot?start=ref_{telegram_id}"
    text = (
        "💰 <b>Зарабатывайте с PAPAHA VPN</b>\n\n"
        "Приглашайте друзей по вашей персональной ссылке. "
        "За каждого активного пользователя, которого вы пригласили, "
        "вы получаете <b>20% с каждой его оплаты</b> — на свой баланс.\n\n"
        "🔗 <b>Ваша ссылка:</b>\n"
        f"<code>{link}</code>\n\n"
        "📊 Вся статистика — в Личном кабинете, раздел «Рефералы»."
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='🔙 Назад', callback_data='back_to_start')]
    ])
    await callback.message.answer(text, reply_markup=keyboard, disable_web_page_preview=True)
    logger.info(f"User {telegram_id} opened referral link")


@router.callback_query(F.data == 'trial_period')
async def trial_period(callback: types.CallbackQuery):
    """Пробный период — одноразово начисляет 15₽ новому пользователю"""
    telegram_id = callback.from_user.id
    await callback.answer()

    user = user_repo.get_user(telegram_id)
    if not user:
        await callback.message.answer("❌ Сначала нажмите /start")
        return

    # Проверяем что пробный период ещё не использован
    if user.get('trial_used', 0):
        await callback.message.answer("❌ Пробный период уже был использован.")
        return

    # Помечаем как использованный (атомарно)
    success = user_repo.use_trial(telegram_id)
    if not success:
        await callback.message.answer("❌ Пробный период уже был использован.")
        return

    # Начисляем 15₽
    user_repo.increase_balance(telegram_id, 15.0)
    user = user_repo.get_user(telegram_id)
    new_balance = user['balance'] if user else 15.0

    await callback.message.answer(
        f"🎉 <b>Пробный период активирован!</b>\n\n"
        f"💰 На баланс зачислено: <b>15₽</b>\n"
        f"📅 Хватит на 3 дня\n\n"
        f"Заходи в Личный кабинет и добавляй устройства!",
        parse_mode='HTML'
    )
    logger.info(f"User {telegram_id} activated trial period, +15₽")


@router.message(F.text, StateFilter(None))
async def handle_payment_amount(message: types.Message):
    """Обработчик ввода суммы платежа от администратора"""
    telegram_id = message.from_user.id
    
    # Проверяем, ожидается ли ввод суммы от этого админа
    if telegram_id not in payment_amount_waiting:
        return  # Игнорируем сообщение, если не ожидаем ввод суммы
    
    # Проверяем права администратора
    if not is_admin(telegram_id):
        return
    
    # Получаем данные из состояния
    state_data = payment_amount_waiting[telegram_id]
    payment_id = state_data['payment_id']
    notification_message_id = state_data['message_id']
    
    # Пытаемся распарсить сумму
    try:
        amount = float(message.text.strip())
        
        if amount <= 0:
            await message.answer('❌ Сумма должна быть больше нуля. Попробуйте еще раз.')
            return
        
    except ValueError:
        await message.answer('❌ Неверный формат. Отправьте сумму числом (например: 149)')
        return
    
    # Получаем данные платежа
    payment = payment_repo.get_payment(payment_id)
    
    if not payment:
        await message.answer('❌ Платеж не найден')
        del payment_amount_waiting[telegram_id]
        return
    
    if payment['status'] != 'pending':
        await message.answer('❌ Платеж уже обработан')
        del payment_amount_waiting[telegram_id]
        return
    
    # Обновляем платеж
    confirmed_at = datetime.now().isoformat()
    payment_repo.update_payment_status(payment_id, 'confirmed', confirmed_at)
    
    # Обновляем сумму платежа
    try:
        conn = db_manager.get_connection()
        conn.execute(
            "UPDATE payments SET amount = ? WHERE id = ?",
            (amount, payment_id)
        )
        conn.commit()
    except Exception as e:
        logger.error(f"Error updating payment amount: {e}")
        await message.answer('❌ Ошибка обновления суммы платежа')
        del payment_amount_waiting[telegram_id]
        return
    
    # Пополняем баланс пользователя
    user_repo.increase_balance(payment['telegram_id'], amount)

    # Реферальное начисление пригласившему (20%)
    try:
        res = user_repo.credit_referral(payment['telegram_id'], amount)
        if res:
            ref_by, reward = res
            from bot.main import bot as _bot
            await _bot.send_message(
                ref_by,
                f"💰 <b>Реферальное начисление</b>\n\n"
                f"Ваш приглашённый пополнил баланс на {amount:.2f}₽.\n"
                f"Вам начислено <b>+{reward:.2f}₽</b> (20%).",
                parse_mode='HTML'
            )
    except Exception as e:
        logger.error(f"referral credit (admin confirm) failed: {e}")

    # Активируем пользователя если был деактивирован
    user = user_repo.get_user(payment['telegram_id'])
    if user and not user['is_active']:
        user_repo.activate_user(payment['telegram_id'])
    
    # Отправляем уведомление пользователю
    try:
        from bot.main import bot
        
        new_balance = user['balance'] + amount if user else amount
        
        await bot.send_message(
            payment['telegram_id'],
            f"✅ <b>Баланс пополнен!</b>\n\n"
            f"💰 Сумма: {amount:.2f}₽\n"
            f"📊 Новый баланс: {new_balance:.2f}₽\n\n"
            f"Теперь вы можете добавлять устройства и пользоваться VPN!"
        )
        
        logger.info(f"Payment confirmation sent to user {payment['telegram_id']}")
        
    except Exception as e:
        logger.error(f"Error sending confirmation to user: {e}")
    
    # Обновляем сообщение с уведомлением
    try:
        from bot.main import bot
        await bot.edit_message_text(
            chat_id=telegram_id,
            message_id=notification_message_id,
            text=f"{message.text}\n\n✅ <b>Подтверждено</b>\n💰 Сумма: {amount:.2f}₽"
        )
    except Exception as e:
        logger.error(f"Error updating notification message: {e}")
    
    # Отправляем подтверждение админу
    await message.answer(f'✅ Платеж подтвержден на сумму {amount:.2f}₽')
    
    # Удаляем состояние
    del payment_amount_waiting[telegram_id]
    
    logger.info(f"Payment {payment_id} confirmed by admin {telegram_id} with amount {amount}")
