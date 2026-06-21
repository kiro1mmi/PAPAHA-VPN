"""
Repository для работы с промокодами
"""
from datetime import datetime
from utils.logger import logger


class PromocodeRepository:
    def __init__(self, db_manager):
        self.db = db_manager

    def get_promocode(self, code):
        """Получение промокода по коду"""
        results = self.db.execute_query(
            "SELECT * FROM promocodes WHERE code = ?", (code,)
        )
        return results[0] if results else None

    def use_promocode(self, code, telegram_id):
        """
        Активация промокода (одноразовый)
        Returns: (success: bool, amount: float, message: str)
        """
        promocode = self.get_promocode(code)

        if not promocode:
            return False, 0.0, "Промокод не найден"

        if promocode['is_used']:
            return False, 0.0, "Промокод уже использован"

        # Помечаем как использованный
        conn = self.db.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE promocodes SET is_used = 1, used_by_telegram_id = ?, used_at = ? WHERE code = ? AND is_used = 0",
                (telegram_id, datetime.now().isoformat(), code)
            )
            conn.commit()
            rows_affected = cursor.rowcount
        finally:
            conn.close()

        if rows_affected == 0:
            return False, 0.0, "Промокод уже использован"

        amount = promocode['amount']
        logger.info(f"Promocode {code} activated by user {telegram_id}, amount: {amount}₽")
        return True, amount, f"Промокод активирован! На ваш баланс зачислено {amount:.0f}₽"

    def get_stats(self):
        """Статистика по промокодам"""
        results = self.db.execute_query(
            "SELECT COUNT(*) as total, SUM(CASE WHEN is_used=1 THEN 1 ELSE 0 END) as used, SUM(CASE WHEN is_used=0 THEN 1 ELSE 0 END) as available FROM promocodes"
        )
        return results[0] if results else None
