"""
Доступ до бази даних SQLite.

Клас Database відповідає лише за підключення, створення схеми та виконання
параметризованих SQL-запитів. Бізнес-правила реалізовано в models.py,
перетворення рядків БД на об'єкти виконують сервіси (services.py).
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).with_name("luggage_storage.db")

# Тарифи, які додаються під час першого створення бази: розмір, ціна, коефіцієнт.
DEFAULT_TARIFFS = (
    ("S", 40.0, 1.5),
    ("M", 60.0, 1.5),
    ("L", 90.0, 1.5),
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS tariffs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    cell_size     TEXT    NOT NULL UNIQUE CHECK (cell_size IN ('S', 'M', 'L')),
    price_per_day REAL    NOT NULL CHECK (price_per_day > 0),
    overdue_rate  REAL    NOT NULL DEFAULT 1.5 CHECK (overdue_rate >= 1),
    pricing       TEXT    NOT NULL DEFAULT 'standard'
                          CHECK (pricing IN ('standard', 'long_term', 'no_penalty'))
);

CREATE TABLE IF NOT EXISTS cells (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    number   TEXT    NOT NULL UNIQUE,
    size     TEXT    NOT NULL REFERENCES tariffs (cell_size)
                     ON UPDATE CASCADE ON DELETE RESTRICT,
    status   TEXT    NOT NULL DEFAULT 'Вільна'
                     CHECK (status IN ('Вільна', 'Зайнята', 'Несправна')),
    location TEXT
);

CREATE TABLE IF NOT EXISTS clients (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name     TEXT    NOT NULL CHECK (length(trim(full_name)) > 0),
    phone         TEXT    NOT NULL UNIQUE,
    document      TEXT,
    registered_at TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS storages (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id     INTEGER NOT NULL REFERENCES clients (id) ON DELETE RESTRICT,
    cell_id       INTEGER NOT NULL REFERENCES cells (id)   ON DELETE RESTRICT,
    access_code   TEXT    NOT NULL,
    description   TEXT,
    placed_at     TEXT    NOT NULL,
    planned_days  INTEGER NOT NULL CHECK (planned_days BETWEEN 1 AND 30),
    price_per_day REAL    NOT NULL CHECK (price_per_day > 0),
    overdue_rate  REAL    NOT NULL CHECK (overdue_rate >= 1),
    returned_at   TEXT,
    total_price   REAL,
    status        TEXT    NOT NULL DEFAULT 'Активне'
                          CHECK (status IN ('Активне', 'Прострочене', 'Завершене', 'Скасоване')),
    pricing       TEXT    NOT NULL DEFAULT 'standard'
                          CHECK (pricing IN ('standard', 'long_term', 'no_penalty'))
);

-- Історія операцій (BR-14). storage_id без зовнішнього ключа:
-- номер квитанції зберігається в історії навіть після скасування.
CREATE TABLE IF NOT EXISTS operations (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    operation  TEXT    NOT NULL
                       CHECK (operation IN ('Розміщення', 'Видача', 'Скасування', 'Відхилено',
                                            'Прострочення')),
    storage_id INTEGER,
    client_id  INTEGER REFERENCES clients (id) ON DELETE RESTRICT,
    cell_id    INTEGER REFERENCES cells (id)   ON DELETE RESTRICT,
    amount     REAL    NOT NULL DEFAULT 0,
    details    TEXT,
    created_at TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_operations_storage ON operations (storage_id);

-- Одна комірка — не більше одного відкритого (активного або простроченого) розміщення (BR-02)
DROP INDEX IF EXISTS ux_storages_active_cell;
CREATE UNIQUE INDEX IF NOT EXISTS ux_storages_open_cell
    ON storages (cell_id) WHERE status IN ('Активне', 'Прострочене');
CREATE INDEX IF NOT EXISTS ix_storages_client ON storages (client_id);
CREATE INDEX IF NOT EXISTS ix_storages_status ON storages (status);
"""


# Таблиці, обмеження CHECK яких змінювались між версіями програми, і ознака
# нової версії. Якщо в наявній БД ознаки немає, таблицю перебудовують
# зі збереженням даних (SQLite не вміє змінювати CHECK через ALTER TABLE).
MIGRATIONS = {
    "storages": "'Прострочене'",
    "operations": "'Прострочення'",
}

# Колонки, додані в пізніших версіях (день 14: стратегія тарифікації).
# Для наявної БД додаються через ALTER TABLE ... ADD COLUMN.
ADDED_COLUMNS = {
    ("tariffs", "pricing"): "TEXT NOT NULL DEFAULT 'standard' "
                            "CHECK (pricing IN ('standard', 'long_term', 'no_penalty'))",
    ("storages", "pricing"): "TEXT NOT NULL DEFAULT 'standard' "
                             "CHECK (pricing IN ('standard', 'long_term', 'no_penalty'))",
}


def _create_table_sql(table: str) -> str:
    """Повертає CREATE TABLE для таблиці з SCHEMA."""
    match = re.search(rf"CREATE TABLE IF NOT EXISTS {table} \(.*?\n\);", SCHEMA, re.S)
    return match.group(0)


def _py_lower(value):
    """Нижній регістр для будь-якої мови (str.casefold); NULL залишається NULL."""
    return value.casefold() if isinstance(value, str) else value


def like_pattern(text: str) -> str:
    """
    Шаблон для LIKE ... ESCAPE '\\': пошук підрядка без урахування регістру.
    Символи % і _ з введення шукаються буквально, а не як шаблони.
    """
    escaped = (text.casefold().replace("\\", "\\\\")
               .replace("%", "\\%").replace("_", "\\_"))
    return f"%{escaped}%"


class DatabaseError(Exception):
    """Помилка роботи з базою даних, зрозуміла для користувача."""


class Database:
    """Підключення до SQLite та виконання запитів."""

    def __init__(self, path: str | Path = DEFAULT_DB_PATH) -> None:
        self.path = str(path)
        self.connection: sqlite3.Connection | None = None
        self._in_transaction = False

    # ---------- підключення ----------

    def connect(self) -> None:
        """Відкриває підключення і вмикає перевірку зовнішніх ключів."""
        if self.connection is not None:
            return
        try:
            self.connection = sqlite3.connect(self.path, timeout=5)
            self.connection.row_factory = sqlite3.Row
            self.connection.execute("PRAGMA foreign_keys = ON")
            # LOWER() у SQLite змінює регістр лише латиниці, тому для пошуку
            # без урахування регістру кирилиці реєструється функція py_lower().
            self.connection.create_function("py_lower", 1, _py_lower, deterministic=True)
            self.connection.execute("SELECT name FROM sqlite_master LIMIT 1")
        except sqlite3.Error as error:
            if self.connection is not None:
                self.connection.close()
                self.connection = None
            raise DatabaseError(f"Не вдалося відкрити базу даних «{self.path}»: "
                                f"{self._error_message(error)}") from error

    def close(self) -> None:
        """Закриває підключення."""
        if self.connection is not None:
            self.connection.close()
            self.connection = None

    def __enter__(self) -> "Database":
        self.connect()
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    # ---------- схема ----------

    def init_schema(self) -> None:
        """Створює таблиці (якщо їх немає) і стандартні тарифи."""
        conn = self._conn()
        try:
            self._migrate(conn)
            conn.executescript(SCHEMA)
            conn.executemany(
                "INSERT OR IGNORE INTO tariffs (cell_size, price_per_day, overdue_rate) "
                "VALUES (?, ?, ?)",
                DEFAULT_TARIFFS,
            )
            conn.commit()
        except sqlite3.Error as error:
            conn.rollback()
            raise DatabaseError("Не вдалося створити структуру бази даних: "
                                f"{self._error_message(error)}") from error

    @staticmethod
    def _migrate(conn: sqlite3.Connection) -> None:
        """Оновлює таблиці бази, створеної попередньою версією програми."""
        for table, marker in MIGRATIONS.items():
            row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?",
                               (table,)).fetchone()
            if row is None or marker in row[0]:
                continue
            new_sql = _create_table_sql(table).replace(
                f"CREATE TABLE IF NOT EXISTS {table} (", f"CREATE TABLE {table}_new (")
            columns = ", ".join(r[1] for r in conn.execute(f"PRAGMA table_info({table})"))
            conn.execute("PRAGMA foreign_keys = OFF")
            conn.executescript(
                "BEGIN;"
                f"{new_sql}"
                f"INSERT INTO {table}_new ({columns}) SELECT {columns} FROM {table};"
                f"DROP TABLE {table};"
                f"ALTER TABLE {table}_new RENAME TO {table};"
                "COMMIT;"
            )
            conn.execute("PRAGMA foreign_keys = ON")
        for (table, column), definition in ADDED_COLUMNS.items():
            exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                                  (table,)).fetchone()
            columns = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
            if exists and column not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
                conn.commit()

    # ---------- запити ----------

    def execute(self, sql: str, params: tuple = ()) -> int:
        """
        Виконує INSERT/UPDATE/DELETE і фіксує зміни.
        Повертає id нового рядка (для INSERT) або кількість змінених рядків.
        """
        conn = self._conn()
        try:
            cursor = conn.execute(sql, params)
            if not self._in_transaction:
                conn.commit()
        except sqlite3.IntegrityError as error:
            if not self._in_transaction:
                conn.rollback()
            raise DatabaseError(self._integrity_message(error)) from error
        except (sqlite3.Error, OverflowError) as error:
            if not self._in_transaction:
                conn.rollback()
            raise DatabaseError(self._error_message(error)) from error
        if sql.lstrip().upper().startswith("INSERT"):
            return cursor.lastrowid
        return cursor.rowcount

    @contextmanager
    def transaction(self):
        """
        Виконує кілька запитів як одну операцію: або всі зміни зберігаються,
        або (у разі помилки) жодна.
        """
        conn = self._conn()
        if self._in_transaction:
            yield self
            return
        self._in_transaction = True
        try:
            yield self
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            self._in_transaction = False

    def fetch_one(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        """Повертає один рядок або None."""
        try:
            return self._conn().execute(sql, params).fetchone()
        except (sqlite3.Error, OverflowError) as error:
            raise DatabaseError(self._error_message(error)) from error

    def fetch_all(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        """Повертає всі рядки результату."""
        try:
            return self._conn().execute(sql, params).fetchall()
        except (sqlite3.Error, OverflowError) as error:
            raise DatabaseError(self._error_message(error)) from error

    # ---------- допоміжне ----------

    def _conn(self) -> sqlite3.Connection:
        if self.connection is None:
            self.connect()
        return self.connection

    @classmethod
    def _error_message(cls, error: Exception) -> str:
        """Перетворює помилку SQLite на зрозуміле повідомлення."""
        if isinstance(error, OverflowError):
            return "Число завелике для збереження в базі даних."
        if isinstance(error, sqlite3.IntegrityError):
            return cls._integrity_message(error)
        text = str(error).lower()
        if "locked" in text or "busy" in text:
            return "База даних зайнята іншою програмою. Закрийте її і спробуйте ще раз."
        if "not a database" in text or "malformed" in text:
            return "Файл бази даних пошкоджений або не є базою SQLite."
        if "readonly" in text or "read-only" in text:
            return "Немає дозволу на запис у файл бази даних."
        if "disk" in text or "full" in text:
            return "Помилка запису на диск (немає місця або доступу)."
        if "unable to open" in text:
            return "Не вдалося відкрити файл бази даних (перевірте шлях і права доступу)."
        return f"Помилка бази даних: {error}"

    @staticmethod
    def _integrity_message(error: sqlite3.IntegrityError) -> str:
        text = str(error)
        if "UNIQUE" in text:
            return "Запис з такими даними вже існує."
        if "FOREIGN KEY" in text:
            return ("Порушено зв'язок між таблицями: запис посилається на неіснуючий "
                    "об'єкт або на нього посилаються інші записи.")
        if "NOT NULL" in text:
            return "Не заповнено обов'язкове поле."
        if "CHECK" in text:
            return "Дані не відповідають обмеженням бази даних."
        return f"Порушено цілісність даних: {text}"
