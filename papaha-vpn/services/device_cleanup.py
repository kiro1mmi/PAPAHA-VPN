"""
Сервис автоматического удаления устройств через 3 дня после обнуления баланса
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


def delete_device_from_marzban(marzban_username: str, token: str) -> bool:
    """Удаление устройства из Marzban"""
    try:
        response = requests.delete(
            f"{config['MARZBAN_API_URL']}/api/user/{marzban_username}",
            headers={'Authorization': f'Bearer {token}'},
            timeout=10
        )
        if response.status_code == 404:
            logger.warning(f"Device {marzban_username} not found in Marzban")
            return True
        response.raise_for_status()
        logger.info(f"Device {marzban_username} deleted from Marzban")
        return True
    except Exception as e:
        logger.error(f"Failed to delete device from Marzban: {e}")
        return False


async def cleanup_expired_devices():
    """Удаление устройств пользователей с балансом 0 более 3 дней"""
    logger.info("Starting device cleanup task...")
    
    db_manager = DatabaseManager(config['DATABASE_PATH'])
    user_repo = UserRepository(db_manager)
    device_repo = DeviceRepository(db_manager)
    
    # Получаем токен Marzban
    marzban_token = get_marzban_token()
    if not marzban_token:
        logger.error("Cannot get Marzban token, skipping cleanup")
        return
    
    try:
        # Получаем всех пользователей с балансом 0
        conn = db_manager.get_connection()
        cursor = conn.cursor()
        
        query = """
            SELECT telegram_id, balance, balance_zero_date
            FROM users
            WHERE balance <= 0 AND balance_zero_date IS NOT NULL
        """
        cursor.execute(query)
        users = cursor.fetchall()
        
        now = datetime.now()
        deleted_count = 0
        
        for user in users:
            telegram_id = user[0]
            balance_zero_date_str = user[2]
            
            # Пропускаем админов
            if telegram_id in config['ADMIN_IDS']:
                continue
            
            # Парсим дату
            try:
                balance_zero_date = datetime.fromisoformat(balance_zero_date_str)
            except:
                logger.error(f"Invalid balance_zero_date for user {telegram_id}")
                continue
            
            # Проверяем, прошло ли 3 дня
            days_passed = (now - balance_zero_date).days
            
            if days_passed >= 3:
                logger.info(f"User {telegram_id} has zero balance for {days_passed} days, deleting devices...")
                
                # Получаем все устройства пользователя
                devices = device_repo.get_user_devices(telegram_id)
                
                for device in devices:
                    device_id = device['id']
                    marzban_username = device['marzban_username']
                    
                    # Удаляем из Marzban
                    delete_device_from_marzban(marzban_username, marzban_token)
                    
                    # Удаляем из БД
                    device_repo.delete_device(device_id)
                    deleted_count += 1
                    logger.info(f"Device {device_id} deleted for user {telegram_id}")
        
        logger.info(f"Device cleanup completed. Deleted {deleted_count} devices.")
        
    except Exception as e:
        logger.error(f"Error in cleanup task: {e}")


async def main():
    """Основной цикл сервиса"""
    logger.info("Device cleanup service started")
    
    while True:
        try:
            await cleanup_expired_devices()
        except Exception as e:
            logger.error(f"Error in cleanup service: {e}")
        
        # Проверяем каждые 6 часов
        await asyncio.sleep(6 * 60 * 60)


if __name__ == '__main__':
    asyncio.run(main())
