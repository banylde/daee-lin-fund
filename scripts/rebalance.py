"""林部正式名单：按周评估，调仓与评估同步；在任者过关则留任，不是每周强制换基。"""
import datetime as dt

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
    """严格晚于 after_date 的下一个周五（周评估窗口）。"""
    d = after_date + dt.timedelta(days=1)
    return d + dt.timedelta(days=(4 - d.weekday()) % 7)


def first_weekly_date(cfg):
    raw = ((cfg or {}).get("rebalance") or {}).get("first_weekly_window")
    if raw:
        return dt.date.fromisoformat(str(raw)[:10])
    return DEFAULT_FIRST_WINDOW


def in_weekly_window(run_date, cfg):
    """与周更作业同日（北京时间周五），且不早于首次生效窗口。"""
    return run_date.weekday() == 4 and run_date >= first_weekly_date(cfg)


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
    """每年 1 月（annual_full_month），在配置 day 日及以后的周五窗口做一次全流程重跑。"""
    if old is None:
        return True
    rb = (cfg or {}).get("rebalance") or {}
    if run_date.month != rb.get("annual_full_month", 1):
        return False
    day = rb.get("day", 25)
    if run_date.day < day:
        return False
    return last_full_rerun_year(old) != run_date.year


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
