"""
Патерн «Стратегія» (Strategy) для розрахунку вартості зберігання.

Задача: камера схову має кілька правил тарифікації (стандартне, довгострокове
зі знижкою, без штрафу за прострочення). Раніше формула вартості була
записана в трьох місцях (models.calculate_price, StorageService.check_issue,
ConsoleApp.place_items), і нове правило довелося б додавати через if/elif
у кожному з них.

Учасники патерна:
  * PricingStrategy  — Strategy: спільний інтерфейс розрахунку;
  * StandardPricing, LongTermPricing, NoPenaltyPricing — ConcreteStrategy;
  * Tariff, Storage (models.py) — Context: зберігають ключ стратегії і
    делегують їй розрахунок, не знаючи формули;
  * StorageService, ConsoleApp — Client: обирають стратегію для тарифу.

Детальний опис: docs/design-pattern.md.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

MIN_DAYS = 1


@dataclass(frozen=True)
class PriceBreakdown:
    """Результат розрахунку: з чого складається сума."""

    regular_days: int
    overdue_days: int
    regular_amount: float
    overdue_amount: float
    discount: float = 0.0

    @property
    def total(self) -> float:
        return round(self.regular_amount + self.overdue_amount - self.discount, 2)


class PricingStrategy(ABC):
    """Strategy: як рахувати вартість зберігання за ціною, коефіцієнтом і добами."""

    key: str = ""
    title: str = ""
    description: str = ""

    def calculate(self, price_per_day: float, overdue_rate: float,
                  planned_days: int, actual_days: int) -> PriceBreakdown:
        """
        Шаблон розрахунку, спільний для всіх стратегій: неповна доба вже
        округлена вгору, мінімум 1 доба; доби ділимо на оплачені й прострочені.
        Самі суми рахують методи конкретної стратегії.
        """
        actual_days = max(MIN_DAYS, actual_days)
        regular_days = min(actual_days, planned_days)
        overdue_days = max(0, actual_days - planned_days)
        regular = round(price_per_day * regular_days, 2)
        overdue = round(self.overdue_amount(price_per_day, overdue_rate, overdue_days), 2)
        discount = round(self.discount(regular, planned_days), 2)
        return PriceBreakdown(regular_days, overdue_days, regular, overdue, discount)

    def prepaid(self, price_per_day: float, overdue_rate: float, planned_days: int) -> float:
        """Сума, яку клієнт сплачує за оплачений термін під час розміщення."""
        return self.calculate(price_per_day, overdue_rate, planned_days, planned_days).total

    @abstractmethod
    def overdue_amount(self, price_per_day: float, overdue_rate: float,
                       overdue_days: int) -> float:
        """Доплата за доби понад оплачений термін."""

    def discount(self, regular_amount: float, planned_days: int) -> float:
        """Знижка на оплачену частину (за замовчуванням відсутня)."""
        return 0.0

    def __str__(self) -> str:
        return self.title


class StandardPricing(PricingStrategy):
    """Стандартний тариф: прострочені доби коштують ціна × коефіцієнт (BR-05)."""

    key = "standard"
    title = "Стандартний"
    description = "доба прострочення = ціна × коефіцієнт"

    def overdue_amount(self, price_per_day: float, overdue_rate: float,
                       overdue_days: int) -> float:
        return price_per_day * overdue_rate * overdue_days


class LongTermPricing(StandardPricing):
    """Довгостроковий тариф: знижка 15 % на оплачену частину, якщо оплачено ≥ 7 діб."""

    key = "long_term"
    title = "Довгостроковий"
    description = "−15 % на оплачені доби, якщо оплачено від 7 діб; прострочення як у стандартному"
    MIN_PAID_DAYS = 7
    DISCOUNT_RATE = 0.15

    def discount(self, regular_amount: float, planned_days: int) -> float:
        if planned_days >= self.MIN_PAID_DAYS:
            return regular_amount * self.DISCOUNT_RATE
        return 0.0


class NoPenaltyPricing(PricingStrategy):
    """Без штрафу: прострочені доби коштують як звичайні (коефіцієнт не застосовується)."""

    key = "no_penalty"
    title = "Без штрафу"
    description = "доба прострочення = звичайна ціна (коефіцієнт не діє)"

    def overdue_amount(self, price_per_day: float, overdue_rate: float,
                       overdue_days: int) -> float:
        return price_per_day * overdue_days


# Реєстр стратегій: ключ зберігається в БД (tariffs.pricing, storages.pricing).
PRICING_STRATEGIES: dict[str, PricingStrategy] = {
    strategy.key: strategy
    for strategy in (StandardPricing(), LongTermPricing(), NoPenaltyPricing())
}
DEFAULT_PRICING = StandardPricing.key


def get_pricing(key: str | None) -> PricingStrategy:
    """Повертає стратегію за ключем; невідомий ключ — помилка."""
    key = key or DEFAULT_PRICING
    if key not in PRICING_STRATEGIES:
        allowed = ", ".join(PRICING_STRATEGIES)
        raise ValueError(f"Невідомий тип тарифікації «{key}». Допустимі: {allowed}.")
    return PRICING_STRATEGIES[key]
