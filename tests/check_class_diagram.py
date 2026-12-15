"""
Перевірка відповідності UML Class Diagram (docs/class-diagram.dot) коду.

Для кожного класу з діаграми порівнює методи й властивості, перелічені на
діаграмі, з тими, що визначені в коді (models, services, repositories,
database, pricing). Також перелічує класи коду, яких немає на діаграмі.

    python tests/check_class_diagram.py

Код завершення 0 — розбіжностей у методах немає.
"""

from __future__ import annotations

import importlib
import inspect
import re
import sys
from enum import Enum
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

MODULES = ("models", "services", "repositories", "database", "pricing")
# Класи, які свідомо показано на інших діаграмах або описано текстом
SHOWN_ELSEWHERE = {
    "StandardPricing": "pattern-diagram.png",
    "LongTermPricing": "pattern-diagram.png",
    "NoPenaltyPricing": "pattern-diagram.png",
    "PriceBreakdown": "pattern-diagram.png",
    "DomainError": "виняток, docs/validation.md",
    "DatabaseError": "виняток, docs/validation.md",
    "NoFreeCellError": "виняток, docs/business-process.md",
    "Repository": "базовий клас репозиторіїв (лише поле db)",
}


def code_classes() -> dict[str, type]:
    found = {}
    for name in MODULES:
        module = importlib.import_module(name)
        for cls_name, obj in vars(module).items():
            if inspect.isclass(obj) and obj.__module__ == module.__name__:
                found[cls_name] = obj
    return found


def code_members(cls: type) -> set[str]:
    if issubclass(cls, Enum):
        return set()
    members = set()
    for name, value in vars(cls).items():
        if name.startswith("__") and name != "__str__":
            continue
        if isinstance(value, (property, staticmethod, classmethod)) or inspect.isfunction(value):
            members.add(name)
    return members


def main() -> int:
    dot = (ROOT / "docs" / "class-diagram.dot").read_text(encoding="utf-8")
    classes = code_classes()
    shown: set[str] = set()
    problems = 0
    for node, body in re.findall(r"\n\s*(\w+) \[label=<(.*?)>\];", dot, re.S):
        for part in re.split(r"<B>(?:<I>)?(\w+)(?:</I>)?</B>", body)[1::2]:
            shown.add(part)
        text = re.sub(r"<[^>]+>", "\n", body)
        listed = set(re.findall(r"[+\-] (\w+)\(", text)) | set(re.findall(r"/ (\w+)\(", text))
        listed |= set(re.findall(r"\+ (\w+): [^\n]*«property»", text))
        names = re.findall(r"<B>(?:<I>)?(\w+)(?:</I>)?</B>", body)
        if len(names) != 1 or names[0] not in classes or names[0] == "PricingStrategy":
            continue
        cls = classes[names[0]]
        members = code_members(cls)
        missing, extra = sorted(members - listed), sorted(listed - members)
        status = "OK" if not (missing or extra) else "РОЗБІЖНІСТЬ"
        if missing or extra:
            problems += 1
        print(f"{names[0]:<22} {status}" + (f"  немає на діаграмі: {missing}" if missing else "")
              + (f"  немає в коді: {extra}" if extra else ""))
    for name in sorted(set(classes) - shown):
        note = SHOWN_ELSEWHERE.get(name)
        if note is None:
            problems += 1
        print(f"{name:<22} {'—' if note else 'НЕМАЄ НА ДІАГРАМІ'}  {note or ''}")
    print(f"\nРозбіжностей: {problems}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
