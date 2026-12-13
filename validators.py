"""
Перевірка (валідація) введених даних.

Кожна функція приймає значення від користувача, очищає його (прибирає зайві
пробіли, нормалізує телефон, номер комірки) і повертає готове значення або
кидає ValidationError з поясненням, що саме не так і яке значення допустиме.

Функції використовуються двічі:
  * у консольному меню (main.py) — щоб одразу повторно запитати поле;
  * у сервісах (services.py) — щоб некоректні дані не потрапили в БД,
    навіть якщо сервіс викликали не з меню (наприклад, з тестів).
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime

from models import MAX_DAYS, MIN_DAYS, DomainError

MAX_SQLITE_INTEGER = 2 ** 63 - 1

NAME_MIN, NAME_MAX = 2, 100
DOCUMENT_MAX = 50
LOCATION_MAX = 50
DESCRIPTION_MAX = 200
PRICE_MAX = 10_000.0
RATE_MIN, RATE_MAX = 1.0, 5.0

NAME_PATTERN = re.compile(r"^[A-Za-zА-ЯЁЄІЇҐа-яёєіїґ'’ʼ\-. ]+$")
PHONE_PATTERN = re.compile(r"^\+380\d{9}$")
CELL_NUMBER_PATTERN = re.compile(r"^[A-Z]{1,2}-\d{1,3}$")
ACCESS_CODE_PATTERN = re.compile(r"^\d{6}$")
CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

# Кириличні літери, схожі на латинські: «А-01», набране в українській розкладці.
CYRILLIC_TO_LATIN = str.maketrans("АВСЕНІКМОРТХ", "ABCEHIKMOPTX")


class ValidationError(DomainError):
    """Некоректне значення поля введення."""


# --------------------------------------------------------------------------
# Текстові поля
# --------------------------------------------------------------------------

def clean_text(value: str, field: str, max_length: int, required: bool = False) -> str:
    """Прибирає зайві пробіли, перевіряє обов'язковість, довжину і керівні символи."""
    if value is None:
        value = ""
    if CONTROL_CHARS.search(value):
        raise ValidationError(f"Поле «{field}» містить недопустимі службові символи.")
    text = " ".join(value.split())
    if required and not text:
        raise ValidationError(f"Поле «{field}» не може бути порожнім.")
    if len(text) > max_length:
        raise ValidationError(
            f"Поле «{field}» задовге: {len(text)} символів, максимум {max_length}.")
    return text


def validate_full_name(value: str) -> str:
    """ПІБ: 2–100 символів, лише літери, пробіл, апостроф, дефіс, крапка."""
    text = clean_text(value, "ПІБ", NAME_MAX, required=True)
    if len(text) < NAME_MIN:
        raise ValidationError(f"ПІБ має містити щонайменше {NAME_MIN} символи.")
    if not NAME_PATTERN.match(text) or not any(ch.isalpha() for ch in text):
        raise ValidationError(
            "ПІБ може містити лише літери, пробіли, апостроф, дефіс і крапку.")
    return text


def normalize_phone(value: str) -> str:
    """
    Телефон у форматі +380XXXXXXXXX. Пробіли, дефіси й дужки прибираються;
    номер, введений як 0XXXXXXXXX або 380XXXXXXXXX, доповнюється до +380.
    """
    text = clean_text(value, "Телефон", 30, required=True)
    digits = re.sub(r"[\s\-()]", "", text)
    if re.fullmatch(r"0\d{9}", digits):
        digits = "+38" + digits
    elif re.fullmatch(r"380\d{9}", digits):
        digits = "+" + digits
    if not PHONE_PATTERN.match(digits):
        raise ValidationError(
            "Телефон має бути у форматі +380XXXXXXXXX (наприклад, +380671234567).")
    return digits


def validate_document(value: str) -> str:
    """Документ (необов'язково): до 50 символів, літери, цифри, пробіл, № і дефіс."""
    text = clean_text(value, "Документ", DOCUMENT_MAX)
    if text and not re.fullmatch(r"[0-9A-Za-zА-ЯЁЄІЇҐа-яёєіїґ'’ʼ№\-. ]+", text):
        raise ValidationError("Документ може містити лише літери, цифри, пробіл, № і дефіс.")
    return text


def validate_cell_number(value: str) -> str:
    """Номер комірки: 1–2 латинські літери, дефіс, 1–3 цифри (A-01, BC-105)."""
    text = clean_text(value, "Номер комірки", 10, required=True)
    text = text.upper().replace(" ", "").translate(CYRILLIC_TO_LATIN)
    if not CELL_NUMBER_PATTERN.match(text):
        raise ValidationError(
            "Номер комірки має вигляд «літера-цифри», наприклад A-01 або BC-105.")
    return text


def validate_size(value: str) -> str:
    """Розмір комірки: S, M або L (кирилична «М» теж приймається)."""
    text = clean_text(value, "Розмір", 1, required=True).upper().translate(CYRILLIC_TO_LATIN)
    if text not in ("S", "M", "L"):
        raise ValidationError("Розмір комірки має бути S, M або L.")
    return text


def validate_location(value: str) -> str:
    return clean_text(value, "Розташування", LOCATION_MAX)


def validate_description(value: str) -> str:
    return clean_text(value, "Опис речей", DESCRIPTION_MAX)


def validate_access_code(value: str) -> str:
    """Код доступу: рівно 6 цифр."""
    text = clean_text(value, "Код доступу", 20, required=True).replace(" ", "")
    if not ACCESS_CODE_PATTERN.match(text):
        raise ValidationError("Код доступу складається з 6 цифр.")
    return text


def validate_search_text(value: str) -> str:
    """Текст для пошуку: необов'язковий, до 50 символів."""
    return clean_text(value, "Текст пошуку", 50)


def parse_date(value: str, field: str = "Дата") -> date:
    """Дата у форматі ДД.ММ.РРРР (або РРРР-ММ-ДД)."""
    text = clean_text(value, field, 10, required=True)
    for fmt in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValidationError(f"Поле «{field}»: введіть існуючу дату у форматі ДД.ММ.РРРР.")


# --------------------------------------------------------------------------
# Числові поля
# --------------------------------------------------------------------------

def parse_int(value: str, field: str, minimum: int | None = None,
              maximum: int | None = None) -> int:
    """Ціле число в межах [minimum; maximum]."""
    text = clean_text(str(value), field, 30, required=True).replace(" ", "")
    if not re.fullmatch(r"[+-]?\d+", text):
        raise ValidationError(f"Поле «{field}»: введіть ціле число.")
    number = int(text)
    if minimum is not None and number < minimum or maximum is not None and number > maximum:
        if maximum is None:
            raise ValidationError(f"Поле «{field}»: число має бути не меншим за {minimum}.")
        raise ValidationError(f"Поле «{field}»: число має бути від {minimum} до {maximum}.")
    return number


def validate_id(value: str | int, field: str = "ID") -> int:
    """Ідентифікатор запису: ціле число від 1 до максимального INTEGER у SQLite."""
    return parse_int(str(value), field, 1, MAX_SQLITE_INTEGER)


def validate_days(value: str | int) -> int:
    return parse_int(str(value), "Кількість діб", MIN_DAYS, MAX_DAYS)


def parse_float(value: str | float, field: str) -> float:
    """Дійсне число; кома замінюється на крапку; nan і inf не приймаються."""
    text = clean_text(str(value), field, 30, required=True).replace(" ", "").replace(",", ".")
    try:
        number = float(text)
    except ValueError:
        raise ValidationError(f"Поле «{field}»: введіть число, наприклад 55 або 55.5.") from None
    if not math.isfinite(number):
        raise ValidationError(f"Поле «{field}»: значення має бути звичайним числом.")
    return number


def validate_price(value: str | float) -> float:
    price = parse_float(value, "Ціна за добу")
    if not 0 < price <= PRICE_MAX:
        raise ValidationError(f"Ціна за добу має бути більшою за 0 і не більшою за {PRICE_MAX:g} грн.")
    return round(price, 2)


def validate_rate(value: str | float) -> float:
    rate = parse_float(value, "Коефіцієнт прострочення")
    if not RATE_MIN <= rate <= RATE_MAX:
        raise ValidationError(f"Коефіцієнт прострочення має бути від {RATE_MIN:g} до {RATE_MAX:g}.")
    return round(rate, 2)
