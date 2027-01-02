"""林部按周评估、同步调仓的单元测试。只用标准库，不访问网络，不改 data/official.json。"""
import copy
import datetime as dt
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rebalance as rb
import trading_day as td
import rule_4433 as r4433

STY = ["成长", "趋势", "质量", "价值", "主题", "海外"]
CFG = {
    "rebalance": {
        "freq": "weekly",
        "months": [1, 4, 7, 10],
        "day": 25,
        "annual_full_month": 1,
        "first_weekly_window": "2026-12-11",
    }
}
THREE = [
    {"style": "趋势", "code": "202019", "name": "南方策略优化混合", "mgr": ["朱恒红"], "weight": 16.8},
    {"style": "价值", "code": "160613", "name": "鹏华盛世创新混合(LOF)A", "mgr": ["伍旋"], "weight": 26.3},
    {"style": "海外", "code": "012060", "name": "富国全球消费精选混合(QDII)人民币A", "mgr": ["彭陈晨"], "weight": 24.2},
]


def three():
    return copy.deepcopy(THREE)


def rec(code, name, style, **kw):
    row = {
        "code": code, "name": name, "style": style, "mgr": kw.get("mgr") or ["经理"],
        "g1": True, "g2": True, "g3": True, "g4": True, "g_company": True,
    }
    row.update(kw)
    return row


def funds_ok():
    return {
        "202019": rec("202019", "南方策略优化混合", "趋势", mgr=["朱恒红"]),
        "160613": rec("160613", "鹏华盛世创新混合(LOF)A", "价值", mgr=["伍旋"]),
        "012060": rec("012060", "富国全球消费精选混合(QDII)人民币A", "海外", mgr=["彭陈晨"]),
    }


class TestNextFriday(unittest.TestCase):
    def test_next_data_refresh_is_next_friday(self):
        cases = [
            (dt.date(2026, 12, 4), dt.date(2026, 12, 11)),
            (dt.date(2026, 12, 9), dt.date(2026, 12, 11)),
            (dt.date(2026, 12, 10), dt.date(2026, 12, 11)),
            (dt.date(2026, 12, 11), dt.date(2026, 12, 18)),
            (dt.date(2026, 12, 12), dt.date(2026, 12, 18)),
            (dt.date(2026, 12, 26), dt.date(2027, 1, 1)),
            (dt.date(2027, 1, 1), dt.date(2027, 1, 8)),
        ]
        for after, expect in cases:
            self.assertEqual(rb.next_friday_window(after), expect, after.isoformat())
            self.assertEqual(rb.next_data_refresh(after), expect, after.isoformat())

    def test_next_rebalance_rolls_off_sse_holiday(self):
        self.assertFalse(td.is_trading_day(dt.date(2027, 1, 1)))
        self.assertTrue(td.is_trading_day(dt.date(2027, 1, 4)))
        self.assertEqual(td.roll_to_trading_day(dt.date(2027, 1, 1)), dt.date(2027, 1, 4))
        self.assertEqual(rb.next_rebalance_date(dt.date(2026, 12, 26)), dt.date(2027, 1, 4))
        self.assertEqual(rb.next_rebalance_date(dt.date(2027, 1, 1)), dt.date(2027, 1, 4))
        self.assertEqual(rb.next_rebalance_date(dt.date(2027, 1, 4)), dt.date(2027, 1, 8))
        self.assertEqual(rb.next_data_refresh(dt.date(2026, 12, 26)), dt.date(2027, 1, 1))
        cal = rb.calendar_fields(dt.date(2026, 12, 26))
        self.assertEqual(cal["freq"], "weekly")
        self.assertEqual(cal["next_rebalance"], "2027-01-04")
        self.assertEqual(cal["next_data_refresh"], "2027-01-01")
        self.assertTrue(cal["next_rebalance_rolled"])

    def test_open_friday_is_not_rolled(self):
        self.assertTrue(td.is_trading_day(dt.date(2026, 12, 25)))
        self.assertEqual(rb.next_rebalance_date(dt.date(2026, 12, 18)), dt.date(2026, 12, 25))
        self.assertFalse(rb.calendar_fields(dt.date(2026, 12, 18))["next_rebalance_rolled"])


class TestWeeklyWindow(unittest.TestCase):
    def test_first_window_not_backdated(self):
        self.assertFalse(rb.in_weekly_window(dt.date(2026, 12, 4), CFG))
        self.assertTrue(rb.in_weekly_window(dt.date(2026, 12, 11), CFG))
        self.assertFalse(rb.in_weekly_window(dt.date(2026, 12, 10), CFG))
        self.assertTrue(rb.in_weekly_window(dt.date(2026, 12, 18), CFG))
        self.assertFalse(rb.in_weekly_window(dt.date(2027, 1, 1), CFG))  # 元旦休市，周五不评估
        self.assertTrue(rb.in_weekly_window(dt.date(2027, 1, 4), CFG))  # 顺延至下一交易日
        self.assertFalse(rb.job_plan(dt.date(2027, 1, 1), CFG)["evaluate"])
        self.assertTrue(rb.job_plan(dt.date(2027, 1, 1), CFG)["data_refresh"])
        self.assertTrue(rb.job_plan(dt.date(2027, 1, 4), CFG)["evaluate"])

    def test_annual_full_once_after_jan_25(self):
        old = {"full_rerun": True, "rebalance_date": "2026-11-06", "picks": THREE}
        self.assertFalse(rb.due_annual_full(dt.date(2026, 12, 11), old, CFG))
        self.assertFalse(rb.due_annual_full(dt.date(2027, 1, 22), old, CFG))  # 周五但未到 25 日
        self.assertTrue(rb.due_annual_full(dt.date(2027, 1, 29), old, CFG))
        self.assertTrue(td.is_trading_day(dt.date(2027, 1, 29)))
        latched = dict(old, full_rerun_year=2027)
        self.assertFalse(rb.due_annual_full(dt.date(2027, 1, 29), latched, CFG))


class TestWeeklyKeep(unittest.TestCase):
    def test_keep_incumbents_no_empty_rebalance(self):
        F = funds_ok()
        # 空缺风格即使有候选也不补入
        newsel = {
            "成长": rec("000001", "某成长候选", "成长"),
            "趋势": rec("202019", "南方策略优化混合", "趋势", mgr=["朱恒红"]),
            "价值": rec("160613", "鹏华盛世创新混合(LOF)A", "价值", mgr=["伍旋"]),
            "海外": rec("012060", "富国全球消费精选混合(QDII)人民币A", "海外", mgr=["彭陈晨"]),
        }
        picks, changes = rb.evaluate_official_picks(
            STY, three(), newsel, F, False,
            lambda rec_, inc: rb.incumbent_keeps(rec_, inc, lambda *a: []),
        )
        codes = {p["style"]: p["code"] for p in picks}
        self.assertEqual(codes, {"趋势": "202019", "价值": "160613", "海外": "012060"})
        self.assertEqual(changes, [])
        self.assertFalse(rb.list_changed(three(), picks))
        self.assertFalse(rb.should_record_rebalance(three(), picks))
        W = rb.inherit_style_weights(STY, three(), picks, offr=None, full=False, weights_fn=lambda p: (_ for _ in ()).throw(AssertionError("不应重算权重")))
        self.assertEqual(W, {"趋势": 16.8, "价值": 26.3, "海外": 24.2})
        self.assertAlmostEqual(sum(v for v in W.values() if v is not None), 67.3)

    def test_vacant_styles_not_filled(self):
        F = funds_ok()
        newsel = {s: rec("9%05d" % i, "%s候选" % s, s) for i, s in enumerate(STY)}
        picks, changes = rb.evaluate_official_picks(
            STY, three(), newsel, F, False,
            lambda rec_, inc: rb.incumbent_keeps(rec_, inc, lambda *a: []),
        )
        self.assertEqual({p["style"] for p in picks}, {"趋势", "价值", "海外"})
        self.assertNotIn("成长", {p["style"] for p in picks})
        self.assertNotIn("质量", {p["style"] for p in picks})
        self.assertNotIn("主题", {p["style"] for p in picks})
        self.assertEqual(changes, [])


class TestReplace(unittest.TestCase):
    def test_fail_gate_replaces_and_inherits_weight(self):
        F = funds_ok()
        F["202019"]["g4"] = False
        nxt = rec("000888", "替补趋势基金", "趋势")
        newsel = {"趋势": nxt}
        picks, changes = rb.evaluate_official_picks(
            STY, three(), newsel, F, False,
            lambda rec_, inc: rb.incumbent_keeps(rec_, inc, lambda *a: []),
        )
        by = {p["style"]: p for p in picks}
        self.assertEqual(by["趋势"]["code"], "000888")
        self.assertEqual(by["价值"]["code"], "160613")
        self.assertTrue(any("南方策略优化混合" in x and "替补趋势基金" in x for x in changes))
        self.assertTrue(rb.should_record_rebalance(three(), picks))
        W = rb.inherit_style_weights(STY, three(), picks, offr=None, full=False, weights_fn=None)
        self.assertEqual(W["趋势"], 16.8)
        self.assertEqual(W["价值"], 26.3)
        self.assertEqual(W["海外"], 24.2)

    def test_trigger_removes_without_replacement(self):
        F = funds_ok()
        newsel = {}  # 无合格替补
        picks, changes = rb.evaluate_official_picks(
            STY, three(), newsel, F, False,
            lambda rec_, inc: rb.incumbent_keeps(rec_, inc, lambda r, o: ["经理变更"] if r["code"] == "202019" else []),
        )
        self.assertNotIn("趋势", {p["style"] for p in picks})
        self.assertEqual({p["style"]: p["code"] for p in picks}, {"价值": "160613", "海外": "012060"})
        self.assertTrue(any("空缺" in x and "趋势" in x for x in changes))
        self.assertTrue(rb.should_record_rebalance(three(), picks))
        W = rb.inherit_style_weights(STY, three(), picks, offr=None, full=False, weights_fn=None)
        self.assertNotIn("趋势", W)
        self.assertEqual(W["价值"], 26.3)
        self.assertAlmostEqual(sum(W.values()), 50.5)  # 不把剩余放大到 100%


class TestCompanyGate(unittest.TestCase):
    def test_company_gate_drops_immediately_outside_window(self):
        # 窗口外（例如周三）仍可立即移出不合格者，不补空缺、不放大权重
        wednesday = dt.date(2026, 12, 9)
        self.assertFalse(rb.in_weekly_window(wednesday, CFG))
        failed = {"202019"}
        kept, dropped = rb.drop_company_failures(three(), lambda p: p["code"] not in failed)
        self.assertEqual([p["code"] for p in dropped], ["202019"])
        self.assertEqual([p["code"] for p in kept], ["160613", "012060"])
        self.assertEqual(kept[0]["weight"], 26.3)
        self.assertEqual(kept[1]["weight"], 24.2)
        self.assertAlmostEqual(sum(p["weight"] for p in kept), 50.5)


class TestFullRerunWeights(unittest.TestCase):
    def test_full_rerun_picks_first_but_no_rescale_if_six_incomplete(self):
        F = funds_ok()
        newsel = {
            "趋势": rec("202019", "南方策略优化混合", "趋势", mgr=["朱恒红"]),
            "价值": rec("160613", "鹏华盛世创新混合(LOF)A", "价值", mgr=["伍旋"]),
            "海外": rec("012060", "富国全球消费精选混合(QDII)人民币A", "海外", mgr=["彭陈晨"]),
            "成长": rec("111111", "新年成长第一", "成长"),
        }
        picks, changes = rb.evaluate_official_picks(
            STY, three(), newsel, F, True,
            lambda rec_, inc: rb.incumbent_keeps(rec_, inc, lambda *a: []),
        )
        codes = {p["style"]: p["code"] for p in picks}
        self.assertEqual(codes["成长"], "111111")
        self.assertTrue(any("成长" in x and "空缺" in x for x in changes))
        called = {"n": 0}

        def boom(offr):
            called["n"] += 1
            return {s: 100 / 6 for s in STY}

        W = rb.inherit_style_weights(STY, three(), picks, offr={"成长": 1}, full=True, weights_fn=boom)
        self.assertEqual(called["n"], 0)  # 六风格未齐，不重算
        self.assertEqual(W["趋势"], 16.8)
        self.assertIsNone(W.get("成长"))  # 原空缺无权重可继承

    def test_full_and_six_filled_recomputes(self):
        prev = three()
        new = three() + [
            {"style": "成长", "code": "A", "name": "a"},
            {"style": "质量", "code": "B", "name": "b"},
            {"style": "主题", "code": "C", "name": "c"},
        ]
        Wcalc = {s: 10.0 + i for i, s in enumerate(STY)}

        def wfn(offr):
            return Wcalc

        W = rb.inherit_style_weights(STY, prev, new, offr={"x": 1}, full=True, weights_fn=wfn)
        self.assertEqual(W["成长"], Wcalc["成长"])
        self.assertEqual(new[0]["weight"], Wcalc["趋势"])


class TestFieldSyncAnd4433(unittest.TestCase):
    def test_latest_and_official_calendar_fields_align(self):
        cal = rb.calendar_fields(dt.date(2026, 12, 26))
        official = {
            "quarter": "2026Q4",
            "rebalance_date": "2026-11-06",
            "freq": cal["freq"],
            "next_rebalance": cal["next_rebalance"],
            "next_data_refresh": cal["next_data_refresh"],
        }
        latest_official = dict(official)
        for key in ("quarter", "rebalance_date", "freq", "next_rebalance", "next_data_refresh"):
            self.assertEqual(latest_official[key], official[key], key)
        self.assertEqual(official["freq"], "weekly")
        self.assertNotEqual(official["freq"], official["quarter"])
        self.assertEqual(official["next_rebalance"], "2027-01-04")
        self.assertTrue(official["next_rebalance"])

    def test_published_files_share_calendar_and_keep_picks(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "data", "latest.json"), encoding="utf-8") as f:
            latest = json.load(f)
        with open(os.path.join(root, "data", "official.json"), encoding="utf-8") as f:
            official = json.load(f)
        for key in ("quarter", "rebalance_date", "freq", "next_rebalance", "next_data_refresh"):
            self.assertEqual(latest["official"].get(key), official.get(key), key)
        self.assertEqual(official["freq"], "weekly")
        self.assertEqual(official["quarter"], "2026Q4")
        as_of = dt.date.fromisoformat((latest.get("calendar") or {}).get("as_of") or "2026-12-26")
        cal = rb.calendar_fields(as_of)
        self.assertEqual(official["next_rebalance"], cal["next_rebalance"])
        self.assertEqual(official["next_data_refresh"], cal["next_data_refresh"])
        self.assertNotEqual(official["next_rebalance"], "2027-01-01")
        self.assertTrue(official.get("locked"))
        self.assertEqual(official["rebalance_date"], "2027-01-04")
        self.assertEqual(
            [p["code"] for p in official["picks"]],
            ["519212", "008134", "026997", "968048", "006373", "027677"],
        )
        self.assertEqual(
            [p["weight"] for p in official["picks"]],
            [16.67, 16.67, 16.67, 16.67, 16.66, 16.66],
        )
        self.assertAlmostEqual(sum(p["weight"] for p in official["picks"]), 100.0, places=2)
        self.assertEqual(latest["company_gate"]["n_missing_company"], 0)
        snap = latest.get("compare_4433") or {}
        self.assertEqual(snap.get("label"), "旁路对照（不参与正式入选）")
        self.assertFalse(snap.get("affects_official"))

    def test_4433_does_not_change_official_picks_or_weights(self):
        F = funds_ok()
        newsel = {
            "成长": rec("000001", "某成长候选", "成长"),
            "趋势": rec("202019", "南方策略优化混合", "趋势", mgr=["朱恒红"]),
            "价值": rec("160613", "鹏华盛世创新混合(LOF)A", "价值", mgr=["伍旋"]),
            "海外": rec("012060", "富国全球消费精选混合(QDII)人民币A", "海外", mgr=["彭陈晨"]),
        }
        picks, changes = rb.evaluate_official_picks(
            STY, three(), newsel, F, False,
            lambda rec_, inc: rb.incumbent_keeps(rec_, inc, lambda *a: []),
        )
        before = copy.deepcopy(picks)
        rows = []
        for s in STY:
            for i in range(8):
                rows.append({
                    "style": s, "code": "%s%02d" % (s, i), "name": "%s对照%s" % (s, i),
                    "r3m": 0.10 - i * 0.01, "r6m": 0.12 - i * 0.01,
                    "r1y": 0.20 - i * 0.02, "r2y": 0.30 - i * 0.02,
                    "r3y": 0.40 - i * 0.02, "r5y": 0.50 - i * 0.02,
                    "official": s in {"趋势", "价值", "海外"} and i == 0,
                })
        snap = r4433.snapshot(rows, STY, official_styles={"趋势", "价值", "海外"}, vacant_styles=["成长", "质量", "主题"])
        self.assertEqual(snap["label"], "旁路对照（不参与正式入选）")
        self.assertFalse(snap["affects_official"])
        self.assertGreaterEqual(snap["by_style"]["成长"]["n_pass"], 1)
        self.assertEqual({p["style"]: p["code"] for p in picks}, {p["style"]: p["code"] for p in before})
        W = rb.inherit_style_weights(STY, three(), picks, offr=None, full=False, weights_fn=None)
        self.assertEqual(W, {"趋势": 16.8, "价值": 26.3, "海外": 24.2})
        self.assertAlmostEqual(sum(W.values()), 67.3)
        self.assertEqual(changes, [])
        self.assertNotIn("成长", {p["style"] for p in picks})

    def test_4433_requires_all_six_legs(self):
        rows = []
        for i in range(8):
            rows.append({
                "style": "成长", "code": "A%02d" % i, "name": "g%s" % i,
                "r3m": 0.2 - i * 0.01, "r6m": 0.2 - i * 0.01,
                "r1y": 0.3 - i * 0.02, "r2y": 0.4 - i * 0.02,
                "r3y": 0.5 - i * 0.02, "r5y": None if i == 0 else 0.6 - i * 0.02,
            })
        ranked = r4433.evaluate_style(rows)
        top = next(x for x in ranked if x["code"] == "A00")
        self.assertFalse(top["pass_4433"])
        self.assertIn("缺区间收益", top["why_4433"])
        winner = next(x for x in ranked if x["code"] == "A01")
        self.assertTrue(winner["pass_4433"])



class TestLockedOfficial(unittest.TestCase):
    def test_locked_official_returns_six_equal_weights(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "config.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        picks, w, is_locked = rb.apply_locked_official(cfg)
        self.assertTrue(is_locked)
        self.assertEqual(
            [p["code"] for p in picks],
            ["519212", "008134", "026997", "968048", "006373", "027677"],
        )
        self.assertEqual(
            [p["weight"] for p in picks],
            [16.67, 16.67, 16.67, 16.67, 16.66, 16.66],
        )
        self.assertAlmostEqual(sum(w.values()), 100.0, places=2)

    def test_unlocked_returns_false(self):
        picks, w, is_locked = rb.apply_locked_official({"locked_official": {"enabled": False}})
        self.assertFalse(is_locked)
        self.assertIsNone(picks)
        self.assertIsNone(w)

if __name__ == "__main__":
    unittest.main(verbosity=2)
