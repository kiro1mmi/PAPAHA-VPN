"""
Обработчик повторных попыток для Marzban API
"""
import asyncio
from typing import Callable, TypeVar
from utils.logger import logger

T = TypeVar('T')


class MarzbanRetryHandler:
    """Обработчик повторных попыток"""
    
    @staticmethod
    async def execute_with_retry(
        func: Callable[[], T],
        max_retries: int = 3,
        delay: int = 5,
        backoff_multiplier: float = 1.5
    ) -> T:
        """
        Выполнение функции с повторными попытками
        
        Args:
            func: Асинхронная функция для выполнения
            max_retries: Максимальное количество попыток
            delay: Начальная задержка между попытками (секунды)
            backoff_multiplier: Множитель для увеличения задержки
            
        Returns:
            Результат выполнения функции
            
        Raises:
            Exception: Если все попытки завершились неудачей
        """
        last_exception = None
        current_delay = delay
        
        for attempt in range(max_retries):
            try:
                result = await func()
                if attempt > 0:
                    logger.info(f"Retry succeeded on attempt {attempt + 1}")
                return result
                
            except Exception as e:
                last_exception = e
                logger.warning(
                    f"Attempt {attempt + 1}/{max_retries} failed: {e}"
                )
                
                if attempt < max_retries - 1:
                    logger.info(f"Retrying in {current_delay} seconds...")
                    await asyncio.sleep(current_delay)
                    current_delay *= backoff_multiplier
        
        logger.error(f"All {max_retries} attempts failed")
        raise last_exception
