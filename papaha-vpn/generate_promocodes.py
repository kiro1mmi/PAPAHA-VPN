#!/usr/bin/env python3
"""
Генератор промокодов для PAPAHA VPN
"""
import random
import string
import sqlite3
from pathlib import Path

def generate_promocode(length=7):
    """Генерация случайного промокода"""
    chars = string.ascii_uppercase + string.digits
    return ''.join(random.choice(chars) for _ in range(length))

def generate_unique_promocodes(count=1000, length=7):
    """Генерация уникальных промокодов"""
    codes = set()
    while len(codes) < count:
        code = generate_promocode(length)
        codes.add(code)
    return sorted(codes)

def main():
    # Путь к БД
    db_path = Path(__file__).parent / 'papaha_vpn.db'
    
    # Подключение к БД
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Применение миграции
    migration_path = Path(__file__).parent / 'database' / 'migrations' / 'add_promocodes.sql'
    with open(migration_path, 'r') as f:
        migration_sql = f.read()
    
    cursor.executescript(migration_sql)
    print("✓ Таблица promocodes создана")
    
    # Генерация промокодов
    print("Генерация 1000 промокодов...")
    promocodes = generate_unique_promocodes(1000, 7)
    
    # Вставка в БД
    for code in promocodes:
        cursor.execute(
            "INSERT OR IGNORE INTO promocodes (code, amount) VALUES (?, ?)",
            (code, 149.0)
        )
    
    conn.commit()
    
    # Сохранение в текстовый файл
    output_file = Path(__file__).parent / 'promocodes.txt'
    with open(output_file, 'w') as f:
        for code in promocodes:
            f.write(f"{code}\n")
    
    print(f"✓ Сгенерировано {len(promocodes)} промокодов")
    print(f"✓ Промокоды сохранены в БД")
    print(f"✓ Промокоды сохранены в файл: {output_file}")
    
    # Статистика
    cursor.execute("SELECT COUNT(*) FROM promocodes WHERE is_used = 0")
    unused = cursor.fetchone()[0]
    print(f"✓ Доступно промокодов: {unused}")
    
    conn.close()

if __name__ == '__main__':
    main()
