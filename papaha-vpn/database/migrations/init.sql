-- Инициализация базы данных PapahaVPN

-- Таблица пользователей
CREATE TABLE IF NOT EXISTS users (
    telegram_id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    marzban_username TEXT UNIQUE,
    balance REAL DEFAULT 0,
    subscription_end TEXT,
    is_active INTEGER DEFAULT 1,
    created_at TEXT NOT NULL,
    last_notified TEXT,
    last_charge_date TEXT
);

-- Таблица устройств
CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id INTEGER NOT NULL,
    device_name TEXT NOT NULL,
    marzban_username TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    FOREIGN KEY (telegram_id) REFERENCES users(telegram_id) ON DELETE CASCADE
);

-- Индексы для оптимизации
CREATE INDEX IF NOT EXISTS idx_devices_telegram_id ON devices(telegram_id);

-- Таблица платежей
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id INTEGER NOT NULL,
    tariff TEXT NOT NULL,
    amount REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    confirmed_at TEXT,
    FOREIGN KEY (telegram_id) REFERENCES users(telegram_id) ON DELETE CASCADE
);

-- Индексы для оптимизации
CREATE INDEX IF NOT EXISTS idx_payments_telegram_id ON payments(telegram_id);
CREATE INDEX IF NOT EXISTS idx_payments_status ON payments(status);

-- ══════════════════════════════════════════════════════════════
-- Flutter App таблицы
-- ══════════════════════════════════════════════════════════════

-- Пользователи Flutter приложения (идентификация по device_id)
CREATE TABLE IF NOT EXISTS app_users (
    device_id TEXT PRIMARY KEY,
    short_id TEXT,
    balance REAL DEFAULT 0.0,
    is_active INTEGER DEFAULT 0,
    created_at TEXT,
    last_charge_date TEXT
);

-- VPN устройства Flutter приложения
CREATE TABLE IF NOT EXISTS app_devices (
    device_id TEXT PRIMARY KEY,
    marzban_username TEXT,
    vless_key TEXT,
    xhttp_key TEXT,
    lte1_key TEXT,
    lte2_key TEXT,
    youtube_key TEXT,
    hysteria2_key TEXT,
    subscription_url TEXT,
    FOREIGN KEY (device_id) REFERENCES app_users(device_id) ON DELETE CASCADE
);

-- Платежи Flutter приложения
CREATE TABLE IF NOT EXISTS app_payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    balance_paid REAL DEFAULT 0.0,
    tariff TEXT,
    yukassa_id TEXT,
    created_at TEXT
);

-- Использованные промокоды
CREATE TABLE IF NOT EXISTS app_used_promocodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    code TEXT NOT NULL,
    used_at TEXT,
    UNIQUE(device_id, code)
);

CREATE INDEX IF NOT EXISTS idx_app_payments_device ON app_payments(device_id);
CREATE INDEX IF NOT EXISTS idx_app_used_promo ON app_used_promocodes(device_id);
