# Модель даних і UML Class Diagram

**Варіант 6: Система управління камерою схову**
**Рівень складності:** 10–12 балів

![UML Class Diagram](class-diagram.png)

## 1. Класи предметної області

Програма має 4 основні класи предметної області (модуль `models.py`), клас запису історії `Operation` і 4 переліки (`Enum`) для розмірів, статусів і типів операцій. Порушення правил предметної області позначаються винятком `DomainError`. Формулу вартості винесено у функцію `calculate_price()`, яку використовують `Tariff.calculate()` і `Storage.calculate_price()`.

### 1.1. `Client`: клієнт камери схову

| Атрибут | Тип | Опис |
|---|---|---|
| `id` | `int` | Унікальний ідентифікатор (з БД) |
| `full_name` | `str` | ПІБ клієнта, не порожнє |
| `phone` | `str` | Телефон у форматі `+380XXXXXXXXX`, унікальний |
| `document` | `str` | Документ, що посвідчує особу |
| `registered_at` | `date` | Дата реєстрації |

| Метод | Призначення |
|---|---|
| `update(full_name, phone, document)` | Змінює дані клієнта з перевіркою |
| `validate()` | Перевіряє ПІБ і телефон, у разі помилки кидає `ValueError` |
| `is_valid_phone(phone)` «static» | Перевіряє формат телефону |
| `__str__()` | Короткий текстовий вигляд для консолі |

### 1.2. `Cell`: комірка

| Атрибут | Тип | Опис |
|---|---|---|
| `id` | `int` | Унікальний ідентифікатор |
| `number` | `str` | Номер комірки, наприклад `A-01`, унікальний |
| `size` | `CellSize` | Розмір: `S`, `M`, `L` |
| `status` | `CellStatus` | Вільна / Зайнята / Несправна |
| `location` | `str` | Ряд або секція |

| Метод | Призначення |
|---|---|
| `is_free()` | Повертає `True`, якщо в комірку можна розмістити речі |
| `occupy()` | Вільна → Зайнята, інакше помилка (BR-01, BR-03) |
| `release()` | Зайнята → Вільна (BR-03) |
| `mark_broken()` | Вільна → Несправна; для зайнятої заборонено (BR-07) |
| `mark_repaired()` | Несправна → Вільна |
| `can_be_changed()` | Чи можна редагувати або видалити комірку (не зайнята) |
| `change_status(target)` | Змінює стан лише за таблицею `CELL_TRANSITIONS` |

### 1.3. `Tariff`: тариф для розміру комірки

| Атрибут | Тип | Опис |
|---|---|---|
| `id` | `int` | Унікальний ідентифікатор |
| `cell_size` | `CellSize` | Розмір, до якого застосовується тариф, унікальний |
| `price_per_day` | `float` | Вартість за добу, грн, > 0 |
| `overdue_rate` | `float` | Коефіцієнт для діб понад оплачений термін, ≥ 1 |

| Метод | Призначення |
|---|---|
| `validate()` | Перевіряє ціну й коефіцієнт (BR-10) |
| `calculate(planned_days, actual_days)` | Рахує вартість за формулою BR-05 |

### 1.4. `Storage`: розміщення (квитанція)

| Атрибут | Тип | Опис |
|---|---|---|
| `id` | `int` | Номер квитанції |
| `client_id` | `int` | Посилання на `Client` |
| `cell_id` | `int` | Посилання на `Cell` |
| `access_code` | `str` | 6-значний код доступу для отримання речей |
| `description` | `str` | Опис речей |
| `placed_at` | `datetime` | Дата й час розміщення |
| `planned_days` | `int` | Оплачений термін, 1–30 діб |
| `price_per_day` | `float` | Ціна за добу на момент оформлення |
| `overdue_rate` | `float` | Коефіцієнт прострочення на момент оформлення |
| `returned_at` | `datetime \| None` | Дата видачі, `None`, поки речі в комірці |
| `total_price` | `float \| None` | Фактична вартість, рахується під час видачі |
| `status` | `StorageStatus` | Активне / Прострочене / Завершене / Скасоване |

| Метод | Призначення |
|---|---|
| `actual_days(now)` | Фактична кількість діб: неповна доба = повна, мінімум 1 |
| `overdue_days(now)` | Кількість діб понад `planned_days` |
| `is_overdue(now)` | Чи прострочене активне розміщення (BR-11) |
| `calculate_price(now)` | Вартість на момент `now` за ціною, зафіксованою під час розміщення (BR-05) |
| `check_code(code)` | Перевіряє код доступу (BR-04) |
| `change_status(target)` | Змінює стан лише за таблицею `STORAGE_TRANSITIONS` |
| `mark_overdue(now)` | Активне → Прострочене, якщо минув оплачений термін |
| `cancel(now)` | Активне → Скасоване протягом 15 хв (BR-13) |
| `is_open` «property» | Активне або Прострочене (речі в комірці) |
| `complete(returned_at, total)` | Завершує розміщення; повторне завершення заборонене |
| `generate_code()` «static» | Генерує випадковий код доступу |
| `__str__()` | Короткий опис квитанції для консолі |

Ціна й коефіцієнт копіюються з тарифу в розміщення в момент оформлення. Тоді зміна тарифу адміністратором не змінює вартість уже прийнятих речей (US-04).

### 1.5. `Operation`: запис історії операцій

| Атрибут | Тип | Опис |
|---|---|---|
| `id` | `int` | Унікальний ідентифікатор |
| `operation` | `OperationType` | Розміщення / Видача / Скасування / Відхилено |
| `storage_id` | `int \| None` | Номер квитанції |
| `client_id`, `cell_id` | `int \| None` | Клієнт і комірка |
| `amount` | `float` | Сума операції |
| `details` | `str` | Деталі або причина відмови |
| `created_at` | `datetime` | Дата й час |

Метод `Storage.can_be_cancelled(now)` перевіряє правило BR-13: скасування лише активного розміщення протягом 15 хв.

### 1.6. Переліки

| Перелік | Значення | Де використовується |
|---|---|---|
| `CellSize` | `S`, `M`, `L` | `Cell.size`, `Tariff.cell_size` |
| `CellStatus` | `FREE` «Вільна», `OCCUPIED` «Зайнята», `BROKEN` «Несправна» | `Cell.status` |
| `StorageStatus` | `ACTIVE` «Активне», `OVERDUE` «Прострочене», `COMPLETED` «Завершене», `CANCELLED` «Скасоване» | `Storage.status` (переходи: [`states.md`](states.md)) |
| `OperationType` | `PLACE` «Розміщення», `ISSUE` «Видача», `CANCEL` «Скасування», `REJECTED` «Відхилено», `OVERDUE` «Прострочення» | `Operation.operation` |

Переліки замість рядків не дають записати в об'єкт неіснуючий розмір чи статус.

## 2. Сервіси та доступ до даних

| Клас | Модуль | Відповідальність |
|---|---|---|
| `Database` | `database.py` | Підключення до SQLite, створення таблиць, виконання параметризованих запитів, транзакції (`transaction()`) для операцій із кількох запитів |
| `ClientService` | `services.py` | CRUD клієнтів, пошук за телефоном і ПІБ, заборона видалення клієнта з активними розміщеннями (BR-08) |
| `CellService` | `services.py` | CRUD комірок, список вільних комірок з фільтром за розміром, зміна стану |
| `TariffService` | `services.py` | Отримання й зміна тарифів |
| `StorageService` | `services.py` | Розміщення речей, видача, розрахунок вартості, список і фільтрація розміщень, прострочені |
| `ReportService` | `services.py` | Звіти (меню 10): заповненість за розмірами (`OccupancyRow`), виручка за період (`RevenueReport`), прострочені розміщення з сумою до сплати (`OverdueRow`); агрегатні SQL-запити — у `ReportRepository` |
| `validators` (модуль функцій) | `validators.py` | Перевірка й нормалізація введених даних; кидає `ValidationError` (див. [`validation.md`](validation.md)) |
| `HistoryService` | `services.py` | Запис і перегляд історії операцій (таблиця `operations`) |
| `PlacementQuote`, `IssueQuote` | `services.py` | Результати попереднього розрахунку під час розміщення і видачі |

Класи предметної області не знають про базу даних. З дня 15 усі SQL-запити й перетворення «рядок ↔ об'єкт» зібрано в репозиторіях (`repositories.py`: `ClientRepository`, `CellRepository`, `TariffRepository`, `StorageRepository`, `OperationRepository`, а з дня 19 — `ReportRepository` для звітів). Сервіси отримують об'єкти від репозиторіїв, викликають методи об'єктів (наприклад, `cell.occupy()`) і передають їх репозиторіям для збереження. Консольне меню (`main.py`) працює лише із сервісами. Див. [`integration-check.md`](integration-check.md).

## 3. Зв'язки між класами

| Зв'язок | Тип | Кратність | Пояснення |
|---|---|---|---|
| `Storage` → `Client` | Асоціація | 0..* : 1 | Клієнт може мати багато розміщень, кожне розміщення належить одному клієнту |
| `Storage` → `Cell` | Асоціація | 0..* : 1 | Комірка за весь час має багато розміщень, але одночасно лише одне активне (BR-02) |
| `Cell` → `Tariff` | Асоціація за розміром | 0..* : 1 | Усі комірки одного розміру мають один тариф |
| `Cell`, `Tariff`, `Storage` → переліки | Залежність «use» | — | Атрибути розміру та статусу мають тип переліку |
| `StorageService` → `Storage` | Залежність «create» | — | Сервіс створює нові розміщення |
| `StorageService` → `CellService`, `TariffService` | Асоціація | 1 : 1 | Для розміщення потрібно знайти вільну комірку і тариф |
| Усі сервіси → `Database` | Асоціація | 1 : 1 | Сервіси отримують спільний об'єкт `Database` через конструктор |

## 4. Де і як зберігаються об'єкти

- Усі дані зберігаються в базі даних SQLite у файлі `luggage_storage.db` у папці проєкту. Тому вони залишаються після закриття й повторного запуску програми (FR-13).
- Робота з БД виконується через стандартний модуль `sqlite3` у класі `Database`.
- Під час першого запуску `Database.init_schema()` створює таблиці (`CREATE TABLE IF NOT EXISTS`) і додає стандартні тарифи для `S`, `M`, `L`.
- Ідентифікатори (`id`) генерує SQLite (`INTEGER PRIMARY KEY AUTOINCREMENT`), тому вони унікальні й не повторюються після видалення.
- Усі значення передаються в SQL лише через параметри (`?`), без склеювання рядків із введенням користувача.
- Увімкнено `PRAGMA foreign_keys = ON`, щоб SQLite сам контролював зовнішні ключі.
- Дати зберігаються як текст у форматі ISO 8601 (`2026-12-11 14:30:00`), щоб їх можна було сортувати й порівнювати в SQL-запитах.
- Для автоматичних тестів використовуватиметься окрема тимчасова БД (`:memory:`), щоб не змінювати робочі дані.
- Файл `*.db` додано в `.gitignore`: у репозиторії зберігається код, що створює базу, а не самі дані.

## 5. Проєкт бази даних (ER-діаграма)

![ER-діаграма](er-diagram.png)

### 5.1. Таблиці

**`tariffs`**: тарифи

| Поле | Тип | Обмеження |
|---|---|---|
| `id` | INTEGER | **PK**, AUTOINCREMENT |
| `cell_size` | TEXT | NOT NULL, UNIQUE, CHECK у (`S`, `M`, `L`) |
| `price_per_day` | REAL | NOT NULL, CHECK > 0 |
| `overdue_rate` | REAL | NOT NULL, DEFAULT 1.5, CHECK ≥ 1 |
| `pricing` | TEXT | NOT NULL, DEFAULT 'standard', CHECK у (standard, long_term, no_penalty) — стратегія тарифікації ([`design-pattern.md`](design-pattern.md)) |

**`cells`**: комірки

| Поле | Тип | Обмеження |
|---|---|---|
| `id` | INTEGER | **PK**, AUTOINCREMENT |
| `number` | TEXT | NOT NULL, UNIQUE |
| `size` | TEXT | NOT NULL, **FK** → `tariffs.cell_size` |
| `status` | TEXT | NOT NULL, DEFAULT 'Вільна', CHECK у (Вільна, Зайнята, Несправна) |
| `location` | TEXT | — |

**`clients`**: клієнти

| Поле | Тип | Обмеження |
|---|---|---|
| `id` | INTEGER | **PK**, AUTOINCREMENT |
| `full_name` | TEXT | NOT NULL, не порожній |
| `phone` | TEXT | NOT NULL, UNIQUE |
| `document` | TEXT | — |
| `registered_at` | TEXT | NOT NULL |

**`storages`**: розміщення

| Поле | Тип | Обмеження |
|---|---|---|
| `id` | INTEGER | **PK**, AUTOINCREMENT (номер квитанції) |
| `client_id` | INTEGER | NOT NULL, **FK** → `clients.id`, ON DELETE RESTRICT |
| `cell_id` | INTEGER | NOT NULL, **FK** → `cells.id`, ON DELETE RESTRICT |
| `access_code` | TEXT | NOT NULL |
| `description` | TEXT | — |
| `placed_at` | TEXT | NOT NULL |
| `planned_days` | INTEGER | NOT NULL, CHECK від 1 до 30 |
| `price_per_day` | REAL | NOT NULL, CHECK > 0 |
| `overdue_rate` | REAL | NOT NULL, CHECK ≥ 1 |
| `returned_at` | TEXT | NULL, поки речі в комірці |
| `total_price` | REAL | NULL, поки речі в комірці |
| `status` | TEXT | NOT NULL, DEFAULT 'Активне', CHECK у (Активне, Прострочене, Завершене, Скасоване) |
| `pricing` | TEXT | NOT NULL, DEFAULT 'standard' — стратегія тарифікації, зафіксована під час розміщення |

**`operations`**: історія операцій (BR-14)

| Поле | Тип | Обмеження |
|---|---|---|
| `id` | INTEGER | **PK**, AUTOINCREMENT |
| `operation` | TEXT | NOT NULL, CHECK у (Розміщення, Видача, Скасування, Відхилено, Прострочення) |
| `storage_id` | INTEGER | Номер квитанції, без FK: зберігається і після скасування |
| `client_id` | INTEGER | **FK** → `clients.id`, ON DELETE RESTRICT |
| `cell_id` | INTEGER | **FK** → `cells.id`, ON DELETE RESTRICT |
| `amount` | REAL | NOT NULL, DEFAULT 0 |
| `details` | TEXT | — |
| `created_at` | TEXT | NOT NULL |

### 5.2. Зв'язки між таблицями

| Зв'язок | Тип | Пояснення |
|---|---|---|
| `storages.client_id` → `clients.id` | N : 1 | У клієнта багато розміщень. `ON DELETE RESTRICT` не дає видалити клієнта, у якого є розміщення |
| `storages.cell_id` → `cells.id` | N : 1 | У комірки багато розміщень у різний час. Видалити комірку з історією розміщень не можна |
| `operations.client_id` → `clients.id` | N : 1 | Клієнт має багато записів в історії; клієнта з історією видалити не можна |
| `operations.cell_id` → `cells.id` | N : 1 | Комірка має багато записів в історії; комірку з історією видалити не можна |
| `cells.size` → `tariffs.cell_size` | N : 1 | Кожна комірка має тариф свого розміру. Не можна створити комірку розміру, для якого немає тарифу |

### 5.3. Індекси

| Індекс | Призначення |
|---|---|
| `ux_storages_open_cell`: UNIQUE (`cell_id`) WHERE `status IN ('Активне', 'Прострочене')` | На рівні БД гарантує, що в комірці не більше одного відкритого розміщення (BR-02) |
| `ix_storages_client` (`client_id`) | Швидкий пошук розміщень клієнта |
| `ix_storages_status` (`status`) | Швидке отримання активних і прострочених розміщень |

### 5.4. Проєкт SQL-схеми

Схему реалізовано в `database.py` (константа `SCHEMA`, метод `Database.init_schema()`). Таблиці створюються програмно під час запуску. Той самий код винесено у файл [`schema.sql`](schema.sql).

```sql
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
```

### 5.5. Відповідність класів і таблиць

| Клас | Таблиця | Примітка |
|---|---|---|
| `Client` | `clients` | Один до одного за полями |
| `Cell` | `cells` | `size` і `status` зберігаються як текстові значення переліків |
| `Tariff` | `tariffs` | Один до одного за полями |
| `Storage` | `storages` | Дати зберігаються як текст ISO 8601 і перетворюються на `datetime` під час читання |
