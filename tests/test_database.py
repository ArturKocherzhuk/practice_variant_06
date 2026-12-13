"""
Тести роботи з SQLite (database.py, repositories.py): CRUD-операції,
обмеження бази даних, транзакції та збереження даних після повторного
відкриття файла бази.

Кожен тест працює з власною базою: у пам'яті (":memory:") або в тимчасовому
файлі, який видаляється після тесту. Робоча база luggage_storage.db не
використовується.

    python -m unittest tests.test_database -v
"""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from database import Database, DatabaseError, like_pattern
from models import Cell, CellStatus, Client, Storage, StorageStatus
from repositories import (
    CellRepository,
    ClientRepository,
    StorageRepository,
    TariffRepository,
)

T0 = datetime(2026, 12, 1, 10, 0, 0)


def open_database(path=":memory:"):
    """Відкриває БД і створює структуру таблиць та стандартні тарифи."""
    db = Database(path)
    db.connect()
    db.init_schema()
    return db


class DatabaseTestCase(unittest.TestCase):
    """Нова БД у пам'яті перед кожним тестом, закриття після нього."""

    def setUp(self):
        self.db = open_database()
        self.clients = ClientRepository(self.db)
        self.cells = CellRepository(self.db)
        self.storages = StorageRepository(self.db)

    def tearDown(self):
        self.db.close()

    def add_client(self, phone="+380671234567", name="Петренко Олена"):
        return self.clients.add(Client(name, phone))

    def add_storage(self, client_id, cell_id, status=StorageStatus.ACTIVE):
        storage = Storage(client_id, cell_id, 2, 60, 1.5, access_code="123456",
                          placed_at=T0, status=status)
        return self.storages.add(storage)


class TestSchema(DatabaseTestCase):
    """Створення структури бази даних."""

    def test_tables_created(self):
        rows = self.db.fetch_all("SELECT name FROM sqlite_master WHERE type = 'table'")
        names = {row["name"] for row in rows}

        for table in ("clients", "cells", "tariffs", "storages", "operations"):
            with self.subTest(table=table):
                self.assertIn(table, names)

    def test_default_tariffs(self):
        tariffs = TariffRepository(self.db).list_all()

        self.assertEqual([(t.cell_size.value, t.price_per_day) for t in tariffs],
                         [("S", 40.0), ("M", 60.0), ("L", 90.0)])

    def test_init_schema_twice_keeps_data(self):
        client_id = self.add_client()

        self.db.init_schema()

        self.assertIsNotNone(self.clients.get(client_id))
        self.assertEqual(len(TariffRepository(self.db).list_all()), 3)


class TestClientCrud(DatabaseTestCase):
    """CRUD клієнтів (SQL INSERT, SELECT, UPDATE, DELETE)."""

    def test_add_client(self):
        client_id = self.add_client()

        self.assertGreater(client_id, 0)

    def test_get_client(self):
        client_id = self.add_client()

        client = self.clients.get(client_id)

        self.assertIsNotNone(client)
        self.assertEqual(client.full_name, "Петренко Олена")
        self.assertEqual(client.phone, "+380671234567")

    def test_get_nonexistent_client(self):
        self.assertIsNone(self.clients.get(999))

    def test_update_client(self):
        client = self.clients.get(self.add_client())
        client.full_name = "Петренко Ольга"

        changed = self.clients.update(client)

        self.assertEqual(changed, 1)
        self.assertEqual(self.clients.get(client.id).full_name, "Петренко Ольга")

    def test_delete_client(self):
        client_id = self.add_client()

        self.clients.delete(client_id)

        self.assertIsNone(self.clients.get(client_id))

    def test_find_case_insensitive_and_literal_percent(self):
        self.add_client("+380501112233", "Коваль Іван")
        self.add_client("+380671234567", "Петренко Олена")

        self.assertEqual(len(self.clients.find("коваль", "full_name", False)), 1)
        self.assertEqual(self.clients.find("%", "full_name", False), [])

    def test_like_pattern_escapes_wildcards(self):
        self.assertEqual(like_pattern("50%_A"), "%50\\%\\_a%")


class TestCellCrud(DatabaseTestCase):
    """CRUD комірок і умовне оновлення стану."""

    def test_add_and_get_by_number(self):
        cell_id = self.cells.add(Cell("A-01", "S", location="Ряд A"))

        cell = self.cells.get_by_number("A-01")

        self.assertEqual(cell.id, cell_id)
        self.assertEqual(cell.location, "Ряд A")
        self.assertTrue(cell.is_free())

    def test_list_free_by_size(self):
        self.cells.add(Cell("A-01", "S"))
        self.cells.add(Cell("B-01", "M"))
        self.cells.add(Cell("B-02", "M", status="Несправна"))

        self.assertEqual([c.number for c in self.cells.list_free("M")], ["B-01"])

    def test_update_status_only_from_expected_state(self):
        cell = self.cells.get(self.cells.add(Cell("A-01", "S")))
        cell.occupy()

        self.assertTrue(self.cells.update_status(cell, expected=CellStatus.FREE))
        self.assertFalse(self.cells.update_status(cell, expected=CellStatus.FREE))


class TestConstraints(DatabaseTestCase):
    """Обмеження SQLite перетворюються на зрозумілі помилки DatabaseError."""

    def test_unique_phone(self):
        self.add_client()

        with self.assertRaises(DatabaseError) as context:
            self.add_client(name="Петренко Ольга")
        self.assertEqual(str(context.exception), "Запис з такими даними вже існує.")

    def test_unique_cell_number(self):
        self.cells.add(Cell("A-01", "S"))

        with self.assertRaises(DatabaseError):
            self.cells.add(Cell("A-01", "M"))

    def test_check_price_per_day(self):
        with self.assertRaises(DatabaseError) as context:
            self.db.execute("UPDATE tariffs SET price_per_day = 0 WHERE cell_size = 'S'")
        self.assertEqual(str(context.exception), "Дані не відповідають обмеженням бази даних.")
        self.assertEqual(TariffRepository(self.db).get("S").price_per_day, 40.0)

    def test_check_storage_status(self):
        client_id = self.add_client()
        storage_id = self.add_storage(client_id, self.cells.add(Cell("A-01", "S")))

        with self.assertRaises(DatabaseError):
            self.db.execute("UPDATE storages SET status = 'Втрачене' WHERE id = ?",
                            (storage_id,))

    def test_foreign_key_unknown_client(self):
        cell_id = self.cells.add(Cell("A-01", "S"))

        with self.assertRaises(DatabaseError) as context:
            self.add_storage(999, cell_id)
        self.assertIn("Порушено зв'язок між таблицями", str(context.exception))

    def test_foreign_key_restrict_delete(self):
        client_id = self.add_client()
        self.add_storage(client_id, self.cells.add(Cell("A-01", "S")))

        with self.assertRaises(DatabaseError):
            self.clients.delete(client_id)
        self.assertIsNotNone(self.clients.get(client_id))

    def test_one_open_storage_per_cell(self):
        client_id = self.add_client()
        cell_id = self.cells.add(Cell("A-01", "S"))
        self.add_storage(client_id, cell_id)

        with self.assertRaises(DatabaseError):
            self.add_storage(client_id, cell_id)

    def test_closed_storage_does_not_block_cell(self):
        client_id = self.add_client()
        cell_id = self.cells.add(Cell("A-01", "S"))
        self.add_storage(client_id, cell_id, status=StorageStatus.COMPLETED)

        storage_id = self.add_storage(client_id, cell_id)

        self.assertGreater(storage_id, 0)


class TestTransactions(DatabaseTestCase):
    """Транзакція: або всі зміни, або жодної."""

    def test_rollback_on_error(self):
        with self.assertRaises(DatabaseError):
            with self.db.transaction():
                self.add_client("+380671234567")
                self.add_client("+380671234567")      # порушення UNIQUE

        self.assertEqual(self.clients.list_all(), [])

    def test_commit_on_success(self):
        with self.db.transaction():
            self.add_client("+380671234567")
            self.add_client("+380501112233", "Коваль Іван")

        self.assertEqual(len(self.clients.list_all()), 2)

    def test_save_state_protects_from_double_completion(self):
        client_id = self.add_client()
        storage = self.storages.get(self.add_storage(client_id, self.cells.add(Cell("A-01", "S"))))
        storage.complete(T0, 60.0)

        first = self.storages.save_state(storage, (StorageStatus.ACTIVE,))
        second = self.storages.save_state(storage, (StorageStatus.ACTIVE,))

        self.assertTrue(first)
        self.assertFalse(second)


class TestPersistence(unittest.TestCase):
    """Збереження даних після закриття та повторного відкриття файла БД."""

    def test_data_persistence(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "test.db"

            first_db = open_database(db_path)
            try:
                client_id = ClientRepository(first_db).add(
                    Client("Петренко Олена", "+380671234567"))
                cell_id = CellRepository(first_db).add(Cell("A-01", "S"))
                storage_id = StorageRepository(first_db).add(
                    Storage(client_id, cell_id, 3, 40, 1.5, access_code="123456",
                            description="Валіза", placed_at=T0))
            finally:
                first_db.close()

            second_db = open_database(db_path)
            try:
                client = ClientRepository(second_db).get(client_id)
                storage = StorageRepository(second_db).get(storage_id)
                self.assertIsNotNone(client)
                self.assertEqual(client.full_name, "Петренко Олена")
                self.assertEqual(storage.description, "Валіза")
                self.assertEqual(storage.placed_at, T0)
                self.assertIs(storage.status, StorageStatus.ACTIVE)
            finally:
                second_db.close()

    def test_changed_state_persists(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "test.db"

            first_db = open_database(db_path)
            try:
                client_id = ClientRepository(first_db).add(
                    Client("Петренко Олена", "+380671234567"))
                cell_id = CellRepository(first_db).add(Cell("A-01", "S"))
                repo = StorageRepository(first_db)
                storage = repo.get(repo.add(Storage(client_id, cell_id, 1, 40, 1.5,
                                                    placed_at=T0)))
                storage.cancel(T0)
                repo.save_state(storage, (StorageStatus.ACTIVE,))
            finally:
                first_db.close()

            second_db = open_database(db_path)
            try:
                saved = StorageRepository(second_db).get(storage.id)
                self.assertIs(saved.status, StorageStatus.CANCELLED)
                self.assertEqual(saved.total_price, 0.0)
            finally:
                second_db.close()


if __name__ == "__main__":
    unittest.main()
