"""
Обработчик промокодов
"""
from aiogram import Router, types, F
from aiogram.filters import Command
import re
from utils.logger import logger
from database.manager import DatabaseManager
from database.repositories.user import UserRepository
from database.repositories.promocode import PromocodeRepository
from utils.config import config

router = Router()

# Инициализация репозиториев
db_manager = DatabaseManager(config['DATABASE_PATH'])
user_repo = UserRepository(db_manager)
promocode_repo = PromocodeRepository(db_manager)

# Паттерн промокода: ровно 7 символов, только буквы и цифры (латиница)
PROMO_PATTERN = re.compile(r'^[A-Z0-9]{7}$')


@router.callback_query(F.data == 'enter_promocode')
async def enter_promocode_callback(callback: types.CallbackQuery):
    """Обработчик нажатия на кнопку Промокоды"""
    logger.info(f"User {callback.from_user.id} pressed promocode button")
    await callback.answer()
    await callback.message.answer(
        "🎁 <b>Введите промокод:</b>\n\n"
        "Промокод состоит из 7 символов (буквы и цифры).",
        parse_mode='HTML'
    )


@router.message(F.text)
async def process_promocode(message: types.Message):
    """Обработка любого текстового сообщения — проверяем на промокод"""
    code = message.text.strip().upper()

    # Если не похоже на промокод — игнорируем
    if not PROMO_PATTERN.match(code):
        return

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
        else:
            await message.answer(f"❌ {msg}", parse_mode='HTML')
            logger.warning(f"User {telegram_id} failed promocode {code}: {msg}")

    except Exception as e:
        logger.error(f"Error processing promocode {code} for user {telegram_id}: {e}")
        await message.answer("❌ Ошибка при активации промокода. Попробуйте позже.", parse_mode='HTML')
