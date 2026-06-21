"""
Обработчики платежей через ЮКассу (Telegram Payments API)
"""
from aiogram import Router, F
from aiogram.types import PreCheckoutQuery, Message, LabeledPrice
from aiogram.filters import Command
from datetime import datetime
from utils.config import config
from utils.logger import logger
from database.manager import DatabaseManager
from database.repositories.user import UserRepository
from database.repositories.payment import PaymentRepository

router = Router()

# Инициализация репозиториев
db_manager = DatabaseManager(config['DATABASE_PATH'])
user_repo = UserRepository(db_manager)
payment_repo = PaymentRepository(db_manager)


@router.pre_checkout_query()
async def process_pre_checkout_query(pre_checkout_query: PreCheckoutQuery):
    """
    Обработка pre_checkout_query - валидация платежа перед оплатой
    """
    try:
        telegram_id = pre_checkout_query.from_user.id
        amount = pre_checkout_query.total_amount / 100  # Telegram передает в копейках
        
        logger.info(f"Pre-checkout query from user {telegram_id}, amount: {amount}₽")
        
        # Проверяем существование пользователя
        user = user_repo.get_user(telegram_id)
        if not user:
            # Создаем пользователя если не существует
            username = pre_checkout_query.from_user.username or ''
            first_name = pre_checkout_query.from_user.first_name or 'User'
            marzban_username = f"papaha_{telegram_id}"
            user_repo.create_user(telegram_id, username, first_name, marzban_username)
        
        # Подтверждаем платеж
        await pre_checkout_query.answer(ok=True)
        logger.info(f"Pre-checkout approved for user {telegram_id}")
        
    except Exception as e:
        logger.error(f"Error in pre_checkout_query: {e}")
        await pre_checkout_query.answer(
            ok=False,
            error_message="Произошла ошибка. Попробуйте позже."
        )


@router.message(F.successful_payment)
async def process_successful_payment(message: Message):
    """
    Обработка successful_payment - зачисление баланса после успешной оплаты
    """
    try:
        telegram_id = message.from_user.id
        payment_info = message.successful_payment
        
        # Сумма в рублях (Telegram передает в копейках)
        amount = payment_info.total_amount / 100
        currency = payment_info.currency
        telegram_payment_charge_id = payment_info.telegram_payment_charge_id
        provider_payment_charge_id = payment_info.provider_payment_charge_id
        
        logger.info(
            f"Successful payment from user {telegram_id}: "
            f"{amount} {currency}, "
            f"TG charge ID: {telegram_payment_charge_id}, "
            f"Provider charge ID: {provider_payment_charge_id}"
        )
        
        # Получаем пользователя
        user = user_repo.get_user(telegram_id)
        if not user:
            logger.error(f"User {telegram_id} not found after payment")
            await message.answer("❌ Ошибка: пользователь не найден")
            return
        
        # Зачисляем баланс
        old_balance = user['balance']
        new_balance = old_balance + amount
        user_repo.update_balance(telegram_id, new_balance)

        # Реферальное начисление пригласившему (20%)
        try:
            res = user_repo.credit_referral(telegram_id, amount)
            if res:
                ref_by, reward = res
                await message.bot.send_message(
                    ref_by,
                    f"💰 <b>Реферальное начисление</b>\n\n"
                    f"Ваш приглашённый пополнил баланс на {amount:.2f}₽.\n"
                    f"Вам начислено <b>+{reward:.2f}₽</b> (20%).",
                    parse_mode='HTML'
                )
        except Exception as e:
            logger.error(f"referral credit (tg payment) failed: {e}")

        # Активируем пользователя если был деактивирован
        if not user['is_active']:
            user_repo.activate_user(telegram_id)
        
        # Создаем запись о платеже
        tariff_name = payment_info.invoice_payload or 'ЮКасса'
        payment_repo.create_payment(
            telegram_id=telegram_id,
            amount=amount,
            tariff=tariff_name,
            status='confirmed'
        )
        
        # Отправляем уведомление пользователю
        days = int(amount / config['DAILY_CHARGE_AMOUNT'])
        await message.answer(
            f"✅ <b>Оплата прошла успешно!</b>\n\n"
            f"💰 Сумма: {amount:.2f}₽\n"
            f"📊 Новый баланс: {new_balance:.2f}₽\n"
            f"📅 Хватит на ~{days} дней\n\n"
            f"Теперь вы можете подключать устройства в Личном кабинете!",
            parse_mode='HTML'
        )
        
        # Отправляем уведомление админам
        for admin_id in config['ADMIN_IDS']:
            try:
                username_tag = f"@{user['username']}" if user['username'] else "нет username"
                await message.bot.send_message(
                    admin_id,
                    f"💰 <b>Новый платеж!</b>\n\n"
                    f"👤 Пользователь: {user['first_name']}\n"
                    f"📱 Username: {username_tag}\n"
                    f"🆔 ID: <code>{telegram_id}</code>\n"
                    f"💵 Сумма: {amount:.2f}₽\n"
                    f"📊 Новый баланс: {new_balance:.2f}₽\n"
                    f"🔑 Provider ID: <code>{provider_payment_charge_id}</code>",
                    parse_mode='HTML'
                )
            except Exception as e:
                logger.error(f"Failed to notify admin {admin_id}: {e}")
        
        logger.info(
            f"Payment processed successfully: "
            f"user={telegram_id}, amount={amount}, new_balance={new_balance}"
        )
        
    except Exception as e:
        logger.error(f"Error processing successful payment: {e}")
        await message.answer(
            "❌ Произошла ошибка при обработке платежа. "
            "Обратитесь в поддержку."
        )
