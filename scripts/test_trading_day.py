"""交易日历单元测试。不访问网络。"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trading_day as td


class TestSseCalendar(unittest.TestCase):
    def test_new_year_2027_closed_then_open(self):
        self.assertFalse(td.is_trading_day("2027-01-01"))
        self.assertFalse(td.is_trading_day("2027-01-02"))
        self.assertFalse(td.is_trading_day("2027-01-03"))
        self.assertTrue(td.is_trading_day("2027-01-04"))
        self.assertEqual(td.next_trading_day("2027-01-01"), dt.date(2027, 1, 4))

    def test_weekend_and_national_day_2027(self):
        self.assertFalse(td.is_trading_day("2027-01-09"))  # Saturday
        self.assertFalse(td.is_trading_day("2027-10-01"))
        self.assertTrue(td.is_trading_day("2027-10-08"))

    def test_regular_friday_open(self):
        self.assertTrue(td.is_trading_day("2026-12-25"))
        self.assertEqual(td.roll_to_trading_day("2026-12-25"), dt.date(2026, 12, 25))

    def test_last_trading_day_on_new_year_holiday(self):
        self.assertEqual(td.last_trading_day_on_or_before("2027-01-01"), dt.date(2026, 12, 31))
        self.assertEqual(td.last_trading_day_on_or_before("2026-12-31"), dt.date(2026, 12, 31))


if __name__ == "__main__":
    unittest.main(verbosity=2)
