"""
Прогін тест-кейсів TC-01 – TC-29 з docs/test-cases.md з журналом виконання.

Кроки кожного кейсу подаються в програму через стандартне введення в тій самій
послідовності, що й у docs/test-cases.md; кожен крок — окремий запуск
`python main.py` із виходом через пункт 0. Прогін іде на копії програми зі
свіжою демо-базою, робоча база luggage_storage.db не змінюється.

    python tests/run_test_cases.py                 журнал у tests/logs/manual-run-<дата>.log
    python tests/run_test_cases.py <файл журналу>

Фактичний результат і статус кожного кейсу заносяться в docs/manual-test-results.md
після перегляду журналу.
"""
import os, re, shutil, sqlite3, subprocess, sys, tempfile, platform
from datetime import datetime

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    SRC, "tests", "logs", f"manual-run-{datetime.now():%Y-%m-%d}.log")
os.makedirs(os.path.dirname(os.path.abspath(LOG)), exist_ok=True)
ENV = dict(os.environ, PYTHONIOENCODING="utf-8")
work = tempfile.mkdtemp(prefix="tc17_")
for name in os.listdir(SRC):
    if name.endswith(".py"):
        shutil.copy(os.path.join(SRC, name), work)
os.makedirs(os.path.join(work, "tests"))
shutil.copy(os.path.join(SRC, "tests", "manual_tools.py"), os.path.join(work, "tests"))
DB = os.path.join(work, "luggage_storage.db")
out = open(LOG, "w", encoding="utf-8")

def w(text=""):
    out.write(text + "\n")

def clean(text):
    keep = []
    for line in text.splitlines():
        if re.search(r"ГОЛОВНЕ МЕНЮ|^-{10,}$|^ ?\d+\. |^={10,}$|Система управління|Варіант:|Версія:|Програму успішно|Роботу програми|^  \d\. ", line):
            continue
        if line.strip() and line.strip() != "Оберіть пункт меню:":
            keep.append(line)
    return "\n".join(keep)

def app(step, lines):
    data = "\n".join(lines + ["0"]) + "\n"
    res = subprocess.run([sys.executable, "main.py"], cwd=work, input=data, text=True,
                         capture_output=True, encoding="utf-8", env=ENV)
    w(f"--- {step}: python main.py, введення: {lines}")
    w(clean(res.stdout))
    if res.stderr.strip():
        w("STDERR: " + res.stderr.strip())
    w(f"(код завершення: {res.returncode})")

def tool(*args):
    res = subprocess.run([sys.executable, "tests/manual_tools.py", *args], cwd=work, text=True,
                         capture_output=True, encoding="utf-8", env=ENV)
    w(f"--- python tests/manual_tools.py {' '.join(repr(a) if ' ' in a else a for a in args)}")
    w(res.stdout.strip() + (("\nSTDERR: " + res.stderr.strip()) if res.stderr.strip() else ""))

def code(n):
    return sqlite3.connect(DB).execute("SELECT access_code FROM storages WHERE id=?", (n,)).fetchone()[0]

def tc(name):
    w(); w("=" * 70); w(f"{name}   [{datetime.now():%d.%m.%Y %H:%M:%S}]"); w("=" * 70)

w(f"Прогін тест-кейсів, початок {datetime.now():%d.%m.%Y %H:%M:%S}")
w(f"ОС: {platform.system()} {platform.release()}; Python {platform.python_version()}; SQLite {sqlite3.sqlite_version}")
w("Підготовка: нова база + python demo_data.py")
r = subprocess.run([sys.executable, "demo_data.py"], cwd=work, text=True, capture_output=True, encoding="utf-8", env=ENV)
w(r.stdout.strip().replace(DB, "luggage_storage.db"))

tc("TC-01"); app("крок 1-2", ["1", "Іваненко Петро", "067 555-12-34", ""])
tc("TC-02"); app("крок 1-2", ["3", "1", "а-04", "s", "Ряд A, низ"])
tc("TC-03"); app("крок 1-3", ["6", "11", "M", "3", "Валіза зелена", "так"])
tc("TC-04"); tool("code", "13"); app("крок 1-3", ["7", "13", code(13), "так"])
tc("TC-05"); app("крок 1-3", ["2", "5", "КОВАЛЬ", "", ""])
tc("TC-06"); app("крок 1", ["5", "так", "M", "", "", "2"]); app("крок 2", ["6", "11", "M", "7", "", "так"])
tc("TC-07"); app("крок 1", ["7", "14", "000000"]); app("крок 2", ["9", "4", "14"])
tc("TC-08"); app("кроки", ["1", "Петренко Ольга", "+380671234567", ""])
tc("TC-09"); app("кроки 1-4", ["abc", "1", "Іван123", "", "Тест Тестович", "12345", "+380991230000", ""])
tc("TC-10"); app("кроки", ["2", "4", "11", "так"])
tc("TC-11"); app("кроки", ["6", "1", "M", "2", "ні"])
tc("TC-12"); app("крок 1", ["2", "2", "999"]); app("крок 2", ["9", "4", "999"]); app("крок 3", ["7", "999", "123456"])
tc("TC-13"); app("кроки", ["6", "12", "S", "0", "31", "30", "", "ні"])
tc("TC-14"); app("крок 1", ["1", "І", "А" * 101, "Ів", "+380991230001", ""]); app("крок 2", ["9", "5", "14", "Б" * 201, "В" * 200])
tc("TC-15"); app("крок 1", ["5", "так", "S", "0", "10000.01", "0.01", "0.99", "5.01", "5", ""]); app("крок 2", ["5", "так", "S", "40", "1.5", ""])
tc("TC-16"); app("крок 1", ["6", "12", "S", "2", "", "так"]); tool("shift", "15", "47.9"); app("крок 3", ["9", "4", "15"]); tool("shift", "15", "48.1"); app("крок 5", ["9", "4", "15"])
tc("TC-17"); app("крок 1", ["6", "13", "S", "1", "", "так"]); tool("shift", "16", "0.23"); app("крок 3", ["9", "6", "16", "так"])
app("крок 4", ["6", "13", "S", "1", "", "так"]); tool("shift", "17", "0.27"); app("крок 6", ["9", "6", "17"])
tc("TC-18"); tool("shift", "15", "49"); app("крок 2", ["7", "15", code(15), "так"])
tc("TC-19"); tool("shift", "17", "26"); app("крок 2-3", ["9", "6", "17"])
tc("TC-20"); app("крок 1", ["9", "6", "13"]); app("крок 2", ["7", "13", code(13)])
tc("TC-21"); app("крок 1", ["4", "A-03"]); app("крок 2", ["4", "C-03", "так"]); app("крок 3", ["4", "C-03", "так"]); app("крок 4", ["3", "5", "A-03", "так"])
tc("TC-22"); w("(програму закрито пунктом 0 у попередньому кроці; новий запуск)")
app("крок 2", ["2", "2", "11"]); app("крок 3", ["9", "4", "14"])
tc("TC-23")
for q in ["UPDATE tariffs SET price_per_day = 0 WHERE cell_size = 'S'",
          "UPDATE storages SET planned_days = 31 WHERE id = 14",
          "UPDATE storages SET status = 'Втрачене' WHERE id = 14",
          "UPDATE cells SET status = 'Зламана' WHERE number = 'A-04'"]:
    tool("sql", q)
tool("show", "tariffs")
tc("TC-24")
for q in ["INSERT INTO cells(number, size) VALUES ('A-01', 'S')",
          "INSERT INTO clients(full_name, phone, registered_at) VALUES ('Дубль Телефон', '+380671234567', '2026-12-13 10:00:00')",
          "INSERT INTO storages(client_id, cell_id, access_code, placed_at, planned_days, price_per_day, overdue_rate) VALUES (12, 7, '123456', '2026-12-13 10:00:00', 1, 60, 1.5)"]:
    tool("sql", q)
tc("TC-25")
for q in ["DELETE FROM clients WHERE id = 11",
          "DELETE FROM cells WHERE number = 'B-04'",
          "INSERT INTO storages(client_id, cell_id, access_code, placed_at, planned_days, price_per_day, overdue_rate) VALUES (999, 13, '123456', '2026-12-13 10:00:00', 1, 40, 1.5)",
          "SELECT count(*) FROM storages"]:
    tool("sql", q)
tc("TC-26"); app("кроки", ["10", "1"])
tc("TC-27"); today = datetime.now().strftime("%d.%m.%Y")
app("крок 1", ["10", "2", "01.01.2026", today]); app("крок 2", ["10", "2", today, today])
app("крок 3", ["10", "2", "01.01.2025", "31.12.2025"]); app("крок 4", ["10", "2", "10.12.2026", "01.12.2026"])
tc("TC-28"); app("кроки", ["10", "3"])
tc("TC-29"); app("кроки", ["9", "4", "16"])
w(); w(f"Кінець прогону {datetime.now():%d.%m.%Y %H:%M:%S}")
out.close()
shutil.rmtree(work)
