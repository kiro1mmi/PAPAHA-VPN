"""
Репозиторий для работы с платежами
"""
from datetime import datetime
from typing import Optional, List, Dict
from database.manager import DatabaseManager
from utils.logger import logger


class PaymentRepository:
    """Репозиторий платежей"""
    
    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager
    
    def create_payment(
        self,
        telegram_id: int,
        tariff: str,
        amount: float,
        status: str = 'pending',
        freekassa_order_id: Optional[str] = None
    ) -> int:
        """
        Создание платежа
        
        Args:
            telegram_id: Telegram ID пользователя
            tariff: Название тарифа
            amount: Сумма платежа
            status: Статус платежа (по умолчанию 'pending')
            freekassa_order_id: Уникальный ID заказа Free Kassa (опционально)
            
        Returns:
            int: ID созданного платежа
        """
        try:
            created_at = datetime.now().isoformat()
            
            # Получаем соединение напрямую
            conn = self.db.get_connection()
            cursor = conn.execute(
                """
                INSERT INTO payments (telegram_id, tariff, amount, status, created_at, freekassa_order_id)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (telegram_id, tariff, amount, status, created_at, freekassa_order_id)
            )
            
            # Получаем ID последней вставленной записи
            payment_id = cursor.lastrowid
            conn.commit()
            
            logger.info(f"Payment {payment_id} created for user {telegram_id}, FK order_id: {freekassa_order_id}")
            return payment_id
            
        except Exception as e:
            logger.error(f"Error creating payment: {e}")
            raise
    
    def update_payment_status(
        self,
        payment_id: int,
        status: str,
        confirmed_at: Optional[str] = None
    ) -> bool:
        """
        Обновление статуса платежа
        
        Args:
            payment_id: ID платежа
            status: Новый статус ('confirmed', 'rejected')
            confirmed_at: Дата подтверждения (опционально)
            
        Returns:
            bool: True если обновление успешно
        """
        try:
            if confirmed_at:
                query = """
                    UPDATE payments 
                    SET status = ?, confirmed_at = ?
                    WHERE id = ?
                """
                self.db.execute_query(query, (status, confirmed_at, payment_id))
            else:
                query = "UPDATE payments SET status = ? WHERE id = ?"
                self.db.execute_query(query, (status, payment_id))
            
            logger.info(f"Payment {payment_id} status updated to {status}")
            return True
            
        except Exception as e:
            logger.error(f"Error updating payment status: {e}")
            return False
    
    def get_payment(self, payment_id: int) -> Optional[Dict]:
        """
        Получение платежа по ID
        
        Args:
            payment_id: ID платежа
            
        Returns:
            Optional[Dict]: Данные платежа или None
        """
        try:
            query = """
                SELECT id, telegram_id, tariff, amount, status, created_at, confirmed_at
                FROM payments
                WHERE id = ?
            """
            results = self.db.execute_query(query, (payment_id,))
            return results[0] if results else None
            
        except Exception as e:
            logger.error(f"Error getting payment: {e}")
            return None
    
    def get_pending_payments(self) -> List[Dict]:
        """
        Получение всех платежей в ожидании
        
        Returns:
            List[Dict]: Список платежей со статусом 'pending'
        """
        try:
            query = """
                SELECT p.id, p.telegram_id, p.tariff, p.amount, p.created_at,
                       u.username, u.first_name
                FROM payments p
                LEFT JOIN users u ON p.telegram_id = u.telegram_id
                WHERE p.status = 'pending'
                ORDER BY p.created_at DESC
            """
            return self.db.execute_query(query)
            
        except Exception as e:
            logger.error(f"Error getting pending payments: {e}")
            return []
    
    def get_all_payments(self) -> List[Dict]:
        """
        Получение всех платежей
        
        Returns:
            List[Dict]: Список всех платежей
        """
        try:
            query = """
                SELECT p.id, p.telegram_id, p.tariff, p.amount, p.status,
                       p.created_at, p.confirmed_at,
                       u.username, u.first_name
                FROM payments p
                LEFT JOIN users u ON p.telegram_id = u.telegram_id
                ORDER BY p.created_at DESC
            """
            return self.db.execute_query(query)
            
        except Exception as e:
            logger.error(f"Error getting all payments: {e}")
            return []
    
    def get_total_revenue(self) -> float:
        """
        Получение общей суммы подтвержденных платежей
        
        Returns:
            float: Общая сумма
        """
        try:
            query = """
                SELECT SUM(amount) as total
                FROM payments
                WHERE status = 'confirmed'
            """
            results = self.db.execute_query(query)
            return results[0]['total'] if results and results[0]['total'] else 0.0
            
        except Exception as e:
            logger.error(f"Error getting total revenue: {e}")
            return 0.0
    
    def get_payment_by_fk_order_id(self, fk_order_id: str) -> Optional[Dict]:
        """
        Получение платежа по freekassa_order_id для проверки дублей
        
        Args:
            fk_order_id: Уникальный ID заказа Free Kassa
            
        Returns:
            Optional[Dict]: Данные платежа или None
        """
        try:
            query = """
                SELECT id, telegram_id, tariff, amount, status, created_at, confirmed_at
                FROM payments
                WHERE freekassa_order_id = ?
            """
            results = self.db.execute_query(query, (fk_order_id,))
            return results[0] if results else None
            
        except Exception as e:
            logger.error(f"Error getting payment by FK order_id: {e}")
            return None
