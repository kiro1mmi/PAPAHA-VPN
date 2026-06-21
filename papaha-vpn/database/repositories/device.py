"""
Репозиторий для работы с устройствами
"""
from datetime import datetime
from typing import Optional, List, Dict
from database.manager import DatabaseManager
from utils.logger import logger


class DeviceRepository:
    """Репозиторий устройств"""
    
    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager
    
    def create_device(
        self,
        telegram_id: int,
        device_name: str,
        marzban_username: str
    ) -> int:
        """
        Создание устройства
        
        Args:
            telegram_id: Telegram ID пользователя
            device_name: Название устройства
            marzban_username: Имя пользователя в Marzban
            
        Returns:
            int: ID созданного устройства
        """
        try:
            created_at = datetime.now().isoformat()
            
            query = """
                INSERT INTO devices (telegram_id, device_name, marzban_username, created_at)
                VALUES (?, ?, ?, ?)
            """
            
            # Используем прямое подключение для получения lastrowid
            conn = self.db.get_connection()
            cursor = conn.cursor()
            cursor.execute(query, (telegram_id, device_name, marzban_username, created_at))
            conn.commit()
            device_id = cursor.lastrowid
            
            logger.info(f"Device {device_id} created for user {telegram_id}")
            return device_id
            
        except Exception as e:
            logger.error(f"Error creating device: {e}")
            raise
    
    def delete_device(self, device_id: int) -> Optional[str]:
        """
        Удаление устройства, возвращает marzban_username для удаления из Marzban
        
        Args:
            device_id: ID устройства
            
        Returns:
            Optional[str]: marzban_username если устройство найдено, иначе None
        """
        try:
            conn = self.db.get_connection()
            cursor = conn.cursor()
            
            # Сначала получаем marzban_username
            cursor.execute("SELECT marzban_username FROM devices WHERE id = ?", (device_id,))
            result = cursor.fetchone()
            
            if not result:
                logger.warning(f"Device {device_id} not found")
                return None
            
            marzban_username = result[0]
            
            # Удаляем устройство
            cursor.execute("DELETE FROM devices WHERE id = ?", (device_id,))
            conn.commit()
            
            logger.info(f"Device {device_id} deleted from database")
            return marzban_username
            
        except Exception as e:
            logger.error(f"Error deleting device: {e}")
            return None
    
    def get_device(self, device_id: int) -> Optional[Dict]:
        """
        Получение устройства по ID
        
        Args:
            device_id: ID устройства
            
        Returns:
            Optional[Dict]: Данные устройства или None
        """
        try:
            query = """
                SELECT id, telegram_id, device_name, marzban_username, created_at
                FROM devices
                WHERE id = ?
            """
            results = self.db.execute_query(query, (device_id,))
            return results[0] if results else None
            
        except Exception as e:
            logger.error(f"Error getting device: {e}")
            return None
    
    def get_user_devices(self, telegram_id: int) -> List[Dict]:
        """
        Получение всех устройств пользователя со всеми протоколами
        
        Args:
            telegram_id: Telegram ID пользователя
            
        Returns:
            List[Dict]: Список устройств с ключами всех протоколов и subscription URL
        """
        try:
            query = """
                SELECT id, device_name, marzban_username, created_at, 
                       vless_key, shadowsocks_key, hysteria2_key, lte_key, subscription_url
                FROM devices
                WHERE telegram_id = ?
                ORDER BY created_at ASC
            """
            return self.db.execute_query(query, (telegram_id,))
            
        except Exception as e:
            logger.error(f"Error getting user devices: {e}")
            return []
    
    def count_user_devices(self, telegram_id: int) -> int:
        """
        Подсчет количества устройств пользователя
        
        Args:
            telegram_id: Telegram ID пользователя
            
        Returns:
            int: Количество устройств
        """
        try:
            query = "SELECT COUNT(*) as count FROM devices WHERE telegram_id = ?"
            results = self.db.execute_query(query, (telegram_id,))
            return results[0]['count'] if results else 0
            
        except Exception as e:
            logger.error(f"Error counting user devices: {e}")
            return 0
    
    def update_device_keys(
        self, 
        device_id: int, 
        vless_key: str = None,
        shadowsocks_key: str = None,
        hysteria2_key: str = None,
        lte_key: str = None,
        subscription_url: str = None
    ) -> bool:
        """
        Обновление ключей всех протоколов устройства и subscription URL
        
        Args:
            device_id: ID устройства
            vless_key: VLESS ключ (Reality)
            shadowsocks_key: Shadowsocks ключ
            hysteria2_key: Hysteria2 ключ
            lte_key: LTE VLESS ключ (xHTTP)
            subscription_url: Subscription ссылка
            
        Returns:
            bool: True если обновление успешно
        """
        try:
            updates = []
            params = []
            
            if vless_key:
                updates.append("vless_key = ?")
                params.append(vless_key)
            if shadowsocks_key:
                updates.append("shadowsocks_key = ?")
                params.append(shadowsocks_key)
            if hysteria2_key:
                updates.append("hysteria2_key = ?")
                params.append(hysteria2_key)
            if lte_key:
                updates.append("lte_key = ?")
                params.append(lte_key)
            if subscription_url:
                updates.append("subscription_url = ?")
                params.append(subscription_url)
            
            if not updates:
                return True
            
            params.append(device_id)
            query = f"UPDATE devices SET {', '.join(updates)} WHERE id = ?"
            self.db.execute_query(query, tuple(params))
            logger.info(f"Protocol keys and subscription updated for device {device_id}")
            return True
            
        except Exception as e:
            logger.error(f"Error updating device keys: {e}")
            return False
