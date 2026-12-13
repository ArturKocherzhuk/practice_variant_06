"""
Допоміжні команди для ручного виконання тест-кейсів (docs/test-cases.md).

Працюють з робочою базою luggage_storage.db у папці проєкту. Запуск
з папки проєкту, коли основна програма закрита:

    python tests/manual_tools.py code 11          код доступу квитанції №11
    python tests/manual_tools.py shift 11 49      «перемістити» розміщення №11 на 49 год у минуле
    python tests/manual_tools.py shift 11 0.25    … на 15 хв у минуле (0.25 год)
    python tests/manual_tools.py show storages    вивести рядки таблиці
    python tests/manual_tools.py sql "UPDATE tariffs SET price_per_day = 0"
                                                  виконати SQL напряму (перевірка обмежень БД)

Команди shift і sql змінюють базу в обхід програми й потрібні лише для
тестування часу та обмежень SQLite.
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "luggage_storage.db"
TABLES = ("clients", "cells", "tariffs", "storages", "operations")


def connect() -> sqlite3.Connection:
    if not DB_PATH.exists():
        sys.exit(f"Базу {DB_PATH.name} не знайдено. Спершу запустіть програму або demo_data.py.")
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def cmd_code(storage_id: str) -> None:
    row = connect().execute("SELECT access_code, status FROM storages WHERE id = ?",
                            (int(storage_id),)).fetchone()
    print(f"Квитанція №{storage_id}: код {row[0]}, стан «{row[1]}»" if row
          else f"Квитанцію №{storage_id} не знайдено.")


def cmd_shift(storage_id: str, hours: str) -> None:
    placed = (datetime.now() - timedelta(hours=float(hours))).replace(microsecond=0)
    conn = connect()
    changed = conn.execute("UPDATE storages SET placed_at = ? WHERE id = ?",
                           (placed.strftime("%Y-%m-%d %H:%M:%S"), int(storage_id))).rowcount
    conn.commit()
    print(f"Квитанція №{storage_id}: placed_at = {placed:%d.%m.%Y %H:%M:%S}" if changed
          else f"Квитанцію №{storage_id} не знайдено.")


def cmd_show(table: str) -> None:
    if table not in TABLES:
        sys.exit(f"Невідома таблиця. Доступні: {', '.join(TABLES)}")
    cursor = connect().execute(f"SELECT * FROM {table} ORDER BY id")
    print(" | ".join(column[0] for column in cursor.description))
    for row in cursor:
        print(" | ".join("" if value is None else str(value) for value in row))


def cmd_sql(query: str) -> None:
    conn = connect()
    try:
        cursor = conn.execute(query)
        conn.commit()
    except sqlite3.Error as error:
        print(f"SQLite відхилив запит: {error.__class__.__name__}: {error}")
        return
    if cursor.description:
        for row in cursor:
            print(row)
    else:
        print(f"Виконано, змінено рядків: {cursor.rowcount}")


COMMANDS = {"code": (cmd_code, 1), "shift": (cmd_shift, 2), "show": (cmd_show, 1),
            "sql": (cmd_sql, 1)}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(1)
    function, count = COMMANDS[sys.argv[1]]
    if len(sys.argv) - 2 != count:
        print(__doc__)
        sys.exit(1)
    function(*sys.argv[2:])
