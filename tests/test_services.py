"""
Тести бізнес-логіки (services.py): реєстрація клієнтів, комірки, тарифи,
розміщення, видача, скасування, прострочення та історія операцій.

Сервіси працюють з окремою базою SQLite в оперативній пам'яті (":memory:"),
яка створюється заново перед кожним тестом; робоча база не змінюється.
Час передається явно (параметр now), тому результати не залежать від того,
коли запускаються тести.

    python -m unittest tests.test_services -v
"""

import unittest
from datetime import date, datetime, timedelta

from database import Database
from models import CellStatus, DomainError, OperationType, StorageStatus
from services import (
    CellService,
    ClientService,
    HistoryService,
    NoFreeCellError,
    ReportService,
    StorageService,
    TariffService,
)

T0 = datetime(2026, 12, 1, 10, 0, 0)


class ServiceTestCase(unittest.TestCase):
    """Спільна підготовка: нова БД у пам'яті і набір сервісів, як у ConsoleApp."""

    def setUp(self):
        self.db = Database(":memory:")
        self.db.connect()
        self.db.init_schema()
        self.clients = ClientService(self.db)
        self.cells = CellService(self.db)
        self.tariffs = TariffService(self.db)
        self.history = HistoryService(self.db)
        self.storages = StorageService(self.db, self.cells, self.tariffs, self.history)

    def tearDown(self):
        self.db.close()

    def place_m(self, days=2, now=T0):
        """Клієнт + комірка M + розміщення; повертає (клієнт, розміщення)."""
        client = self.clients.add("Петренко Олена", "0671234567", "")
        self.cells.add("B-01", "M", "")
        return client, self.storages.place(client.id, "M", days, "Валіза", now=now)


class TestClientService(ServiceTestCase):
    """Клієнти: FR-04, FR-05, BR-08, BR-09."""

    def test_add_client_normalizes_phone(self):
        client = self.clients.add("Петренко Олена", "067 123-45-67", "")

        self.assertEqual(client.id, 1)
        self.assertEqual(self.clients.get(1).phone, "+380671234567")

    def test_duplicate_phone_rejected(self):
        self.clients.add("Петренко Олена", "+380671234567", "")

        with self.assertRaises(DomainError):
            self.clients.add("Петренко Ольга", "067 123 45 67", "")
        self.assertEqual(len(self.clients.list_all()), 1)

    def test_get_nonexistent_client(self):
        with self.assertRaises(DomainError):
            self.clients.get(999)

    def test_find_case_insensitive_cyrillic(self):
        self.clients.add("Коваль Іван", "+380501112233", "")
        self.clients.add("Ковальчук Дмитро", "+380501234999", "")
        self.clients.add("Петренко Олена", "+380671234567", "")

        found = self.clients.find("КОВАЛЬ")

        self.assertEqual([c.full_name for c in found], ["Коваль Іван", "Ковальчук Дмитро"])

    def test_delete_client_without_storages(self):
        client = self.clients.add("Петренко Олена", "+380671234567", "")

        self.clients.delete(client.id)

        self.assertEqual(self.clients.list_all(), [])

    def test_delete_client_with_open_storage_rejected(self):
        client, _ = self.place_m()

        with self.assertRaises(DomainError):
            self.clients.delete(client.id)
        self.assertIsNotNone(self.clients.get(client.id))


class TestCellAndTariffService(ServiceTestCase):
    """Комірки і тарифи: FR-01, FR-03, FR-06, BR-07, BR-09, BR-10."""

    def test_add_cell_normalizes_number(self):
        cell = self.cells.add("а-04", "s", "Ряд A")

        self.assertEqual(cell.number, "A-04")
        self.assertIs(self.cells.get_by_number("A-04").status, CellStatus.FREE)

    def test_duplicate_cell_number_rejected(self):
        self.cells.add("A-01", "S", "")

        with self.assertRaises(DomainError):
            self.cells.add("a-01", "M", "")

    def test_mark_free_cell_broken_and_back(self):
        self.cells.add("A-01", "S", "")

        self.cells.change_status("A-01", "Несправна")
        self.assertIs(self.cells.get_by_number("A-01").status, CellStatus.BROKEN)
        self.cells.change_status("A-01", "Вільна")
        self.assertIs(self.cells.get_by_number("A-01").status, CellStatus.FREE)

    def test_occupied_cell_cannot_change_or_be_deleted(self):
        self.place_m()

        with self.assertRaises(DomainError):
            self.cells.change_status("B-01", "Несправна")
        with self.assertRaises(DomainError):
            self.cells.delete("B-01")

    def test_set_tariff(self):
        tariff = self.tariffs.set_tariff("M", 70, 2, "no_penalty")

        self.assertEqual(self.tariffs.get("M").price_per_day, 70.0)
        self.assertEqual(tariff.pricing, "no_penalty")

    def test_set_invalid_tariff_rejected(self):
        for price, rate in ((0, 1.5), (60, 0.5)):
            with self.subTest(price=price, rate=rate):
                with self.assertRaises(DomainError):
                    self.tariffs.set_tariff("M", price, rate)
        self.assertEqual(self.tariffs.get("M").price_per_day, 60.0)


class TestPlacement(ServiceTestCase):
    """Розміщення речей: FR-07, FR-08, BR-01, BR-03, BR-12, BR-14."""

    def test_place_occupies_cell_and_logs_operation(self):
        _, storage = self.place_m(days=3)

        self.assertEqual(storage.id, 1)
        self.assertIs(storage.status, StorageStatus.ACTIVE)
        self.assertIs(self.cells.get_by_number("B-01").status, CellStatus.OCCUPIED)
        operations = self.history.list(storage.id)
        self.assertEqual([op.operation for op in operations], [OperationType.PLACE])
        self.assertEqual(operations[0].amount, 180.0)

    def test_quote_does_not_change_database(self):
        client = self.clients.add("Петренко Олена", "+380671234567", "")
        self.cells.add("B-01", "M", "")

        quote = self.storages.quote(client.id, "M", 7)

        self.assertEqual(quote.cell.number, "B-01")
        self.assertEqual(quote.amount, 420.0)
        self.assertTrue(self.cells.get_by_number("B-01").is_free())
        self.assertEqual(self.storages.list(), [])

    def test_no_free_cell_offers_larger_size(self):
        client = self.clients.add("Петренко Олена", "+380671234567", "")
        self.cells.add("C-01", "L", "")

        with self.assertRaises(NoFreeCellError) as context:
            self.storages.quote(client.id, "M", 2)
        self.assertEqual(context.exception.alternatives, ["L"])

    def test_broken_cell_not_used(self):
        client = self.clients.add("Петренко Олена", "+380671234567", "")
        self.cells.add("B-01", "M", "")
        self.cells.change_status("B-01", "Несправна")

        with self.assertRaises(NoFreeCellError):
            self.storages.place(client.id, "M", 1, "", now=T0)

    def test_tariff_change_does_not_affect_existing_storage(self):
        _, storage = self.place_m(days=2)

        self.tariffs.set_tariff("M", 100, 3)

        saved = self.storages.get(storage.id)
        self.assertEqual(saved.price_per_day, 60.0)
        self.assertEqual(saved.overdue_rate, 1.5)


class TestIssue(ServiceTestCase):
    """Видача речей: FR-09, BR-04, BR-05, BR-11."""

    def test_issue_charges_actual_days(self):
        _, storage = self.place_m(days=3)

        issued = self.storages.issue(storage.id, storage.access_code, T0 + timedelta(hours=5))

        self.assertIs(issued.status, StorageStatus.COMPLETED)
        self.assertEqual(issued.total_price, 60.0)
        self.assertTrue(self.cells.get_by_number("B-01").is_free())

    def test_issue_overdue_with_surcharge(self):
        _, storage = self.place_m(days=2)
        now = T0 + timedelta(hours=49)

        quote = self.storages.check_issue(storage.id, storage.access_code, now)
        issued = self.storages.issue(storage.id, storage.access_code, now)

        self.assertEqual(quote.overdue_days, 1)
        self.assertEqual(issued.total_price, 210.0)   # 2 × 60 + 1 × 60 × 1.5

    def test_wrong_code_rejected_and_logged(self):
        _, storage = self.place_m()
        wrong = "000000" if storage.access_code != "000000" else "111111"

        with self.assertRaises(DomainError):
            self.storages.issue(storage.id, wrong, T0 + timedelta(hours=1))

        self.assertIs(self.storages.get(storage.id).status, StorageStatus.ACTIVE)
        last = self.history.list(storage.id)[-1]
        self.assertIs(last.operation, OperationType.REJECTED)

    def test_issue_twice_rejected(self):
        _, storage = self.place_m()
        self.storages.issue(storage.id, storage.access_code, T0 + timedelta(hours=1))

        with self.assertRaises(DomainError):
            self.storages.issue(storage.id, storage.access_code, T0 + timedelta(hours=2))
        self.assertEqual(self.storages.get(storage.id).total_price, 60.0)

    def test_unknown_receipt_rejected(self):
        with self.assertRaises(DomainError):
            self.storages.issue(999, "123456", T0)


class TestCancelAndOverdue(ServiceTestCase):
    """Скасування (BR-13) і автоматичне прострочення (BR-11)."""

    def test_cancel_within_15_minutes(self):
        _, storage = self.place_m()

        self.storages.cancel(storage.id, T0 + timedelta(minutes=15))

        saved = self.storages.get(storage.id)
        self.assertIs(saved.status, StorageStatus.CANCELLED)
        self.assertEqual(saved.total_price, 0.0)
        self.assertTrue(self.cells.get_by_number("B-01").is_free())

    def test_cancel_after_15_minutes_rejected(self):
        _, storage = self.place_m()

        with self.assertRaises(DomainError):
            self.storages.cancel(storage.id, T0 + timedelta(minutes=16))
        self.assertIs(self.storages.get(storage.id).status, StorageStatus.ACTIVE)
        self.assertFalse(self.cells.get_by_number("B-01").is_free())

    def test_cancel_completed_rejected(self):
        _, storage = self.place_m()
        self.storages.issue(storage.id, storage.access_code, T0 + timedelta(minutes=5))

        with self.assertRaises(DomainError):
            self.storages.cancel(storage.id, T0 + timedelta(minutes=6))
        self.assertIs(self.storages.get(storage.id).status, StorageStatus.COMPLETED)

    def test_issue_cancelled_rejected(self):
        _, storage = self.place_m()
        self.storages.cancel(storage.id, T0 + timedelta(minutes=1))

        with self.assertRaises(DomainError):
            self.storages.issue(storage.id, storage.access_code, T0 + timedelta(minutes=2))

    def test_refresh_overdue_boundary(self):
        _, storage = self.place_m(days=2)

        self.assertEqual(self.storages.refresh_overdue(T0 + timedelta(hours=48)), 0)
        self.assertEqual(self.storages.refresh_overdue(T0 + timedelta(hours=48, seconds=1)), 1)

        self.assertIs(self.storages.get(storage.id).status, StorageStatus.OVERDUE)
        self.assertIs(self.history.list(storage.id)[-1].operation, OperationType.OVERDUE)

    def test_cancel_overdue_rejected(self):
        _, storage = self.place_m(days=1)

        with self.assertRaises(DomainError):
            self.storages.cancel(storage.id, T0 + timedelta(hours=26))
        self.assertIs(self.storages.get(storage.id).status, StorageStatus.OVERDUE)

    def test_check_cancel_before_confirmation(self):
        _, storage = self.place_m()

        checked = self.storages.check_cancel(storage.id, T0 + timedelta(minutes=5))

        self.assertEqual(checked.id, storage.id)
        self.assertIs(self.storages.get(storage.id).status, StorageStatus.ACTIVE)
        self.assertFalse(self.cells.get_by_number("B-01").is_free())

    def test_check_cancel_rejects_completed(self):
        _, storage = self.place_m()
        self.storages.issue(storage.id, storage.access_code, T0 + timedelta(minutes=5))

        with self.assertRaises(DomainError):
            self.storages.check_cancel(storage.id, T0 + timedelta(minutes=6))

    def test_history_of_full_cycle(self):
        _, storage = self.place_m(days=1)
        self.storages.refresh_overdue(T0 + timedelta(hours=26))
        self.storages.issue(storage.id, storage.access_code, T0 + timedelta(hours=27))

        operations = [op.operation for op in self.history.list(storage.id)]

        self.assertEqual(operations, [OperationType.PLACE, OperationType.OVERDUE,
                                      OperationType.ISSUE])


class TestReports(ServiceTestCase):
    """Звіти (FR-12, US-08): заповненість, виручка, прострочені розміщення."""

    def setUp(self):
        super().setUp()
        self.reports = ReportService(self.db)
        self.anna = self.clients.add("Петренко Олена", "+380671234567", "")
        self.ivan = self.clients.add("Коваль Іван", "+380501112233", "")
        for number, size in (("A-01", "S"), ("A-02", "S"), ("B-01", "M"), ("C-01", "L")):
            self.cells.add(number, size, "")
        self.cells.change_status("A-02", "Несправна")

    def test_occupancy_by_size(self):
        self.storages.place(self.anna.id, "S", 1, "", now=T0)

        rows = {row.size: row for row in self.reports.occupancy()}

        self.assertEqual((rows["S"].free, rows["S"].occupied, rows["S"].broken), (0, 1, 1))
        self.assertEqual((rows["M"].free, rows["M"].occupied), (1, 0))
        self.assertEqual(rows["S"].occupied_percent, 100.0)
        self.assertEqual(rows["M"].occupied_percent, 0.0)

    def test_revenue_counts_only_completed_in_period(self):
        first = self.storages.place(self.anna.id, "M", 2, "", now=T0)
        second = self.storages.place(self.ivan.id, "L", 1, "", now=T0)
        cancelled = self.storages.place(self.anna.id, "S", 1, "", now=T0)
        self.storages.cancel(cancelled.id, T0 + timedelta(minutes=1))
        self.storages.issue(first.id, first.access_code, T0 + timedelta(hours=5))   # 01.12
        self.storages.issue(second.id, second.access_code, T0 + timedelta(days=2))  # 03.12

        december_1 = self.reports.revenue(date(2026, 12, 1), date(2026, 12, 1))
        both_days = self.reports.revenue(date(2026, 12, 1), date(2026, 12, 3))

        self.assertEqual((december_1.count, december_1.total), (1, 60.0))
        self.assertEqual(both_days.by_size, {"M": (1, 60.0), "L": (1, 225.0)})
        self.assertEqual(both_days.total, 285.0)

    def test_revenue_empty_period(self):
        report = self.reports.revenue(date(2026, 11, 1), date(2026, 11, 30))

        self.assertEqual((report.count, report.total), (0, 0.0))

    def test_revenue_wrong_period_rejected(self):
        with self.assertRaises(DomainError):
            self.reports.revenue(date(2026, 12, 10), date(2026, 12, 1))

    def test_overdue_sorted_by_largest(self):
        short = self.storages.place(self.anna.id, "S", 2, "", now=T0)
        long = self.storages.place(self.ivan.id, "M", 1, "", now=T0)
        self.storages.place(self.anna.id, "L", 10, "", now=T0)        # ще не прострочене

        rows = self.reports.overdue(T0 + timedelta(days=3, hours=1))

        self.assertEqual([r.storage.id for r in rows], [long.id, short.id])
        self.assertEqual([r.overdue_days for r in rows], [3, 2])
        self.assertEqual(rows[0].amount_due, 330.0)      # 60 + 3 × 90
        self.assertEqual(rows[0].client_name, "Коваль Іван")

    def test_completed_not_in_overdue_report(self):
        storage = self.storages.place(self.anna.id, "S", 1, "", now=T0)
        self.storages.issue(storage.id, storage.access_code, T0 + timedelta(days=3))

        self.assertEqual(self.reports.overdue(T0 + timedelta(days=5)), [])


if __name__ == "__main__":
    unittest.main()
