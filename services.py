"""
Бізнес-логіка системи управління камерою схову (сервісний шар).

Сервіси керують бізнес-процесами: перевіряють введені дані (validators.py),
застосовують правила предметних класів (models.py) і стратегій тарифікації
(pricing.py), а зберігають і читають дані лише через репозиторії
(repositories.py). SQL-запитів у цьому модулі немає (день 15).

Операції з кількох змін виконуються в транзакції Database.transaction():
або зберігаються всі зміни, або жодна.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

import validators as v
from database import Database
from models import (
    CANCEL_WINDOW_MINUTES,
    OPEN_STORAGE_STATUSES,
    Cell,
    CellStatus,
    Client,
    DomainError,
    Operation,
    OperationType,
    Storage,
    StorageStatus,
    Tariff,
    to_enum,
)
from pricing import PRICING_STRATEGIES, PriceBreakdown
from repositories import (  # noqa: F401  (CLIENT_SORT і под. використовує меню)
    CELL_SORT,
    CLIENT_SORT,
    OPEN_STATUS_VALUES,
    STORAGE_SORT,
    CellRepository,
    ClientRepository,
    OperationRepository,
    ReportRepository,
    StorageRepository,
    TariffRepository,
)

SIZE_ORDER = ("S", "M", "L")


def now_seconds() -> datetime:
    return datetime.now().replace(microsecond=0)


# --------------------------------------------------------------------------
# Історія операцій
# --------------------------------------------------------------------------

class HistoryService:
    """Запис і перегляд історії операцій (таблиця operations, BR-14)."""

    def __init__(self, db: Database) -> None:
        self.operations = OperationRepository(db)

    def log(self, operation: Operation) -> Operation:
        """Додає запис в історію. У транзакції фіксується разом з нею."""
        operation.id = self.operations.add(operation)
        return operation

    def list(self, storage_id: int | None = None, limit: int = 50) -> list[Operation]:
        """Історія для квитанції (у хронологічному порядку) або останні записи загалом."""
        if storage_id is not None:
            return self.operations.list_for_storage(storage_id)
        return self.operations.list_recent(limit)


# --------------------------------------------------------------------------
# Клієнти
# --------------------------------------------------------------------------

class ClientService:
    """Реєстрація, перегляд, пошук, редагування та видалення клієнтів."""

    def __init__(self, db: Database) -> None:
        self.repo = ClientRepository(db)
        self.operations = OperationRepository(db)

    def add(self, full_name: str, phone: str, document: str) -> Client:
        """Реєструє клієнта. Телефон має бути унікальним (BR-09)."""
        client = Client(v.validate_full_name(full_name), v.normalize_phone(phone),
                        v.validate_document(document))
        if self.repo.phone_taken(client.phone):
            raise DomainError(f"Клієнт з телефоном {client.phone} уже зареєстрований.")
        client.id = self.repo.add(client)
        return client

    def get(self, client_id: int) -> Client:
        client = self.repo.get(client_id)
        if client is None:
            raise DomainError(f"Клієнта з ID {client_id} не знайдено.")
        return client

    def get_by_phone(self, phone: str) -> Client:
        phone = v.normalize_phone(phone)
        client = self.repo.get_by_phone(phone)
        if client is None:
            raise DomainError(f"Клієнта з телефоном {phone} не знайдено.")
        return client

    def list_all(self) -> list[Client]:
        return self.repo.list_all()

    def find(self, text: str = "", sort_by: str = "full_name",
             descending: bool = False) -> list[Client]:
        """Пошук за частиною ПІБ, телефону або документа без урахування регістру."""
        return self.repo.find(v.validate_search_text(text), sort_by, descending)

    def update(self, client: Client) -> None:
        """Зберігає змінені ПІБ, телефон і документ клієнта."""
        client.full_name = v.validate_full_name(client.full_name)
        client.phone = v.normalize_phone(client.phone)
        client.document = v.validate_document(client.document)
        client.validate()
        if self.repo.phone_taken(client.phone, exclude_id=client.id):
            raise DomainError(f"Телефон {client.phone} вже належить іншому клієнту.")
        if self.repo.update(client) == 0:
            raise DomainError(f"Клієнта з ID {client.id} не знайдено.")

    def delete(self, client_id: int) -> None:
        """
        Видаляє клієнта. Заборонено, якщо є незавершені розміщення (BR-08),
        історія розміщень або записи в історії операцій (BR-14).
        """
        self.get(client_id)
        total, open_count = self.repo.storage_counts(client_id)
        if open_count:
            raise DomainError(
                f"Видалення заборонене: у клієнта є незавершені розміщення ({open_count}).")
        if total:
            raise DomainError(
                "Видалення заборонене: у клієнта є історія розміщень "
                f"({total}), її потрібно зберегти для звітів.")
        if self.operations.count_for_client(client_id):
            raise DomainError("Видалення заборонене: клієнт є в історії операцій.")
        self.repo.delete(client_id)


# --------------------------------------------------------------------------
# Комірки
# --------------------------------------------------------------------------

class CellService:
    """Облік комірок і зміна їхнього стану."""

    def __init__(self, db: Database) -> None:
        self.repo = CellRepository(db)
        self.operations = OperationRepository(db)

    def add(self, number: str, size: str, location: str) -> Cell:
        """Додає комірку. Номер має бути унікальним (BR-09)."""
        cell = Cell(v.validate_cell_number(number), v.validate_size(size), CellStatus.FREE,
                    v.validate_location(location))
        if self.repo.number_taken(cell.number):
            raise DomainError(f"Комірка з номером {cell.number} вже існує.")
        cell.id = self.repo.add(cell)
        return cell

    def get(self, cell_id: int) -> Cell:
        cell = self.repo.get(cell_id)
        if cell is None:
            raise DomainError(f"Комірку з ID {cell_id} не знайдено.")
        return cell

    def get_by_number(self, number: str) -> Cell:
        number = v.validate_cell_number(number)
        cell = self.repo.get_by_number(number)
        if cell is None:
            raise DomainError(f"Комірку {number} не знайдено.")
        return cell

    def list_all(self) -> list[Cell]:
        return self.repo.list_all()

    def list_free(self, size: str | None = None) -> list[Cell]:
        """Вільні комірки, за потреби лише вказаного розміру."""
        return self.repo.list_free(v.validate_size(size) if size else None)

    def search(self, text: str = "", size: str | None = None, status: str | None = None,
               sort_by: str = "number", descending: bool = False) -> list[Cell]:
        """Пошук за номером або розташуванням, фільтри за розміром і станом, сортування."""
        return self.repo.search(
            v.validate_search_text(text),
            v.validate_size(size) if size else None,
            to_enum(CellStatus, status).value if status else None,
            sort_by, descending)

    def update(self, cell: Cell) -> None:
        """Зберігає номер, розмір і розташування. Зайняту комірку змінювати не можна (BR-07)."""
        cell.number = v.validate_cell_number(cell.number)
        cell.location = v.validate_location(cell.location)
        if not self.get(cell.id).can_be_changed():
            raise DomainError("Комірка зайнята, редагувати її неможливо.")
        if self.repo.number_taken(cell.number, exclude_id=cell.id):
            raise DomainError(f"Комірка з номером {cell.number} вже існує.")
        self.repo.update(cell)

    def change_status(self, number: str, status: str) -> Cell:
        """
        Вільна ↔ Несправна (UC-08). Стан «Зайнята» змінюється лише під час
        розміщення та видачі речей.
        """
        cell = self.get_by_number(number)
        previous = cell.status
        target = to_enum(CellStatus, status)
        if target is CellStatus.BROKEN:
            cell.mark_broken()
        elif target is CellStatus.FREE:
            cell.mark_repaired()
        else:
            raise DomainError("Стан «Зайнята» встановлюється автоматично під час розміщення речей.")
        if not self.repo.update_status(cell, expected=previous):
            raise DomainError(f"Стан комірки {cell.number} вже змінено іншою операцією.")
        return cell

    def delete(self, number: str) -> None:
        """
        Видаляє комірку. Заборонено для зайнятої комірки (BR-07) і для комірки
        з історією розміщень або операцій.
        """
        cell = self.get_by_number(number)
        if not cell.can_be_changed():
            raise DomainError("Видалення заборонене: у комірці зберігаються речі.")
        total = self.repo.storage_count(cell.id)
        if total:
            raise DomainError(
                f"Видалення заборонене: з коміркою пов'язано {total} розміщень "
                "в історії. Позначте її як несправну замість видалення.")
        if self.operations.count_for_cell(cell.id):
            raise DomainError("Видалення заборонене: комірка є в історії операцій. "
                              "Позначте її як несправну замість видалення.")
        self.repo.delete(cell.id)


# --------------------------------------------------------------------------
# Тарифи
# --------------------------------------------------------------------------

class TariffService:
    """Перегляд і зміна тарифів."""

    def __init__(self, db: Database) -> None:
        self.repo = TariffRepository(db)

    def get(self, size: str) -> Tariff:
        size = v.validate_size(size)
        tariff = self.repo.get(size)
        if tariff is None:
            raise DomainError(f"Для розміру {size} не задано тариф.")
        return tariff

    def list_all(self) -> list[Tariff]:
        return self.repo.list_all()

    def set_tariff(self, size: str, price_per_day: float, overdue_rate: float,
                   pricing: str | None = None) -> Tariff:
        """
        Змінює ціну, коефіцієнт і стратегію тарифікації (pricing — ключ з
        PRICING_STRATEGIES; None — без змін). Діє лише на нові розміщення (US-04).
        """
        current = self.get(size)
        if pricing is not None and pricing not in PRICING_STRATEGIES:
            raise v.ValidationError(f"Невідомий тип тарифікації «{pricing}».")
        tariff = Tariff(current.cell_size, v.validate_price(price_per_day),
                        v.validate_rate(overdue_rate), pricing or current.pricing,
                        id=current.id)
        self.repo.update(tariff)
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
    """Розміщення, видача, скасування речей і автоматичне прострочення."""

    def __init__(self, db: Database, cells: CellService, tariffs: TariffService,
                 history: HistoryService | None = None) -> None:
        self.db = db
        self.cells = cells
        self.tariffs = tariffs
        self.history = history or HistoryService(db)
        self.repo = StorageRepository(db)
        self.client_repo = ClientRepository(db)
        self.cell_repo = CellRepository(db)

    # ---------- розміщення (UC-03) ----------

    def quote(self, client_id: int, size: str, days: int) -> PlacementQuote:
        """Перевіряє передумови і підбирає комірку, нічого не змінюючи в БД."""
        days = v.validate_days(days)
        client = self.client_repo.get(client_id)
        if client is None:
            raise DomainError(f"Клієнта з ID {client_id} не знайдено.")
        tariff = self.tariffs.get(size)
        size = tariff.cell_size.value
        free_cells = self.cells.list_free(size)
        if not free_cells:
            raise NoFreeCellError(size, self._larger_free_sizes(size))
        return PlacementQuote(client, free_cells[0], tariff, days)

    def place(self, client_id: int, size: str, days: int, description: str,
              now: datetime | None = None) -> Storage:
        """
        Створює квитанцію, займає комірку і записує операцію в історію
        в одній транзакції. Комірка займається, лише якщо вона досі вільна.
        """
        offer = self.quote(client_id, size, days)
        cell = offer.cell
        storage = Storage(offer.client.id, cell.id, offer.days, offer.tariff.price_per_day,
                          offer.tariff.overdue_rate,
                          description=v.validate_description(description),
                          placed_at=now, pricing=offer.tariff.pricing)
        cell.occupy()
        with self.db.transaction():
            storage.id = self.repo.add(storage)
            self._save_cell(cell, expected=CellStatus.FREE,
                            error=f"Комірка {cell.number} вже недоступна. Спробуйте ще раз.")
            self._log(OperationType.PLACE, storage, offer.amount,
                      f"комірка {cell.number}, діб: {offer.days}", storage.placed_at)
        return storage

    def _larger_free_sizes(self, size: str) -> list[str]:
        """Більші за size розміри, для яких є вільні комірки (BR-12)."""
        larger = SIZE_ORDER[SIZE_ORDER.index(size) + 1:]
        return [s for s in larger if self.cells.list_free(s)]

    # ---------- видача (UC-04) ----------

    def check_issue(self, storage_id: int, code: str,
                    now: datetime | None = None) -> IssueQuote:
        """
        Перевіряє, що речі можна видати, і рахує суму стратегією тарифікації.
        Нічого не змінює, крім запису в історії про відхилену спробу.
        """
        now = now or now_seconds()
        storage_id = v.validate_id(storage_id, "Номер квитанції")
        code = v.validate_access_code(code)
        self.refresh_overdue(now)
        found = self.repo.get_details(storage_id)
        if found is None:
            self.history.log(Operation(OperationType.REJECTED, storage_id, None, None, 0,
                                       "видача: квитанцію не знайдено"))
            raise DomainError("Невірний номер квитанції або код доступу.")
        storage, client_name, cell_number = found
        if storage.status is StorageStatus.COMPLETED:
            self._reject(storage, "повторна видача")
            raise DomainError(
                f"Розміщення вже завершене: речі видано "
                f"{storage.returned_at:%d.%m.%Y %H:%M}, сплачено {storage.total_price:.2f} грн.")
        if storage.status is StorageStatus.CANCELLED:
            self._reject(storage, "розміщення скасоване")
            raise DomainError(f"Розміщення №{storage.id} скасоване "
                              f"{storage.returned_at:%d.%m.%Y %H:%M}, видача неможлива.")
        if not storage.check_code(code):
            self._reject(storage, "невірний код доступу")
            raise DomainError("Невірний номер квитанції або код доступу.")
        return IssueQuote(storage, client_name, cell_number,
                          storage.actual_days(now), storage.price_breakdown(now))

    def issue(self, storage_id: int, code: str, now: datetime | None = None) -> Storage:
        """
        Завершує розміщення, звільняє комірку і записує видачу в історію
        в одній транзакції. Повторне завершення неможливе.
        """
        now = now or now_seconds()
        quote = self.check_issue(storage_id, code, now)
        storage = quote.storage
        previous = storage.status
        storage.complete(now, quote.total)
        details = f"{previous.value} → {storage.status.value}, діб: {quote.actual_days}"
        if quote.overdue_days:
            details += f", прострочено діб: {quote.overdue_days}"
        self._close(storage, OPEN_STORAGE_STATUSES, storage.total_price, details, now,
                    OperationType.ISSUE, "Розміщення вже завершене іншою операцією.")
        return storage

    # ---------- скасування (BR-13) ----------

    def check_cancel(self, storage_id: int, now: datetime | None = None) -> Storage:
        """
        Перевіряє, що розміщення можна скасувати, нічого не змінюючи (крім
        автоматичного прострочення). Викликається до запиту підтвердження.
        """
        now = now or now_seconds()
        self.refresh_overdue(now)
        storage = self.get(storage_id)
        storage.check_cancel(now)
        return storage

    def cancel(self, storage_id: int, now: datetime | None = None) -> None:
        """
        Активне → Скасоване протягом CANCEL_WINDOW_MINUTES хв після оформлення.
        Квитанція не видаляється: вона зберігається зі станом «Скасоване».
        """
        now = now or now_seconds()
        storage = self.check_cancel(storage_id, now)
        storage.cancel(now)                      # перевірка переходу і правила 15 хв
        cell_number = self.cells.get(storage.cell_id).number
        self._close(storage, (StorageStatus.ACTIVE,), 0,
                    f"Активне → Скасоване, комірка {cell_number}", now,
                    OperationType.CANCEL, "Стан розміщення вже змінено іншою операцією.")

    def _close(self, storage: Storage, expected: tuple[StorageStatus, ...], amount: float,
               details: str, now: datetime, operation: OperationType, conflict: str) -> None:
        """
        Спільний крок видачі й скасування: в одній транзакції зберігає новий
        стан розміщення, звільняє комірку і пише запис в історію.
        """
        cell = self.cells.get(storage.cell_id)
        cell.release()
        with self.db.transaction():
            if not self.repo.save_state(storage, expected):
                raise DomainError(conflict)
            self._save_cell(cell, expected=CellStatus.OCCUPIED,
                            error=f"Комірка {cell.number} має неочікуваний стан.")
            self._log(operation, storage, amount, details, now)

    # ---------- автоматичне прострочення (BR-11) ----------

    def refresh_overdue(self, now: datetime | None = None) -> int:
        """
        Активне → Прострочене для всіх розміщень, у яких минув оплачений термін.
        Повертає кількість змінених розміщень.
        """
        now = now or now_seconds()
        overdue = [s for s in self.repo.list_by_status(StorageStatus.ACTIVE)
                   if s.overdue_days(now) > 0]
        if not overdue:
            return 0
        with self.db.transaction():
            for storage in overdue:
                storage.mark_overdue(now)
                self.repo.save_state(storage, (StorageStatus.ACTIVE,))
                self._log(OperationType.OVERDUE, storage, 0,
                          f"Активне → Прострочене, прострочено діб: {storage.overdue_days(now)}",
                          now)
        return len(overdue)

    # ---------- перегляд, зміна опису, пошук ----------

    def get(self, storage_id: int) -> Storage:
        storage = self.repo.get(storage_id)
        if storage is None:
            raise DomainError(f"Квитанцію №{storage_id} не знайдено.")
        return storage

    def update_description(self, storage_id: int, description: str) -> Storage:
        """Змінює опис речей відкритого розміщення."""
        storage = self.get(storage_id)
        if not storage.is_open:
            raise DomainError(f"Розміщення в стані «{storage.status.value}» змінювати не можна.")
        storage.description = v.validate_description(description)
        self.repo.update_description(storage)
        return storage

    def list(self, client_id: int | None = None, status: str | None = None,
             sort_by: str = "placed_at") -> list[Storage]:
        """Розміщення з необов'язковими фільтрами за клієнтом і станом."""
        statuses = (status,) if status else None
        return [item for item, _, _ in
                self.search(client_id=client_id, statuses=statuses, sort_by=sort_by)]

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
        Пошук розміщень: text — частина ПІБ, телефону, номера комірки або опису;
        statuses, size, date_from / date_to (включно) — фільтри; sort_by — ключ STORAGE_SORT.
        """
        if date_from and date_to and date_from > date_to:
            raise v.ValidationError("Дата «з» не може бути пізнішою за дату «по».")
        values = tuple(to_enum(StorageStatus, s).value for s in statuses) if statuses else None
        return self.repo.search(v.validate_search_text(text), values,
                                    v.validate_size(size) if size else None,
                                    date_from, date_to, client_id, sort_by, descending)

    def list_overdue(self, now: datetime | None = None) -> list[Storage]:
        """Прострочені розміщення (спочатку оновлює стани)."""
        self.refresh_overdue(now)
        return self.list(status=StorageStatus.OVERDUE.value)

    # ---------- допоміжне ----------

    def _save_cell(self, cell: Cell, expected: CellStatus, error: str) -> None:
        """Зберігає стан комірки, лише якщо в БД він досі expected; інакше — відкат."""
        if not self.cell_repo.update_status(cell, expected):
            raise DomainError(error)

    def _log(self, operation: OperationType, storage: Storage, amount: float,
             details: str, created_at: datetime | None = None) -> None:
        self.history.log(Operation(operation, storage.id, storage.client_id, storage.cell_id,
                                   amount, details, created_at=created_at))

    def _reject(self, storage: Storage, reason: str) -> None:
        """Фіксує в історії відхилену спробу видачі (окремо від транзакцій)."""
        self._log(OperationType.REJECTED, storage, 0, f"видача: {reason}")


# --------------------------------------------------------------------------
# Звіти
# --------------------------------------------------------------------------

@dataclass
class OccupancyRow:
    """Рядок звіту про заповненість: комірки одного розміру за станами."""

    size: str
    free: int = 0
    occupied: int = 0
    broken: int = 0

    @property
    def total(self) -> int:
        return self.free + self.occupied + self.broken

    @property
    def occupied_percent(self) -> float:
        """Частка зайнятих серед справних комірок, %."""
        working = self.free + self.occupied
        return round(self.occupied * 100 / working, 1) if working else 0.0


@dataclass
class RevenueReport:
    """Виручка за період: завершені розміщення з датою повернення в періоді."""

    date_from: date
    date_to: date
    by_size: dict[str, tuple[int, float]]     # розмір -> (кількість, сума)

    @property
    def count(self) -> int:
        return sum(n for n, _ in self.by_size.values())

    @property
    def total(self) -> float:
        return round(sum(amount for _, amount in self.by_size.values()), 2)


@dataclass
class OverdueRow:
    """Рядок звіту про прострочені розміщення."""

    storage: Storage
    client_name: str
    client_phone: str
    cell_number: str
    overdue_days: int
    amount_due: float                         # сума до сплати, якщо видати зараз


class ReportService:
    """Звіти (FR-12, US-08): заповненість, виручка за період, прострочені розміщення."""

    def __init__(self, db: Database) -> None:
        self.repo = ReportRepository(db)

    def occupancy(self) -> list[OccupancyRow]:
        """Кількість вільних, зайнятих і несправних комірок для кожного розміру."""
        rows = {size: OccupancyRow(size) for size in SIZE_ORDER}
        fields = {CellStatus.FREE.value: "free", CellStatus.OCCUPIED.value: "occupied",
                  CellStatus.BROKEN.value: "broken"}
        for row in self.repo.cell_counts():
            setattr(rows[row["size"]], fields[row["status"]], row["n"])
        return list(rows.values())

    def revenue(self, date_from: date, date_to: date) -> RevenueReport:
        """Сума завершених розміщень, повернутих у період [date_from; date_to] включно."""
        if date_from > date_to:
            raise v.ValidationError("Дата «з» не може бути пізнішою за дату «по».")
        by_size = {row["size"]: (row["n"], round(row["total"], 2))
                   for row in self.repo.revenue_by_size(date_from, date_to)}
        return RevenueReport(date_from, date_to, by_size)

    def overdue(self, now: datetime | None = None) -> list[OverdueRow]:
        """
        Відкриті розміщення, у яких минув оплачений термін, від найбільшого
        прострочення; сума до сплати рахується стратегією тарифікації.
        """
        now = now or now_seconds()
        rows = [OverdueRow(storage, name, phone, cell, storage.overdue_days(now),
                           storage.price_breakdown(now).total)
                for storage, name, phone, cell in self.repo.open_storages()
                if storage.overdue_days(now) > 0]
        return sorted(rows, key=lambda r: (-r.overdue_days, r.storage.id))
