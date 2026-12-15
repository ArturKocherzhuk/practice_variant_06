"""
Модульні тести класів предметної області (models.py) і стратегій
тарифікації (pricing.py). База даних і меню не використовуються.

    python -m unittest tests.test_models -v
"""

import unittest
from datetime import datetime, timedelta

from models import (
    CANCEL_WINDOW_MINUTES,
    Cell,
    CellSize,
    CellStatus,
    Client,
    DomainError,
    Storage,
    StorageStatus,
    Tariff,
    days_text,
    plural,
)
from pricing import (
    LongTermPricing,
    NoPenaltyPricing,
    StandardPricing,
    get_pricing,
)

T0 = datetime(2026, 12, 1, 10, 0, 0)


def make_storage(planned_days=2, price=40.0, rate=1.5, pricing="standard",
                 status=StorageStatus.ACTIVE):
    """Розміщення, оформлене о T0, з відомим кодом доступу."""
    return Storage(client_id=1, cell_id=1, planned_days=planned_days, price_per_day=price,
                   overdue_rate=rate, access_code="123456", placed_at=T0,
                   status=status, pricing=pricing, id=1)


class TestClient(unittest.TestCase):
    """Клієнт: перевірка ПІБ і телефону (FR-04)."""

    def test_create_valid_client(self):
        client = Client("  Петренко Олена  ", "+380671234567")

        self.assertEqual(client.full_name, "Петренко Олена")
        self.assertEqual(client.phone, "+380671234567")

    def test_empty_name_rejected(self):
        with self.assertRaises(DomainError):
            Client("   ", "+380671234567")

    def test_wrong_phone_format_rejected(self):
        with self.assertRaises(DomainError):
            Client("Петренко Олена", "0671234567")

    def test_failed_update_keeps_old_data(self):
        client = Client("Петренко Олена", "+380671234567")

        with self.assertRaises(DomainError):
            client.update("Коваль Іван", "12345", "")

        self.assertEqual(client.full_name, "Петренко Олена")
        self.assertEqual(client.phone, "+380671234567")


class TestCell(unittest.TestCase):
    """Комірка: стани «Вільна», «Зайнята», «Несправна» (FR-03, BR-01, BR-07)."""

    def setUp(self):
        self.cell = Cell("a-01", "M", id=1)

    def test_initial_state_is_free(self):
        self.assertEqual(self.cell.number, "A-01")
        self.assertIs(self.cell.size, CellSize.M)
        self.assertTrue(self.cell.is_free())

    def test_occupy_free_cell(self):
        self.cell.occupy()

        self.assertIs(self.cell.status, CellStatus.OCCUPIED)
        self.assertFalse(self.cell.can_be_changed())

    def test_occupy_occupied_cell_rejected(self):
        self.cell.occupy()

        with self.assertRaises(DomainError):
            self.cell.occupy()

    def test_release_occupied_cell(self):
        self.cell.occupy()

        self.cell.release()

        self.assertIs(self.cell.status, CellStatus.FREE)

    def test_release_free_cell_rejected(self):
        with self.assertRaises(DomainError):
            self.cell.release()

    def test_broken_and_repaired(self):
        self.cell.mark_broken()
        self.assertIs(self.cell.status, CellStatus.BROKEN)

        self.cell.mark_repaired()
        self.assertIs(self.cell.status, CellStatus.FREE)

    def test_mark_occupied_cell_broken_rejected(self):
        self.cell.occupy()

        with self.assertRaises(DomainError):
            self.cell.mark_broken()

    def test_occupy_broken_cell_rejected(self):
        self.cell.mark_broken()

        with self.assertRaises(DomainError):
            self.cell.occupy()

    def test_unknown_size_rejected(self):
        with self.assertRaises(DomainError):
            Cell("A-02", "XL")


class TestTariff(unittest.TestCase):
    """Тариф: ціна > 0, коефіцієнт ≥ 1, відома стратегія (BR-10)."""

    def test_valid_tariff(self):
        tariff = Tariff("S", 40, 1.5)

        self.assertEqual(tariff.price_per_day, 40.0)
        self.assertIsInstance(tariff.strategy, StandardPricing)

    def test_zero_price_rejected(self):
        with self.assertRaises(DomainError):
            Tariff("S", 0, 1.5)

    def test_rate_below_one_rejected(self):
        with self.assertRaises(DomainError):
            Tariff("S", 40, 0.99)

    def test_unknown_pricing_rejected(self):
        with self.assertRaises(DomainError):
            Tariff("S", 40, 1.5, pricing="vip")

    def test_prepaid_for_planned_days(self):
        self.assertEqual(Tariff("M", 60, 1.5).prepaid(3), 180.0)


class TestStorageDays(unittest.TestCase):
    """Розміщення: підрахунок діб і прострочення (BR-05, BR-11)."""

    def setUp(self):
        self.storage = make_storage(planned_days=2)

    def test_minimum_one_day(self):
        self.assertEqual(self.storage.actual_days(T0 + timedelta(minutes=5)), 1)

    def test_partial_day_counts_as_full(self):
        self.assertEqual(self.storage.actual_days(T0 + timedelta(hours=24, seconds=1)), 2)

    def test_not_overdue_exactly_at_end_of_term(self):
        now = T0 + timedelta(hours=48)

        self.assertEqual(self.storage.overdue_days(now), 0)
        self.assertFalse(self.storage.is_overdue(now))

    def test_overdue_one_second_after_term(self):
        now = T0 + timedelta(hours=48, seconds=1)

        self.assertEqual(self.storage.overdue_days(now), 1)
        self.assertTrue(self.storage.is_overdue(now))

    def test_mark_overdue_before_term_rejected(self):
        with self.assertRaises(DomainError):
            self.storage.mark_overdue(T0 + timedelta(hours=47))

    def test_mark_overdue_after_term(self):
        self.storage.mark_overdue(T0 + timedelta(hours=49))

        self.assertIs(self.storage.status, StorageStatus.OVERDUE)

    def test_planned_days_out_of_range_rejected(self):
        for days in (0, 31):
            with self.subTest(days=days):
                with self.assertRaises(DomainError):
                    make_storage(planned_days=days)


class TestStorageStates(unittest.TestCase):
    """Розміщення: видача, скасування, заборонені переходи (BR-13, states.md)."""

    def setUp(self):
        self.storage = make_storage(planned_days=2)

    def test_generated_code_has_six_digits(self):
        code = Storage.generate_code()

        self.assertEqual(len(code), 6)
        self.assertTrue(code.isdigit())

    def test_check_code(self):
        self.assertTrue(self.storage.check_code(" 123456 "))
        self.assertFalse(self.storage.check_code("000000"))

    def test_complete_active_storage(self):
        returned = T0 + timedelta(hours=5)

        self.storage.complete(returned, 40.0)

        self.assertIs(self.storage.status, StorageStatus.COMPLETED)
        self.assertEqual(self.storage.returned_at, returned)
        self.assertEqual(self.storage.total_price, 40.0)

    def test_complete_twice_rejected(self):
        self.storage.complete(T0 + timedelta(hours=5), 40.0)

        with self.assertRaises(DomainError):
            self.storage.complete(T0 + timedelta(hours=6), 40.0)

    def test_cancel_within_window(self):
        now = T0 + timedelta(minutes=CANCEL_WINDOW_MINUTES)

        self.storage.cancel(now)

        self.assertIs(self.storage.status, StorageStatus.CANCELLED)
        self.assertEqual(self.storage.total_price, 0.0)

    def test_cancel_after_window_rejected(self):
        now = T0 + timedelta(minutes=CANCEL_WINDOW_MINUTES, seconds=1)

        with self.assertRaises(DomainError):
            self.storage.cancel(now)
        self.assertIs(self.storage.status, StorageStatus.ACTIVE)

    def test_cancel_overdue_rejected(self):
        self.storage.mark_overdue(T0 + timedelta(hours=49))

        with self.assertRaises(DomainError):
            self.storage.cancel(T0 + timedelta(hours=49))
        self.assertIs(self.storage.status, StorageStatus.OVERDUE)

    def test_overdue_can_be_completed(self):
        self.storage.mark_overdue(T0 + timedelta(hours=49))

        self.storage.complete(T0 + timedelta(hours=49), 140.0)

        self.assertIs(self.storage.status, StorageStatus.COMPLETED)

    def test_final_states_have_no_transitions(self):
        for status in (StorageStatus.COMPLETED, StorageStatus.CANCELLED):
            for target in StorageStatus:
                with self.subTest(status=status.value, target=target.value):
                    storage = make_storage(status=status)
                    with self.assertRaises(DomainError):
                        storage.change_status(target)

    def test_check_cancel_does_not_change_state(self):
        self.storage.check_cancel(T0 + timedelta(minutes=5))

        self.assertIs(self.storage.status, StorageStatus.ACTIVE)

    def test_check_cancel_rejects_completed_and_late(self):
        late = make_storage()
        completed = make_storage(status=StorageStatus.COMPLETED)

        with self.assertRaises(DomainError):
            late.check_cancel(T0 + timedelta(minutes=16))
        with self.assertRaises(DomainError):
            completed.check_cancel(T0 + timedelta(minutes=1))

    def test_storage_price_standard_with_overdue(self):
        now = T0 + timedelta(hours=49)

        self.assertEqual(self.storage.calculate_price(now), 140.0)


class TestPricingStrategies(unittest.TestCase):
    """Патерн «Стратегія»: три способи розрахунку вартості (BR-05)."""

    def test_standard_without_overdue(self):
        result = StandardPricing().calculate(60, 1.5, planned_days=3, actual_days=1)

        self.assertEqual(result.regular_days, 1)
        self.assertEqual(result.total, 60.0)

    def test_standard_with_overdue(self):
        result = StandardPricing().calculate(40, 1.5, planned_days=2, actual_days=3)

        self.assertEqual(result.regular_amount, 80.0)
        self.assertEqual(result.overdue_amount, 60.0)
        self.assertEqual(result.total, 140.0)

    def test_zero_actual_days_counted_as_one(self):
        result = StandardPricing().calculate(40, 1.5, planned_days=2, actual_days=0)

        self.assertEqual(result.total, 40.0)

    def test_long_term_discount_from_seven_days(self):
        self.assertEqual(LongTermPricing().prepaid(60, 1.5, 7), 357.0)

    def test_long_term_no_discount_below_seven_days(self):
        self.assertEqual(LongTermPricing().prepaid(60, 1.5, 6), 360.0)

    def test_long_term_overdue_not_discounted(self):
        result = LongTermPricing().calculate(90, 1.5, planned_days=7, actual_days=9)

        self.assertAlmostEqual(result.discount, 94.5)
        self.assertEqual(result.overdue_amount, 270.0)
        self.assertEqual(result.total, 805.5)

    def test_no_penalty_ignores_rate(self):
        result = NoPenaltyPricing().calculate(40, 5, planned_days=2, actual_days=4)

        self.assertEqual(result.overdue_amount, 80.0)
        self.assertEqual(result.total, 160.0)

    def test_get_pricing_default_and_unknown(self):
        self.assertIsInstance(get_pricing(None), StandardPricing)
        self.assertIsInstance(get_pricing("long_term"), LongTermPricing)
        with self.assertRaises(ValueError):
            get_pricing("vip")


class TestPlural(unittest.TestCase):
    """Узгодження числівників у повідомленнях (виправлення BUG-04)."""

    def test_days_text(self):
        cases = {1: "1 доба", 2: "2 доби", 4: "4 доби", 5: "5 діб", 11: "11 діб",
                 12: "12 діб", 14: "14 діб", 21: "21 доба", 22: "22 доби", 30: "30 діб"}
        for number, expected in cases.items():
            with self.subTest(number=number):
                self.assertEqual(days_text(number), expected)

    def test_plural_other_words(self):
        self.assertEqual(plural(1, "розміщення", "розміщень", "розміщень"), "1 розміщення")
        self.assertEqual(plural(3, "видача", "видачі", "видач"), "3 видачі")
        self.assertEqual(plural(111, "видача", "видачі", "видач"), "111 видач")


if __name__ == "__main__":
    unittest.main()
