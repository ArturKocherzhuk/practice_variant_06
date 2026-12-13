"""
Демонстраційні дані для перевірки пошуку, фільтрації та сортування.

Запуск:
    python demo_data.py                  # заповнити luggage_storage.db (лише якщо вона порожня)
    python demo_data.py demo.db          # створити й заповнити окрему базу

Дані створюються через сервіси (ті самі перевірки й транзакції, що й у меню).
Дати розміщення задаються параметром now, тому в базі є розміщення в усіх
станах: активні, прострочені, завершені (з доплатою і без) і скасовані.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta

from database import DEFAULT_DB_PATH, Database
from services import CellService, ClientService, HistoryService, StorageService, TariffService

CLIENTS = [
    ("Петренко Олена Іванівна", "+380671234567", "ID-картка 001234567"),
    ("Коваль Іван Петрович", "+380501112233", "паспорт ВК 123456"),
    ("Шевченко Тарас Григорович", "+380931234500", ""),
    ("Бондаренко Марія Олегівна", "+380661010101", "ID-картка 009876543"),
    ("Kovalenko Andrii", "+380971112244", "passport FA 555777"),
    ("Мельник Ольга Василівна", "+380631234567", ""),
    ("Ковальчук Дмитро Сергійович", "+380501234999", "водійське АВ 777111"),
    ("Ткаченко Ірина Андріївна", "+380682223344", ""),
    ("О'Ніл Мері-Енн", "+380991112200", "passport US 12345678"),
    ("Савченко Петро Миколайович", "+380671119988", ""),
]

CELLS = [
    ("A-01", "S", "Ряд A, верх"), ("A-02", "S", "Ряд A, верх"), ("A-03", "S", "Ряд A, низ"),
    ("B-01", "M", "Ряд B"), ("B-02", "M", "Ряд B"), ("B-03", "M", "Ряд B"), ("B-04", "M", "Ряд B"),
    ("C-01", "L", "Ряд C, біля входу"), ("C-02", "L", "Ряд C"), ("C-03", "L", "Ряд C"),
    ("D-01", "M", "Склад"), ("D-02", "L", "Склад"),
]

# (індекс клієнта, розмір, оплачені доби, опис, днів тому, дія)
# дія: None — залишити відкритим; ("issue", днів після розміщення); ("cancel", хвилин)
STORAGES = [
    (0, "M", 3, "Валіза синя", 1, None),                     # активне
    (1, "S", 1, "Рюкзак чорний", 4, None),                   # прострочене
    (2, "L", 5, "Велосипед складаний", 10, ("issue", 4)),    # завершене вчасно
    (3, "M", 2, "Дві сумки, червона і сіра", 8, ("issue", 5)),  # завершене з доплатою
    (4, "S", 2, "Laptop bag", 6, ("cancel", 5)),             # скасоване
    (5, "L", 7, "Валіза велика сіра", 3, None),              # активне
    (6, "M", 1, "Коробка з документами", 6, None),           # прострочене
    (0, "S", 2, "Парасолька і пакет", 20, ("issue", 2)),     # завершене (Петренко вдруге)
    (7, "M", 10, "Гітара в чохлі", 2, None),                 # активне
    (8, "L", 3, "Валіза червона", 15, ("issue", 9)),         # завершене з доплатою
    (9, "S", 1, "Пакет з покупками", 0, ("cancel", 3)),      # скасоване
    (1, "M", 4, "Сумка спортивна", 12, ("issue", 3)),        # завершене (Коваль вдруге)
]


def load_demo_data(db: Database, now: datetime | None = None) -> dict[str, int]:
    """Заповнює порожню базу демонстраційними даними. Повертає кількість записів."""
    now = (now or datetime.now()).replace(microsecond=0)
    if db.fetch_one("SELECT COUNT(*) AS n FROM clients")["n"]:
        raise RuntimeError("База вже містить дані. Укажіть інший файл, наприклад: "
                           "python demo_data.py demo.db")
    clients = ClientService(db)
    cells = CellService(db)
    tariffs = TariffService(db)
    storages = StorageService(db, cells, tariffs, HistoryService(db))

    client_ids = [clients.add(*item).id for item in CLIENTS]
    for number, size, location in CELLS:
        cells.add(number, size, location)
    cells.change_status("D-01", "Несправна")
    # Великі комірки здебільшого беруть надовго: для L — довгостроковий тариф (патерн Strategy).
    tariffs.set_tariff("L", 90, 1.5, "long_term")

    # Події виконуються в хронологічному порядку, щоб комірки займались і
    # звільнялись так, як це було б у реальній роботі камери схову.
    events = []
    for number, (index, size, days, description, days_ago, action) in enumerate(STORAGES):
        placed_at = now - timedelta(days=days_ago, hours=2)
        events.append((placed_at, "place", number))
        if action and action[0] == "issue":
            events.append((placed_at + timedelta(days=action[1], hours=-1), "issue", number))
        elif action and action[0] == "cancel":
            events.append((placed_at + timedelta(minutes=action[1]), "cancel", number))

    created = {}
    for moment, kind, number in sorted(events):
        index, size, days, description, _, _ = STORAGES[number]
        if kind == "place":
            created[number] = storages.place(client_ids[index], size, days, description,
                                             now=moment)
        elif kind == "issue":
            storage = created[number]
            storages.issue(storage.id, storage.access_code, now=moment)
        else:
            storages.cancel(created[number].id, now=moment)
    storages.refresh_overdue(now)

    return {table: db.fetch_one(f"SELECT COUNT(*) AS n FROM {table}")["n"]
            for table in ("clients", "cells", "storages", "operations")}


def main() -> None:
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_DB_PATH
    with Database(path) as db:
        db.init_schema()
        try:
            counts = load_demo_data(db)
        except RuntimeError as error:
            print(error)
            return
    print(f"Демонстраційні дані додано в «{path}»:")
    for table, count in counts.items():
        print(f"  {table}: {count}")


if __name__ == "__main__":
    main()
