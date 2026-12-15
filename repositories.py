"""
Шар доступу до даних (репозиторії).

Тут і лише тут записані SQL-запити до SQLite та перетворення
«рядок таблиці ↔ об'єкт предметної області». Сервіси (services.py) не містять
SQL: вони викликають методи репозиторіїв і методи предметних класів.

  main.py (меню) → services.py (бізнес-процеси) → repositories.py (SQL)
                          ↓                                ↓
                  models.py, pricing.py              database.py (sqlite3)
                  (правила, без SQL)

Репозиторії не перевіряють бізнес-правил і не валідують введення — вони
отримують уже перевірені значення. Усі запити параметризовані (?), а
вирази ORDER BY беруться лише з білих списків *_SORT.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from database import Database, like_pattern
from models import (
    OPEN_STORAGE_STATUSES,
    Cell,
    CellStatus,
    Client,
    DomainError,
    Operation,
    Storage,
    StorageStatus,
    Tariff,
)

DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"
DATE_FORMAT = "%Y-%m-%d"
OPEN_STATUS_VALUES = tuple(status.value for status in OPEN_STORAGE_STATUSES)
SIZE_SQL_ORDER = "CASE {col} WHEN 'S' THEN 1 WHEN 'M' THEN 2 ELSE 3 END"

# Білі списки полів сортування: користувач обирає ключ, а в SQL потрапляє
# лише заздалегідь написаний вираз (ORDER BY не можна передати параметром «?»).
CLIENT_SORT = {
    "full_name": ("ПІБ", "py_lower(full_name)"),
    "registered_at": ("Дата реєстрації", "registered_at"),
    "id": ("ID", "id"),
}
CELL_SORT = {
    "number": ("Номер", "number"),
    "size": ("Розмір", SIZE_SQL_ORDER.format(col="size")),
    "status": ("Стан", "status"),
}
STORAGE_SORT = {
    "placed_at": ("Дата розміщення", "s.placed_at"),
    "id": ("Номер квитанції", "s.id"),
    "client": ("ПІБ клієнта", "py_lower(c.full_name)"),
    "cell": ("Номер комірки", "k.number"),
    "days": ("Оплачені доби", "s.planned_days"),
    "amount": ("Сума", "COALESCE(s.total_price, s.price_per_day * s.planned_days)"),
}

LIKE = "LIKE ? ESCAPE '\\'"


def order_by(sort_map: dict, sort_by: str, descending: bool, tie_breaker: str) -> str:
    """Формує ORDER BY з білого списку; невідомий ключ — помилка, а не SQL-ін'єкція."""
    if sort_by not in sort_map:
        raise DomainError(f"Сортування за «{sort_by}» не підтримується.")
    direction = "DESC" if descending else "ASC"
    return f" ORDER BY {sort_map[sort_by][1]} {direction}, {tie_breaker} {direction}"


def placeholders(values) -> str:
    """'?, ?, ?' для умови IN (...)."""
    return ", ".join("?" * len(values))


# --------------------------------------------------------------------------
# Перетворення дат і рядків таблиць на об'єкти
# --------------------------------------------------------------------------

def format_datetime(value: datetime | None) -> str | None:
    return value.strftime(DATETIME_FORMAT) if value else None


def parse_datetime(value: str | None) -> datetime | None:
    return datetime.strptime(value, DATETIME_FORMAT) if value else None


def row_to_client(row: sqlite3.Row) -> Client:
    return Client(row["full_name"], row["phone"], row["document"] or "",
                  date.fromisoformat(row["registered_at"]), id=row["id"])


def row_to_cell(row: sqlite3.Row) -> Cell:
    return Cell(row["number"], row["size"], row["status"], row["location"] or "",
                id=row["id"])


def row_to_tariff(row: sqlite3.Row) -> Tariff:
    return Tariff(row["cell_size"], row["price_per_day"], row["overdue_rate"],
                  row["pricing"], id=row["id"])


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
        pricing=row["pricing"],
        id=row["id"],
    )


def row_to_operation(row: sqlite3.Row) -> Operation:
    return Operation(row["operation"], row["storage_id"], row["client_id"], row["cell_id"],
                     row["amount"], row["details"] or "", parse_datetime(row["created_at"]),
                     id=row["id"])


class Repository:
    """Спільна основа: посилання на Database."""

    def __init__(self, db: Database) -> None:
        self.db = db


# --------------------------------------------------------------------------
# Клієнти
# --------------------------------------------------------------------------

class ClientRepository(Repository):

    def add(self, client: Client) -> int:
        return self.db.execute(
            "INSERT INTO clients (full_name, phone, document, registered_at) VALUES (?, ?, ?, ?)",
            (client.full_name, client.phone, client.document, client.registered_at.isoformat()))

    def get(self, client_id: int) -> Client | None:
        row = self.db.fetch_one("SELECT * FROM clients WHERE id = ?", (client_id,))
        return row_to_client(row) if row else None

    def get_by_phone(self, phone: str) -> Client | None:
        row = self.db.fetch_one("SELECT * FROM clients WHERE phone = ?", (phone,))
        return row_to_client(row) if row else None

    def phone_taken(self, phone: str, exclude_id: int | None = None) -> bool:
        row = self.db.fetch_one("SELECT id FROM clients WHERE phone = ? AND id IS NOT ?",
                                (phone, exclude_id))
        return row is not None

    def list_all(self) -> list[Client]:
        return [row_to_client(r) for r in self.db.fetch_all("SELECT * FROM clients ORDER BY id")]

    def find(self, text: str, sort_by: str, descending: bool) -> list[Client]:
        """Підрядок у ПІБ, документі або телефоні, без урахування регістру."""
        sql, params = "SELECT * FROM clients", []
        if text:
            conditions = [f"py_lower(full_name) {LIKE}", f"py_lower(document) {LIKE}"]
            params += [like_pattern(text), like_pattern(text)]
            digits = "".join(ch for ch in text if ch.isdigit() or ch == "+")
            if digits:
                conditions.append(f"phone {LIKE}")
                params.append(like_pattern(digits))
            sql += " WHERE " + " OR ".join(conditions)
        sql += order_by(CLIENT_SORT, sort_by, descending, "id")
        return [row_to_client(r) for r in self.db.fetch_all(sql, tuple(params))]

    def update(self, client: Client) -> int:
        return self.db.execute(
            "UPDATE clients SET full_name = ?, phone = ?, document = ? WHERE id = ?",
            (client.full_name, client.phone, client.document, client.id))

    def delete(self, client_id: int) -> int:
        return self.db.execute("DELETE FROM clients WHERE id = ?", (client_id,))

    def storage_counts(self, client_id: int) -> tuple[int, int]:
        """(усього розміщень, з них відкритих)."""
        row = self.db.fetch_one(
            "SELECT COUNT(*) AS total, "
            f"COALESCE(SUM(status IN ({placeholders(OPEN_STATUS_VALUES)})), 0) AS open "
            "FROM storages WHERE client_id = ?", (*OPEN_STATUS_VALUES, client_id))
        return row["total"], row["open"]


# --------------------------------------------------------------------------
# Комірки
# --------------------------------------------------------------------------

class CellRepository(Repository):

    def add(self, cell: Cell) -> int:
        return self.db.execute(
            "INSERT INTO cells (number, size, status, location) VALUES (?, ?, ?, ?)",
            (cell.number, cell.size.value, cell.status.value, cell.location))

    def get(self, cell_id: int) -> Cell | None:
        row = self.db.fetch_one("SELECT * FROM cells WHERE id = ?", (cell_id,))
        return row_to_cell(row) if row else None

    def get_by_number(self, number: str) -> Cell | None:
        row = self.db.fetch_one("SELECT * FROM cells WHERE number = ?", (number,))
        return row_to_cell(row) if row else None

    def number_taken(self, number: str, exclude_id: int | None = None) -> bool:
        row = self.db.fetch_one("SELECT id FROM cells WHERE number = ? AND id IS NOT ?",
                                (number, exclude_id))
        return row is not None

    def list_all(self) -> list[Cell]:
        return [row_to_cell(r) for r in self.db.fetch_all("SELECT * FROM cells ORDER BY number")]

    def list_free(self, size: str | None = None) -> list[Cell]:
        """Вільні комірки (за потреби одного розміру): S→M→L, далі за номером."""
        sql, params = "SELECT * FROM cells WHERE status = ?", [CellStatus.FREE.value]
        if size:
            sql += " AND size = ?"
            params.append(size)
        sql += f" ORDER BY {SIZE_SQL_ORDER.format(col='size')}, number"
        return [row_to_cell(r) for r in self.db.fetch_all(sql, tuple(params))]

    def search(self, text: str, size: str | None, status: str | None,
               sort_by: str, descending: bool) -> list[Cell]:
        conditions, params = [], []
        if text:
            conditions.append(f"(py_lower(number) {LIKE} OR py_lower(location) {LIKE})")
            params += [like_pattern(text), like_pattern(text)]
        if size:
            conditions.append("size = ?")
            params.append(size)
        if status:
            conditions.append("status = ?")
            params.append(status)
        sql = "SELECT * FROM cells"
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += order_by(CELL_SORT, sort_by, descending, "number")
        return [row_to_cell(r) for r in self.db.fetch_all(sql, tuple(params))]

    def update(self, cell: Cell) -> int:
        return self.db.execute(
            "UPDATE cells SET number = ?, size = ?, location = ? WHERE id = ?",
            (cell.number, cell.size.value, cell.location, cell.id))

    def update_status(self, cell: Cell, expected: CellStatus) -> bool:
        """
        Зберігає новий стан комірки, лише якщо в БД вона досі в стані expected
        (захист від подвійного зайняття / звільнення). Повертає True, якщо змінено.
        """
        changed = self.db.execute("UPDATE cells SET status = ? WHERE id = ? AND status = ?",
                                  (cell.status.value, cell.id, expected.value))
        return changed == 1

    def delete(self, cell_id: int) -> int:
        return self.db.execute("DELETE FROM cells WHERE id = ?", (cell_id,))

    def storage_count(self, cell_id: int) -> int:
        row = self.db.fetch_one("SELECT COUNT(*) AS n FROM storages WHERE cell_id = ?",
                                (cell_id,))
        return row["n"]


# --------------------------------------------------------------------------
# Тарифи
# --------------------------------------------------------------------------

class TariffRepository(Repository):

    def get(self, size: str) -> Tariff | None:
        row = self.db.fetch_one("SELECT * FROM tariffs WHERE cell_size = ?", (size,))
        return row_to_tariff(row) if row else None

    def list_all(self) -> list[Tariff]:
        rows = self.db.fetch_all(
            f"SELECT * FROM tariffs ORDER BY {SIZE_SQL_ORDER.format(col='cell_size')}")
        return [row_to_tariff(r) for r in rows]

    def update(self, tariff: Tariff) -> int:
        return self.db.execute(
            "UPDATE tariffs SET price_per_day = ?, overdue_rate = ?, pricing = ? WHERE id = ?",
            (tariff.price_per_day, tariff.overdue_rate, tariff.pricing, tariff.id))


# --------------------------------------------------------------------------
# Розміщення
# --------------------------------------------------------------------------

STORAGE_DETAILS_SQL = (
    "SELECT s.*, c.full_name AS client_name, k.number AS cell_number "
    "FROM storages s "
    "JOIN clients c ON c.id = s.client_id "
    "JOIN cells k ON k.id = s.cell_id")


class StorageRepository(Repository):

    def add(self, storage: Storage) -> int:
        return self.db.execute(
            "INSERT INTO storages (client_id, cell_id, access_code, description, placed_at, "
            "planned_days, price_per_day, overdue_rate, status, pricing) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (storage.client_id, storage.cell_id, storage.access_code, storage.description,
             format_datetime(storage.placed_at), storage.planned_days, storage.price_per_day,
             storage.overdue_rate, storage.status.value, storage.pricing))

    def get(self, storage_id: int) -> Storage | None:
        row = self.db.fetch_one("SELECT * FROM storages WHERE id = ?", (storage_id,))
        return row_to_storage(row) if row else None

    def get_details(self, storage_id: int) -> tuple[Storage, str, str] | None:
        """Розміщення з ПІБ клієнта і номером комірки (JOIN трьох таблиць)."""
        row = self.db.fetch_one(f"{STORAGE_DETAILS_SQL} WHERE s.id = ?", (storage_id,))
        return (row_to_storage(row), row["client_name"], row["cell_number"]) if row else None

    def list_by_status(self, status: StorageStatus) -> list[Storage]:
        rows = self.db.fetch_all("SELECT * FROM storages WHERE status = ? ORDER BY id",
                                 (status.value,))
        return [row_to_storage(r) for r in rows]

    def save_state(self, storage: Storage, expected: tuple[StorageStatus, ...]) -> bool:
        """
        Зберігає стан, дату повернення і суму, лише якщо в БД розміщення досі
        в одному зі станів expected (захист від повторного завершення).
        """
        values = [status.value for status in expected]
        changed = self.db.execute(
            "UPDATE storages SET status = ?, returned_at = ?, total_price = ? "
            f"WHERE id = ? AND status IN ({placeholders(values)})",
            (storage.status.value, format_datetime(storage.returned_at), storage.total_price,
             storage.id, *values))
        return changed == 1

    def update_description(self, storage: Storage) -> int:
        return self.db.execute("UPDATE storages SET description = ? WHERE id = ?",
                               (storage.description, storage.id))

    def search(self, text: str, statuses: tuple[str, ...] | None, size: str | None,
               date_from: date | None, date_to: date | None, client_id: int | None,
               sort_by: str, descending: bool) -> list[tuple[Storage, str, str]]:
        conditions, params = [], []
        if text:
            pattern = like_pattern(text)
            conditions.append(f"(py_lower(c.full_name) {LIKE} OR c.phone {LIKE} "
                              f"OR py_lower(k.number) {LIKE} OR py_lower(s.description) {LIKE})")
            params += [pattern] * 4
        if client_id is not None:
            conditions.append("s.client_id = ?")
            params.append(client_id)
        if statuses:
            conditions.append(f"s.status IN ({placeholders(statuses)})")
            params.extend(statuses)
        if size:
            conditions.append("k.size = ?")
            params.append(size)
        if date_from:
            conditions.append("s.placed_at >= ?")
            params.append(date_from.strftime(DATE_FORMAT))
        if date_to:
            conditions.append("s.placed_at < ?")
            params.append((date_to + timedelta(days=1)).strftime(DATE_FORMAT))
        sql = STORAGE_DETAILS_SQL
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += order_by(STORAGE_SORT, sort_by, descending, "s.id")
        rows = self.db.fetch_all(sql, tuple(params))
        return [(row_to_storage(r), r["client_name"], r["cell_number"]) for r in rows]


# --------------------------------------------------------------------------
# Історія операцій
# --------------------------------------------------------------------------

class OperationRepository(Repository):

    def add(self, operation: Operation) -> int:
        return self.db.execute(
            "INSERT INTO operations (operation, storage_id, client_id, cell_id, amount, "
            "details, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (operation.operation.value, operation.storage_id, operation.client_id,
             operation.cell_id, operation.amount, operation.details,
             format_datetime(operation.created_at)))

    def list_for_storage(self, storage_id: int) -> list[Operation]:
        rows = self.db.fetch_all("SELECT * FROM operations WHERE storage_id = ? ORDER BY id",
                                 (storage_id,))
        return [row_to_operation(r) for r in rows]

    def list_recent(self, limit: int) -> list[Operation]:
        rows = self.db.fetch_all("SELECT * FROM operations ORDER BY id DESC LIMIT ?", (limit,))
        return [row_to_operation(r) for r in rows]

    def count_for_client(self, client_id: int) -> int:
        return self.db.fetch_one("SELECT COUNT(*) AS n FROM operations WHERE client_id = ?",
                                 (client_id,))["n"]

    def count_for_cell(self, cell_id: int) -> int:
        return self.db.fetch_one("SELECT COUNT(*) AS n FROM operations WHERE cell_id = ?",
                                 (cell_id,))["n"]


# --------------------------------------------------------------------------
# Звіти (FR-12, US-08)
# --------------------------------------------------------------------------

class ReportRepository(Repository):
    """Агрегатні запити для звітів: GROUP BY, SUM, COUNT."""

    def cell_counts(self) -> list[sqlite3.Row]:
        """Кількість комірок за розміром і станом."""
        return self.db.fetch_all(
            "SELECT size, status, COUNT(*) AS n FROM cells GROUP BY size, status "
            f"ORDER BY {SIZE_SQL_ORDER.format(col='size')}, status")

    def revenue_by_size(self, date_from: date, date_to: date) -> list[sqlite3.Row]:
        """
        Кількість і сума завершених розміщень, у яких дата повернення входить
        у період [date_from; date_to], за розміром комірки.
        """
        return self.db.fetch_all(
            "SELECT k.size AS size, COUNT(*) AS n, COALESCE(SUM(s.total_price), 0) AS total "
            "FROM storages s JOIN cells k ON k.id = s.cell_id "
            "WHERE s.status = ? AND date(s.returned_at) BETWEEN ? AND ? "
            f"GROUP BY k.size ORDER BY {SIZE_SQL_ORDER.format(col='k.size')}",
            (StorageStatus.COMPLETED.value, date_from.strftime(DATE_FORMAT),
             date_to.strftime(DATE_FORMAT)))

    def open_storages(self) -> list[tuple[Storage, str, str, str]]:
        """Відкриті розміщення з ПІБ і телефоном клієнта та номером комірки."""
        rows = self.db.fetch_all(
            "SELECT s.*, c.full_name AS client_name, c.phone AS client_phone, "
            "k.number AS cell_number FROM storages s "
            "JOIN clients c ON c.id = s.client_id JOIN cells k ON k.id = s.cell_id "
            f"WHERE s.status IN ({placeholders(OPEN_STATUS_VALUES)}) ORDER BY s.id",
            OPEN_STATUS_VALUES)
        return [(row_to_storage(r), r["client_name"], r["client_phone"], r["cell_number"])
                for r in rows]
