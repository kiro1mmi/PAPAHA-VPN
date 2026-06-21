"""
Менеджер базы данных SQLite
"""
import sqlite3
import os
from typing import Optional
from utils.logger import logger


class DatabaseManager:
    """Менеджер базы данных"""
    
    def __init__(self, db_path: str):
        """
        Инициализация менеджера БД
        
        Args:
            db_path: Путь к файлу базы данных
        """
        self.db_path = db_path
        self.init_database()
    
    def get_connection(self) -> sqlite3.Connection:
        """
        Получение подключения к БД (thread-safe)
        
        Returns:
            sqlite3.Connection: Подключение к базе данных
        """
        # Создаем новое подключение для каждого потока
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn
    
    def init_database(self) -> None:
        """Инициализация базы данных из SQL файла"""
        try:
            # Чтение SQL скрипта
            sql_path = os.path.join(
                os.path.dirname(__file__),
                'migrations',
                'init.sql'
            )
            
            with open(sql_path, 'r', encoding='utf-8') as f:
                sql_script = f.read()
            
            # Выполнение скрипта
            conn = self.get_connection()
            conn.executescript(sql_script)
            conn.commit()
            
            logger.info(f"Database initialized at {self.db_path}")
            
        except Exception as e:
            logger.error(f"Error initializing database: {e}")
            raise
    
    def execute_query(self, query: str, params: tuple = ()) -> list:
        """
        Выполнение SQL запроса (thread-safe)
        
        Args:
            query: SQL запрос
            params: Параметры запроса
            
        Returns:
            list: Результаты запроса
        """
        conn = None
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute(query, params)
            
            # Если это SELECT запрос
            if query.strip().upper().startswith('SELECT'):
                results = cursor.fetchall()
                return [dict(row) for row in results]
            
            # Для INSERT/UPDATE/DELETE
            conn.commit()
            return []
            
        except Exception as e:
            logger.error(f"Database query error: {e}")
            logger.error(f"Query: {query}")
            logger.error(f"Params: {params}")
            raise
        finally:
            if conn:
                conn.close()
    
    def close(self) -> None:
        """Закрытие подключения к БД (не используется в thread-safe режиме)"""
        logger.info("Database manager closed")
