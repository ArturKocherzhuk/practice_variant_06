"""
Класи предметної області системи управління камерою схову.

На цьому етапі (день 5) створено каркас: переліки та класи з атрибутами.
Методи класів буде реалізовано на етапі розробки (день 6).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum


class CellSize(Enum):
    """Розмір комірки."""

    S = "S"
    M = "M"
    L = "L"


class CellStatus(Enum):
    """Стан комірки."""

    FREE = "Вільна"
    OCCUPIED = "Зайнята"
    BROKEN = "Несправна"


class StorageStatus(Enum):
    """Статус розміщення речей."""

    ACTIVE = "Активне"
    COMPLETED = "Завершене"


@dataclass
class Client:
    """Клієнт, який здає речі на зберігання."""

    id: int | None
    full_name: str
    phone: str
    document: str = ""
    registered_at: date | None = None


@dataclass
class Cell:
    """Комірка камери схову."""

    id: int | None
    number: str
    size: CellSize
    status: CellStatus = CellStatus.FREE
    location: str = ""


@dataclass
class Tariff:
    """Тариф зберігання для певного розміру комірки."""

    id: int | None
    cell_size: CellSize
    price_per_day: float
    overdue_rate: float = 1.5


@dataclass
class Storage:
    """Розміщення речей у комірці (квитанція)."""

    id: int | None
    client_id: int
    cell_id: int
    access_code: str
    placed_at: datetime
    planned_days: int
    price_per_day: float
    overdue_rate: float
    description: str = ""
    returned_at: datetime | None = None
    total_price: float | None = None
    status: StorageStatus = StorageStatus.ACTIVE
