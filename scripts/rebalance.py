"""林部正式名单：按周评估，调仓与评估同步；在任者过关则留任，不是每周强制换基。"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from trading_day import is_trading_day, roll_to_trading_day

BJ = dt.timezone(dt.timedelta(hours=8))
DEFAULT_FIRST_WINDOW = dt.date(2026, 12, 11)


def beijing_today(now=None):
    """当前北京时间日期。测试可传入 now。"""
    if now is None:
        now = dt.datetime.now(BJ)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=BJ)
    return now.astimezone(BJ).date()


def next_friday_window(after_date):
    """严格晚于 after_date 的下一个周五（日历周五，周度数据刷新日）。"""
    d = after_date + dt.timedelta(days=1)
    return d + dt.timedelta(days=(4 - d.weekday()) % 7)


def friday_on_or_before(day):
    """当天或之前最近的周五。"""
    return day - dt.timedelta(days=(day.weekday() - 4) % 7)


def eval_date_for_friday(friday):
    """该周评估/调仓窗口：周五若休市则顺延至下一个交易日。"""
    return roll_to_trading_day(friday)


def next_data_refresh(after_date):
    """下次周度数据刷新日：下一个日历周五，即使当天休市也照常刷新。"""
    return next_friday_window(after_date)


def next_rebalance_date(after_date):
    """下次评估/调仓窗口：严格晚于 after_date；周五休市则顺延至下一个交易日。"""
    prev_friday = friday_on_or_before(after_date)
    friday = next_friday_window(after_date)
    candidates = []
    for f in (prev_friday, friday, next_friday_window(friday)):
        ev = eval_date_for_friday(f)
        if ev > after_date:
            candidates.append(ev)
    return min(candidates)


def first_weekly_date(cfg):
    raw = ((cfg or {}).get("rebalance") or {}).get("first_weekly_window")
    if raw:
        return dt.date.fromisoformat(str(raw)[:10])
    return DEFAULT_FIRST_WINDOW


def in_weekly_window(run_date, cfg):
    """评估窗口：周五若开市则为当天，休市则顺延到下一个交易日。不早于首次生效窗口。"""
    if run_date < first_weekly_date(cfg):
        return False
    friday = friday_on_or_before(run_date)
    if friday < first_weekly_date(cfg):
        return False
    return run_date == eval_date_for_friday(friday)


def scheduled_friday_for_run(run_date):
    """本次运行对应的日历周五（用于年度全流程起算）。"""
    return friday_on_or_before(run_date)


def calendar_fields(run_date):
    """latest.json / official.json 共用的日期口径。"""
    nxt_eval = next_rebalance_date(run_date)
    nxt_refresh = next_data_refresh(run_date)
    return {
        "freq": "weekly",
        "next_rebalance": nxt_eval.isoformat(),
        "next_data_refresh": nxt_refresh.isoformat(),
        "next_rebalance_rolled": nxt_eval != friday_on_or_before(nxt_eval),
        "calendar_basis": "周度数据刷新日=日历周五；评估/调仓窗口=该周五，遇 A 股休市顺延至下一个交易日",
    }


def job_plan(run_date, cfg):
    """周更作业：周五刷新数据；评估只在交易日窗口进行。"""
    refresh = run_date.weekday() == 4
    evaluate = in_weekly_window(run_date, cfg)
    return {
        "run_date": run_date.isoformat(),
        "data_refresh": refresh,
        "evaluate": evaluate,
        "run": bool(refresh or evaluate),
        "trading_day": is_trading_day(run_date),
    }


def last_full_rerun_year(old):
    if not old:
        return None
    if old.get("full_rerun_year") is not None:
        try:
            return int(old["full_rerun_year"])
        except (TypeError, ValueError):
            pass
    if old.get("full_rerun") and old.get("rebalance_date"):
        try:
            return dt.date.fromisoformat(str(old["rebalance_date"])[:10]).year
        except ValueError:
            return None
    return None


def due_annual_full(run_date, old, cfg):
    """每年 1 月（annual_full_month），在配置 day 日及以后的周五窗口做一次全流程重跑。

    若该周五休市，顺延后的交易日仍算这一次窗口；起算日看对应的日历周五。
    """
    if old is None:
        return True
    rb = (cfg or {}).get("rebalance") or {}
    friday = scheduled_friday_for_run(run_date)
    if friday.month != rb.get("annual_full_month", 1):
        return False
    day = rb.get("day", 25)
    if friday.day < day:
        return False
    return last_full_rerun_year(old) != friday.year


def incumbent_keeps(rec, inc, trig_fn):
    """在任者仍过四关、公司门槛合格、无替换触发则留任。"""
    if not rec or not inc:
        return False
    if not all(rec.get(k) for k in ("g1", "g2", "g3", "g4", "g_company")):
        return False
    if trig_fn and trig_fn(rec, inc):
        return False
    return True


def evaluate_official_picks(styles, old_picks, newsel, fund_index, full, keep_fn):
    """按留任/替换规则评估正式名单。

    全流程重跑取各类第一。非全流程时，空缺风格不强制补入；在任者不过关或触发替换
    时调出，有合格新选则替换，否则该风格暂空。
    返回 (new_picks, changes)。
    """
    old_by = {p.get("style"): p for p in (old_picks or [])}
    picks, changes = {}, []
    newsel = newsel or {}
    fund_index = fund_index or {}
    for s in styles:
        inc = None if full else old_by.get(s)
        incr = fund_index.get(inc["code"]) if inc and inc.get("code") else None
        if inc and keep_fn(incr, inc):
            r = incr
        elif full or inc:
            r = newsel.get(s)
        else:
            r = None
        if r:
            row = {"style": s, "code": r["code"], "name": r["name"], "mgr": r.get("mgr")}
            if inc and inc.get("code") == r["code"] and inc.get("weight") is not None:
                row["weight"] = inc["weight"]
            picks[s] = row
        if inc and (not r or r.get("code") != inc.get("code")):
            changes.append("%s：%s→%s" % (s, inc.get("name"), r["name"] if r else "空缺"))
        elif full and r and not inc:
            changes.append("%s：空缺→%s" % (s, r["name"]))
    new_picks = [picks[s] for s in styles if s in picks]
    return new_picks, changes


def list_changed(prev, new):
    """只比较各风格代码（空缺也算变化），不把权重或名称改动当成调仓。"""
    prev_m = {p.get("style"): p.get("code") for p in (prev or [])}
    new_m = {p.get("style"): p.get("code") for p in (new or [])}
    return prev_m != new_m


def should_record_rebalance(prev, new):
    """名单未变（无调入调出）不写空调仓记录。首次建立（原名单为空但有新名单）要记。"""
    if not list_changed(prev, new):
        return False
    if not (prev or []) and not (new or []):
        return False
    return True


def drop_company_failures(picks, is_ok):
    """公司门槛不合格者立即移出。返回 (kept, dropped)。"""
    kept, dropped = [], []
    for p in picks or []:
        (kept if is_ok(p) else dropped).append(p)
    return kept, dropped


def inherit_style_weights(all_styles, prev_picks, new_picks, offr, full, weights_fn):
    """替换某风格时继承该风格原权重。

    仅全流程重跑且六风格齐全时才重算波动率倒数权重；六风格未齐不放大到 100%。
    会把 weight 写回 new_picks 各条，并返回 {style: weight}。
    """
    new_picks = new_picks or []
    filled = {p.get("style") for p in new_picks}
    if full and all(s in filled for s in all_styles) and weights_fn and offr:
        W = weights_fn(offr)
        for p in new_picks:
            p["weight"] = W.get(p.get("style"))
        return {s: W.get(s) for s in filled}
    prev_w = {p.get("style"): p.get("weight") for p in (prev_picks or [])}
    W = {}
    for p in new_picks:
        p["weight"] = prev_w.get(p.get("style"))
        W[p.get("style")] = p["weight"]
    return W



def apply_locked_official(cfg):
    """若 config.locked_official.enabled 为真，返回 (picks, weights_map, True)。
    锁定模式下跳过周评估、年度全量重跑与公司门槛移出，保持固定名单与权重。
    """
    locked = (cfg or {}).get("locked_official") or {}
    if not locked.get("enabled"):
        return None, None, False
    raw_picks = locked.get("picks") or []
    if not raw_picks:
        raise RuntimeError("locked_official.enabled 为真，但 picks 为空")
    picks, weights = [], {}
    for p in raw_picks:
        row = {
            "style": p["style"],
            "code": str(p["code"]).strip(),
            "name": p["name"],
            "mgr": list(p.get("mgr") or []),
            "weight": float(p["weight"]),
        }
        picks.append(row)
        weights[row["style"]] = row["weight"]
    return picks, weights, True

if __name__ == "__main__":
    import json
    cfg_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json")
    cfg = json.load(open(cfg_path, encoding="utf-8"))
    today = beijing_today()
    plan = job_plan(today, cfg)
    plan.update(calendar_fields(today))
    print(json.dumps(plan, ensure_ascii=False))
    if len(sys.argv) > 1 and sys.argv[1] == "--should-run":
        sys.exit(0 if plan["run"] else 2)
