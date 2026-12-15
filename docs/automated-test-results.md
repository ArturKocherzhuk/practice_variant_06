# Результати автоматизованого тестування (unittest)

**Актуальний стан (15.12.2026, версія 1.3.0):** 128 тестів, 128 ok, 0 FAIL, 0 ERROR.

Автоматизовані тести перевіряють бізнес-логіку, моделі, перевірку введення й роботу з SQLite без консольного меню та без `input()`. Вони доповнюють ручне тестування ([manual-test-results.md](manual-test-results.md)): ручні тест-кейси перевіряють програму через меню, автоматизовані можна повторювати після кожної зміни коду за долю секунди.

## 1. Структура

```
practice_variant_06/
├── models.py, pricing.py, validators.py, services.py, repositories.py, database.py
└── tests/
    ├── __init__.py            # порожній, робить tests пакетом
    ├── test_models.py         # модульні тести класів і стратегій тарифікації
    ├── test_validators.py     # модульні тести перевірки введення
    ├── test_services.py       # бізнес-логіка на базі SQLite у пам'яті
    ├── test_database.py       # CRUD, обмеження, транзакції, збереження даних
    ├── integration_check.py   # наскрізні сценарії (день 15), окремо від unittest
    └── logs/unittest-run-2026-12-13.txt   # повний вивід останнього запуску
```

| Файл | Що тестується | Класи тестів | Тестів |
|---|---|---|---|
| `test_models.py` | `Client`, `Cell`, `Tariff`, `Storage`, стратегії `pricing.py`, узгодження числівників | `TestClient`, `TestCell`, `TestTariff`, `TestStorageDays`, `TestStorageStates`, `TestPricingStrategies`, `TestPlural` | 47 |
| `test_validators.py` | телефон, ПІБ, діб, ціна, коефіцієнт, номер комірки, розмір, код, опис, ID | `TestPhone`, `TestFullName`, `TestDaysPriceRate`, `TestOtherFields` | 18 |
| `test_services.py` | `ClientService`, `CellService`, `TariffService`, `StorageService`, `HistoryService`, `ReportService` | `TestClientService`, `TestCellAndTariffService`, `TestPlacement`, `TestIssue`, `TestCancelAndOverdue`, `TestReports` | 37 |
| `test_database.py` | `Database`, репозиторії, обмеження SQLite, транзакції, файл БД | `TestSchema`, `TestClientCrud`, `TestCellCrud`, `TestConstraints`, `TestTransactions`, `TestPersistence` | 26 |
| **Усього** | | **23 класи** | **128** |

У день 19 додано 12 тестів (було 116): перевірка скасування до запиту підтвердження (BUG-01), узгодження числівників (BUG-04) і звіти (меню 10).

### Відповідність вимогам рівня 10–12

Завдання дня 18 вимагає щонайменше 8 тестів: по 2 для класів, бізнес-логіки, помилок і SQLite. Фактично:

| Категорія | Вимога | Є | Де |
|---|---|---|---|
| Класи | ≥ 2 | 37 | `test_models.py`: `TestClient`, `TestCell`, `TestTariff`, `TestStorageDays`, `TestStorageStates` |
| Бізнес-логіка | ≥ 2 | 45 | `test_services.py` (37) і стратегії тарифікації `TestPricingStrategies` (8) |
| Помилкові операції (`assertRaises`) | ≥ 2 | 56 | у всіх файлах: 19 у `test_models.py`, 17 у `test_services.py`, 12 у `test_validators.py`, 8 у `test_database.py` |
| SQLite (окрема тестова база) | ≥ 2 | 26 | `test_database.py`: `:memory:` і тимчасовий файл; ще 29 тестів `test_services.py` працюють з базою в пам'яті |

Категорії перетинаються: тест помилкової операції одночасно належить до класів, бізнес-логіки або SQLite. Тому сума більша за 128.

`test_models.py` і `test_validators.py` — модульні тести: вони перевіряють окремі класи й функції без бази даних. `test_services.py` і `test_database.py` працюють з реальною SQLite (в пам'яті або в тимчасовому файлі), тобто це інтеграційні тести рівня «логіка + БД».

## 2. Принципи, за якими написані тести

- **Arrange-Act-Assert.** У кожному тесті спочатку підготовка даних, потім одна дія, потім перевірки; блоки відокремлені порожнім рядком. Приклад:

  ```python
  def test_issue_overdue_with_surcharge(self):
      _, storage = self.place_m(days=2)                       # Arrange
      now = T0 + timedelta(hours=49)

      issued = self.storages.issue(storage.id, storage.access_code, now)   # Act

      self.assertEqual(issued.total_price, 210.0)             # Assert: 2 × 60 + 1 × 60 × 1.5
  ```

- **Незалежність.** `setUp()` перед кожним тестом створює нові об'єкти або нову базу `Database(":memory:")`, а `tearDown()` закриває з'єднання. Порядок виконання тестів не впливає на результат.
- **Окрема тестова база.** Жоден тест не відкриває робочу `luggage_storage.db`. Тести збереження даних використовують `tempfile.TemporaryDirectory()`, каталог видаляється після тесту.
- **Час передається явно.** Бізнес-правила залежать від часу (прострочення через 48 год, скасування до 15 хв), тому тести передають параметр `now` з фіксованою датою `T0 = 01.12.2026 10:00`. Результат не залежить від того, коли запускаються тести.
- **Позитивні, негативні та граничні випадки.** Наприклад, для скасування перевіряються рівно 15 хв (дозволено) і 15 хв 1 с (заборонено); для прострочення — рівно 48 год і 48 год 1 с; для ПІБ — 1, 2, 100 і 101 символ.
- **Один сценарій — один тест.** Схожі вхідні дані в межах одного сценарію перевіряються через `self.subTest()`: невдача одного значення не приховує інші.
- **Змістовні назви:** `test_cancel_overdue_rejected`, `test_tariff_change_does_not_affect_existing_storage`, `test_one_open_storage_per_cell`.

## 3. Що покривають тести

| Вимога / правило | Тести |
|---|---|
| FR-04, BR-09 реєстрація, унікальний телефон | `TestClient`, `TestPhone`, `TestClientService.test_duplicate_phone_rejected`, `TestConstraints.test_unique_phone` |
| FR-05 пошук без урахування регістру | `test_find_case_insensitive_cyrillic`, `test_find_case_insensitive_and_literal_percent`, `test_like_pattern_escapes_wildcards` |
| FR-01, FR-03, BR-07 комірки та їхні стани | `TestCell`, `TestCellAndTariffService`, `TestCellCrud` |
| FR-06, BR-10 тарифи | `TestTariff`, `test_set_tariff`, `test_set_invalid_tariff_rejected`, `test_check_price_per_day` |
| FR-07, FR-08, BR-01, BR-03, BR-12 розміщення | `TestPlacement` |
| BR-05 розрахунок вартості (патерн «Стратегія») | `TestPricingStrategies`, `test_issue_charges_actual_days`, `test_issue_overdue_with_surcharge` |
| FR-09, BR-04 видача за кодом | `TestIssue`, `test_check_code` |
| BR-06 термін 1–30 діб | `test_planned_days_out_of_range_rejected`, `test_days_boundaries` |
| BR-08 видалення клієнта | `test_delete_client_with_open_storage_rejected`, `test_foreign_key_restrict_delete` |
| BR-11 автоматичне прострочення | `TestStorageDays`, `test_refresh_overdue_boundary` |
| BR-13 скасування до 15 хв | `test_cancel_within_window`, `test_cancel_after_window_rejected`, `TestCancelAndOverdue` |
| BR-14 історія операцій | `test_place_occupies_cell_and_logs_operation`, `test_wrong_code_rejected_and_logged`, `test_history_of_full_cycle` |
| Стани й переходи (states.md) | `TestStorageStates`, `test_final_states_have_no_transitions`, `test_cancel_completed_rejected`, `test_issue_cancelled_rejected` |
| BR-02, FR-13 обмеження SQLite | `TestConstraints` |
| Транзакції | `TestTransactions` |
| Збереження після повторного відкриття БД | `TestPersistence` |
| FR-14 перевірка введення | `test_validators.py` |

| FR-12 звіти (заповненість, виручка за період, прострочені) | `TestReports` |
| BUG-01, BUG-04 (регресія) | `test_check_cancel_*`, `TestPlural` |

Не покривається: консольне меню `main.py` (тексти таблиць, порядок запитів). Меню перевіряється ручними тест-кейсами. Дефекти BUG-01 – BUG-04 з [bug-reports.md](bug-reports.md) спочатку стосувалися саме меню, тому тести бізнес-логіки їх не виявили. Після виправлення логіку, яку вони зачіпали (`check_cancel`, `plural`), винесено з меню в моделі й сервіси і покрито тестами.

## 4. Тести SQLite

**База в пам'яті.** У `test_database.py` і `test_services.py` кожен тест отримує нову базу:

```python
def setUp(self):
    self.db = Database(":memory:")
    self.db.connect()
    self.db.init_schema()      # ті самі таблиці, обмеження й тарифи, що й у робочій БД

def tearDown(self):
    self.db.close()            # база в пам'яті зникає
```

Схема проєкту складніша за навчальний приклад з однією таблицею: п'ять таблиць, CHECK, UNIQUE, FOREIGN KEY і частковий унікальний індекс. Тому тести обмежень перевіряють, що SQLite відхиляє некоректні дані і що `Database` перетворює помилку на зрозуміле повідомлення. Наприклад, при порушенні CHECK повідомлення таке: «Дані не відповідають обмеженням бази даних.»

**Збереження даних.** База `:memory:` зникає після закриття, тому `TestPersistence` використовує тимчасовий файл:

```python
def test_data_persistence(self):
    with tempfile.TemporaryDirectory() as temp_dir:
        db_path = Path(temp_dir) / "test.db"
        first_db = open_database(db_path)
        try:
            ...                                   # додати клієнта, комірку, розміщення
        finally:
            first_db.close()
        second_db = open_database(db_path)        # повторне відкриття файла
        try:
            ...                                   # записи на місці, дата й стан збережені
        finally:
            second_db.close()
```

Другий тест, `test_changed_state_persists`, перевіряє, що після повторного відкриття зберігається й зміна стану (розміщення «Скасоване», сума 0.00).

## 5. Запуск

З кореневої папки проєкту:

```bash
python -m unittest discover -s tests -v          # усі тести
python -m unittest tests.test_models -v          # один файл
python -m unittest tests.test_services.TestIssue -v
python -m unittest tests.test_models.TestCell.test_occupy_free_cell -v
```

Якщо команда `python` недоступна, використайте `python3` або `py`.

## 6. Результати

Останній запуск — 15.12.2026, версія 1.3.0, Python 3.10.12, SQLite 3.37.2. Повний вивід — у [`tests/logs/unittest-run-2026-12-15.txt`](../tests/logs/unittest-run-2026-12-15.txt); перший запуск (13.12.2026, 116 тестів) — у [`tests/logs/unittest-run-2026-12-13.txt`](../tests/logs/unittest-run-2026-12-13.txt).

```
test_add_and_get_by_number (test_database.TestCellCrud) ... ok
...
test_normalize_phone_variants (test_validators.TestPhone) ... ok

----------------------------------------------------------------------
Ran 128 tests in 0.219s

OK
```

| Файл | Тестів | ok | FAIL | ERROR |
|---|---|---|---|---|
| test_database.py | 26 | 26 | 0 | 0 |
| test_models.py | 47 | 47 | 0 | 0 |
| test_services.py | 37 | 37 | 0 | 0 |
| test_validators.py | 18 | 18 | 0 | 0 |
| **Усього** | **128** | **128** | **0** | **0** |

Інтеграційна перевірка `python tests/integration_check.py` на тій самій версії: 35 з 35.

Тести можна запускати скільки завгодно разів: кожен створює власну базу, робоча `luggage_storage.db` не відкривається і не змінюється.

## 7. Аналіз: чи виявляють тести помилки

Перевірку виконано 13.12.2026 на версії 1.2.0 (116 тестів). Щоб переконатися, що тести справді перевіряють логіку, у копію проєкту по черзі вносились навмисні помилки. Основний код при цьому не змінювався.

**Помилка 1.** У `LongTermPricing.discount` умову `planned_days >= 7` замінено на `planned_days > 7`: знижка перестає діяти рівно на 7 діб.

```
FAIL: test_long_term_discount_from_seven_days (test_models.TestPricingStrategies)
AssertionError: 420.0 != 357.0
FAIL: test_long_term_overdue_not_discounted (test_models.TestPricingStrategies)
AssertionError: 0.0 != 94.5 within 7 places (94.5 difference)
Ran 116 tests
FAILED (failures=2)
```

Помилку виявили граничні тести: умова ламається лише на значенні 7, і саме його вони перевіряють.

**Помилка 2.** У `Storage.can_be_cancelled` умову `minutes <= 15` замінено на `minutes < 15`.

```
ERROR: test_cancel_within_window (test_models.TestStorageStates)
models.DomainError: Скасування можливе лише протягом 15 хв після оформлення. ...
ERROR: test_cancel_within_15_minutes (test_services.TestCancelAndOverdue)
models.DomainError: Скасування можливе лише протягом 15 хв після оформлення. ...
Ran 116 tests
FAILED (errors=2)
```

Тут статус **ERROR**, а не FAIL: виняток виник у дії, яка мала завершитися успішно, і тест не дійшов до перевірки `assert…`. **FAIL** означає, що код виконався, але результат не збігся з очікуваним.

Після повернення правильного коду всі 116 тестів знову проходять. Успішні тести підтверджують перевірені сценарії, але не гарантують відсутності всіх дефектів: дефекти меню з дня 17 ці тести не виявляють.

## 8. Відповіді на контрольні запитання

1. **Автоматизоване тестування** — перевірка програми кодом, який виконує сценарії і порівнює фактичний результат з очікуваним.
2. **Ручне й автоматизоване тестування.** У ручному дії виконує людина, воно зручне для дослідження інтерфейсу. Автоматизоване виконує програма, воно швидко й однаково повторюється після кожної зміни.
3. **Модульне тестування** — перевірка окремої функції, методу або класу незалежно від інших частин (тут: `test_models.py`, `test_validators.py`).
4. **unittest і TestCase.** `unittest` — стандартний модуль для тестів. `TestCase` — базовий клас, методи якого з префіксом `test_` є тестами; він також дає методи `assert…`.
5. **Arrange-Act-Assert:** підготовка даних → виконання дії → перевірка результату.
6. **assertEqual / assertTrue / assertFalse** перевіряють рівність значень, істинність і хибність умови.
7. **Перевірка винятку:** `with self.assertRaises(DomainError): ...` — тест не пройде, якщо винятку немає.
8. **setUp() і tearDown().** `setUp()` готує свіжі дані перед кожним тестом, `tearDown()` звільняє ресурси після нього (закриває з'єднання з БД).
9. **Незалежність тестів.** Тести мають бути незалежними, щоб результат не залежав від порядку запуску й однієї невдачі не тягнула за собою інші.
10. **Запуск усіх тестів:** `python -m unittest discover -s tests -v`.
11. **FAIL і ERROR.** FAIL — перевірка `assert…` не виконалась. ERROR — непередбачений виняток під час виконання тесту (див. розділ 7).
12. **Окрема тестова база** потрібна, щоб тести не псували робочі дані і завжди починали з відомого стану.
13. **SQLite у режимі `:memory:`** — база існує лише в оперативній пам'яті, поки відкрите з'єднання; вона швидка і після закриття зникає.
14. **Перевірка збереження:** записати дані у тимчасовий файл БД, закрити з'єднання, відкрити файл знову і прочитати записи (`TestPersistence`).
15. **Повторення тестів після змін коду** показує, чи не зламала зміна те, що вже працювало (регресія). Розділ 7 це демонструє.
