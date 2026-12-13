"""
Бізнес-логіка системи управління камерою схову.

Сервіси поєднують предметні класи (models.py) і доступ до БД (database.py):
читають рядки з бази, перетворюють їх на об'єкти, викликають методи об'єктів
і зберігають результат. Консольне меню працює лише із сервісами.

Патерн «Стратегія» (день 14): вартість зберігання рахує стратегія тарифікації
(pricing.py), обрана для тарифу і зафіксована в розміщенні (storages.pricing).

Пошук, фільтрація, сортування (день 13): методи ClientService.find(),
CellService.search(), StorageService.search() будують параметризовані
SQL-запити з WHERE / LIKE / ORDER BY; пошук без урахування регістру через
функцію py_lower() (database.py), поля сортування — лише з білого списку.

Валідація (день 12): усі дані, що потрапляють у БД, перевіряються функціями
validators.py; обмеження SQLite (UNIQUE, FK, CHECK) — останній рівень захисту.

Стан реалізації (день 11): стани комірок і розміщень із перевіркою
переходів за таблицями CELL_TRANSITIONS і STORAGE_TRANSITIONS (models.py),
стан зберігається в SQLite; автоматичний перехід «Активне → Прострочене».
Раніше (день 10): CRUD через параметризовані SQL-запити
INSERT, SELECT, UPDATE, DELETE з контролем зв'язків між таблицями; повний
життєвий цикл бізнес-процесу: розміщення → видача з розрахунком або
скасування за правилами; історія операцій у таблиці operations; пов'язані
записи оновлюються узгоджено в одній транзакції. Пошук і звіти поки кидають
NotImplementedYet, а меню показує «Функція буде реалізована пізніше».
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import validators as v
from database import Database, like_pattern
from pricing import PRICING_STRATEGIES, PriceBreakdown
from models import (
    Cell,
    CellSize,
    CellStatus,
    Client,
    DomainError,
    Storage,
    CANCEL_WINDOW_MINUTES,
    OPEN_STORAGE_STATUSES,
    Operation,
    OperationType,
    StorageStatus,
    Tariff,
    to_enum,
)

DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"
DATE_FORMAT = "%Y-%m-%d"
SIZE_ORDER = ("S", "M", "L")
OPEN_STATUS_VALUES = tuple(status.value for status in OPEN_STORAGE_STATUSES)
OPEN_STATUS_SQL = "('Активне', 'Прострочене')"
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


def order_by(sort_map: dict, sort_by: str, descending: bool, tie_breaker: str) -> str:
    """Формує ORDER BY з білого списку; невідомий ключ — помилка, а не SQL-ін'єкція."""
    if sort_by not in sort_map:
        raise DomainError(f"Сортування за «{sort_by}» не підтримується.")
    direction = "DESC" if descending else "ASC"
    return f" ORDER BY {sort_map[sort_by][1]} {direction}, {tie_breaker} {direction}"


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


def now_seconds() -> datetime:
    return datetime.now().replace(microsecond=0)


# --------------------------------------------------------------------------
# Історія операцій
# --------------------------------------------------------------------------

class HistoryService:
    """Запис і перегляд історії операцій (таблиця operations, BR-14)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def log(self, operation: Operation) -> Operation:
        """Додає запис в історію (INSERT). У транзакції фіксується разом з нею."""
        operation.id = self.db.execute(
            "INSERT INTO operations (operation, storage_id, client_id, cell_id, amount, "
            "details, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (operation.operation.value, operation.storage_id, operation.client_id,
             operation.cell_id, operation.amount, operation.details,
             format_datetime(operation.created_at)),
        )
        return operation

    def list(self, storage_id: int | None = None, limit: int = 50) -> list[Operation]:
        """Історія для квитанції (у хронологічному порядку) або останні записи загалом."""
        if storage_id is not None:
            rows = self.db.fetch_all(
                "SELECT * FROM operations WHERE storage_id = ? ORDER BY id", (storage_id,))
        else:
            rows = self.db.fetch_all(
                "SELECT * FROM operations ORDER BY id DESC LIMIT ?", (limit,))
        return [row_to_operation(r) for r in rows]

    def count_for(self, column: str, value: int) -> int:
        """Кількість записів історії для клієнта або комірки."""
        if column not in ("client_id", "cell_id"):
            raise ValueError(column)
        row = self.db.fetch_one(f"SELECT COUNT(*) AS n FROM operations WHERE {column} = ?",
                                (value,))
        return row["n"]


# --------------------------------------------------------------------------
# Клієнти
# --------------------------------------------------------------------------

class ClientService:
    """Реєстрація, перегляд, пошук, редагування та видалення клієнтів."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, full_name: str, phone: str, document: str) -> Client:
        """Реєструє клієнта (INSERT). Телефон має бути унікальним (BR-09)."""
        client = Client(v.validate_full_name(full_name), v.normalize_phone(phone),
                        v.validate_document(document))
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
        phone = v.normalize_phone(phone)
        row = self.db.fetch_one("SELECT * FROM clients WHERE phone = ?", (phone,))
        if row is None:
            raise DomainError(f"Клієнта з телефоном {phone} не знайдено.")
        return row_to_client(row)

    def list_all(self) -> list[Client]:
        """Усі клієнти, відсортовані за ID (SELECT)."""
        return [row_to_client(r) for r in self.db.fetch_all("SELECT * FROM clients ORDER BY id")]

    def find(self, text: str = "", sort_by: str = "full_name",
             descending: bool = False) -> list[Client]:
        """
        Пошук клієнтів за частиною ПІБ, телефону або документа без урахування
        регістру (SELECT ... WHERE py_lower(...) LIKE ? ... ORDER BY ...).
        Порожній текст — усі клієнти.
        """
        text = v.validate_search_text(text)
        sql, params = "SELECT * FROM clients", []
        if text:
            digits = "".join(ch for ch in text if ch.isdigit() or ch == "+")
            conditions = ["py_lower(full_name) LIKE ? ESCAPE '\\'",
                          "py_lower(document) LIKE ? ESCAPE '\\'"]
            params += [like_pattern(text), like_pattern(text)]
            if digits:
                conditions.append("phone LIKE ? ESCAPE '\\'")
                params.append(like_pattern(digits))
            sql += " WHERE " + " OR ".join(conditions)
        sql += order_by(CLIENT_SORT, sort_by, descending, "id")
        return [row_to_client(r) for r in self.db.fetch_all(sql, tuple(params))]

    def update(self, client: Client) -> None:
        """Зберігає змінені ПІБ, телефон і документ клієнта (UPDATE)."""
        client.full_name = v.validate_full_name(client.full_name)
        client.phone = v.normalize_phone(client.phone)
        client.document = v.validate_document(client.document)
        client.validate()
        if self.db.fetch_one("SELECT id FROM clients WHERE phone = ? AND id <> ?",
                             (client.phone, client.id)):
            raise DomainError(f"Телефон {client.phone} вже належить іншому клієнту.")
        changed = self.db.execute(
            "UPDATE clients SET full_name = ?, phone = ?, document = ? WHERE id = ?",
            (client.full_name, client.phone, client.document, client.id),
        )
        if changed == 0:
            raise DomainError(f"Клієнта з ID {client.id} не знайдено.")

    def delete(self, client_id: int) -> None:
        """
        Видаляє клієнта (DELETE). Заборонено, якщо в клієнта є активні
        розміщення (BR-08) або історія розміщень (FK ON DELETE RESTRICT).
        """
        self.get(client_id)
        counts = self.db.fetch_one(
            "SELECT COUNT(*) AS total, "
            f"COALESCE(SUM(status IN {OPEN_STATUS_SQL}), 0) AS active "
            "FROM storages WHERE client_id = ?",
            (client_id,),
        )
        if counts["active"]:
            raise DomainError(
                f"Видалення заборонене: у клієнта є незавершені розміщення ({counts['active']}).")
        if counts["total"]:
            raise DomainError(
                "Видалення заборонене: у клієнта є історія розміщень "
                f"({counts['total']}), її потрібно зберегти для звітів.")
        if HistoryService(self.db).count_for("client_id", client_id):
            raise DomainError("Видалення заборонене: клієнт є в історії операцій.")
        self.db.execute("DELETE FROM clients WHERE id = ?", (client_id,))


# --------------------------------------------------------------------------
# Комірки
# --------------------------------------------------------------------------

class CellService:
    """Облік комірок і зміна їхнього стану."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, number: str, size: str, location: str) -> Cell:
        """Додає комірку (INSERT). Номер має бути унікальним (BR-09)."""
        cell = Cell(v.validate_cell_number(number), v.validate_size(size), CellStatus.FREE,
                    v.validate_location(location))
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
        number = v.validate_cell_number(number)
        row = self.db.fetch_one("SELECT * FROM cells WHERE number = ?", (number,))
        if row is None:
            raise DomainError(f"Комірку {number} не знайдено.")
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

    def search(self, text: str = "", size: str | None = None, status: str | None = None,
               sort_by: str = "number", descending: bool = False) -> list[Cell]:
        """
        Пошук комірок за частиною номера або розташування (без урахування регістру),
        фільтри за розміром і станом, сортування — усе в одному SQL-запиті.
        """
        text = v.validate_search_text(text)
        conditions, params = [], []
        if text:
            conditions.append("(py_lower(number) LIKE ? ESCAPE '\\' "
                              "OR py_lower(location) LIKE ? ESCAPE '\\')")
            params += [like_pattern(text), like_pattern(text)]
        if size:
            conditions.append("size = ?")
            params.append(v.validate_size(size))
        if status:
            conditions.append("status = ?")
            params.append(to_enum(CellStatus, status).value)
        sql = "SELECT * FROM cells"
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += order_by(CELL_SORT, sort_by, descending, "number")
        return [row_to_cell(r) for r in self.db.fetch_all(sql, tuple(params))]

    def update(self, cell: Cell) -> None:
        """
        Зберігає змінені номер, розмір і розташування (UPDATE).
        Зайняту комірку редагувати не можна (BR-07).
        """
        cell.number = v.validate_cell_number(cell.number)
        cell.location = v.validate_location(cell.location)
        current = self.get(cell.id)
        if not current.can_be_changed():
            raise DomainError("Комірка зайнята, редагувати її неможливо.")
        if self.db.fetch_one("SELECT id FROM cells WHERE number = ? AND id <> ?",
                             (cell.number, cell.id)):
            raise DomainError(f"Комірка з номером {cell.number} вже існує.")
        self.db.execute(
            "UPDATE cells SET number = ?, size = ?, location = ? WHERE id = ?",
            (cell.number, cell.size.value, cell.location, cell.id),
        )

    def change_status(self, number: str, status: str) -> Cell:
        """
        Вільна ↔ Несправна (UC-08). Стан «Зайнята» змінюється лише під час
        розміщення та видачі речей.
        """
        cell = self.get_by_number(number)
        target = to_enum(CellStatus, status)
        if target is CellStatus.BROKEN:
            cell.mark_broken()
        elif target is CellStatus.FREE:
            cell.mark_repaired()
        else:
            raise DomainError("Стан «Зайнята» встановлюється автоматично під час розміщення речей.")
        self.db.execute("UPDATE cells SET status = ? WHERE id = ?",
                        (cell.status.value, cell.id))
        return cell

    def delete(self, number: str) -> None:
        """
        Видаляє комірку (DELETE). Заборонено для зайнятої комірки (BR-07)
        і для комірки з історією розміщень (FK ON DELETE RESTRICT).
        """
        cell = self.get_by_number(number)
        if not cell.can_be_changed():
            raise DomainError("Видалення заборонене: у комірці зберігаються речі.")
        row = self.db.fetch_one("SELECT COUNT(*) AS total FROM storages WHERE cell_id = ?",
                                (cell.id,))
        if row["total"]:
            raise DomainError(
                f"Видалення заборонене: з коміркою пов'язано {row['total']} розміщень "
                "в історії. Позначте її як несправну замість видалення.")
        if HistoryService(self.db).count_for("cell_id", cell.id):
            raise DomainError("Видалення заборонене: комірка є в історії операцій. "
                              "Позначте її як несправну замість видалення.")
        self.db.execute("DELETE FROM cells WHERE id = ?", (cell.id,))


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

    def set_tariff(self, size: str, price_per_day: float, overdue_rate: float,
                   pricing: str | None = None) -> Tariff:
        """
        Змінює тариф для розміру (UPDATE): ціну, коефіцієнт і стратегію
        тарифікації (pricing — ключ з PRICING_STRATEGIES; None — без змін).
        Діє лише на нові розміщення: у вже створених розміщеннях ціна і
        стратегія зафіксовані (US-04).
        """
        current = self.get(size)
        if pricing is not None and pricing not in PRICING_STRATEGIES:
            raise v.ValidationError(f"Невідомий тип тарифікації «{pricing}».")
        tariff = Tariff(v.validate_size(size), v.validate_price(price_per_day),
                        v.validate_rate(overdue_rate), pricing or current.pricing,
                        id=current.id)
        self.db.execute(
            "UPDATE tariffs SET price_per_day = ?, overdue_rate = ?, pricing = ? WHERE id = ?",
            (tariff.price_per_day, tariff.overdue_rate, tariff.pricing, tariff.id),
        )
        return tariff


# --------------------------------------------------------------------------
# Розміщення
# --------------------------------------------------------------------------

class NoFreeCellError(DomainError):
    """Немає вільної комірки потрібного розміру; alternatives — більші розміри, де є місця."""

    def __init__(self, size: str, alternatives: list[str]) -> None:
        self.size = size
        self.alternatives = alternatives
        text = f"Немає вільних комірок розміру {size}."
        if alternatives:
            text += f" Є вільні комірки більшого розміру: {', '.join(alternatives)}."
        super().__init__(text)


@dataclass
class PlacementQuote:
    """Попередній розрахунок розміщення: що буде оформлено і скільки це коштує."""

    client: Client
    cell: Cell
    tariff: Tariff
    days: int

    @property
    def amount(self) -> float:
        """Сума за оплачений термін за поточним тарифом і його стратегією."""
        return self.tariff.prepaid(self.days)


@dataclass
class IssueQuote:
    """Розрахунок під час видачі: скільки діб зберігалися речі і скільки сплатити."""

    storage: Storage
    client_name: str
    cell_number: str
    actual_days: int
    price: PriceBreakdown          # результат роботи стратегії тарифікації

    @property
    def overdue_days(self) -> int:
        return self.price.overdue_days

    @property
    def total(self) -> float:
        return self.price.total


class StorageService:
    """Розміщення і видача речей, розрахунок вартості."""

    def __init__(self, db: Database, cells: CellService, tariffs: TariffService,
                 history: HistoryService | None = None) -> None:
        self.db = db
        self.cells = cells
        self.tariffs = tariffs
        self.history = history or HistoryService(db)

    def quote(self, client_id: int, size: str, days: int) -> PlacementQuote:
        """
        Крок 1 бізнес-процесу «Розміщення речей»: перевіряє передумови
        і підбирає комірку, нічого не змінюючи в БД.
        """
        days = v.validate_days(days)
        size = v.validate_size(size)
        row = self.db.fetch_one("SELECT * FROM clients WHERE id = ?", (client_id,))
        if row is None:
            raise DomainError(f"Клієнта з ID {client_id} не знайдено.")
        client = row_to_client(row)
        tariff = self.tariffs.get(size)
        free_cells = self.cells.list_free(tariff.cell_size.value)
        if not free_cells:
            raise NoFreeCellError(tariff.cell_size.value,
                                  self._larger_free_sizes(tariff.cell_size.value))
        return PlacementQuote(client, free_cells[0], tariff, days)

    def place(self, client_id: int, size: str, days: int, description: str,
              now: datetime | None = None) -> Storage:
        """
        Крок 2 бізнес-процесу (UC-03): створює квитанцію (INSERT INTO storages)
        і позначає комірку зайнятою (UPDATE cells) в одній транзакції.
        Комірка займається лише якщо вона досі вільна; інакше всі зміни
        скасовуються, і БД залишається узгодженою.
        """
        offer = self.quote(client_id, size, days)
        cell = offer.cell
        storage = Storage(offer.client.id, cell.id, offer.days, offer.tariff.price_per_day,
                          offer.tariff.overdue_rate, description=v.validate_description(description),
                          placed_at=now, pricing=offer.tariff.pricing)
        cell.occupy()
        with self.db.transaction():
            storage.id = self.db.execute(
                "INSERT INTO storages (client_id, cell_id, access_code, description, "
                "placed_at, planned_days, price_per_day, overdue_rate, status, pricing) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (storage.client_id, storage.cell_id, storage.access_code,
                 storage.description, format_datetime(storage.placed_at),
                 storage.planned_days, storage.price_per_day, storage.overdue_rate,
                 storage.status.value, storage.pricing),
            )
            changed = self.db.execute(
                "UPDATE cells SET status = ? WHERE id = ? AND status = ?",
                (CellStatus.OCCUPIED.value, cell.id, CellStatus.FREE.value),
            )
            if changed != 1:
                raise DomainError(f"Комірка {cell.number} вже недоступна. Спробуйте ще раз.")
            self.history.log(Operation(
                OperationType.PLACE, storage.id, storage.client_id, cell.id,
                offer.amount, f"комірка {cell.number}, діб: {days}",
                created_at=storage.placed_at))
        return storage

    def _larger_free_sizes(self, size: str) -> list[str]:
        """Більші за size розміри, для яких є вільні комірки (BR-12)."""
        larger = SIZE_ORDER[SIZE_ORDER.index(size) + 1:]
        return [s for s in larger if self.cells.list_free(s)]

    def calculate_price(self, storage: Storage, now: datetime) -> float:
        """Вартість зберігання рахує сам об'єкт Storage (предметна логіка)."""
        return storage.calculate_price(now)

    def check_issue(self, storage_id: int, code: str,
                    now: datetime | None = None) -> IssueQuote:
        """
        Крок 1 завершення процесу (UC-04): перевіряє, що речі можна видати,
        і рахує суму (UC-12, UC-13). Нічого не змінює, крім запису в історії
        про відхилену спробу.
        """
        now = now or now_seconds()
        storage_id = v.validate_id(storage_id, "Номер квитанції")
        code = v.validate_access_code(code)
        self.refresh_overdue(now)
        row = self.db.fetch_one(
            "SELECT s.*, c.full_name AS client_name, k.number AS cell_number "
            "FROM storages s JOIN clients c ON c.id = s.client_id "
            "JOIN cells k ON k.id = s.cell_id WHERE s.id = ?", (storage_id,))
        if row is None:
            self._reject(storage_id, None, None, "квитанцію не знайдено")
            raise DomainError("Невірний номер квитанції або код доступу.")
        storage = row_to_storage(row)
        if storage.status is StorageStatus.COMPLETED:
            self._reject(storage.id, storage.client_id, storage.cell_id, "повторна видача")
            raise DomainError(
                f"Розміщення вже завершене: речі видано "
                f"{storage.returned_at:%d.%m.%Y %H:%M}, сплачено {storage.total_price:.2f} грн.")
        if storage.status is StorageStatus.CANCELLED:
            self._reject(storage.id, storage.client_id, storage.cell_id,
                         "розміщення скасоване")
            raise DomainError(f"Розміщення №{storage.id} скасоване "
                              f"{storage.returned_at:%d.%m.%Y %H:%M}, видача неможлива.")
        if not storage.check_code(code):
            self._reject(storage.id, storage.client_id, storage.cell_id, "невірний код доступу")
            raise DomainError("Невірний номер квитанції або код доступу.")

        return IssueQuote(storage, row["client_name"], row["cell_number"],
                          storage.actual_days(now), storage.price_breakdown(now))

    def issue(self, storage_id: int, code: str, now: datetime | None = None) -> Storage:
        """
        Крок 2 завершення процесу: в одній транзакції завершує розміщення
        (UPDATE storages), звільняє комірку (UPDATE cells) і записує видачу
        в історію (INSERT INTO operations). Повторне завершення неможливе.
        """
        now = now or now_seconds()
        quote = self.check_issue(storage_id, code, now)
        storage = quote.storage
        previous_status = storage.status
        cell = self.cells.get(storage.cell_id)
        storage.complete(now, quote.total)
        cell.release()
        with self.db.transaction():
            changed = self.db.execute(
                "UPDATE storages SET returned_at = ?, total_price = ?, status = ? "
                f"WHERE id = ? AND status IN {OPEN_STATUS_SQL}",
                (format_datetime(storage.returned_at), storage.total_price,
                 storage.status.value, storage.id),
            )
            if changed != 1:
                raise DomainError("Розміщення вже завершене іншою операцією.")
            changed = self.db.execute(
                "UPDATE cells SET status = ? WHERE id = ? AND status = ?",
                (CellStatus.FREE.value, cell.id, CellStatus.OCCUPIED.value),
            )
            if changed != 1:
                raise DomainError(f"Комірка {cell.number} має неочікуваний стан.")
            details = f"{previous_status.value} → {storage.status.value}, діб: {quote.actual_days}"
            if quote.overdue_days:
                details += f", прострочено діб: {quote.overdue_days}"
            self.history.log(Operation(OperationType.ISSUE, storage.id, storage.client_id,
                                       cell.id, storage.total_price, details, created_at=now))
        return storage

    def _reject(self, storage_id: int | None, client_id: int | None,
                cell_id: int | None, reason: str) -> None:
        """Фіксує в історії відхилену спробу видачі (окремо від транзакцій)."""
        self.history.log(Operation(OperationType.REJECTED, storage_id, client_id, cell_id,
                                   0, f"видача: {reason}"))

    def update_description(self, storage_id: int, description: str) -> Storage:
        """Змінює опис речей активного розміщення (UPDATE)."""
        storage = self.get(storage_id)
        if not storage.is_open:
            raise DomainError(f"Розміщення в стані «{storage.status.value}» змінювати не можна.")
        storage.description = v.validate_description(description)
        self.db.execute("UPDATE storages SET description = ? WHERE id = ?",
                        (storage.description, storage.id))
        return storage

    def cancel(self, storage_id: int, now: datetime | None = None) -> None:
        """
        Скасовує помилково оформлене розміщення без оплати: перехід
        «Активне → Скасоване» (BR-13, лише протягом CANCEL_WINDOW_MINUTES хв).
        В одній транзакції зберігає новий стан розміщення (UPDATE storages),
        звільняє комірку (UPDATE cells) і записує скасування в історію.
        Квитанція не видаляється: її стан «Скасоване» видно в історії.
        """
        now = now or now_seconds()
        self.refresh_overdue(now)
        storage = self.get(storage_id)
        storage.cancel(now)                      # перевірка переходу і правила 15 хв
        cell = self.cells.get(storage.cell_id)
        cell.release()
        with self.db.transaction():
            changed = self.db.execute(
                "UPDATE storages SET status = ?, returned_at = ?, total_price = ? "
                "WHERE id = ? AND status = ?",
                (storage.status.value, format_datetime(storage.returned_at),
                 storage.total_price, storage.id, StorageStatus.ACTIVE.value))
            if changed != 1:
                raise DomainError("Стан розміщення вже змінено іншою операцією.")
            self.db.execute("UPDATE cells SET status = ? WHERE id = ?",
                            (cell.status.value, cell.id))
            self.history.log(Operation(OperationType.CANCEL, storage.id, storage.client_id,
                                       cell.id, 0, f"Активне → Скасоване, комірка {cell.number}",
                                       created_at=now))

    def refresh_overdue(self, now: datetime | None = None) -> int:
        """
        Автоматичний перехід «Активне → Прострочене» (BR-11) для всіх розміщень,
        у яких минув оплачений термін. Новий стан зберігається в SQLite і
        записується в історію. Повертає кількість змінених розміщень.
        """
        now = now or now_seconds()
        rows = self.db.fetch_all("SELECT * FROM storages WHERE status = ?",
                                 (StorageStatus.ACTIVE.value,))
        overdue = [row_to_storage(r) for r in rows]
        overdue = [item for item in overdue if item.overdue_days(now) > 0]
        if not overdue:
            return 0
        with self.db.transaction():
            for storage in overdue:
                storage.mark_overdue(now)
                self.db.execute("UPDATE storages SET status = ? WHERE id = ? AND status = ?",
                                (storage.status.value, storage.id,
                                 StorageStatus.ACTIVE.value))
                self.history.log(Operation(
                    OperationType.OVERDUE, storage.id, storage.client_id, storage.cell_id, 0,
                    f"Активне → Прострочене, прострочено діб: {storage.overdue_days(now)}",
                    created_at=now))
        return len(overdue)

    def get(self, storage_id: int) -> Storage:
        """Розміщення за номером квитанції (SELECT)."""
        row = self.db.fetch_one("SELECT * FROM storages WHERE id = ?", (storage_id,))
        if row is None:
            raise DomainError(f"Квитанцію №{storage_id} не знайдено.")
        return row_to_storage(row)

    def list(self, client_id: int | None = None, status: str | None = None,
             sort_by: str = "placed_at") -> list[Storage]:
        """Розміщення з необов'язковими фільтрами за клієнтом і статусом (SELECT)."""
        statuses = (status,) if status else None
        return [item for item, _, _ in self.list_with_details(client_id, statuses)]

    def list_with_details(self, client_id: int | None = None,
                          statuses: tuple[str, ...] | None = None
                          ) -> list[tuple[Storage, str, str]]:
        """Розміщення разом з ПІБ клієнта та номером комірки (від старих до нових)."""
        return self.search(client_id=client_id, statuses=statuses)

    def search(self, text: str = "", statuses: tuple[str, ...] | None = None,
               size: str | None = None, date_from: date | None = None,
               date_to: date | None = None, client_id: int | None = None,
               sort_by: str = "placed_at", descending: bool = False
               ) -> list[tuple[Storage, str, str]]:
        """
        Пошук розміщень (SELECT з JOIN storages, clients, cells):
          * text — частина ПІБ клієнта, телефону, номера комірки або опису речей
            (без урахування регістру);
          * statuses — фільтр за станом; size — за розміром комірки;
          * date_from / date_to — період розміщення (включно);
          * sort_by — ключ з STORAGE_SORT, descending — напрямок.
        """
        text = v.validate_search_text(text)
        sql = ("SELECT s.*, c.full_name AS client_name, k.number AS cell_number "
               "FROM storages s "
               "JOIN clients c ON c.id = s.client_id "
               "JOIN cells k ON k.id = s.cell_id")
        conditions, params = [], []
        if text:
            pattern = like_pattern(text)
            conditions.append("(py_lower(c.full_name) LIKE ? ESCAPE '\\' "
                              "OR c.phone LIKE ? ESCAPE '\\' "
                              "OR py_lower(k.number) LIKE ? ESCAPE '\\' "
                              "OR py_lower(s.description) LIKE ? ESCAPE '\\')")
            params += [pattern, pattern, pattern, pattern]
        if client_id is not None:
            conditions.append("s.client_id = ?")
            params.append(client_id)
        if statuses:
            values = [to_enum(StorageStatus, item).value for item in statuses]
            conditions.append(f"s.status IN ({', '.join('?' * len(values))})")
            params.extend(values)
        if size:
            conditions.append("k.size = ?")
            params.append(v.validate_size(size))
        if date_from and date_to and date_from > date_to:
            raise v.ValidationError("Дата «з» не може бути пізнішою за дату «по».")
        if date_from:
            conditions.append("s.placed_at >= ?")
            params.append(date_from.strftime(DATE_FORMAT))
        if date_to:
            conditions.append("s.placed_at < ?")
            params.append((date_to + timedelta(days=1)).strftime(DATE_FORMAT))
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += order_by(STORAGE_SORT, sort_by, descending, "s.id")
        rows = self.db.fetch_all(sql, tuple(params))
        return [(row_to_storage(r), r["client_name"], r["cell_number"]) for r in rows]

    def list_overdue(self, now: datetime | None = None) -> list[Storage]:
        """Прострочені розміщення (спочатку оновлює стани)."""
        self.refresh_overdue(now)
        return self.list(status=StorageStatus.OVERDUE.value)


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
