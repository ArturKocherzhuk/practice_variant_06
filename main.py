"""
Система управління камерою схову.

Навчальна практика з розробки та тестування програмного забезпечення.
Варіант 6.
Виконав: Кочержук Артур, група ІС 23-01.
"""

from __future__ import annotations

from typing import Callable, Sequence

from database import Database, DatabaseError
from models import MAX_DAYS, MIN_DAYS, Cell, Client, DomainError, Storage, calculate_price
from services import (
    CellService,
    ClientService,
    ReportService,
    StorageService,
    TariffService,
)

PROGRAM_NAME = "Система управління камерою схову"
VARIANT = 6
VERSION = "0.4.0"
LINE = "=" * 50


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

def ask_text(prompt: str, required: bool = True) -> str:
    """Запитує рядок. Обов'язкове поле не може бути порожнім."""
    while True:
        value = input(prompt).strip()
        if value or not required:
            return value
        print("Поле не може бути порожнім.")


def ask_int(prompt: str, minimum: int | None = None, maximum: int | None = None) -> int:
    """Запитує ціле число в заданих межах, доки не буде введено правильне значення."""
    while True:
        raw = input(prompt).strip()
        try:
            value = int(raw)
        except ValueError:
            print("Введіть ціле число.")
            continue
        if minimum is not None and value < minimum:
            print(f"Число має бути не меншим за {minimum}." if maximum is None
                  else f"Число має бути від {minimum} до {maximum}.")
            continue
        if maximum is not None and value > maximum:
            print(f"Число має бути від {minimum} до {maximum}." if minimum is not None
                  else f"Число має бути не більшим за {maximum}.")
            continue
        return value


def ask_phone(prompt: str = "Телефон (+380XXXXXXXXX): ") -> str:
    """Запитує телефон, доки він не матиме формат +380XXXXXXXXX."""
    while True:
        value = input(prompt).strip()
        if Client.is_valid_phone(value):
            return value
        print("Телефон має бути у форматі +380XXXXXXXXX, наприклад +380671234567.")


def ask_size(prompt: str = "Розмір комірки (S, M, L): ") -> str:
    """Запитує розмір комірки."""
    while True:
        value = input(prompt).strip().upper()
        if value in ("S", "M", "L"):
            return value
        print("Допустимі розміри: S, M, L.")


def print_table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> None:
    """Виводить дані у вигляді таблиці з вирівняними стовпцями."""
    text_rows = [[str(cell) for cell in row] for row in rows]
    widths = [max(len(h), *(len(r[i]) for r in text_rows)) for i, h in enumerate(headers)]
    line = "-+-".join("-" * w for w in widths)
    print(" | ".join(h.ljust(w) for h, w in zip(headers, widths)))
    print(line)
    for row in text_rows:
        print(" | ".join(v.ljust(w) for v, w in zip(row, widths)))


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
        self.storages = StorageService(db, self.cells, self.tariffs)
        self.reports = ReportService(db)

        # ключ пункту -> (назва пункту, обробник)
        self.menu: dict[str, tuple[str, Callable[[], None]]] = {
            "1": ("Зареєструвати клієнта", self.register_client),
            "2": ("Переглянути та знайти клієнтів", self.find_clients),
            "3": ("Керувати комірками", self.manage_cells),
            "4": ("Змінити стан комірки", self.change_cell_status),
            "5": ("Керувати тарифами", self.manage_tariffs),
            "6": ("Розмістити речі", self.place_items),
            "7": ("Видати речі", self.issue_items),
            "8": ("Переглянути вільні комірки", self.show_free_cells),
            "9": ("Переглянути розміщення", self.show_storages),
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
        full_name = ask_text("ПІБ: ")
        phone = ask_phone()
        document = ask_text("Документ (Enter — пропустити): ", required=False)
        client = self.clients.add(full_name, phone, document)
        print(f"Клієнта зареєстровано. ID: {client.id}")
        print(client)

    def find_clients(self) -> None:
        choose("Перегляд клієнтів:", {
            "1": ("Усі клієнти", lambda: self.print_clients(self.clients.list_all())),
            "2": ("Клієнт за ID", self.show_client_by_id),
        })

    def show_client_by_id(self) -> None:
        client = self.clients.get(ask_int("ID клієнта: ", 1))
        print(client)
        self.print_storages(self.storages.list_with_details(client_id=client.id),
                            "У клієнта ще немає розміщень.")

    # ---------- 3–5. Комірки й тарифи ----------

    def manage_cells(self) -> None:
        choose("Керування комірками:", {
            "1": ("Додати комірку", self.add_cell),
            "2": ("Усі комірки", lambda: self.print_cells(self.cells.list_all())),
            "3": ("Комірка за номером", self.show_cell_by_number),
        })

    def add_cell(self) -> None:
        number = ask_text("Номер комірки (наприклад, A-01): ")
        size = ask_size()
        location = ask_text("Розташування (Enter — пропустити): ", required=False)
        cell = self.cells.add(number, size, location)
        print(f"Комірку додано. ID: {cell.id}")
        print(cell)

    def show_cell_by_number(self) -> None:
        print(self.cells.get_by_number(ask_text("Номер комірки: ")))

    def change_cell_status(self) -> None:
        self.cells.change_status("", "")

    def manage_tariffs(self) -> None:
        tariffs = self.tariffs.list_all()
        if not tariffs:
            print("Тарифи не задано.")
            return
        print_table(("ID", "Розмір", "Ціна за добу, грн", "Коефіцієнт прострочення"),
                    [(t.id, t.cell_size.value, f"{t.price_per_day:.2f}", f"{t.overdue_rate:g}")
                     for t in tariffs])
        print("Зміна тарифів буде реалізована пізніше.")

    # ---------- 6–9. Розміщення ----------

    def place_items(self) -> None:
        key = ask_text("ID або телефон клієнта: ")
        client = self.clients.get(int(key)) if key.isdigit() else self.clients.get_by_phone(key)
        print(f"Клієнт: {client.full_name}")
        size = ask_size()
        days = ask_int(f"Кількість діб ({MIN_DAYS}–{MAX_DAYS}): ", MIN_DAYS, MAX_DAYS)
        description = ask_text("Опис речей (Enter — пропустити): ", required=False)
        storage = self.storages.place(client.id, size, days, description)
        cell = self.cells.get(storage.cell_id)
        print("\nРечі розміщено. КВИТАНЦІЯ")
        print(f"  Номер квитанції: {storage.id}")
        print(f"  Комірка:         {cell.number} (розмір {cell.size.value})")
        print(f"  Код доступу:     {storage.access_code}")
        print(f"  Дата розміщення: {storage.placed_at:%d.%m.%Y %H:%M}")
        print(f"  Оплачено діб:    {storage.planned_days}")
        prepaid = calculate_price(storage.price_per_day, storage.overdue_rate,
                                  storage.planned_days, storage.planned_days)
        print(f"  До сплати:       {prepaid:.2f} грн "
              f"({storage.planned_days} × {storage.price_per_day:.2f})")

    def issue_items(self) -> None:
        self.storages.issue(0, "")

    def show_free_cells(self) -> None:
        size = ask_text("Розмір (S, M, L або Enter — усі): ", required=False)
        self.print_cells(self.cells.list_free(size or None), "Вільних комірок немає.")

    def show_storages(self) -> None:
        choose("Перегляд розміщень:", {
            "1": ("Усі розміщення", lambda: self.print_storages(
                self.storages.list_with_details())),
            "2": ("Лише активні", lambda: self.print_storages(
                self.storages.list_with_details(status="Активне"), "Активних розміщень немає.")),
            "3": ("Розміщення за номером квитанції", self.show_storage_by_id),
        })

    def show_storage_by_id(self) -> None:
        storage = self.storages.get(ask_int("Номер квитанції: ", 1))
        client = self.clients.get(storage.client_id)
        cell = self.cells.get(storage.cell_id)
        print(f"Квитанція №{storage.id} — {storage.status.value}")
        print(f"  Клієнт:    {client.full_name}, {client.phone}")
        print(f"  Комірка:   {cell.number} (розмір {cell.size.value})")
        print(f"  Розміщено: {storage.placed_at:%d.%m.%Y %H:%M}, оплачено діб: {storage.planned_days}")
        print(f"  Тариф:     {storage.price_per_day:.2f} грн/доба, прострочення ×{storage.overdue_rate:g}")
        if storage.description:
            print(f"  Речі:      {storage.description}")

    # ---------- 10. Звіти ----------

    def show_reports(self) -> None:
        self.reports.occupancy()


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
