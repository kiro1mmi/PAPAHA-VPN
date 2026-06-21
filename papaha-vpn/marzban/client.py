"""
Клиент для работы с Marzban API
"""
import aiohttp
import base64
from typing import Optional, Dict
from utils.logger import logger


class MarzbanClient:
    """Клиент для работы с Marzban API"""
    
    def __init__(self, api_url: str, username: str, password: str):
        """
        Инициализация клиента
        
        Args:
            api_url: URL Marzban API (http://127.0.0.1:8000)
            username: Имя пользователя для аутентификации
            password: Пароль для аутентификации
        """
        self.api_url = api_url.rstrip('/')
        self.auth_header = self._create_auth_header(username, password)
        self.session: Optional[aiohttp.ClientSession] = None
    
    def _create_auth_header(self, username: str, password: str) -> str:
        """Создание заголовка Basic Auth"""
        credentials = f"{username}:{password}"
        encoded = base64.b64encode(credentials.encode()).decode()
        return f"Basic {encoded}"
    
    async def _get_session(self) -> aiohttp.ClientSession:
        """Получение или создание сессии"""
        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession(
                headers={'Authorization': self.auth_header}
            )
        return self.session
    
    async def create_user(self, username: str) -> Dict:
        """
        Создание пользователя в Marzban со всеми протоколами
        
        Args:
            username: Имя пользователя (papaha_{telegram_id})
            
        Returns:
            Dict: {
                'username': str, 
                'vless_key': str,
                'shadowsocks_key': str,
                'hysteria2_key': str,
                'subscription_url': str
            }
            
        Raises:
            Exception: Если создание не удалось
        """
        session = await self._get_session()
        
        # Включаем все протоколы - Marzban сам распределит по доступным inbound'ам
        payload = {
            "username": username,
            "proxies": {
                "vless": {},
                "shadowsocks": {},
                "hysteria2": {}
            },
            "data_limit": 0,
            "expire": None,
            "status": "active"
        }
        
        try:
            async with session.post(
                f"{self.api_url}/api/user",
                json=payload
            ) as response:
                if response.status != 201:
                    error_text = await response.text()
                    logger.error(f"Failed to create user in Marzban: {error_text}")
                    raise Exception(f"Marzban API error: {error_text}")
                
                data = await response.json()
                logger.info(f"User {username} created in Marzban with all protocols")
                
                # Парсим ключи по протоколам
                links = data.get('links', [])
                result = {
                    'username': data['username'],
                    'vless_key': None,
                    'shadowsocks_key': None,
                    'hysteria2_key': None,
                    'subscription_url': data.get('subscription_url')
                }
                
                # Распределяем ключи по протоколам
                for link in links:
                    if link.startswith('vless://'):
                        result['vless_key'] = link
                    elif link.startswith('ss://'):
                        result['shadowsocks_key'] = link
                    elif link.startswith('hysteria2://') or link.startswith('hy2://'):
                        result['hysteria2_key'] = link
                
                logger.info(f"Generated keys - VLESS: {bool(result['vless_key'])}, SS: {bool(result['shadowsocks_key'])}, HY2: {bool(result['hysteria2_key'])}")
                
                return result
                
        except aiohttp.ClientError as e:
            logger.error(f"Network error creating user: {e}")
            raise Exception(f"Network error: {e}")
    
    async def get_user(self, username: str) -> Dict:
        """
        Получение данных пользователя со всеми протоколами
        
        Args:
            username: Имя пользователя
            
        Returns:
            Dict: {
                'username': str, 
                'status': str, 
                'vless_key': str,
                'shadowsocks_key': str,
                'hysteria2_key': str,
                'used_traffic': int
            }
            
        Raises:
            Exception: Если пользователь не найден или ошибка API
        """
        session = await self._get_session()
        
        try:
            async with session.get(
                f"{self.api_url}/api/user/{username}"
            ) as response:
                if response.status == 404:
                    logger.warning(f"User {username} not found in Marzban")
                    raise Exception(f"User {username} not found")
                
                if response.status != 200:
                    error_text = await response.text()
                    logger.error(f"Failed to get user from Marzban: {error_text}")
                    raise Exception(f"Marzban API error: {error_text}")
                
                data = await response.json()
                
                # Парсим ключи по протоколам
                links = data.get('links', [])
                result = {
                    'username': data['username'],
                    'status': data['status'],
                    'vless_key': None,
                    'shadowsocks_key': None,
                    'hysteria2_key': None,
                    'used_traffic': data.get('used_traffic', 0),
                    'data_limit': data.get('data_limit', 0)
                }
                
                # Распределяем ключи по протоколам
                for link in links:
                    if link.startswith('vless://'):
                        result['vless_key'] = link
                    elif link.startswith('ss://'):
                        result['shadowsocks_key'] = link
                    elif link.startswith('hysteria2://') or link.startswith('hy2://'):
                        result['hysteria2_key'] = link
                
                return result
                
        except aiohttp.ClientError as e:
            logger.error(f"Network error getting user: {e}")
            raise Exception(f"Network error: {e}")
    
    async def update_user(self, username: str, is_active: bool) -> bool:
        """
        Обновление статуса пользователя
        
        Args:
            username: Имя пользователя
            is_active: Активен ли пользователь
            
        Returns:
            bool: True если обновление успешно
            
        Raises:
            Exception: Если обновление не удалось
        """
        session = await self._get_session()
        
        payload = {
            "status": "active" if is_active else "disabled"
        }
        
        try:
            async with session.put(
                f"{self.api_url}/api/user/{username}",
                json=payload
            ) as response:
                if response.status != 200:
                    error_text = await response.text()
                    logger.error(f"Failed to update user in Marzban: {error_text}")
                    raise Exception(f"Marzban API error: {error_text}")
                
                logger.info(f"User {username} updated in Marzban: {'active' if is_active else 'disabled'}")
                return True
                
        except aiohttp.ClientError as e:
            logger.error(f"Network error updating user: {e}")
            raise Exception(f"Network error: {e}")
    
    async def delete_user(self, username: str) -> bool:
        """
        Удаление пользователя
        
        Args:
            username: Имя пользователя
            
        Returns:
            bool: True если удаление успешно
        """
        session = await self._get_session()
        
        try:
            async with session.delete(
                f"{self.api_url}/api/user/{username}"
            ) as response:
                if response.status == 404:
                    logger.warning(f"User {username} not found in Marzban, skipping deletion")
                    return True
                
                if response.status != 200:
                    error_text = await response.text()
                    logger.error(f"Failed to delete user from Marzban: {error_text}")
                    raise Exception(f"Marzban API error: {error_text}")
                
                logger.info(f"User {username} deleted from Marzban")
                return True
                
        except aiohttp.ClientError as e:
            logger.error(f"Network error deleting user: {e}")
            raise Exception(f"Network error: {e}")
    
    async def close(self):
        """Закрытие сессии"""
        if self.session and not self.session.closed:
            await self.session.close()
            logger.info("Marzban client session closed")
