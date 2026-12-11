"""
Бізнес-логіка системи управління камерою схову.

На цьому етапі (день 5) створено каркас сервісів. Кожен метод поки
кидає NotImplementedError: меню перехоплює цей виняток і повідомляє,
що функцію буде реалізовано пізніше.
"""

from __future__ import annotations


class NotImplementedYet(NotImplementedError):
    """Функція передбачена, але ще не реалізована."""

    def __init__(self) -> None:
        super().__init__("Функція буде реалізована пізніше.")


class ClientService:
    """Реєстрація, перегляд, пошук, редагування та видалення клієнтів."""

    def add(self, full_name: str, phone: str, document: str):
        raise NotImplementedYet()

    def list_all(self):
        raise NotImplementedYet()

    def find(self, text: str):
        raise NotImplementedYet()

    def update(self, client):
        raise NotImplementedYet()

    def delete(self, client_id: int):
        raise NotImplementedYet()


class CellService:
    """Облік комірок і зміна їхнього стану."""

    def add(self, number: str, size: str, location: str):
        raise NotImplementedYet()

    def list_all(self):
        raise NotImplementedYet()

    def list_free(self, size: str | None = None):
        raise NotImplementedYet()

    def change_status(self, number: str, status: str):
        raise NotImplementedYet()

    def delete(self, number: str):
        raise NotImplementedYet()


class TariffService:
    """Перегляд і зміна тарифів."""

    def list_all(self):
        raise NotImplementedYet()

    def set_tariff(self, size: str, price_per_day: float, overdue_rate: float):
        raise NotImplementedYet()


class StorageService:
    """Розміщення і видача речей, розрахунок вартості."""

    def place(self, client_id: int, size: str, days: int, description: str):
        raise NotImplementedYet()

    def issue(self, storage_id: int, code: str):
        raise NotImplementedYet()

    def list(self, client_id: int | None = None, status: str | None = None):
        raise NotImplementedYet()


class ReportService:
    """Звіти: заповненість, виручка, прострочені розміщення."""

    def occupancy(self):
        raise NotImplementedYet()

    def revenue(self, date_from, date_to):
        raise NotImplementedYet()

    def overdue(self):
        raise NotImplementedYet()
