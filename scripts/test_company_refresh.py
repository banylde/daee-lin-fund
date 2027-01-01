"""公司规模报告期选择：覆盖不足不切换。不访问网络。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import refresh_company_whitelist as rc


class TestPickPeriod(unittest.TestCase):
    def test_skip_incomplete_q4_keep_complete_q3(self):
        coverage = {
            "candidates": ["2026-12-31", "2026-09-30", "2026-06-30"],
            "n": {"2026-12-31": 1, "2026-09-30": 162, "2026-06-30": 162},
            "missing_heads": {"2026-12-31": ["80000248"], "2026-09-30": [], "2026-06-30": []},
        }
        self.assertEqual(rc.pick_period(coverage, "2026-06-30"), "2026-09-30")

    def test_do_not_roll_back(self):
        coverage = {
            "candidates": ["2026-09-30", "2026-06-30"],
            "n": {"2026-09-30": 80, "2026-06-30": 162},
            "missing_heads": {"2026-09-30": ["80000229"], "2026-06-30": []},
        }
        self.assertEqual(rc.pick_period(coverage, "2026-09-30"), "2026-09-30")

    def test_missing_head_blocks_switch(self):
        coverage = {
            "candidates": ["2026-09-30", "2026-06-30"],
            "n": {"2026-09-30": 162, "2026-06-30": 162},
            "missing_heads": {"2026-09-30": ["80000229"], "2026-06-30": []},
        }
        self.assertEqual(rc.pick_period(coverage, "2026-06-30"), "2026-06-30")


if __name__ == "__main__":
    unittest.main(verbosity=2)
