"""
Сервис ежедневного списания баланса (4.97₽ в день)
"""
import asyncio
import sys
import os
from datetime import datetime, timedelta

# Добавляем путь к корню проекта
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.config import config
from utils.logger import logger
from database.manager import DatabaseManager
from database.repositories.user import UserRepository
from database.repositories.device import DeviceRepository
import requests


def get_marzban_token():
    """Получение токена доступа к Marzban API"""
    try:
        response = requests.post(
            f"{config['MARZBAN_API_URL']}/api/admin/token",
            data={
                'username': config['MARZBAN_USERNAME'],
                'password': config['MARZBAN_PASSWORD']
            },
            timeout=10
        )
        response.raise_for_status()
        data = response.json()
        return data['access_token']
    except Exception as e:
        logger.error(f"Failed to get Marzban token: {e}")
        return None


def disable_user_in_marzban(marzban_username: str, token: str) -> bool:
    """Отключение пользователя в Marzban"""
    try:
        # Получаем данные пользователя
        response = requests.get(
            f"{config['MARZBAN_API_URL']}/api/user/{marzban_username}",
            headers={'Authorization': f'Bearer {token}'},
            timeout=10
        )
        
        if response.status_code == 404:
            logger.warning(f"User {marzban_username} not found in Marzban")
            return True
            
        response.raise_for_status()
        user_data = response.json()
        
        # Обновляем статус на disabled
        user_data['status'] = 'disabled'
        
        response = requests.put(
            f"{config['MARZBAN_API_URL']}/api/user/{marzban_username}",
            headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
            json=user_data,
            timeout=10
        )
        response.raise_for_status()
        logger.info(f"User {marzban_username} disabled in Marzban")
        return True
    except Exception as e:
        logger.error(f"Failed to disable user in Marzban: {e}")
        return False


async def charge_daily_fee():
    """Списание ежедневной платы со всех активных пользователей"""
    logger.info("Starting daily charge task...")
    
    db_manager = DatabaseManager(config['DATABASE_PATH'])
    user_repo = UserRepository(db_manager)
    device_repo = DeviceRepository(db_manager)
    
    # Получаем токен Marzban
    marzban_token = get_marzban_token()
    if not marzban_token:
        logger.error("Cannot get Marzban token, skipping daily charge")
        return
    
    try:
        # Получаем всех активных пользователей с устройствами
        conn = db_manager.get_connection()
        cursor = conn.cursor()
        
        query = """
            SELECT DISTINCT u.telegram_id, u.balance, u.is_active
            FROM users u
            INNER JOIN devices d ON u.telegram_id = d.telegram_id
            WHERE u.is_active = 1
        """
        cursor.execute(query)
        users = cursor.fetchall()
        
        charged_count = 0
        disabled_count = 0
        daily_charge = config['DAILY_CHARGE_AMOUNT']
        
        for user in users:
            telegram_id = user[0]
            balance = user[1]
            
            # Списываем плату со всех пользователей (включая админов)
            new_balance = balance - daily_charge
            
            if new_balance < 0:
                new_balance = 0
            
            # Обновляем баланс
            user_repo.update_balance(telegram_id, new_balance)
            charged_count += 1
            logger.info(f"Charged {daily_charge}₽ from user {telegram_id}. New balance: {new_balance}₽")
            
            # Если баланс стал 0, отключаем пользователя
            if new_balance <= 0:
                # Устанавливаем дату обнуления баланса
                cursor.execute(
                    "UPDATE users SET balance_zero_date = ?, is_active = 0 WHERE telegram_id = ?",
                    (datetime.now().isoformat(), telegram_id)
                )
                conn.commit()
                
                # Отключаем все устройства пользователя в Marzban
                devices = device_repo.get_user_devices(telegram_id)
                for device in devices:
                    marzban_username = device['marzban_username']
                    disable_user_in_marzban(marzban_username, marzban_token)
                
                disabled_count += 1
                logger.info(f"User {telegram_id} disabled due to zero balance")
        
        logger.info(f"Daily charge completed. Charged {charged_count} users, disabled {disabled_count} users.")
        
    except Exception as e:
        logger.error(f"Error in daily charge task: {e}")


async def main():
    """Основной цикл сервиса"""
    logger.info("Daily charge service started")
    
    while True:
        try:
            now = datetime.now()

            # Вычисляем время следующего запуска в 00:00
            next_run = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)

            # Запускаем только если сейчас между 00:00 и 00:05 (окно запуска)
            if now.hour == 0 and now.minute < 5:
                await charge_daily_fee()

            # Ждем до следующего запуска
            sleep_seconds = (next_run - datetime.now()).total_seconds()
            logger.info(f"Next charge in {sleep_seconds/3600:.1f} hours")
            await asyncio.sleep(sleep_seconds)
            
        except Exception as e:
            logger.error(f"Error in daily charge service: {e}")
            # В случае ошибки ждем 1 час и пробуем снова
            await asyncio.sleep(3600)


if __name__ == '__main__':
    asyncio.run(main())
