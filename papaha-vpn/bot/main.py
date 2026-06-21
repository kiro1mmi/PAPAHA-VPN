"""
Главный файл Telegram бота PapahaVPN
"""
import asyncio
from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.storage.memory import MemoryStorage
from utils.config import config
from utils.logger import logger
from database.manager import DatabaseManager
from database.repositories.user import UserRepository
from database.repositories.device import DeviceRepository
from database.repositories.payment import PaymentRepository
from marzban.client import MarzbanClient
from marzban.retry_handler import MarzbanRetryHandler

# Импорт обработчиков
from bot.handlers import start, admin, callbacks, payments, promocode

# Инициализация бота
bot = Bot(token=config['TELEGRAM_BOT_TOKEN'], default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher(storage=MemoryStorage())

# Инициализация БД
db_manager = DatabaseManager(config['DATABASE_PATH'])
user_repo = UserRepository(db_manager)
device_repo = DeviceRepository(db_manager)
payment_repo = PaymentRepository(db_manager)

# Инициализация Marzban клиента
marzban_client = MarzbanClient(
    api_url=config['MARZBAN_API_URL'],
    username=config['MARZBAN_USERNAME'],
    password=config['MARZBAN_PASSWORD']
)
retry_handler = MarzbanRetryHandler()

# Регистрация обработчиков
dp.include_router(start.router)
dp.include_router(admin.router)
dp.include_router(promocode.router)
dp.include_router(callbacks.router)
dp.include_router(payments.router)


async def main():
    """Запуск бота"""
    logger.info("Starting PapahaVPN bot...")
    
    try:
        # Запуск polling
        await dp.start_polling(bot)
    finally:
        # Закрытие соединений
        await marzban_client.close()
        db_manager.close()
        await bot.session.close()
        logger.info("Bot stopped")


if __name__ == '__main__':
    asyncio.run(main())
