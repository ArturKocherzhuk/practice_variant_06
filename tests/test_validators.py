"""
Модульні тести перевірки введених даних (validators.py): формати,
нормалізація та граничні значення полів (FR-14).

    python -m unittest tests.test_validators -v
"""

import unittest

import validators as v


class TestPhone(unittest.TestCase):
    """Телефон: нормалізація до +380XXXXXXXXX."""

    def test_normalize_phone_variants(self):
        for raw in ("+380671234567", "067 123-45-67", "(067) 123 45 67", "380671234567"):
            with self.subTest(raw=raw):
                self.assertEqual(v.normalize_phone(raw), "+380671234567")

    def test_invalid_phones_rejected(self):
        for raw in ("12345", "+38067123456", "+3806712345678", "+380abc234567", ""):
            with self.subTest(raw=raw):
                with self.assertRaises(v.ValidationError):
                    v.normalize_phone(raw)


class TestFullName(unittest.TestCase):
    """ПІБ: 2–100 символів, лише літери та розділювачі."""

    def test_boundary_lengths_accepted(self):
        self.assertEqual(v.validate_full_name("Ів"), "Ів")
        self.assertEqual(v.validate_full_name("А" * 100), "А" * 100)

    def test_boundary_lengths_rejected(self):
        for name in ("І", "А" * 101):
            with self.subTest(length=len(name)):
                with self.assertRaises(v.ValidationError):
                    v.validate_full_name(name)

    def test_extra_spaces_removed(self):
        self.assertEqual(v.validate_full_name("  Коваль   Іван  "), "Коваль Іван")

    def test_apostrophe_and_hyphen_allowed(self):
        self.assertEqual(v.validate_full_name("Мар'яна Кос-Анатольська"),
                         "Мар'яна Кос-Анатольська")

    def test_digits_rejected(self):
        with self.assertRaises(v.ValidationError):
            v.validate_full_name("Іван123")

    def test_control_characters_rejected(self):
        with self.assertRaises(v.ValidationError):
            v.validate_full_name("Іван\x00Петро")


class TestDaysPriceRate(unittest.TestCase):
    """Кількість діб 1–30, ціна (0; 10000], коефіцієнт [1; 5] (BR-06, BR-10)."""

    def test_days_boundaries(self):
        self.assertEqual(v.validate_days("1"), 1)
        self.assertEqual(v.validate_days(30), 30)
        for days in ("0", "31", "-1", "2.5", "abc"):
            with self.subTest(days=days):
                with self.assertRaises(v.ValidationError):
                    v.validate_days(days)

    def test_price_boundaries(self):
        self.assertEqual(v.validate_price("0.01"), 0.01)
        self.assertEqual(v.validate_price("10000"), 10000.0)
        for price in ("0", "10000.01", "-5", "nan", "inf"):
            with self.subTest(price=price):
                with self.assertRaises(v.ValidationError):
                    v.validate_price(price)

    def test_price_with_comma(self):
        self.assertEqual(v.validate_price("55,5"), 55.5)

    def test_rate_boundaries(self):
        self.assertEqual(v.validate_rate("1"), 1.0)
        self.assertEqual(v.validate_rate("5"), 5.0)
        for rate in ("0.99", "5.01"):
            with self.subTest(rate=rate):
                with self.assertRaises(v.ValidationError):
                    v.validate_rate(rate)


class TestOtherFields(unittest.TestCase):
    """Номер комірки, розмір, код доступу, опис, ID."""

    def test_cell_number_normalized(self):
        self.assertEqual(v.validate_cell_number("а-04"), "A-04")
        self.assertEqual(v.validate_cell_number(" bc-105 "), "BC-105")

    def test_cell_number_wrong_format(self):
        for number in ("A04", "ABC-1", "A-1234", "1-A"):
            with self.subTest(number=number):
                with self.assertRaises(v.ValidationError):
                    v.validate_cell_number(number)

    def test_size_accepts_cyrillic_m(self):
        self.assertEqual(v.validate_size("м"), "M")
        with self.assertRaises(v.ValidationError):
            v.validate_size("X")

    def test_access_code(self):
        self.assertEqual(v.validate_access_code("012 345"), "012345")
        for code in ("12345", "1234567", "12a456"):
            with self.subTest(code=code):
                with self.assertRaises(v.ValidationError):
                    v.validate_access_code(code)

    def test_description_boundary(self):
        self.assertEqual(len(v.validate_description("В" * 200)), 200)
        with self.assertRaises(v.ValidationError):
            v.validate_description("Б" * 201)

    def test_id_must_be_positive(self):
        self.assertEqual(v.validate_id("7"), 7)
        with self.assertRaises(v.ValidationError):
            v.validate_id("0")


if __name__ == "__main__":
    unittest.main()
