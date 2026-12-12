"""
Бізнес-логіка системи управління камерою схову.

Сервіси поєднують предметні класи (models.py) і доступ до БД (database.py):
читають рядки з бази, перетворюють їх на об'єкти, викликають методи об'єктів
і зберігають результат. Консольне меню працює лише із сервісами.

На етапі дня 6 підготовлено зв'язок сервісів із Database та перетворення
«рядок БД ↔ об'єкт». Операції CRUD буде реалізовано на наступних етапах:
поки що вони кидають NotImplementedYet, а меню показує повідомлення
«Функція буде реалізована пізніше».
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from database import Database
from models import Cell, Client, Storage, Tariff

DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"
DATE_FORMAT = "%Y-%m-%d"


class NotImplementedYet(NotImplementedError):
    """Функція передбачена, але ще не реалізована."""

    def __init__(self) -> None:
        super().__init__("Функція буде реалізована пізніше.")


# --------------------------------------------------------------------------
# Перетворення дат і рядків БД на об'єкти
# --------------------------------------------------------------------------

def format_datetime(value: datetime | None) -> str | None:
    return value.strftime(DATETIME_FORMAT) if value else None


def parse_datetime(value: str | None) -> datetime | None:
    return datetime.strptime(value, DATETIME_FORMAT) if value else None


def row_to_client(row: sqlite3.Row) -> Client:
    return Client(row["full_name"], row["phone"], row["document"] or "",
                  date.fromisoformat(row["registered_at"]), id=row["id"])


def row_to_cell(row: sqlite3.Row) -> Cell:
    return Cell(row["number"], row["size"], row["status"],
                row["location"] or "", id=row["id"])


def row_to_tariff(row: sqlite3.Row) -> Tariff:
    return Tariff(row["cell_size"], row["price_per_day"], row["overdue_rate"],
                  id=row["id"])


def row_to_storage(row: sqlite3.Row) -> Storage:
    return Storage(
        client_id=row["client_id"],
        cell_id=row["cell_id"],
        planned_days=row["planned_days"],
        price_per_day=row["price_per_day"],
        overdue_rate=row["overdue_rate"],
        access_code=row["access_code"],
        description=row["description"] or "",
        placed_at=parse_datetime(row["placed_at"]),
        returned_at=parse_datetime(row["returned_at"]),
        total_price=row["total_price"],
        status=row["status"],
        id=row["id"],
    )


# --------------------------------------------------------------------------
# Сервіси
# --------------------------------------------------------------------------

class ClientService:
    """Реєстрація, перегляд, пошук, редагування та видалення клієнтів."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, full_name: str, phone: str, document: str) -> Client:
        raise NotImplementedYet()

    def get(self, client_id: int) -> Client:
        raise NotImplementedYet()

    def list_all(self) -> list[Client]:
        raise NotImplementedYet()

    def find(self, text: str) -> list[Client]:
        raise NotImplementedYet()

    def update(self, client: Client) -> None:
        raise NotImplementedYet()

    def delete(self, client_id: int) -> None:
        raise NotImplementedYet()


class CellService:
    """Облік комірок і зміна їхнього стану."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, number: str, size: str, location: str) -> Cell:
        raise NotImplementedYet()

    def get_by_number(self, number: str) -> Cell:
        raise NotImplementedYet()

    def list_all(self) -> list[Cell]:
        raise NotImplementedYet()

    def list_free(self, size: str | None = None) -> list[Cell]:
        raise NotImplementedYet()

    def update(self, cell: Cell) -> None:
        raise NotImplementedYet()

    def change_status(self, number: str, status: str) -> None:
        raise NotImplementedYet()

    def delete(self, number: str) -> None:
        raise NotImplementedYet()


class TariffService:
    """Перегляд і зміна тарифів."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self, size: str) -> Tariff:
        raise NotImplementedYet()

    def list_all(self) -> list[Tariff]:
        raise NotImplementedYet()

    def set_tariff(self, size: str, price_per_day: float, overdue_rate: float) -> Tariff:
        raise NotImplementedYet()


class StorageService:
    """Розміщення і видача речей, розрахунок вартості."""

    def __init__(self, db: Database, cells: CellService, tariffs: TariffService) -> None:
        self.db = db
        self.cells = cells
        self.tariffs = tariffs

    def place(self, client_id: int, size: str, days: int, description: str) -> Storage:
        raise NotImplementedYet()

    def calculate_price(self, storage: Storage, now: datetime) -> float:
        """Вартість зберігання рахує сам об'єкт Storage (предметна логіка)."""
        return storage.calculate_price(now)

    def issue(self, storage_id: int, code: str) -> Storage:
        raise NotImplementedYet()

    def get(self, storage_id: int) -> Storage:
        raise NotImplementedYet()

    def list(self, client_id: int | None = None, status: str | None = None,
             sort_by: str = "placed_at") -> list[Storage]:
        raise NotImplementedYet()

    def list_overdue(self, now: datetime) -> list[Storage]:
        raise NotImplementedYet()


class ReportService:
    """Звіти: заповненість, виручка, прострочені розміщення."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def occupancy(self) -> dict:
        raise NotImplementedYet()

    def revenue(self, date_from: date, date_to: date) -> float:
        raise NotImplementedYet()

    def overdue(self, now: datetime) -> list[Storage]:
        raise NotImplementedYet()
