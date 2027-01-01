"""按同一截止日刷新混合型规模前二十白名单。

只采用 GetGmbdChart（fundType=002）里覆盖完整的季末点。
覆盖不足、头部公司缺数、或抓取失败时保留原文件，不改门槛规则。
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WL_PATH = os.path.join(ROOT, "data", "company_whitelist.json")
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://fund.eastmoney.com/Company/lsgm.html"}
CHART = "https://fund.eastmoney.com/Company/home/GetGmbdChart?gsid={gid}&fundType=002"
LIST_URL = "https://fund.eastmoney.com/company/default.html"
QUARTER_ENDS = ("03-31", "06-30", "09-30", "12-31")
MIN_COVERAGE = 150
BJ = dt.timezone(dt.timedelta(hours=8))


def get(url, tries=3):
    err = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "ignore")
        except Exception as e:
            err = e
            time.sleep(1.2 * (i + 1))
    raise err


def company_ids():
    html = get(LIST_URL)
    ids = sorted(set(re.findall(r"/[Cc]ompany/(\d+)\.html", html)))
    if len(ids) < 100:
        raise RuntimeError("基金公司一览解析到的公司数过少：%s" % len(ids))
    return ids


def chart(gid):
    payload = json.loads(get(CHART.format(gid=gid)))
    xs = payload.get("x") or []
    ys = payload.get("y") or []
    return payload.get("company"), dict(zip(xs, ys))


def quarter_candidates(today=None):
    today = today or dt.datetime.now(BJ).date()
    out = []
    for year in (today.year, today.year - 1):
        for md in reversed(QUARTER_ENDS):
            d = dt.date.fromisoformat("%s-%s" % (year, md))
            if d <= today:
                out.append(d.isoformat())
    return out


def load_existing():
    with open(WL_PATH, encoding="utf-8") as f:
        return json.load(f)


def legal_index(existing):
    by_id = {}
    for row in existing.get("top20") or []:
        if row.get("company_id"):
            by_id[str(row["company_id"])] = row
    return by_id


def pick_period(coverage, existing_period):
    """选最新且覆盖完整的季末。不得回退到比当前更旧的一期。"""
    current = existing_period or ""
    for period in coverage["candidates"]:
        n = coverage["n"].get(period) or 0
        missing_heads = coverage["missing_heads"].get(period) or []
        if n >= MIN_COVERAGE and not missing_heads and period >= current:
            return period
    return current


def build_top20(points, existing):
    ranked = sorted(points, key=lambda x: -x["mixed_yi"])
    if len(ranked) < 21:
        raise RuntimeError("有混合型规模的公司不足 21 家，不能确认前二十无并列")
    top = ranked[:20]
    if ranked[19]["mixed_yi"] == ranked[20]["mixed_yi"]:
        raise RuntimeError("第20与第21名混合型规模并列，不自动改白名单")
    known = legal_index(existing)
    rows = []
    for i, item in enumerate(top, 1):
        old = known.get(item["company_id"]) or {}
        short = item["short_name"] or old.get("company")
        full = old.get("company") or short
        aliases = list(old.get("aliases") or [])
        for a in (full, short, (short or "").replace("基金", ""), (full or "").replace("基金管理有限公司", "").replace("基金管理股份有限公司", "")):
            a = (a or "").strip()
            if a and a not in aliases:
                aliases.append(a)
        rows.append({
            "rank": i,
            "company": full,
            "company_id": item["company_id"],
            "url": "https://fund.eastmoney.com/Company/%s.html" % item["company_id"],
            "mixed_yi": round(float(item["mixed_yi"]), 4),
            "aliases": aliases,
            "chart": CHART.format(gid=item["company_id"]),
        })
    return rows, ranked[20]


def refresh(today=None, write=True):
    existing = load_existing()
    current = existing.get("period") or existing.get("period_end")
    ids = company_ids()
    series = {}
    fail = 0
    for i, gid in enumerate(ids):
        try:
            name, pts = chart(gid)
            series[gid] = {"short_name": name, "pts": pts}
        except Exception:
            fail += 1
        if i and i % 40 == 0:
            time.sleep(0.2)
    if fail > 20 or len(series) < 100:
        raise RuntimeError("公司规模序列失败过多：fail=%s ok=%s" % (fail, len(series)))

    candidates = quarter_candidates(today)
    n = {}
    missing_heads = {}
    head_ids = [str(r.get("company_id")) for r in existing.get("top20") or [] if r.get("company_id")]
    for period in candidates:
        have = [gid for gid, row in series.items() if period in (row.get("pts") or {})]
        n[period] = len(have)
        missing_heads[period] = [gid for gid in head_ids if gid not in series or period not in (series[gid].get("pts") or {})]
    coverage = {"candidates": candidates, "n": n, "missing_heads": missing_heads}
    period = pick_period(coverage, current)
    report = {
        "current_period": current,
        "chosen_period": period,
        "coverage": n,
        "missing_heads": missing_heads,
        "n_companies_queried": len(ids),
        "n_series_ok": len(series),
        "n_fetch_fail": fail,
        "changed": False,
    }
    if not period or period == current:
        report["reason"] = "没有更新且覆盖完整的季末，保持 %s" % current
        q4 = n.get("2026-12-31")
        if q4 is not None:
            report["note_2026_12_31"] = "2026-12-31 仅 %s 家有点，不能作为同一统计期" % q4
        return report

    points = []
    for gid, row in series.items():
        val = (row.get("pts") or {}).get(period)
        if val in (None, ""):
            continue
        points.append({
            "company_id": gid,
            "short_name": row.get("short_name"),
            "mixed_yi": float(val),
        })
    top20, runner = build_top20(points, existing)
    now = dt.datetime.now(BJ).strftime("%Y-%m-%d %H:%M")
    updated = dict(existing)
    updated.update({
        "period": period,
        "period_label": "%s年%s（同一截止日的公司混合型规模）" % (period[:4], {"03-31": "一季度末", "06-30": "二季度末", "09-30": "三季度末", "12-31": "四季度末"}[period[5:]]),
        "period_end": period,
        "period_end_basis": "天天基金公司页 GetGmbdChart（fundType=002 混合型）时间序列中的 %s 点。该日期在序列中明确标出，不是由年份表惯例推断。" % period,
        "retrieved_at": now,
        "n_companies_queried": len(ids),
        "n_companies_with_point": len(points),
        "coverage_note": "查询基金公司一览 %s 家：%s 家有 %s 混合型数据点。2026-12-31 仅 %s 家有点，不能作为完整季度排名。各公司最新日点日期参差，不用作白名单。" % (
            len(ids), len(points), period, n.get("2026-12-31") or 0),
        "cutoff_note": "第20名%s%s亿元，第21名%s%s亿元，无并列。" % (
            top20[19]["company"], top20[19]["mixed_yi"], runner.get("short_name") or runner["company_id"], round(float(runner["mixed_yi"]), 4)),
        "top20": top20,
    })
    not_used = [x for x in (existing.get("not_used") or []) if "2026-09-30" not in x]
    if period != "2026-12-31":
        not_used.append("2026-12-31 混合型序列（覆盖不足，不能作为完整季度排名）")
    if period != "2026-09-30":
        not_used.append("2026-09-30 混合型序列（已被更新的完整季末替代）")
    updated["not_used"] = not_used
    if write:
        json.dump(updated, open(WL_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        open(WL_PATH, "a", encoding="utf-8").write("\n")
    report["changed"] = True
    report["n_companies_with_point"] = len(points)
    report["top20"] = [(r["rank"], r["company"], r["mixed_yi"]) for r in top20]
    report["reason"] = "已切换到覆盖完整的 %s" % period
    return report


def main():
    try:
        report = refresh(write=True)
    except Exception as e:
        print(json.dumps({"ok": False, "kept_existing": True, "error": str(e)[:300]}, ensure_ascii=False))
        return 0
    print(json.dumps({"ok": True, **report}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
