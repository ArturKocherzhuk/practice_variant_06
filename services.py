"""
Бізнес-логіка системи управління камерою схову.

Сервіси поєднують предметні класи (models.py) і доступ до БД (database.py):
читають рядки з бази, перетворюють їх на об'єкти, викликають методи об'єктів
і зберігають результат. Консольне меню працює лише із сервісами.

Стан реалізації (день 7): додавання (SQL INSERT) та перегляд (SQL SELECT)
клієнтів, комірок, тарифів і розміщень. Редагування, видалення, видача речей
і звіти поки кидають NotImplementedYet, а меню показує повідомлення
«Функція буде реалізована пізніше».
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from database import Database
from models import (
    Cell,
    CellSize,
    CellStatus,
    Client,
    DomainError,
    Storage,
    StorageStatus,
    Tariff,
    to_enum,
)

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
# Клієнти
# --------------------------------------------------------------------------

class ClientService:
    """Реєстрація, перегляд, пошук, редагування та видалення клієнтів."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, full_name: str, phone: str, document: str) -> Client:
        """Реєструє клієнта (INSERT). Телефон має бути унікальним (BR-09)."""
        client = Client(full_name, phone, document)
        if self.db.fetch_one("SELECT id FROM clients WHERE phone = ?", (client.phone,)):
            raise DomainError(f"Клієнт з телефоном {client.phone} уже зареєстрований.")
        client.id = self.db.execute(
            "INSERT INTO clients (full_name, phone, document, registered_at) "
            "VALUES (?, ?, ?, ?)",
            (client.full_name, client.phone, client.document,
             client.registered_at.isoformat()),
        )
        return client

    def get(self, client_id: int) -> Client:
        """Повертає клієнта за ID (SELECT)."""
        row = self.db.fetch_one("SELECT * FROM clients WHERE id = ?", (client_id,))
        if row is None:
            raise DomainError(f"Клієнта з ID {client_id} не знайдено.")
        return row_to_client(row)

    def get_by_phone(self, phone: str) -> Client:
        """Повертає клієнта за телефоном (SELECT)."""
        row = self.db.fetch_one("SELECT * FROM clients WHERE phone = ?", (phone.strip(),))
        if row is None:
            raise DomainError(f"Клієнта з телефоном {phone.strip()} не знайдено.")
        return row_to_client(row)

    def list_all(self) -> list[Client]:
        """Усі клієнти, відсортовані за ID (SELECT)."""
        return [row_to_client(r) for r in self.db.fetch_all("SELECT * FROM clients ORDER BY id")]

    def find(self, text: str) -> list[Client]:
        raise NotImplementedYet()

    def update(self, client: Client) -> None:
        raise NotImplementedYet()

    def delete(self, client_id: int) -> None:
        raise NotImplementedYet()


# --------------------------------------------------------------------------
# Комірки
# --------------------------------------------------------------------------

class CellService:
    """Облік комірок і зміна їхнього стану."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, number: str, size: str, location: str) -> Cell:
        """Додає комірку (INSERT). Номер має бути унікальним (BR-09)."""
        cell = Cell(number, size, CellStatus.FREE, location)
        if self.db.fetch_one("SELECT id FROM cells WHERE number = ?", (cell.number,)):
            raise DomainError(f"Комірка з номером {cell.number} вже існує.")
        cell.id = self.db.execute(
            "INSERT INTO cells (number, size, status, location) VALUES (?, ?, ?, ?)",
            (cell.number, cell.size.value, cell.status.value, cell.location),
        )
        return cell

    def get(self, cell_id: int) -> Cell:
        """Повертає комірку за ID (SELECT)."""
        row = self.db.fetch_one("SELECT * FROM cells WHERE id = ?", (cell_id,))
        if row is None:
            raise DomainError(f"Комірку з ID {cell_id} не знайдено.")
        return row_to_cell(row)

    def get_by_number(self, number: str) -> Cell:
        """Повертає комірку за номером (SELECT)."""
        row = self.db.fetch_one("SELECT * FROM cells WHERE number = ?",
                                (number.strip().upper(),))
        if row is None:
            raise DomainError(f"Комірку {number.strip().upper()} не знайдено.")
        return row_to_cell(row)

    def list_all(self) -> list[Cell]:
        """Усі комірки, відсортовані за номером (SELECT)."""
        return [row_to_cell(r) for r in self.db.fetch_all("SELECT * FROM cells ORDER BY number")]

    def list_free(self, size: str | None = None) -> list[Cell]:
        """Вільні комірки, за потреби лише вказаного розміру (SELECT ... WHERE)."""
        if size:
            size_value = to_enum(CellSize, size.strip().upper()).value
            rows = self.db.fetch_all(
                "SELECT * FROM cells WHERE status = ? AND size = ? ORDER BY number",
                (CellStatus.FREE.value, size_value))
        else:
            rows = self.db.fetch_all(
                "SELECT * FROM cells WHERE status = ? ORDER BY size, number",
                (CellStatus.FREE.value,))
        return [row_to_cell(r) for r in rows]

    def update(self, cell: Cell) -> None:
        raise NotImplementedYet()

    def change_status(self, number: str, status: str) -> None:
        raise NotImplementedYet()

    def delete(self, number: str) -> None:
        raise NotImplementedYet()


# --------------------------------------------------------------------------
# Тарифи
# --------------------------------------------------------------------------

class TariffService:
    """Перегляд і зміна тарифів."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self, size: str) -> Tariff:
        """Тариф для розміру комірки (SELECT)."""
        size_value = to_enum(CellSize, size.strip().upper()).value
        row = self.db.fetch_one("SELECT * FROM tariffs WHERE cell_size = ?", (size_value,))
        if row is None:
            raise DomainError(f"Для розміру {size_value} не задано тариф.")
        return row_to_tariff(row)

    def list_all(self) -> list[Tariff]:
        """Усі тарифи (SELECT)."""
        rows = self.db.fetch_all(
            "SELECT * FROM tariffs ORDER BY CASE cell_size "
            "WHEN 'S' THEN 1 WHEN 'M' THEN 2 ELSE 3 END")
        return [row_to_tariff(r) for r in rows]

    def set_tariff(self, size: str, price_per_day: float, overdue_rate: float) -> Tariff:
        raise NotImplementedYet()


# --------------------------------------------------------------------------
# Розміщення
# --------------------------------------------------------------------------

class StorageService:
    """Розміщення і видача речей, розрахунок вартості."""

    def __init__(self, db: Database, cells: CellService, tariffs: TariffService) -> None:
        self.db = db
        self.cells = cells
        self.tariffs = tariffs

    def place(self, client_id: int, size: str, days: int, description: str) -> Storage:
        """
        Розміщує речі (UC-03): підбирає вільну комірку потрібного розміру,
        фіксує тариф, створює квитанцію (INSERT) і позначає комірку зайнятою.
        """
        if self.db.fetch_one("SELECT id FROM clients WHERE id = ?", (client_id,)) is None:
            raise DomainError(f"Клієнта з ID {client_id} не знайдено.")
        tariff = self.tariffs.get(size)
        free_cells = self.cells.list_free(tariff.cell_size.value)
        if not free_cells:
            raise DomainError(f"Немає вільних комірок розміру {tariff.cell_size.value}.")
        cell = free_cells[0]

        storage = Storage(client_id, cell.id, days, tariff.price_per_day,
                          tariff.overdue_rate, description=description)
        cell.occupy()
        with self.db.transaction():
            storage.id = self.db.execute(
                "INSERT INTO storages (client_id, cell_id, access_code, description, "
                "placed_at, planned_days, price_per_day, overdue_rate, status) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (storage.client_id, storage.cell_id, storage.access_code,
                 storage.description, format_datetime(storage.placed_at),
                 storage.planned_days, storage.price_per_day, storage.overdue_rate,
                 storage.status.value),
            )
            self.db.execute("UPDATE cells SET status = ? WHERE id = ?",
                            (cell.status.value, cell.id))
        return storage

    def calculate_price(self, storage: Storage, now: datetime) -> float:
        """Вартість зберігання рахує сам об'єкт Storage (предметна логіка)."""
        return storage.calculate_price(now)

    def issue(self, storage_id: int, code: str) -> Storage:
        raise NotImplementedYet()

    def get(self, storage_id: int) -> Storage:
        """Розміщення за номером квитанції (SELECT)."""
        row = self.db.fetch_one("SELECT * FROM storages WHERE id = ?", (storage_id,))
        if row is None:
            raise DomainError(f"Квитанцію №{storage_id} не знайдено.")
        return row_to_storage(row)

    def list(self, client_id: int | None = None, status: str | None = None,
             sort_by: str = "placed_at") -> list[Storage]:
        """Розміщення з необов'язковими фільтрами за клієнтом і статусом (SELECT)."""
        return [item for item, _, _ in self.list_with_details(client_id, status)]

    def list_with_details(self, client_id: int | None = None,
                          status: str | None = None) -> list[tuple[Storage, str, str]]:
        """
        Розміщення разом з ПІБ клієнта та номером комірки.
        SELECT з JOIN трьох пов'язаних таблиць: storages, clients, cells.
        """
        sql = ("SELECT s.*, c.full_name AS client_name, k.number AS cell_number "
               "FROM storages s "
               "JOIN clients c ON c.id = s.client_id "
               "JOIN cells k ON k.id = s.cell_id")
        conditions, params = [], []
        if client_id is not None:
            conditions.append("s.client_id = ?")
            params.append(client_id)
        if status:
            conditions.append("s.status = ?")
            params.append(to_enum(StorageStatus, status).value)
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY s.placed_at, s.id"
        rows = self.db.fetch_all(sql, tuple(params))
        return [(row_to_storage(r), r["client_name"], r["cell_number"]) for r in rows]

    def list_overdue(self, now: datetime) -> list[Storage]:
        raise NotImplementedYet()


# --------------------------------------------------------------------------
# Звіти
# --------------------------------------------------------------------------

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
