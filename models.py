"""
Класи предметної області системи управління камерою схову.

Модуль містить лише предметну логіку: класи не знають про базу даних.
Збереження об'єктів у SQLite виконують сервіси (services.py) через
клас Database (database.py).
"""

from __future__ import annotations

import math
import re
import secrets
from datetime import date, datetime
from enum import Enum

from pricing import DEFAULT_PRICING, PriceBreakdown, PricingStrategy, get_pricing

SECONDS_IN_DAY = 24 * 60 * 60
MIN_DAYS = 1
MAX_DAYS = 30
CODE_LENGTH = 6
CANCEL_WINDOW_MINUTES = 15
PHONE_PATTERN = re.compile(r"^\+380\d{9}$")


class DomainError(ValueError):
    """Порушення правил предметної області (некоректні дані або дія)."""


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
    """Стан розміщення речей (UML State Machine: docs/states.md)."""

    ACTIVE = "Активне"
    OVERDUE = "Прострочене"
    COMPLETED = "Завершене"
    CANCELLED = "Скасоване"


# Дозволені переходи станів. Усе, чого немає в таблиці, заборонено.
CELL_TRANSITIONS: dict[CellStatus, frozenset[CellStatus]] = {
    CellStatus.FREE: frozenset({CellStatus.OCCUPIED, CellStatus.BROKEN}),
    CellStatus.OCCUPIED: frozenset({CellStatus.FREE}),
    CellStatus.BROKEN: frozenset({CellStatus.FREE}),
}

STORAGE_TRANSITIONS: dict[StorageStatus, frozenset[StorageStatus]] = {
    StorageStatus.ACTIVE: frozenset({StorageStatus.OVERDUE, StorageStatus.COMPLETED,
                                     StorageStatus.CANCELLED}),
    StorageStatus.OVERDUE: frozenset({StorageStatus.COMPLETED}),
    StorageStatus.COMPLETED: frozenset(),
    StorageStatus.CANCELLED: frozenset(),
}

OPEN_STORAGE_STATUSES = (StorageStatus.ACTIVE, StorageStatus.OVERDUE)


def check_transition(table: dict, current: Enum, target: Enum, what: str) -> None:
    """Кидає DomainError, якщо перехід current → target не дозволений таблицею."""
    if target not in table[current]:
        raise DomainError(
            f"Недопустимий перехід стану {what}: «{current.value}» → «{target.value}».")


class OperationType(Enum):
    """Тип запису в історії операцій."""

    PLACE = "Розміщення"
    ISSUE = "Видача"
    CANCEL = "Скасування"
    REJECTED = "Відхилено"
    OVERDUE = "Прострочення"


def plural(number: int, one: str, few: str, many: str) -> str:
    """
    Число з узгодженим іменником: plural(1, "доба", "доби", "діб") → «1 доба»,
    2–4 → «доби», 5–20 → «діб», 21 → «доба», 22 → «доби», 111 → «діб».
    """
    n = abs(number)
    if n % 10 == 1 and n % 100 != 11:
        word = one
    elif 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        word = few
    else:
        word = many
    return f"{number} {word}"


def days_text(number: int) -> str:
    """«1 доба», «3 доби», «7 діб»."""
    return plural(number, "доба", "доби", "діб")


def to_enum(enum_cls, value):
    """Перетворює рядок на значення переліку або кидає DomainError."""
    if isinstance(value, enum_cls):
        return value
    for item in enum_cls:
        if value in (item.value, item.name):
            return item
    allowed = ", ".join(item.value for item in enum_cls)
    raise DomainError(f"Недопустиме значення «{value}». Допустимі: {allowed}.")


# --------------------------------------------------------------------------
# Клієнт
# --------------------------------------------------------------------------

class Client:
    """Клієнт, який здає речі на зберігання."""

    def __init__(self, full_name: str, phone: str, document: str = "",
                 registered_at: date | None = None, id: int | None = None) -> None:
        self.id = id
        self.full_name = full_name.strip()
        self.phone = phone.strip()
        self.document = document.strip()
        self.registered_at = registered_at or date.today()
        self.validate()

    @staticmethod
    def is_valid_phone(phone: str) -> bool:
        """Перевіряє формат телефону +380XXXXXXXXX."""
        return bool(PHONE_PATTERN.match(phone))

    def validate(self) -> None:
        """Перевіряє ПІБ і телефон (BR-09 перевіряється на рівні БД)."""
        if not self.full_name:
            raise DomainError("ПІБ клієнта не може бути порожнім.")
        if not self.is_valid_phone(self.phone):
            raise DomainError("Телефон має бути у форматі +380XXXXXXXXX.")

    def update(self, full_name: str, phone: str, document: str) -> None:
        """Змінює дані клієнта. Якщо дані некоректні, об'єкт не змінюється."""
        old = (self.full_name, self.phone, self.document)
        self.full_name, self.phone, self.document = (
            full_name.strip(), phone.strip(), document.strip())
        try:
            self.validate()
        except DomainError:
            self.full_name, self.phone, self.document = old
            raise

    def __str__(self) -> str:
        doc = f", документ: {self.document}" if self.document else ""
        return f"[{self.id}] {self.full_name}, тел. {self.phone}{doc}"


# --------------------------------------------------------------------------
# Комірка
# --------------------------------------------------------------------------

class Cell:
    """Комірка камери схову."""

    def __init__(self, number: str, size: CellSize | str,
                 status: CellStatus | str = CellStatus.FREE,
                 location: str = "", id: int | None = None) -> None:
        self.id = id
        self.number = number.strip().upper()
        if not self.number:
            raise DomainError("Номер комірки не може бути порожнім.")
        self.size = to_enum(CellSize, size)
        self.status = to_enum(CellStatus, status)
        self.location = location.strip()

    def is_free(self) -> bool:
        """Чи можна розмістити речі в комірці (BR-01)."""
        return self.status is CellStatus.FREE

    def change_status(self, target: CellStatus) -> None:
        """Змінює стан лише за таблицею CELL_TRANSITIONS."""
        check_transition(CELL_TRANSITIONS, self.status, target, f"комірки {self.number}")
        self.status = target

    def occupy(self) -> None:
        """Вільна → Зайнята (BR-01, BR-03)."""
        if not self.is_free():
            raise DomainError(f"Комірка {self.number} недоступна: {self.status.value}.")
        self.change_status(CellStatus.OCCUPIED)

    def release(self) -> None:
        """Зайнята → Вільна після видачі речей (BR-03)."""
        if self.status is not CellStatus.OCCUPIED:
            raise DomainError(f"Комірка {self.number} не зайнята.")
        self.change_status(CellStatus.FREE)

    def mark_broken(self) -> None:
        """Вільна → Несправна. Зайняту комірку змінювати не можна (BR-07)."""
        if self.status is CellStatus.OCCUPIED:
            raise DomainError("У комірці зберігаються речі, змінити стан неможливо.")
        if self.status is CellStatus.BROKEN:
            raise DomainError(f"Комірка {self.number} вже несправна.")
        self.change_status(CellStatus.BROKEN)

    def mark_repaired(self) -> None:
        """Несправна → Вільна."""
        if self.status is not CellStatus.BROKEN:
            raise DomainError(f"Комірка {self.number} не є несправною.")
        self.change_status(CellStatus.FREE)

    def can_be_changed(self) -> bool:
        """Чи можна редагувати або видаляти комірку (BR-07)."""
        return self.status is not CellStatus.OCCUPIED

    def __str__(self) -> str:
        place = f", {self.location}" if self.location else ""
        return f"Комірка {self.number} (розмір {self.size.value}{place}): {self.status.value}"


# --------------------------------------------------------------------------
# Тариф
# --------------------------------------------------------------------------

class Tariff:
    """Тариф зберігання для певного розміру комірки."""

    def __init__(self, cell_size: CellSize | str, price_per_day: float,
                 overdue_rate: float = 1.5, pricing: str = DEFAULT_PRICING,
                 id: int | None = None) -> None:
        self.id = id
        self.cell_size = to_enum(CellSize, cell_size)
        self.price_per_day = float(price_per_day)
        self.overdue_rate = float(overdue_rate)
        self.pricing = pricing
        self.validate()

    @property
    def strategy(self) -> PricingStrategy:
        """Стратегія тарифікації (патерн Strategy, pricing.py)."""
        return get_pricing(self.pricing)

    def validate(self) -> None:
        """Ціна за добу > 0, коефіцієнт прострочення ≥ 1 (BR-10)."""
        if not math.isfinite(self.price_per_day) or self.price_per_day <= 0:
            raise DomainError("Ціна за добу має бути більшою за 0.")
        if not math.isfinite(self.overdue_rate) or self.overdue_rate < 1:
            raise DomainError("Коефіцієнт прострочення не може бути меншим за 1.")
        try:
            get_pricing(self.pricing)
        except ValueError as error:
            raise DomainError(str(error)) from None

    def calculate(self, planned_days: int, actual_days: int) -> float:
        """Вартість зберігання: формулу визначає обрана стратегія."""
        return self.strategy.calculate(self.price_per_day, self.overdue_rate,
                                       planned_days, actual_days).total

    def prepaid(self, planned_days: int) -> float:
        """Сума до сплати під час розміщення за planned_days діб."""
        return self.strategy.prepaid(self.price_per_day, self.overdue_rate, planned_days)

    def __str__(self) -> str:
        return (f"Розмір {self.cell_size.value}: {self.price_per_day:.2f} грн/доба, "
                f"прострочення ×{self.overdue_rate:g}, тарифікація «{self.strategy.title}»")


# --------------------------------------------------------------------------
# Розміщення
# --------------------------------------------------------------------------

class Storage:
    """Розміщення речей у комірці (квитанція)."""

    def __init__(self, client_id: int, cell_id: int, planned_days: int,
                 price_per_day: float, overdue_rate: float,
                 access_code: str | None = None, description: str = "",
                 placed_at: datetime | None = None,
                 returned_at: datetime | None = None,
                 total_price: float | None = None,
                 status: StorageStatus | str = StorageStatus.ACTIVE,
                 pricing: str = DEFAULT_PRICING,
                 id: int | None = None) -> None:
        if not MIN_DAYS <= planned_days <= MAX_DAYS:
            raise DomainError(f"Термін зберігання має бути від {MIN_DAYS} до {MAX_DAYS} діб.")
        self.id = id
        self.client_id = client_id
        self.cell_id = cell_id
        self.access_code = access_code or self.generate_code()
        self.description = description.strip()
        self.placed_at = placed_at or datetime.now().replace(microsecond=0)
        self.planned_days = planned_days
        self.price_per_day = float(price_per_day)
        self.overdue_rate = float(overdue_rate)
        self.returned_at = returned_at
        self.total_price = total_price
        self.status = to_enum(StorageStatus, status)
        self.pricing = pricing          # ключ стратегії, зафіксований під час розміщення

    @staticmethod
    def generate_code() -> str:
        """Випадковий 6-значний код доступу."""
        return "".join(str(secrets.randbelow(10)) for _ in range(CODE_LENGTH))

    def actual_days(self, now: datetime) -> int:
        """Фактична кількість діб: неповна доба = повна, мінімум 1 (BR-05)."""
        seconds = (now - self.placed_at).total_seconds()
        return max(MIN_DAYS, math.ceil(seconds / SECONDS_IN_DAY))

    def overdue_days(self, now: datetime) -> int:
        """Кількість діб понад оплачений термін."""
        return max(0, self.actual_days(now) - self.planned_days)

    @property
    def is_open(self) -> bool:
        """Речі ще в комірці: розміщення активне або прострочене."""
        return self.status in OPEN_STORAGE_STATUSES

    def is_overdue(self, now: datetime) -> bool:
        """Відкрите розміщення, у якого минув оплачений термін (BR-11)."""
        return self.is_open and self.overdue_days(now) > 0

    def change_status(self, target: StorageStatus) -> None:
        """Змінює стан лише за таблицею STORAGE_TRANSITIONS."""
        check_transition(STORAGE_TRANSITIONS, self.status, target, f"розміщення №{self.id}")
        self.status = target

    def mark_overdue(self, now: datetime) -> None:
        """Активне → Прострочене, коли минув оплачений термін (BR-11)."""
        if self.overdue_days(now) <= 0:
            raise DomainError("Оплачений термін ще не минув, розміщення не прострочене.")
        self.change_status(StorageStatus.OVERDUE)

    @property
    def strategy(self) -> PricingStrategy:
        """Стратегія тарифікації, зафіксована під час розміщення."""
        return get_pricing(self.pricing)

    def price_breakdown(self, now: datetime) -> PriceBreakdown:
        """Деталізація вартості на момент now (делегується стратегії)."""
        return self.strategy.calculate(self.price_per_day, self.overdue_rate,
                                       self.planned_days, self.actual_days(now))

    def calculate_price(self, now: datetime) -> float:
        """Вартість на момент now за ціною і стратегією, зафіксованими під час розміщення."""
        return self.price_breakdown(now).total

    def prepaid(self) -> float:
        """Сума, сплачена під час розміщення за оплачений термін."""
        return self.strategy.prepaid(self.price_per_day, self.overdue_rate, self.planned_days)

    def check_code(self, code: str) -> bool:
        """Перевіряє код доступу (BR-04)."""
        return secrets.compare_digest(self.access_code, code.strip())

    def can_be_cancelled(self, now: datetime) -> bool:
        """Скасувати без оплати можна лише активне розміщення
        протягом CANCEL_WINDOW_MINUTES хвилин після оформлення (BR-13)."""
        minutes = (now - self.placed_at).total_seconds() / 60
        return self.status is StorageStatus.ACTIVE and minutes <= CANCEL_WINDOW_MINUTES

    def complete(self, returned_at: datetime, total: float) -> None:
        """Активне / Прострочене → Завершене (видача речей). Повторне завершення заборонене."""
        if self.status is StorageStatus.COMPLETED:
            raise DomainError("Розміщення вже завершене, речі видано раніше.")
        self.change_status(StorageStatus.COMPLETED)
        self.returned_at = returned_at
        self.total_price = total

    def check_cancel(self, now: datetime) -> None:
        """
        Перевіряє, що розміщення можна скасувати, нічого не змінюючи: перехід
        у стан «Скасоване» дозволений і не минуло CANCEL_WINDOW_MINUTES хв (BR-13).
        """
        check_transition(STORAGE_TRANSITIONS, self.status, StorageStatus.CANCELLED,
                         f"розміщення №{self.id}")
        if not self.can_be_cancelled(now):
            raise DomainError(
                f"Скасування можливе лише протягом {CANCEL_WINDOW_MINUTES} хв після "
                "оформлення. Оформіть видачу речей з оплатою (меню 7).")

    def cancel(self, now: datetime) -> None:
        """Активне → Скасоване протягом CANCEL_WINDOW_MINUTES хв (BR-13)."""
        self.check_cancel(now)
        self.change_status(StorageStatus.CANCELLED)
        self.returned_at = now
        self.total_price = 0.0

    def __str__(self) -> str:
        text = (f"Квитанція №{self.id}: клієнт {self.client_id}, комірка {self.cell_id}, "
                f"з {self.placed_at:%d.%m.%Y %H:%M}, оплачено діб: {self.planned_days} — "
                f"{self.status.value}")
        if self.total_price is not None:
            text += f", сплачено {self.total_price:.2f} грн"
        return text


# --------------------------------------------------------------------------
# Історія операцій
# --------------------------------------------------------------------------

class Operation:
    """Запис історії: що сталося з розміщенням, коли і на яку суму."""

    def __init__(self, operation: OperationType | str, storage_id: int | None,
                 client_id: int | None, cell_id: int | None, amount: float = 0.0,
                 details: str = "", created_at: datetime | None = None,
                 id: int | None = None) -> None:
        self.id = id
        self.operation = to_enum(OperationType, operation)
        self.storage_id = storage_id
        self.client_id = client_id
        self.cell_id = cell_id
        self.amount = float(amount)
        self.details = details
        self.created_at = created_at or datetime.now().replace(microsecond=0)

    def __str__(self) -> str:
        receipt = f"квитанція №{self.storage_id}" if self.storage_id else "без квитанції"
        money = f", {self.amount:.2f} грн" if self.amount else ""
        note = f" ({self.details})" if self.details else ""
        return (f"{self.created_at:%d.%m.%Y %H:%M} {self.operation.value}: "
                f"{receipt}{money}{note}")


# --------------------------------------------------------------------------
# Приклади створення об'єктів і виклику методів
# --------------------------------------------------------------------------

def demo() -> None:
    """Створює приклади об'єктів і показує роботу їхніх методів."""
    from datetime import timedelta

    print("=== Клієнт ===")
    client = Client("Петренко Олена Іванівна", "+380671234567", "ID-картка 001234567", id=1)
    print(client)
    try:
        Client("Іван", "0671234567")
    except DomainError as error:
        print("Помилка, як і очікувалось:", error)

    print("\n=== Тариф ===")
    tariff = Tariff(CellSize.M, 60, 1.5, id=2)
    print(tariff)
    print("Вартість 3 діб з 3 оплачених:", tariff.calculate(3, 3), "грн")
    print("Вартість 5 діб з 3 оплачених:", tariff.calculate(3, 5), "грн")

    print("\n=== Комірка ===")
    cell = Cell("a-01", "M", location="Ряд A", id=1)
    print(cell, "| вільна:", cell.is_free())
    cell.occupy()
    print(cell, "| можна змінювати:", cell.can_be_changed())
    try:
        cell.mark_broken()
    except DomainError as error:
        print("Помилка, як і очікувалось:", error)

    print("\n=== Розміщення ===")
    placed = datetime.now().replace(microsecond=0) - timedelta(days=4, hours=2)
    storage = Storage(client.id, cell.id, planned_days=3,
                      price_per_day=tariff.price_per_day,
                      overdue_rate=tariff.overdue_rate,
                      description="Валіза синя", placed_at=placed, id=1)
    now = datetime.now()
    print(storage)
    print("Код доступу:", storage.access_code)
    print("Фактично діб:", storage.actual_days(now),
          "| прострочено діб:", storage.overdue_days(now),
          "| прострочене:", storage.is_overdue(now))
    print("Неправильний код підходить:", storage.check_code("000000x"))
    total = storage.calculate_price(now)
    storage.complete(now, total)
    cell.release()
    print(storage)
    print(cell)


if __name__ == "__main__":
    demo()
