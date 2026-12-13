-- SQL-схема бази даних «Система управління камерою схову» (варіант 6)
-- Таблиці створюються програмно методом Database.init_schema() у database.py.
-- Цей файл містить той самий код для перегляду та ручного створення БД.

PRAGMA foreign_keys = ON;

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

-- Стандартні тарифи
INSERT OR IGNORE INTO tariffs (cell_size, price_per_day, overdue_rate) VALUES ('S', 40.0, 1.5);
INSERT OR IGNORE INTO tariffs (cell_size, price_per_day, overdue_rate) VALUES ('M', 60.0, 1.5);
INSERT OR IGNORE INTO tariffs (cell_size, price_per_day, overdue_rate) VALUES ('L', 90.0, 1.5);
