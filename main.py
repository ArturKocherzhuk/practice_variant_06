"""
Система управління камерою схову.

Навчальна практика з розробки та тестування програмного забезпечення.
Варіант 6.
Виконав: Кочержук Артур, група ІС 23-01.
"""

from __future__ import annotations

from typing import Callable

from database import Database, DatabaseError
from models import DomainError
from services import (
    CellService,
    ClientService,
    ReportService,
    StorageService,
    TariffService,
)

PROGRAM_NAME = "Система управління камерою схову"
VARIANT = 6
VERSION = "0.3.0"
LINE = "=" * 50


def show_header() -> None:
    """Виводить назву програми, номер варіанта та версію."""
    print(LINE)
    print(PROGRAM_NAME)
    print(f"Варіант: {VARIANT}")
    print(f"Версія: {VERSION}")
    print(LINE)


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
            print(f"\n>>> {title}")
            try:
                action()
            except NotImplementedError as error:
                print(error)
            except (DomainError, DatabaseError) as error:
                print(f"Помилка: {error}")
            except KeyboardInterrupt:
                print("\nОперацію скасовано.")

        print("Роботу програми завершено. До побачення!")

    # ---------- обробники пунктів меню ----------
    # Поки сервіси не реалізовані, кожен виклик повертає повідомлення
    # «Функція буде реалізована пізніше».

    def register_client(self) -> None:
        self.clients.add("", "", "")

    def find_clients(self) -> None:
        self.clients.list_all()

    def manage_cells(self) -> None:
        self.cells.list_all()

    def change_cell_status(self) -> None:
        self.cells.change_status("", "")

    def manage_tariffs(self) -> None:
        self.tariffs.list_all()

    def place_items(self) -> None:
        self.storages.place(0, "", 0, "")

    def issue_items(self) -> None:
        self.storages.issue(0, "")

    def show_free_cells(self) -> None:
        self.cells.list_free()

    def show_storages(self) -> None:
        self.storages.list()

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
