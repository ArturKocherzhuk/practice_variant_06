# Перевірка відповідності UML-діаграм коду

Перевірку виконано 15.12.2026 для версії 1.3.0, після виправлення дефектів і реалізації звітів (день 19).

## 1. Підсумок

| Діаграма | Файл | Результат перевірки | Зміни |
|---|---|---|---|
| Use Case | [`use-case.png`](use-case.png) | Відповідає: усі 10 варіантів використання є в меню, зокрема UC-10 «Переглянути звіти» (пункт 10, реалізований у день 19) | не потрібні |
| Class Diagram | [`class-diagram.png`](class-diagram.png), [`class-diagram.dot`](class-diagram.dot) | Знайдено 6 розбіжностей, усі виправлено | оновлено |
| State Machine | [`state-diagram.png`](state-diagram.png) | Відповідає таблиці `STORAGE_TRANSITIONS` у `models.py` | не потрібні |
| ER-діаграма | [`er-diagram.png`](er-diagram.png) | Відповідає схемі `database.py` і [`schema.sql`](schema.sql): 5 таблиць, ті самі стовпці й зв'язки | не потрібні |
| Патерн «Стратегія» | [`pattern-diagram.png`](pattern-diagram.png) | Відповідає `pricing.py`: `PricingStrategy` і три нащадки з методами `calculate`, `prepaid`, `overdue_amount`, `discount` | не потрібні |

## 2. Class Diagram

### Як перевірялось

Для перевірки написано скрипт [`tests/check_class_diagram.py`](../tests/check_class_diagram.py). Він бере кожен клас з `class-diagram.dot`, порівнює перелічені методи й властивості з тими, що визначені в коді (`models`, `services`, `repositories`, `database`, `pricing`), і показує класи коду, яких немає на діаграмі.

```
python tests/check_class_diagram.py
```

### Знайдені розбіжності та виправлення

| № | Розбіжність | Причина | Виправлення на діаграмі |
|---|---|---|---|
| 1 | `ReportService`: атрибут `db: Database`, методи повертали `dict`, `float`, `list[Storage]` | на діаграмі був план, звіти реалізовано лише в день 19 | атрибут `repo: ReportRepository`; `occupancy(): list[OccupancyRow]`, `revenue(...): RevenueReport`, `overdue(now=None): list[OverdueRow]` |
| 2 | Немає класу `ReportRepository` | новий клас дня 19 | додано «repository» `ReportRepository` зі зв'язком до `Database`; зв'язок `ReportService → Database` замінено на `ReportService → ReportRepository` |
| 3 | Немає `OccupancyRow`, `RevenueReport`, `OverdueRow` | нові dataclass для результатів звітів | додано блок трьох dataclass із залежністю «create» від `ReportService` |
| 4 | `Storage` і `StorageService` без `check_cancel()` | новий метод (виправлення BUG-01) | додано `Storage.check_cancel(now)` і `StorageService.check_cancel(storage_id, now=None): Storage` |
| 5 | `StorageService` без `_larger_free_sizes()` | приватний метод, пропущений у дні 15 | додано |
| 6 | `Database`: немає `_in_transaction`, `_conn()`, `_migrate()`, `_integrity_message()`, `_error_message()` | приватні члени, пропущені раніше | додано атрибут і приватні методи |

### Результат після виправлення

```
CellSize               OK
...
Storage                OK
Database               OK
StorageService         OK
ReportService          OK
...
ReportRepository       OK
DatabaseError          —  виняток, docs/validation.md
DomainError            —  виняток, docs/validation.md
LongTermPricing        —  pattern-diagram.png
NoFreeCellError        —  виняток, docs/business-process.md
NoPenaltyPricing       —  pattern-diagram.png
PriceBreakdown         —  pattern-diagram.png
Repository             —  базовий клас репозиторіїв (лише поле db)
StandardPricing        —  pattern-diagram.png

Розбіжностей: 0
```

Класи стратегій і `PriceBreakdown` свідомо показано на окремій діаграмі патерну, а винятки описано в документації валідації та бізнес-процесу. На загальній діаграмі вони перевантажили б схему.

## 3. State Machine Diagram

| Перехід на діаграмі | Код |
|---|---|
| [*] → Активне (розмістити речі, є вільна комірка) | `StorageService.place()` створює `Storage` зі станом `ACTIVE` |
| Активне → Прострочене (минув оплачений термін) | `Storage.mark_overdue()`, `StorageService.refresh_overdue()` |
| Активне → Завершене, Прострочене → Завершене (видати речі, правильний код) | `Storage.complete()`, `StorageService.issue()` |
| Активне → Скасоване (≤ 15 хв після оформлення) | `Storage.check_cancel()` / `cancel()`, `StorageService.cancel()` |
| Завершене, Скасоване — кінцеві | `STORAGE_TRANSITIONS[COMPLETED] = STORAGE_TRANSITIONS[CANCELLED] = ∅` |

Заборонені переходи («Прострочене» → «Скасоване», «Завершене» → будь-який) перевіряються в TC-19, TC-20 і в автотестах `test_final_states_have_no_transitions`, `test_cancel_overdue_rejected`. Зміна дня 19 (`check_cancel`) лише переносить перевірку на момент до запиту підтвердження; діаграма не змінюється.

## 4. ER-діаграма

Таблиці `clients`, `cells`, `tariffs`, `storages`, `operations`, їхні стовпці, первинні та зовнішні ключі, обмеження CHECK / UNIQUE і частковий індекс `ux_storages_open_cell` збігаються з `SCHEMA` у `database.py`. Звіти дня 19 використовують наявні таблиці через агрегатні запити (`GROUP BY`, `SUM`, `COUNT`), тому структура бази не змінювалась.
