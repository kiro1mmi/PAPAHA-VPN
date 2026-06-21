"""
Репозиторий для работы с пользователями
"""
from datetime import datetime
from typing import Optional, List, Dict
from database.manager import DatabaseManager
from utils.logger import logger


class UserRepository:
    """Репозиторий пользователей"""
    
    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager
    
    def create_user(
        self,
        telegram_id: int,
        username: str,
        first_name: str,
        marzban_username: str
    ) -> bool:
        """
        Создание пользователя
        
        Args:
            telegram_id: Telegram ID
            username: Telegram username
            first_name: Имя пользователя
            marzban_username: Имя пользователя в Marzban
            
        Returns:
            bool: True если создание успешно
        """
        try:
            created_at = datetime.now().isoformat()
            
            query = """
                INSERT OR IGNORE INTO users 
                (telegram_id, username, first_name, marzban_username, created_at)
                VALUES (?, ?, ?, ?, ?)
            """
            
            self.db.execute_query(
                query,
                (telegram_id, username, first_name, marzban_username, created_at)
            )
            
            logger.info(f"User {telegram_id} created successfully")
            return True
            
        except Exception as e:
            logger.error(f"Error creating user: {e}")
            return False
    
    def get_user(self, telegram_id: int) -> Optional[Dict]:
        """
        Получение пользователя
        
        Args:
            telegram_id: Telegram ID
            
        Returns:
            Optional[Dict]: Данные пользователя или None
        """
        try:
            query = """
                SELECT telegram_id, username, first_name, marzban_username,
                       balance, subscription_end, is_active, created_at,
                       last_notified, last_charge_date
                FROM users
                WHERE telegram_id = ?
            """
            
            results = self.db.execute_query(query, (telegram_id,))
            return results[0] if results else None
            
        except Exception as e:
            logger.error(f"Error getting user: {e}")
            return None
    
    def get_user_by_username(self, username: str) -> Optional[Dict]:
        """
        Получение пользователя по username
        
        Args:
            username: Telegram username (без @)
            
        Returns:
            Optional[Dict]: Данные пользователя или None
        """
        try:
            query = """
                SELECT telegram_id, username, first_name, marzban_username,
                       balance, subscription_end, is_active, created_at,
                       last_notified, last_charge_date
                FROM users
                WHERE username = ?
            """
            
            results = self.db.execute_query(query, (username,))
            return results[0] if results else None
            
        except Exception as e:
            logger.error(f"Error getting user by username: {e}")
            return None
    
    def update_balance(self, telegram_id: int, new_balance: float) -> bool:
        """
        Обновление баланса пользователя
        
        Args:
            telegram_id: Telegram ID
            new_balance: Новый баланс
            
        Returns:
            bool: True если обновление успешно
        """
        try:
            # Получаем текущий баланс
            user = self.get_user(telegram_id)
            old_balance = user['balance'] if user else 0
            
            # Если баланс стал 0 или меньше, устанавливаем balance_zero_date
            if new_balance <= 0 and old_balance > 0:
                balance_zero_date = datetime.now().isoformat()
                query = "UPDATE users SET balance = ?, balance_zero_date = ? WHERE telegram_id = ?"
                self.db.execute_query(query, (new_balance, balance_zero_date, telegram_id))
                logger.info(f"Balance updated for user {telegram_id}: {new_balance}, zero date set")
            # Если баланс пополнен, сбрасываем balance_zero_date
            elif new_balance > 0 and old_balance <= 0:
                query = "UPDATE users SET balance = ?, balance_zero_date = NULL WHERE telegram_id = ?"
                self.db.execute_query(query, (new_balance, telegram_id))
                logger.info(f"Balance updated for user {telegram_id}: {new_balance}, zero date cleared")
            else:
                query = "UPDATE users SET balance = ? WHERE telegram_id = ?"
                self.db.execute_query(query, (new_balance, telegram_id))
                logger.info(f"Balance updated for user {telegram_id}: {new_balance}")
            
            return True
            
        except Exception as e:
            logger.error(f"Error updating balance: {e}")
            return False
    
    def increase_balance(self, telegram_id: int, amount: float) -> bool:
        """
        Увеличение баланса пользователя
        
        Args:
            telegram_id: Telegram ID
            amount: Сумма пополнения
            
        Returns:
            bool: True если обновление успешно
        """
        try:
            query = "UPDATE users SET balance = balance + ? WHERE telegram_id = ?"
            self.db.execute_query(query, (amount, telegram_id))
            logger.info(f"Balance increased for user {telegram_id}: +{amount}")
            return True
            
        except Exception as e:
            logger.error(f"Error increasing balance: {e}")
            return False
    
    def deactivate_user(self, telegram_id: int) -> bool:
        """
        Деактивация пользователя
        
        Args:
            telegram_id: Telegram ID
            
        Returns:
            bool: True если деактивация успешна
        """
        try:
            subscription_end = datetime.now().isoformat()
            query = """
                UPDATE users 
                SET is_active = 0, subscription_end = ?
                WHERE telegram_id = ?
            """
            self.db.execute_query(query, (subscription_end, telegram_id))
            logger.info(f"User {telegram_id} deactivated")
            return True
            
        except Exception as e:
            logger.error(f"Error deactivating user: {e}")
            return False
    
    def activate_user(self, telegram_id: int) -> bool:
        """
        Активация пользователя и включение всех его устройств в Marzban
        
        Args:
            telegram_id: Telegram ID
            
        Returns:
            bool: True если активация успешна
        """
        try:
            query = "UPDATE users SET is_active = 1 WHERE telegram_id = ?"
            self.db.execute_query(query, (telegram_id,))
            logger.info(f"User {telegram_id} activated in database")
            
            # Включаем все устройства пользователя в Marzban
            try:
                from database.repositories.device import DeviceRepository
                from utils.config import config
                import requests
                
                # Получаем токен Marzban
                response = requests.post(
                    f"{config['MARZBAN_API_URL']}/api/admin/token",
                    data={
                        'username': config['MARZBAN_USERNAME'],
                        'password': config['MARZBAN_PASSWORD']
                    },
                    timeout=10
                )
                response.raise_for_status()
                token = response.json()['access_token']
                
                # Получаем все устройства пользователя
                device_repo = DeviceRepository(self.db)
                devices = device_repo.get_user_devices(telegram_id)
                
                # Включаем каждое устройство в Marzban
                for device in devices:
                    marzban_username = device['marzban_username']
                    try:
                        # Получаем данные пользователя из Marzban
                        user_response = requests.get(
                            f"{config['MARZBAN_API_URL']}/api/user/{marzban_username}",
                            headers={'Authorization': f'Bearer {token}'},
                            timeout=10
                        )
                        
                        if user_response.status_code == 404:
                            logger.warning(f"Device {marzban_username} not found in Marzban")
                            continue
                        
                        user_response.raise_for_status()
                        user_data = user_response.json()
                        
                        # Обновляем статус на active
                        user_data['status'] = 'active'
                        
                        update_response = requests.put(
                            f"{config['MARZBAN_API_URL']}/api/user/{marzban_username}",
                            headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
                            json=user_data,
                            timeout=10
                        )
                        update_response.raise_for_status()
                        logger.info(f"Device {marzban_username} enabled in Marzban")
                        
                    except Exception as e:
                        logger.error(f"Failed to enable device {marzban_username} in Marzban: {e}")
                        
            except Exception as e:
                logger.error(f"Failed to enable devices in Marzban: {e}")
                # Не возвращаем False, так как пользователь активирован в БД
            
            return True
            
        except Exception as e:
            logger.error(f"Error activating user: {e}")
            return False
    
    def get_active_users(self) -> List[Dict]:
        """
        Получение всех активных пользователей
        
        Returns:
            List[Dict]: Список активных пользователей
        """
        try:
            query = """
                SELECT telegram_id, username, first_name, marzban_username,
                       balance, subscription_end, last_notified, last_charge_date
                FROM users
                WHERE is_active = 1
            """
            return self.db.execute_query(query)
            
        except Exception as e:
            logger.error(f"Error getting active users: {e}")
            return []
    
    def update_last_charge_date(self, telegram_id: int, date: str) -> bool:
        """
        Обновление даты последнего списания
        
        Args:
            telegram_id: Telegram ID
            date: Дата в формате ISO
            
        Returns:
            bool: True если обновление успешно
        """
        try:
            query = "UPDATE users SET last_charge_date = ? WHERE telegram_id = ?"
            self.db.execute_query(query, (date, telegram_id))
            return True
            
        except Exception as e:
            logger.error(f"Error updating last charge date: {e}")
            return False
    
    def update_last_notified(self, telegram_id: int, date: str) -> bool:
        """
        Обновление даты последнего уведомления
        
        Args:
            telegram_id: Telegram ID
            date: Дата в формате ISO
            
        Returns:
            bool: True если обновление успешно
        """
        try:
            query = "UPDATE users SET last_notified = ? WHERE telegram_id = ?"
            self.db.execute_query(query, (date, telegram_id))
            return True
            
        except Exception as e:
            logger.error(f"Error updating last notified: {e}")
            return False
    
    def get_all_users(self) -> List[Dict]:
        """
        Получение всех пользователей
        
        Returns:
            List[Dict]: Список всех пользователей
        """
        try:
            query = """
                SELECT telegram_id, username, first_name, marzban_username,
                       balance, subscription_end, is_active, created_at
                FROM users
                ORDER BY created_at DESC
            """
            return self.db.execute_query(query)
            
        except Exception as e:
            logger.error(f"Error getting all users: {e}")
            return []
    
    def use_trial(self, telegram_id: int) -> bool:
        """Пометить пробный период как использованный"""
        try:
            query = "UPDATE users SET trial_used = 1 WHERE telegram_id = ? AND trial_used = 0"
            conn = self.db.get_connection()
            try:
                cursor = conn.cursor()
                cursor.execute(query, (telegram_id,))
                conn.commit()
                return cursor.rowcount > 0
            finally:
                conn.close()
        except Exception as e:
            logger.error(f"Error using trial for {telegram_id}: {e}")
            return False

    def set_referred_by(self, telegram_id: int, ref_by: int) -> bool:
        """Привязать пригласившего (только если ещё не привязан)."""
        try:
            conn = self.db.get_connection()
            try:
                cur = conn.cursor()
                cur.execute(
                    "UPDATE users SET referred_by = ? WHERE telegram_id = ? AND (referred_by IS NULL)",
                    (ref_by, telegram_id),
                )
                conn.commit()
                return cur.rowcount > 0
            finally:
                conn.close()
        except Exception as e:
            logger.error(f"Error set_referred_by {telegram_id}: {e}")
            return False

    def set_referral_activated(self, telegram_id: int) -> bool:
        """Отметить, что пользователь получил реферальную ссылку."""
        try:
            self.db.execute_query(
                "UPDATE users SET referral_activated = 1 WHERE telegram_id = ?", (telegram_id,)
            )
            return True
        except Exception as e:
            logger.error(f"Error set_referral_activated {telegram_id}: {e}")
            return False

    def credit_referral(self, payer_id: int, amount: float, percent: float = 0.20):
        """Начислить рефереру процент с оплаты приглашённого. Возвращает (ref_by, reward) или None."""
        try:
            conn = self.db.get_connection()
            try:
                row = conn.execute(
                    "SELECT referred_by FROM users WHERE telegram_id = ?", (payer_id,)
                ).fetchone()
                ref_by = row["referred_by"] if row and row["referred_by"] else None
                if not ref_by or int(ref_by) == int(payer_id):
                    return None
                reward = round(float(amount) * percent, 2)
                conn.execute("UPDATE users SET balance = balance + ? WHERE telegram_id = ?", (reward, ref_by))
                conn.execute(
                    "INSERT INTO referral_earnings (referrer_id, referral_id, amount_paid, reward, created_at) VALUES (?,?,?,?,?)",
                    (ref_by, payer_id, float(amount), reward, datetime.now().isoformat()),
                )
                conn.commit()
                return (int(ref_by), reward)
            finally:
                conn.close()
        except Exception as e:
            logger.error(f"Error credit_referral {payer_id}: {e}")
            return None

    def get_users_count(self) -> Dict[str, int]:
        """
        Получение статистики по пользователям
        
        Returns:
            Dict: {'total': int, 'active': int}
        """
        try:
            total_query = "SELECT COUNT(*) as count FROM users"
            active_query = "SELECT COUNT(*) as count FROM users WHERE is_active = 1"
            
            total_result = self.db.execute_query(total_query)
            active_result = self.db.execute_query(active_query)
            
            return {
                'total': total_result[0]['count'] if total_result else 0,
                'active': active_result[0]['count'] if active_result else 0
            }
            
        except Exception as e:
            logger.error(f"Error getting users count: {e}")
            return {'total': 0, 'active': 0}
