"""
Доменные модели
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class User:
    """Модель пользователя"""
    telegram_id: int
    username: str
    first_name: str
    marzban_username: str
    balance: float = 0.0
    subscription_end: Optional[str] = None
    is_active: bool = True
    created_at: Optional[str] = None
    last_notified: Optional[str] = None
    last_charge_date: Optional[str] = None


@dataclass
class Device:
    """Модель устройства"""
    id: int
    telegram_id: int
    device_name: str
    marzban_username: str
    created_at: str
    access_key: Optional[str] = None


@dataclass
class Payment:
    """Модель платежа"""
    id: int
    telegram_id: int
    tariff: str
    amount: float
    status: str  # 'pending', 'confirmed', 'rejected'
    created_at: str
    confirmed_at: Optional[str] = None


@dataclass
class Tariff:
    """Модель тарифа"""
    name: str
    period_days: int
    amount: float
    description: str
