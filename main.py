"""
Система управління камерою схову.

Навчальна практика з розробки та тестування програмного забезпечення.
Варіант 6.
Виконав: Кочержук Артур, група ІС 23-01.
"""

from __future__ import annotations

import traceback
from pathlib import Path
from typing import Callable, Sequence, TypeVar

import validators as v
from database import Database, DatabaseError
from pricing import PRICING_STRATEGIES
from models import (
    CANCEL_WINDOW_MINUTES,
    MAX_DAYS,
    MIN_DAYS,
    CELL_TRANSITIONS,
    STORAGE_TRANSITIONS,
    Cell,
    CellSize,
    CellStatus,
    Client,
    DomainError,
    Operation,
    Storage,
    StorageStatus,
    days_text,
    plural,
)
from services import (
    CELL_SORT,
    CLIENT_SORT,
    STORAGE_SORT,
    CellService,
    ClientService,
    HistoryService,
    NoFreeCellError,
    OPEN_STATUS_VALUES,
    ReportService,
    StorageService,
    TariffService,
)

from validators import ValidationError

T = TypeVar("T")
PROGRAM_NAME = "Система управління камерою схову"
VARIANT = 6
VERSION = "1.3.0"
LINE = "=" * 50
ERROR_LOG = Path(__file__).with_name("errors.log")


def show_header() -> None:
    """Виводить назву програми, номер варіанта та версію."""
    print(LINE)
    print(PROGRAM_NAME)
    print(f"Варіант: {VARIANT}")
    print(f"Версія: {VERSION}")
    print(LINE)


# --------------------------------------------------------------------------
# Допоміжні функції введення та виведення
# --------------------------------------------------------------------------

def ask(prompt: str, validator: Callable[[str], T], default: T | None = None,
        allow_empty: bool = False) -> T:
    """
    Запитує значення, доки validator не прийме його. Повідомлення ValidationError
    показується користувачу, і поле запитується повторно — програма не зупиняється.
    Enter залишає default (якщо задано) або повертає порожній рядок (allow_empty).
    """
    while True:
        raw = input(prompt)
        if not raw.strip():
            if default is not None:
                return default
            if allow_empty:
                return ""  # type: ignore[return-value]
        try:
            return validator(raw)
        except ValidationError as error:
            print(f"  ✗ {error}")


def ask_text(prompt: str, required: bool = True, max_length: int = 200) -> str:
    """Запитує довільний рядок з перевіркою довжини."""
    return ask(prompt, lambda raw: v.clean_text(raw, "Значення", max_length, required),
               allow_empty=not required)


def ask_int(prompt: str, minimum: int | None = 1, maximum: int | None = None) -> int:
    """Запитує ціле число в межах; за замовчуванням — ID від 1 до максимуму SQLite."""
    maximum = v.MAX_SQLITE_INTEGER if maximum is None else maximum
    return ask(prompt, lambda raw: v.parse_int(raw, "Число", minimum, maximum))


def ask_phone(prompt: str = "Телефон (+380XXXXXXXXX): ") -> str:
    return ask(prompt, v.normalize_phone)


def ask_size(prompt: str = "Розмір комірки (S, M, L): ") -> str:
    return ask(prompt, v.validate_size)


def ask_edit(label: str, current, validator: Callable[[str], T]) -> T:
    """Запитує нове значення поля з перевіркою. Enter залишає поточне значення."""
    shown = f"{current:g}" if isinstance(current, float) else (current or "—")
    return ask(f"{label} [{shown}]: ", validator, default=current)


def confirm(question: str) -> bool:
    """Підтвердження дії: так / ні (Enter — ні)."""
    while True:
        answer = input(f"{question} (так/ні): ").strip().lower()
        if answer in ("так", "т", "yes", "y"):
            return True
        if answer in ("ні", "н", "no", "n", ""):
            return False
        print("  ✗ Введіть «так» або «ні».")


def print_table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> None:
    """Виводить дані у вигляді таблиці з вирівняними стовпцями."""
    text_rows = [[str(cell) for cell in row] for row in rows]
    widths = [max(len(h), *(len(r[i]) for r in text_rows)) for i, h in enumerate(headers)]
    line = "-+-".join("-" * w for w in widths)
    print(" | ".join(h.ljust(w) for h, w in zip(headers, widths)))
    print(line)
    for row in text_rows:
        print(" | ".join(v.ljust(w) for v, w in zip(row, widths)))


def pick(title: str, options: dict[str, str], allow_skip: bool = True) -> str | None:
    """
    Вибір одного значення зі списку (для фільтрів і сортування).
    Повертає ключ обраного варіанта або None, якщо натиснуто Enter (без фільтра).
    """
    keys = list(options)
    print(title)
    for number, key in enumerate(keys, start=1):
        print(f"  {number}. {options[key]}")
    hint = ", Enter — без вибору" if allow_skip else ""
    while True:
        raw = input(f"Ваш вибір (1–{len(keys)}{hint}): ").strip()
        if not raw and allow_skip:
            return None
        if raw.isdigit() and 1 <= int(raw) <= len(keys):
            return keys[int(raw) - 1]
        print(f"  ✗ Введіть число від 1 до {len(keys)}.")


def ask_sort(sort_map: dict[str, tuple[str, str]], default: str) -> tuple[str, bool]:
    """Запитує поле і напрямок сортування."""
    key = pick(f"Сортувати за (Enter — {sort_map[default][0].lower()}):",
               {k: label for k, (label, _) in sort_map.items()}) or default
    descending = pick("Напрямок (Enter — за зростанням):",
                      {"asc": "За зростанням (А→Я, 0→9, старі→нові)",
                       "desc": "За спаданням (Я→А, 9→0, нові→старі)"}) == "desc"
    return key, descending


def choose(title: str, options: dict[str, tuple[str, Callable[[], None]]]) -> None:
    """Показує підменю і виконує обрану дію (0 — повернення)."""
    while True:
        print(f"\n{title}")
        for key, (label, _) in options.items():
            print(f"  {key}. {label}")
        print("  0. Назад")
        choice = input("Ваш вибір: ").strip()
        if choice == "0":
            return
        if choice in options:
            options[choice][1]()
            return
        print(f"Пункту «{choice}» немає. Спробуйте ще раз.")


# --------------------------------------------------------------------------
# Консольний застосунок
# --------------------------------------------------------------------------

class ConsoleApp:
    """Консольне меню програми: показ пунктів, вибір і виклик дій."""

    EXIT_KEY = "0"

    def __init__(self, db: Database) -> None:
        self.db = db
        self.clients = ClientService(db)
        self.cells = CellService(db)
        self.tariffs = TariffService(db)
        self.history = HistoryService(db)
        self.storages = StorageService(db, self.cells, self.tariffs, self.history)
        self.reports = ReportService(db)

        # ключ пункту -> (назва пункту, обробник)
        self.menu: dict[str, tuple[str, Callable[[], None]]] = {
            "1": ("Зареєструвати клієнта", self.register_client),
            "2": ("Клієнти: перегляд, редагування, видалення", self.find_clients),
            "3": ("Керувати комірками", self.manage_cells),
            "4": ("Змінити стан комірки", self.change_cell_status),
            "5": ("Тарифи: перегляд і зміна", self.manage_tariffs),
            "6": ("Розмістити речі", self.place_items),
            "7": ("Видати речі", self.issue_items),
            "8": ("Переглянути вільні комірки", self.show_free_cells),
            "9": ("Розміщення: перегляд, зміна, скасування, історія", self.show_storages),
            "10": ("Звіти", self.show_reports),
        }

    # ---------- робота меню ----------

    def show_menu(self) -> None:
        """Виводить пункти головного меню."""
        print()
        print("ГОЛОВНЕ МЕНЮ")
        print("-" * 50)
        for key, (title, _) in self.menu.items():
            print(f"{key:>2}. {title}")
        print(f"{self.EXIT_KEY:>2}. Вихід")
        print("-" * 50)

    def run(self) -> None:
        """Головний цикл: показує меню, поки користувач не обере вихід."""
        show_header()
        print("Програму успішно запущено.")
        try:
            changed = self.storages.refresh_overdue()
        except (DomainError, DatabaseError) as error:
            print(f"Помилка оновлення станів: {error}")
        else:
            if changed:
                print("Оплачений термін минув для "
                      f"{plural(changed, 'розміщення', 'розміщень', 'розміщень')}: "
                      "стан змінено на «Прострочене».")
        while True:
            self.show_menu()
            try:
                choice = input("Оберіть пункт меню: ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break

            if choice == self.EXIT_KEY:
                break
            if not choice:
                print("Помилка: ви нічого не ввели. Введіть номер пункту меню.")
                continue
            if choice not in self.menu:
                print(f"Помилка: пункту «{choice}» немає в меню. "
                      f"Введіть число від 0 до {len(self.menu)}.")
                continue

            title, action = self.menu[choice]
            print(f"\n>>> {title}  (Ctrl+C — скасувати)")
            try:
                action()
            except NotImplementedError as error:
                print(error)
            except (DomainError, DatabaseError) as error:
                print(f"Помилка: {error}")
            except (KeyboardInterrupt, EOFError):
                print("\nОперацію скасовано.")
            except Exception as error:  # останній рубіж: програма не завершується аварійно
                print(f"Неочікувана помилка: {error.__class__.__name__}: {error}")
                print("Операцію перервано, незбережені зміни скасовано. Програма продовжує роботу.")
                with open(ERROR_LOG, "a", encoding="utf-8") as log:
                    log.write(traceback.format_exc() + "\n")

        print("Роботу програми завершено. До побачення!")

    # ---------- виведення об'єктів ----------

    @staticmethod
    def print_clients(clients: list[Client]) -> None:
        if not clients:
            print("Список клієнтів порожній.")
            return
        print_table(("ID", "ПІБ", "Телефон", "Документ", "Зареєстровано"),
                    [(c.id, c.full_name, c.phone, c.document or "—",
                      f"{c.registered_at:%d.%m.%Y}") for c in clients])
        print(f"Усього: {len(clients)}")

    @staticmethod
    def print_cells(cells: list[Cell], empty_text: str = "Список комірок порожній.") -> None:
        if not cells:
            print(empty_text)
            return
        print_table(("ID", "Номер", "Розмір", "Стан", "Розташування"),
                    [(c.id, c.number, c.size.value, c.status.value, c.location or "—")
                     for c in cells])
        print(f"Усього: {len(cells)}")

    @staticmethod
    def print_storages(items: list[tuple[Storage, str, str]],
                       empty_text: str = "Розміщень немає.") -> None:
        if not items:
            print(empty_text)
            return
        print_table(("Квитанція", "Клієнт", "Комірка", "Розміщено", "Діб", "Грн/доба",
                     "Статус", "Сплачено"),
                    [(s.id, client, cell, f"{s.placed_at:%d.%m.%Y %H:%M}", s.planned_days,
                      f"{s.price_per_day:.2f}", s.status.value,
                      "—" if s.total_price is None else f"{s.total_price:.2f}")
                     for s, client, cell in items])
        print(f"Усього: {len(items)}")

    # ---------- 1. Клієнти ----------

    def register_client(self) -> None:
        full_name = ask("ПІБ: ", v.validate_full_name)
        phone = ask_phone()
        document = ask("Документ (Enter — пропустити): ", v.validate_document, allow_empty=True)
        client = self.clients.add(full_name, phone, document)
        print(f"Клієнта зареєстровано. ID: {client.id}")
        print(client)

    def find_clients(self) -> None:
        choose("Перегляд клієнтів:", {
            "1": ("Усі клієнти", lambda: self.print_clients(self.clients.list_all())),
            "2": ("Клієнт за ID", self.show_client_by_id),
            "3": ("Редагувати клієнта", self.edit_client),
            "4": ("Видалити клієнта", self.delete_client),
            "5": ("Пошук і сортування клієнтів", self.search_clients),
        })

    def show_client_by_id(self) -> None:
        client = self.clients.get(ask_int("ID клієнта: ", 1))
        print(client)
        self.print_storages(self.storages.list_with_details(client_id=client.id),
                            "У клієнта ще немає розміщень.")

    def edit_client(self) -> None:
        client = self.clients.get(ask_int("ID клієнта для редагування: ", 1))
        print(f"Поточні дані: {client}")
        print("Введіть нові значення (Enter — залишити поточне).")
        full_name = ask_edit("ПІБ", client.full_name, v.validate_full_name)
        phone = ask_edit("Телефон", client.phone, v.normalize_phone)
        document = ask_edit("Документ", client.document, v.validate_document)
        client.update(full_name, phone, document)
        self.clients.update(client)
        print("Дані клієнта збережено:")
        print(self.clients.get(client.id))

    def delete_client(self) -> None:
        client = self.clients.get(ask_int("ID клієнта для видалення: ", 1))
        print(f"Буде видалено: {client}")
        if not confirm("Підтверджуєте видалення?"):
            print("Видалення скасовано.")
            return
        self.clients.delete(client.id)
        print(f"Клієнта з ID {client.id} видалено.")

    # ---------- 3–5. Комірки й тарифи ----------

    def manage_cells(self) -> None:
        choose("Керування комірками:", {
            "1": ("Додати комірку", self.add_cell),
            "2": ("Усі комірки", lambda: self.print_cells(self.cells.list_all())),
            "3": ("Комірка за номером", self.show_cell_by_number),
            "4": ("Редагувати комірку", self.edit_cell),
            "5": ("Видалити комірку", self.delete_cell),
            "6": ("Пошук, фільтрація і сортування комірок", self.search_cells),
        })

    def add_cell(self) -> None:
        number = ask("Номер комірки (наприклад, A-01): ", v.validate_cell_number)
        size = ask_size()
        location = ask("Розташування (Enter — пропустити): ", v.validate_location,
                       allow_empty=True)
        cell = self.cells.add(number, size, location)
        print(f"Комірку додано. ID: {cell.id}")
        print(cell)

    def show_cell_by_number(self) -> None:
        print(self.cells.get_by_number(ask("Номер комірки: ", v.validate_cell_number)))

    def find_cell(self, prompt: str) -> Cell:
        """Знаходить комірку за ID (число) або за номером (наприклад, A-01)."""
        key = ask_text(prompt, max_length=20)
        if key.isdigit():
            return self.cells.get(v.validate_id(key, "ID комірки"))
        return self.cells.get_by_number(key)

    def edit_cell(self) -> None:
        cell = self.find_cell("ID або номер комірки для редагування: ")
        print(f"Поточні дані: {cell}")
        if not cell.can_be_changed():
            print("Комірка зайнята, редагувати її неможливо.")
            return
        print("Введіть нові значення (Enter — залишити поточне).")
        number = ask_edit("Номер", cell.number, v.validate_cell_number)
        size = ask_edit("Розмір (S, M, L)", cell.size.value, v.validate_size)
        location = ask_edit("Розташування", cell.location, v.validate_location)
        updated = Cell(number, size, cell.status, location, id=cell.id)
        self.cells.update(updated)
        print("Дані комірки збережено:")
        print(self.cells.get(cell.id))

    def delete_cell(self) -> None:
        cell = self.find_cell("ID або номер комірки для видалення: ")
        print(f"Буде видалено: {cell}")
        if not confirm("Підтверджуєте видалення?"):
            print("Видалення скасовано.")
            return
        self.cells.delete(cell.number)
        print(f"Комірку {cell.number} видалено.")

    def change_cell_status(self) -> None:
        cell = self.find_cell("ID або номер комірки: ")
        print(f"Поточний стан: {cell}")
        if cell.status is CellStatus.FREE:
            target, question = CellStatus.BROKEN, "Позначити комірку як несправну?"
        elif cell.status is CellStatus.BROKEN:
            target, question = CellStatus.FREE, "Повернути комірку в роботу (Вільна)?"
        else:
            print("У комірці зберігаються речі, змінити стан неможливо.")
            return
        if not confirm(question):
            print("Зміну стану скасовано.")
            return
        cell = self.cells.change_status(cell.number, target.value)
        print(f"Стан комірки {cell.number} змінено на «{cell.status.value}».")

    def manage_tariffs(self) -> None:
        tariffs = self.tariffs.list_all()
        if not tariffs:
            print("Тарифи не задано.")
            return
        print_table(("ID", "Розмір", "Ціна за добу, грн", "Коефіцієнт прострочення",
                     "Тарифікація"),
                    [(t.id, t.cell_size.value, f"{t.price_per_day:.2f}", f"{t.overdue_rate:g}",
                      t.strategy.title) for t in tariffs])
        print("\nТипи тарифікації:")
        for strategy in PRICING_STRATEGIES.values():
            print(f"  {strategy.title}: {strategy.description}")
        if not confirm("Змінити тариф?"):
            return
        size = ask_size()
        current = self.tariffs.get(size)
        price = ask_edit("Ціна за добу, грн (0.01–10000)", current.price_per_day, v.validate_price)
        rate = ask_edit("Коефіцієнт прострочення (1–5)", current.overdue_rate, v.validate_rate)
        pricing = pick(f"Тарифікація (Enter — залишити «{current.strategy.title}»):",
                       {key: f"{st.title} — {st.description}"
                        for key, st in PRICING_STRATEGIES.items()})
        tariff = self.tariffs.set_tariff(size, price, rate, pricing)
        print(f"Тариф збережено: {tariff}")
        print("Новий тариф діє для нових розміщень; ціна в уже оформлених квитанціях не змінюється.")

    # ---------- 6–9. Розміщення ----------

    def find_or_register_client(self) -> Client | None:
        """Передумова розміщення: клієнт зареєстрований. Якщо ні — пропонує реєстрацію."""
        key = ask_text("ID або телефон клієнта: ", max_length=30)
        try:
            return (self.clients.get(v.validate_id(key, "ID клієнта")) if key.isdigit()
                    else self.clients.get_by_phone(key))
        except DomainError as error:
            print(error)
            if not confirm("Зареєструвати нового клієнта?"):
                return None
            full_name = ask("ПІБ: ", v.validate_full_name)
            try:
                phone = v.normalize_phone(key)
            except ValidationError:
                phone = ask_phone()
            document = ask("Документ (Enter — пропустити): ", v.validate_document,
                           allow_empty=True)
            client = self.clients.add(full_name, phone, document)
            print(f"Клієнта зареєстровано. ID: {client.id}")
            return client

    def place_items(self) -> None:
        """Основний бізнес-процес: розміщення речей на зберігання (UC-03)."""
        client = self.find_or_register_client()
        if client is None:
            print("Розміщення скасовано.")
            return
        print(f"Клієнт: {client.full_name}, {client.phone}")
        size = ask_size()
        days = ask(f"Кількість діб ({MIN_DAYS}–{MAX_DAYS}): ", v.validate_days)

        try:
            offer = self.storages.quote(client.id, size, days)
        except NoFreeCellError as error:
            print(error)
            if not error.alternatives:
                print("Розміщення неможливе: усі комірки потрібного розміру зайняті.")
                return
            size = error.alternatives[0]
            if not confirm(f"Розмістити в комірці розміру {size}?"):
                print("Розміщення скасовано.")
                return
            offer = self.storages.quote(client.id, size, days)

        description = ask("Опис речей (до 200 символів, Enter — пропустити): ",
                          v.validate_description, allow_empty=True)
        print("\nПеревірте дані розміщення:")
        print(f"  Клієнт:       {offer.client.full_name}")
        print(f"  Комірка:      {offer.cell.number} (розмір {offer.cell.size.value})")
        print(f"  Термін:       {days_text(offer.days)} × {offer.tariff.price_per_day:.2f} грн")
        print(f"  Тарифікація:  {offer.tariff.strategy.title}")
        print(f"  Вартість за весь термін: {offer.amount:.2f} грн "
              "(сплачується під час видачі за фактичний час зберігання)")
        overdue_day = offer.tariff.strategy.calculate(
            offer.tariff.price_per_day, offer.tariff.overdue_rate, 1, 2).overdue_amount
        print(f"  Кожна доба понад оплачений термін коштуватиме {overdue_day:.2f} грн.")
        if not confirm("Оформити розміщення?"):
            print("Розміщення скасовано. Дані не змінено.")
            return

        storage = self.storages.place(client.id, size, days, description)
        cell = self.cells.get(storage.cell_id)
        prepaid = storage.prepaid()
        print("\nРечі розміщено. КВИТАНЦІЯ")
        print(f"  Номер квитанції: {storage.id}")
        print(f"  Клієнт:          {client.full_name}")
        print(f"  Комірка:         {cell.number} (розмір {cell.size.value}) — {cell.status.value}")
        print(f"  Код доступу:     {storage.access_code}")
        print(f"  Дата розміщення: {storage.placed_at:%d.%m.%Y %H:%M}")
        print(f"  Термін:          {days_text(storage.planned_days)}")
        print(f"  Вартість за термін: {prepaid:.2f} грн "
              f"({storage.planned_days} × {storage.price_per_day:.2f}, "
              f"тарифікація «{storage.strategy.title}»)")
        print("  Оплата: під час видачі речей за фактичну кількість діб.")
        print("Повідомте клієнту номер квитанції та код доступу: без них речі не видаються.")

    def issue_items(self) -> None:
        """Завершення бізнес-процесу: видача речей і розрахунок (UC-04)."""
        storage_id = ask("Номер квитанції: ", lambda raw: v.validate_id(raw, "Номер квитанції"))
        code = ask("Код доступу (6 цифр): ", v.validate_access_code)
        quote = self.storages.check_issue(storage_id, code)
        s = quote.storage
        print(f"\nКвитанція №{s.id}: {quote.client_name}, комірка {quote.cell_number}")
        print(f"  Розміщено:        {s.placed_at:%d.%m.%Y %H:%M}")
        print(f"  Зберігалось діб:  {quote.actual_days} (термін при оформленні: {s.planned_days})")
        price = quote.price
        print(f"  Тарифікація:      {s.strategy.title}")
        print(f"  Основна сума:     {price.regular_amount:.2f} грн "
              f"({price.regular_days} × {s.price_per_day:.2f})")
        if price.discount:
            print(f"  Знижка:          −{price.discount:.2f} грн")
        if price.overdue_days:
            print(f"  Прострочення:     {price.overdue_amount:.2f} грн "
                  f"({days_text(price.overdue_days)}, {s.strategy.description})")
        print(f"  РАЗОМ:            {quote.total:.2f} грн")
        if not confirm("Підтвердити оплату і видати речі?"):
            print("Видачу скасовано. Речі залишаються в комірці.")
            return
        storage = self.storages.issue(storage_id, code)
        print(f"Речі видано. Квитанцію №{storage.id} закрито ({storage.status.value}), "
              f"сплачено {storage.total_price:.2f} грн.")
        print(f"Комірка {quote.cell_number} знову вільна.")

    def show_free_cells(self) -> None:
        size = ask("Розмір (S, M, L або Enter — усі): ", v.validate_size, allow_empty=True)
        self.print_cells(self.cells.list_free(size or None), "Вільних комірок немає.")

    def show_storages(self) -> None:
        self.storages.refresh_overdue()
        choose("Розміщення:", {
            "1": ("Усі розміщення", lambda: self.print_storages(
                self.storages.list_with_details())),
            "2": ("Відкриті (активні та прострочені)", lambda: self.print_storages(
                self.storages.list_with_details(statuses=OPEN_STATUS_VALUES),
                "Відкритих розміщень немає.")),
            "3": ("Прострочені", lambda: self.print_storages(
                self.storages.list_with_details(statuses=(StorageStatus.OVERDUE.value,)),
                "Прострочених розміщень немає.")),
            "4": ("Розміщення за номером квитанції", self.show_storage_by_id),
            "5": ("Змінити опис речей", self.edit_storage),
            "6": (f"Скасувати розміщення (до {CANCEL_WINDOW_MINUTES} хв після оформлення)",
                  self.cancel_storage),
            "7": ("Історія операцій", self.show_history),
            "8": ("Стани та дозволені переходи", self.show_transitions),
            "9": ("Пошук, фільтрація і сортування розміщень", self.search_storages),
        })

    @staticmethod
    def show_transitions() -> None:
        """Виводить таблиці дозволених переходів станів (docs/states.md)."""
        for title, table in (("Розміщення", STORAGE_TRANSITIONS), ("Комірка", CELL_TRANSITIONS)):
            print(f"\n{title}:")
            for state, targets in table.items():
                ordered = [t for t in type(state) if t in targets]
                allowed = ", ".join(t.value for t in ordered) or "— (кінцевий стан)"
                print(f"  {state.value:<12} → {allowed}")

    def show_storage_by_id(self) -> None:
        storage = self.storages.get(ask_int("Номер квитанції: ", 1))
        client = self.clients.get(storage.client_id)
        cell = self.cells.get(storage.cell_id)
        print(f"Квитанція №{storage.id} — {storage.status.value}")
        print(f"  Клієнт:    {client.full_name}, {client.phone}")
        print(f"  Комірка:   {cell.number} (розмір {cell.size.value})")
        print(f"  Розміщено: {storage.placed_at:%d.%m.%Y %H:%M}, оплачено діб: {storage.planned_days}")
        print(f"  Тариф:     {storage.price_per_day:.2f} грн/доба, прострочення ×{storage.overdue_rate:g}")
        print(f"  Тарифікація: {storage.strategy.title} ({storage.strategy.description})")
        if storage.description:
            print(f"  Речі:      {storage.description}")
        if storage.status is StorageStatus.COMPLETED:
            print(f"  Видано:    {storage.returned_at:%d.%m.%Y %H:%M}, "
                  f"сплачено {storage.total_price:.2f} грн")
        elif storage.status is StorageStatus.CANCELLED:
            print(f"  Скасовано: {storage.returned_at:%d.%m.%Y %H:%M}, без оплати")
        self.print_history(self.history.list(storage.id), "Історія квитанції:")

    @staticmethod
    def print_history(operations: list[Operation], title: str = "Історія операцій:") -> None:
        if not operations:
            print("Історія операцій порожня.")
            return
        print(title)
        print_table(("Дата", "Операція", "Квитанція", "Сума, грн", "Деталі"),
                    [(f"{o.created_at:%d.%m.%Y %H:%M}", o.operation.value,
                      o.storage_id or "—", f"{o.amount:.2f}" if o.amount else "—",
                      o.details or "—") for o in operations])

    # ---------- Пошук, фільтрація, сортування (день 13) ----------

    def search_clients(self) -> None:
        text = ask("Частина ПІБ, телефону або документа (Enter — усі): ",
                   v.validate_search_text, allow_empty=True)
        sort_by, descending = ask_sort(CLIENT_SORT, "full_name")
        found = self.clients.find(text, sort_by, descending)
        if not found:
            print(f"Клієнтів за запитом «{text}» не знайдено.")
            return
        self.print_clients(found)

    def search_cells(self) -> None:
        text = ask("Частина номера або розташування (Enter — усі): ",
                   v.validate_search_text, allow_empty=True)
        size = pick("Розмір:", {s.value: s.value for s in CellSize})
        status = pick("Стан:", {s.value: s.value for s in CellStatus})
        sort_by, descending = ask_sort(CELL_SORT, "number")
        self.print_cells(self.cells.search(text, size, status, sort_by, descending),
                         "Комірок, що відповідають умовам, не знайдено.")

    def search_storages(self) -> None:
        self.storages.refresh_overdue()
        text = ask("Частина ПІБ, телефону, номера комірки або опису речей (Enter — усі): ",
                   v.validate_search_text, allow_empty=True)
        status = pick("Стан:", {"open": "Відкриті (активні та прострочені)",
                               **{s.value: s.value for s in StorageStatus}})
        statuses = OPEN_STATUS_VALUES if status == "open" else ((status,) if status else None)
        size = pick("Розмір комірки:", {s.value: s.value for s in CellSize})
        date_from = ask("Розміщено з (ДД.ММ.РРРР, Enter — без обмеження): ",
                        lambda raw: v.parse_date(raw, "Дата з"), allow_empty=True) or None
        date_to = ask("Розміщено по (ДД.ММ.РРРР, Enter — без обмеження): ",
                      lambda raw: v.parse_date(raw, "Дата по"), allow_empty=True) or None
        sort_by, descending = ask_sort(STORAGE_SORT, "placed_at")
        self.print_storages(
            self.storages.search(text, statuses, size, date_from, date_to,
                                 sort_by=sort_by, descending=descending),
            "Розміщень, що відповідають умовам, не знайдено.")

    def show_history(self) -> None:
        self.print_history(self.history.list(), "Останні операції (нові зверху):")

    def edit_storage(self) -> None:
        storage = self.storages.get(ask_int("Номер квитанції: ", 1))
        print(f"Поточний опис: {storage.description or '—'}")
        description = ask("Новий опис речей (до 200 символів): ", v.validate_description,
                          allow_empty=True)
        storage = self.storages.update_description(storage.id, description)
        print(f"Опис збережено: {storage.description or '—'}")

    def cancel_storage(self) -> None:
        # спершу перевірка правил (стан, 15 хв), і лише потім запит підтвердження
        storage = self.storages.check_cancel(ask_int("Номер квитанції для скасування: ", 1))
        cell = self.cells.get(storage.cell_id)
        print(f"Квитанція №{storage.id}, комірка {cell.number}, {storage.status.value}")
        if not confirm("Скасувати розміщення без оплати і звільнити комірку?"):
            print("Скасування відмінено.")
            return
        self.storages.cancel(storage.id)
        print(f"Розміщення №{storage.id} скасовано, комірка {cell.number} знову вільна. "
              "Запис про скасування збережено в історії.")

    # ---------- 10. Звіти ----------

    def show_reports(self) -> None:
        choose("Звіти:", {
            "1": ("Заповненість камери схову за розмірами", self.report_occupancy),
            "2": ("Виручка за період", self.report_revenue),
            "3": ("Прострочені розміщення", self.report_overdue),
        })

    def report_occupancy(self) -> None:
        rows = self.reports.occupancy()
        print("Заповненість камери схову:")
        print_table(("Розмір", "Вільні", "Зайняті", "Несправні", "Усього", "Зайнято, %"),
                    [(r.size, r.free, r.occupied, r.broken, r.total,
                      f"{r.occupied_percent:g}") for r in rows])
        print(f"Усього комірок: {sum(r.total for r in rows)}, вільних: "
              f"{sum(r.free for r in rows)}, зайнятих: {sum(r.occupied for r in rows)}, "
              f"несправних: {sum(r.broken for r in rows)}.")
        print("Зайнято, % — частка зайнятих серед справних комірок.")

    def report_revenue(self) -> None:
        date_from = ask("Дата з (ДД.ММ.РРРР): ", lambda raw: v.parse_date(raw, "Дата з"))
        date_to = ask("Дата по (ДД.ММ.РРРР): ", lambda raw: v.parse_date(raw, "Дата по"))
        report = self.reports.revenue(date_from, date_to)
        print(f"Виручка з {report.date_from:%d.%m.%Y} по {report.date_to:%d.%m.%Y} "
              "(завершені розміщення за датою видачі):")
        if not report.by_size:
            print("За цей період речей не видавали, виручка 0.00 грн.")
            return
        print_table(("Розмір", "Видач", "Сума, грн"),
                    [(size, n, f"{amount:.2f}") for size, (n, amount) in report.by_size.items()])
        print(f"РАЗОМ: {plural(report.count, 'видача', 'видачі', 'видач')}, "
              f"{report.total:.2f} грн.")

    def report_overdue(self) -> None:
        rows = self.reports.overdue()
        if not rows:
            print("Прострочених розміщень немає.")
            return
        print("Прострочені розміщення (від найбільшого прострочення):")
        print_table(("Квитанція", "Клієнт", "Телефон", "Комірка", "Розміщено", "Оплачено",
                     "Прострочено", "До сплати, грн"),
                    [(r.storage.id, r.client_name, r.client_phone, r.cell_number,
                      f"{r.storage.placed_at:%d.%m.%Y %H:%M}", days_text(r.storage.planned_days),
                      days_text(r.overdue_days), f"{r.amount_due:.2f}") for r in rows])
        print(f"Усього: {len(rows)}, до сплати разом: "
              f"{sum(r.amount_due for r in rows):.2f} грн.")


def main() -> None:
    """Точка входу: відкриває БД, запускає меню і закриває БД."""
    try:
        with Database() as db:
            db.init_schema()
            ConsoleApp(db).run()
    except DatabaseError as error:
        print(f"Помилка: {error}")


if __name__ == "__main__":
    main()
