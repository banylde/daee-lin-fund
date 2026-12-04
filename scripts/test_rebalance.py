"""林部按周评估、同步调仓的单元测试。只用标准库，不访问网络，不改 data/official.json。"""
import copy
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rebalance as rb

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
    def test_next_rebalance_is_next_friday(self):
        cases = [
            (dt.date(2026, 12, 4), dt.date(2026, 12, 11)),
            (dt.date(2026, 12, 9), dt.date(2026, 12, 11)),
            (dt.date(2026, 12, 10), dt.date(2026, 12, 11)),
            (dt.date(2026, 12, 11), dt.date(2026, 12, 18)),
            (dt.date(2026, 12, 12), dt.date(2026, 12, 18)),
            (dt.date(2027, 1, 1), dt.date(2027, 1, 8)),
        ]
        for after, expect in cases:
            self.assertEqual(rb.next_friday_window(after), expect, after.isoformat())


class TestWeeklyWindow(unittest.TestCase):
    def test_first_window_not_backdated(self):
        self.assertFalse(rb.in_weekly_window(dt.date(2026, 12, 4), CFG))
        self.assertTrue(rb.in_weekly_window(dt.date(2026, 12, 11), CFG))
        self.assertFalse(rb.in_weekly_window(dt.date(2026, 12, 10), CFG))
        self.assertTrue(rb.in_weekly_window(dt.date(2026, 12, 18), CFG))

    def test_annual_full_once_after_jan_25(self):
        old = {"full_rerun": True, "rebalance_date": "2026-11-06", "picks": THREE}
        self.assertFalse(rb.due_annual_full(dt.date(2026, 12, 11), old, CFG))
        self.assertFalse(rb.due_annual_full(dt.date(2027, 1, 22), old, CFG))  # 周五但未到 25 日
        self.assertTrue(rb.due_annual_full(dt.date(2027, 1, 29), old, CFG))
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
