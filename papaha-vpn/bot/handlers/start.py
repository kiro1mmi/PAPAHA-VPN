"""
Обработчик команды /start
"""
from aiogram import Router, types
from aiogram.filters import Command, CommandObject
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo, FSInputFile
from utils.config import config
from utils.logger import logger
from database.manager import DatabaseManager
from database.repositories.user import UserRepository
import os

router = Router()

db_manager = DatabaseManager(config['DATABASE_PATH'])
user_repo = UserRepository(db_manager)


@router.message(Command('help'))
async def cmd_help(message: types.Message):
    """Помощь и FAQ"""
    help_text = """
❓ <b>Помощь по PAPAHA VPN</b>

<b>📱 Как начать пользоваться:</b>
1. Пополните баланс в Личном кабинете
2. Скачайте приложение с app.papaha.site
3. Войдите по вашему ID из бота
4. Нажмите кнопку подключения

<b>💰 Тарификация:</b>
• 4.97₽ в день при активном использовании
• Списание только за дни подключения
• Неограниченный трафик

<b>📋 Доступные команды:</b>
/start - Главное меню
/status - Мой статус и баланс
/referral - Реферальная программа
/help - Эта справка
/support - Связь с поддержкой

<b>❓ Частые вопросы:</b>
• <b>Не подключается?</b> Проверьте баланс и интернет
• <b>Медленно работает?</b> Попробуйте другой сервер
• <b>Как добавить устройство?</b> Используйте один ID на всех устройствах

📞 Поддержка: @mgkurbanov
"""
    await message.answer(help_text, parse_mode='HTML')


@router.message(Command('status'))
async def cmd_status(message: types.Message):
    """Статус пользователя"""
    telegram_id = message.from_user.id
    user = user_repo.get_user(telegram_id)
    
    if not user:
        await message.answer('❌ Пользователь не найден. Используйте /start')
        return
    
    days_remaining = int(user['balance'] / 4.97) if user['balance'] > 0 else 0
    status_emoji = '✅' if user['is_active'] else '❌'
    status_text = 'Активна' if user['is_active'] else 'Неактивна'
    
    status_msg = f"""
📊 <b>Ваш статус</b>

{status_emoji} Подписка: {status_text}
💰 Баланс: {user['balance']:.2f}₽
📅 Осталось дней: ~{days_remaining}
🆔 Ваш ID: <code>{user['marzban_username']}</code>

💡 <b>Ваш ID для входа в приложения:</b>
Используйте этот ID для входа на всех устройствах (Android, Windows, TV)

📱 Скачать приложение: app.papaha.site
"""
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='💰 Пополнить баланс', web_app=WebAppInfo(url=config['MINI_APP_URL']))],
        [InlineKeyboardButton(text='📱 Скачать приложение', url='https://app.papaha.site/')]
    ])
    
    await message.answer(status_msg, parse_mode='HTML', reply_markup=keyboard)


@router.message(Command('referral'))
async def cmd_referral(message: types.Message):
    """Реферальная программа"""
    telegram_id = message.from_user.id
    user = user_repo.get_user(telegram_id)
    
    if not user:
        await message.answer('❌ Используйте /start для начала')
        return
    
    # Получаем статистику рефералов
    ref_link = f"https://t.me/{(await message.bot.get_me()).username}?start=ref_{telegram_id}"
    
    # Считаем рефералов и заработок
    conn = db_manager.get_connection()
    cursor = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(referral_earnings), 0) FROM users WHERE referred_by = ?",
        (telegram_id,)
    )
    ref_count, ref_earnings = cursor.fetchone()
    
    referral_msg = f"""
💰 <b>Реферальная программа</b>

Приглашайте друзей и получайте <b>20% с каждой их оплаты</b> — навсегда!

📊 <b>Ваша статистика:</b>
👥 Приглашено друзей: {ref_count}
💵 Заработано: {ref_earnings:.2f}₽

🔗 <b>Ваша реферальная ссылка:</b>
<code>{ref_link}</code>

<b>Как это работает:</b>
1. Поделитесь ссылкой с другом
2. Друг регистрируется по вашей ссылке
3. Когда друг пополняет баланс, вам начисляется 20%
4. Бонусы начисляются с каждого пополнения — навсегда!

💡 <b>Бонус для друга:</b>
Ваш друг получит +50₽ при первом пополнении!
"""
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='📤 Поделиться ссылкой', 
                            url=f'https://t.me/share/url?url={ref_link}&text=Присоединяйся к PAPAHA VPN! Получи +50₽ при первом пополнении')]
    ])
    
    await message.answer(referral_msg, parse_mode='HTML', reply_markup=keyboard)


@router.message(Command('support'))
async def cmd_support(message: types.Message):
    """Контакты поддержки"""
    support_msg = """
📞 <b>Служба поддержки</b>

💬 Telegram: @mgkurbanov
📧 Email: support@papaha.site
🌐 Сайт: papaha.site

<b>Время ответа:</b>
Обычно отвечаем в течение 1-2 часов

<b>Перед обращением:</b>
• Проверьте раздел /help
• Укажите ваш ID: <code>{user_id}</code>
• Опишите проблему подробно

📱 Также можете написать в наш канал новостей
"""
    user = user_repo.get_user(message.from_user.id)
    user_id = user['marzban_username'] if user else 'неизвестен'
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='💬 Написать в поддержку', url='https://t.me/mgkurbanov')],
        [InlineKeyboardButton(text='📢 Канал новостей', url=config['NEWS_CHANNEL'])]
    ])
    
    await message.answer(support_msg.format(user_id=user_id), parse_mode='HTML', reply_markup=keyboard)


@router.message(Command('start'))
async def cmd_start(message: types.Message, command: CommandObject = None):
    telegram_id = message.from_user.id
    username = message.from_user.username
    first_name = message.from_user.first_name

    logger.info(f"User {telegram_id} ({username}) started the bot")

    # Создаём пользователя, если он новый (для трекинга рефералов и пробного периода)
    user = user_repo.get_user(telegram_id)
    is_new = user is None
    if is_new:
        user_repo.create_user(telegram_id, username or '', first_name or 'User', f'papaha_{telegram_id}')

    # Захват реферала из /start ref_<id> (только для новых пользователей)
    try:
        payload = command.args if command else None
        if payload and payload.startswith('ref_'):
            ref_by = int(payload[4:])
            if ref_by != telegram_id:
                if user_repo.set_referred_by(telegram_id, ref_by):
                    logger.info(f"User {telegram_id} referred by {ref_by}")
    except Exception as e:
        logger.error(f"referral capture error: {e}")

    user = user_repo.get_user(telegram_id)
    keyboard_buttons = []

    keyboard_buttons.append([InlineKeyboardButton(
        text='🏔 Личный кабинет',
        web_app=WebAppInfo(url=config['MINI_APP_URL'])
    )])

    keyboard_buttons.append([
        InlineKeyboardButton(text='📢 Новости', url=config['NEWS_CHANNEL']),
        InlineKeyboardButton(text='💝 Благотворительность', url=config['CHARITY_CHANNEL'])
    ])

    trial_used = user.get('trial_used', 0) if user else 0

    keyboard_buttons.append([
        InlineKeyboardButton(text='🎁 Промокоды', callback_data='enter_promocode'),
        *([] if trial_used else [InlineKeyboardButton(text='🆓 Пробный период (3 дня)', callback_data='trial_period')])
    ])

    keyboard_buttons.append([InlineKeyboardButton(text='💰 Заработать', callback_data='earn_ref')])

    keyboard_buttons.append([InlineKeyboardButton(
        text='📖 Инструкция',
        url=config['INSTRUCTION_URL']
    )])

    keyboard_buttons.append([InlineKeyboardButton(
        text='📱 Приложение',
        url='https://app.papaha.site/'
    )])

    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)

    welcome_text = f"""🏔 <b>PapahaVPN — Привет, {first_name}!</b>

💳 <b>Тарифы:</b>
• 1 месяц — 149₽
• 3 месяца — 399₽
• 6 месяцев — 749₽

⚡️ <b>Зайди в Личный кабинет, пополни баланс и забудь о границах!</b>
"""
    
    # Отправляем видео с текстом и кнопками
    # Видео находится в корне проекта (на уровень выше bot/)
    video_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), '..', 'Video.MP4')
    video_path = os.path.abspath(video_path)
    
    logger.info(f"Looking for video at: {video_path}")
    
    if os.path.exists(video_path):
        # Пробуем отправить видео с retry
        max_retries = 3
        for attempt in range(max_retries):
            try:
                video = FSInputFile(video_path)
                await message.answer_video(
                    video=video,
                    caption=welcome_text,
                    reply_markup=keyboard,
                    parse_mode='HTML',
                    read_timeout=30,
                    write_timeout=30
                )
                logger.info(f"Video sent to user {telegram_id}")
                break  # Успешно отправлено
            except Exception as e:
                logger.error(f"Failed to send video to user {telegram_id} (attempt {attempt + 1}/{max_retries}): {e}")
                if attempt == max_retries - 1:
                    # Последняя попытка не удалась - отправляем просто текст
                    await message.answer(welcome_text, reply_markup=keyboard, parse_mode='HTML')
                    logger.warning(f"Sent text without video to user {telegram_id} after {max_retries} failed attempts")
    else:
        logger.warning(f"Video file not found at {video_path}")
        # Если видео не найдено, отправляем просто текст
        await message.answer(welcome_text, reply_markup=keyboard, parse_mode='HTML')
