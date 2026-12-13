"""
Інтеграційна перевірка: модулі models, pricing, validators, services,
repositories, database і меню main працюють разом від початку до кінця.

Запуск із папки проєкту:
    python tests/integration_check.py

Кожен сценарій виконується на окремій тимчасовій базі SQLite в пам'яті,
робоча база luggage_storage.db не змінюється. Код завершення 0 — усі
перевірки пройшли, 1 — є помилки.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from database import Database  # noqa: E402
from models import CellStatus, DomainError, StorageStatus  # noqa: E402
from services import (  # noqa: E402
    CellService,
    ClientService,
    HistoryService,
    NoFreeCellError,
    StorageService,
    TariffService,
)

T0 = datetime(2026, 12, 1, 10, 0, 0)
results: list[tuple[str, str, bool]] = []


def check(scenario: str, text: str, condition: bool) -> None:
    results.append((scenario, text, bool(condition)))
    print(f"  {'✓' if condition else '✗'} {text}")


def expect_error(scenario: str, text: str, action, fragment: str = "") -> None:
    try:
        action()
    except DomainError as error:
        check(scenario, f"{text}: «{error}»", fragment in str(error))
    else:
        check(scenario, f"{text}: помилки не було", False)


def app():
    """Свіжа БД у пам'яті і набір сервісів, як у ConsoleApp."""
    db = Database(":memory:")
    db.connect()
    db.init_schema()
    cells, tariffs, history = CellService(db), TariffService(db), HistoryService(db)
    return (db, ClientService(db), cells, tariffs, history,
            StorageService(db, cells, tariffs, history))


# --------------------------------------------------------------------------

def scenario_1() -> None:
    name = "1"
    print("\nСценарій 1. Повний цикл: реєстрація → розміщення → прострочення → видача з доплатою")
    db, clients, cells, tariffs, history, storages = app()
    client = clients.add("Петренко Олена", "067 123 45 67", "")
    check(name, f"телефон нормалізовано: {client.phone}", client.phone == "+380671234567")
    cells.add("A-01", "M", "Ряд A")
    storage = storages.place(client.id, "M", 2, "Валіза", now=T0)
    check(name, "квитанція №1, комірка A-01 «Зайнята»",
          storage.id == 1 and cells.get_by_number("A-01").status is CellStatus.OCCUPIED)

    changed = storages.refresh_overdue(T0 + timedelta(days=3))
    check(name, "через 3 доби стан «Прострочене»",
          changed == 1 and storages.get(1).status is StorageStatus.OVERDUE)

    expect_error(name, "невірний код", lambda: storages.check_issue(1, "000000", T0 + timedelta(days=3)),
                 "Невірний")
    quote = storages.check_issue(1, storage.access_code, T0 + timedelta(days=3, hours=1))
    check(name, f"розрахунок: 2×60 + 2×60×1.5 = {quote.total:.2f}", quote.total == 300.0)
    done = storages.issue(1, storage.access_code, T0 + timedelta(days=3, hours=1))
    check(name, "розміщення «Завершене», сума 300.00",
          done.status is StorageStatus.COMPLETED and storages.get(1).total_price == 300.0)
    check(name, "комірка A-01 знову «Вільна»",
          cells.get_by_number("A-01").status is CellStatus.FREE)
    kinds = [o.operation.value for o in history.list(1)]
    check(name, f"історія: {kinds}",
          kinds == ["Розміщення", "Прострочення", "Відхилено", "Видача"])
    expect_error(name, "повторна видача", lambda: storages.issue(1, storage.access_code),
                 "вже завершене")


def scenario_2() -> None:
    name = "2"
    print("\nСценарій 2. Розміщення → скасування за правилом 15 хв → контроль зв'язків")
    db, clients, cells, tariffs, history, storages = app()
    client = clients.add("Коваль Іван", "+380501112233", "")
    cells.add("B-01", "S", "")
    storage = storages.place(client.id, "S", 1, "", now=T0)
    expect_error(name, "скасування через 20 хв",
                 lambda: storages.cancel(storage.id, T0 + timedelta(minutes=20)), "15 хв")
    storages.cancel(storage.id, T0 + timedelta(minutes=5))
    check(name, "через 5 хв: «Скасоване», сума 0, комірка «Вільна»",
          storages.get(storage.id).status is StorageStatus.CANCELLED
          and storages.get(storage.id).total_price == 0
          and cells.get_by_number("B-01").status is CellStatus.FREE)
    expect_error(name, "видача скасованого",
                 lambda: storages.issue(storage.id, storage.access_code), "скасоване")
    expect_error(name, "видалення клієнта з історією", lambda: clients.delete(client.id),
                 "заборонене")
    expect_error(name, "видалення комірки з історією", lambda: cells.delete("B-01"),
                 "заборонене")
    cells.change_status("B-01", "Несправна")
    expect_error(name, "розміщення в несправній комірці",
                 lambda: storages.place(client.id, "S", 1, ""), "Немає вільних")


def scenario_3() -> None:
    name = "3"
    print("\nСценарій 3. Тариф зі стратегією → розміщення → зміна тарифу → пошук → редагування → видача")
    db, clients, cells, tariffs, history, storages = app()
    client = clients.add("Kovalenko Andrii", "+380971112244", "passport FA 555777")
    cells.add("C-01", "L", "Ряд C")
    tariffs.set_tariff("L", 90, 1.5, "long_term")
    offer = storages.quote(client.id, "L", 7)
    check(name, f"передоплата довгострокового тарифу 7×90 −15% = {offer.amount:.2f}",
          offer.amount == 535.5)
    storage = storages.place(client.id, "L", 7, "Велосипед", now=T0)
    tariffs.set_tariff("L", 100, 2, "standard")
    fixed = storages.get(storage.id)
    check(name, "після зміни тарифу квитанція зберегла 90 грн і «long_term»",
          fixed.price_per_day == 90 and fixed.pricing == "long_term")
    found = storages.search("KOVA", statuses=("Активне",), size="L")
    check(name, "пошук «KOVA» серед активних L знаходить квитанцію",
          [s.id for s, _, _ in found] == [storage.id])
    storages.update_description(storage.id, "Велосипед складаний")
    check(name, "пошук за новим описом «СКЛАДАН»",
          [s.id for s, _, _ in storages.search("СКЛАДАН")] == [storage.id])
    done = storages.issue(storage.id, storage.access_code, T0 + timedelta(days=6))
    check(name, f"видача через 6 діб з 7: 6×90 −15% = {done.total_price:.2f}",
          done.total_price == 459.0)
    check(name, "клієнта знайдено пошуком за телефоном «0971»",
          [c.id for c in clients.find("0971")] == [client.id])


def scenario_4() -> None:
    name = "4"
    print("\nСценарій 4. Узгодженість даних: немає вільних комірок, відкат транзакції")
    db, clients, cells, tariffs, history, storages = app()
    client = clients.add("Мельник Ольга", "+380631234567", "")
    cells.add("A-01", "S", "")
    cells.add("C-01", "L", "")
    storages.place(client.id, "S", 1, "", now=T0)
    try:
        storages.quote(client.id, "S", 1)
        check(name, "немає вільних S", False)
    except NoFreeCellError as error:
        check(name, f"немає вільних S, пропозиція більшої: {error.alternatives}",
              error.alternatives == ["L"])

    original_quote = storages.quote

    def stale_quote(*args):
        offer = original_quote(*args)
        db.execute("UPDATE cells SET status = 'Зайнята' WHERE id = ?", (offer.cell.id,))
        return offer

    storages.quote = stale_quote
    before = len(storages.search())
    expect_error(name, "комірку зайняли між розрахунком і оформленням",
                 lambda: storages.place(client.id, "L", 1, ""), "недоступна")
    check(name, "транзакцію відкочено: нових квитанцій немає", len(storages.search()) == before)


def scenario_5_menu() -> None:
    name = "5"
    print("\nСценарій 5. Через консольне меню (main.py) на окремій тимчасовій БД")
    with tempfile.TemporaryDirectory() as folder:
        for file in ("main.py", "services.py", "repositories.py", "models.py", "pricing.py",
                     "validators.py", "database.py"):
            (Path(folder) / file).write_bytes((ROOT / file).read_bytes())

        def run(lines: list[str]) -> str:
            return subprocess.run([sys.executable, "main.py"], cwd=folder, text=True,
                                  input="\n".join(lines + ["0"]) + "\n",
                                  capture_output=True, timeout=60).stdout

        out = run(["1", "Тест Тестович", "+380991234567", "",
                   "3", "1", "A-01", "M", "",
                   "6", "1", "M", "2", "Рюкзак", "так"])
        code = re.search(r"Код доступу:\s+(\d{6})", out)
        check(name, "реєстрація, додавання комірки, розміщення через меню",
              "Клієнта зареєстровано. ID: 1" in out and code is not None)
        out = run(["7", "1", code.group(1) if code else "000000", "так", "9", "4", "1"])
        check(name, "видача через меню після перезапуску програми (дані збереглися)",
              "Речі видано. Квитанцію №1 закрито (Завершене)" in out)
        check(name, "історія квитанції показує розміщення і видачу",
              "Розміщення" in out and "Видача" in out)
        check(name, "немає трасувань помилок", "Traceback" not in out)


def architecture_check() -> None:
    name = "A"
    print("\nПеревірка відокремлення бізнес-логіки від SQLite")
    sql = re.compile(r"\b(SELECT|INSERT INTO|UPDATE \w+ SET|DELETE FROM|CREATE TABLE)\b")
    for file in ("models.py", "pricing.py", "validators.py", "services.py", "main.py"):
        source = (ROOT / file).read_text(encoding="utf-8")
        tree = ast.parse(source)
        imports = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
                   for alias in node.names}
        imports |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        strings = [n.value for n in ast.walk(tree)
                   if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        has_sql = any(sql.search(text) for text in strings)
        check(name, f"{file}: без sqlite3 і без SQL-запитів",
              "sqlite3" not in imports and not has_sql)
    for file in ("models.py", "pricing.py"):
        tree = ast.parse((ROOT / file).read_text(encoding="utf-8"))
        modules = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        check(name, f"{file}: не залежить від database / repositories / services",
              not modules & {"database", "repositories", "services"})


def main() -> int:
    for step in (scenario_1, scenario_2, scenario_3, scenario_4, scenario_5_menu,
                 architecture_check):
        step()
    failed = [r for r in results if not r[2]]
    print(f"\nПеревірок: {len(results)}, успішних: {len(results) - len(failed)}, "
          f"помилок: {len(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
