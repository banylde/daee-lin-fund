"""investool 4433 法则旁路对照。只观察，不参与正式入选、名单或权重。

口径：
- 近 1/2/3/5 年同类排名前 1/4
- 近 3/6 个月同类排名前 1/3
同类 = 本看板同风格、过准入且公司门槛合格的基金。
缺任一区间收益则该只不通过，不编造排名。
"""

LABEL = "旁路对照（不参与正式入选）"
PEER = "本看板同风格、过准入且公司门槛合格"
YEAR_KEYS = ("r1y", "r2y", "r3y", "r5y")
MONTH_KEYS = ("r3m", "r6m")
YEAR_TOP = 0.25
MONTH_TOP = 1.0 / 3.0
YEAR_CUT = 100.0 * (1.0 - YEAR_TOP)  # 前 1/4 → 排名分 ≥ 75
MONTH_CUT = 100.0 * (1.0 - MONTH_TOP)  # 前 1/3 → 排名分 ≥ 66.666...


def pct_rank(vals, higher=True):
    """与看板相同的 0~100 排名分。None 视为最差。"""
    idx = sorted(range(len(vals)), key=lambda i: (vals[i] is None, -(vals[i] or 0) if higher else (vals[i] or 0)))
    n = len(vals)
    out = [0.0] * n
    for r, i in enumerate(idx):
        out[i] = 100.0 if n == 1 else round(100 * (n - 1 - r) / (n - 1), 1)
    return out


def _need_keys():
    return YEAR_KEYS + MONTH_KEYS


def evaluate_style(rows):
    """对同一风格的对照池打 4433。rows 每项至少含 code/name 与各区间收益。

    返回带 ranks / pass_4433 / why_4433 的新列表，不改入参。
    """
    rows = [dict(r) for r in (rows or [])]
    n = len(rows)
    ranks = {k: pct_rank([r.get(k) for r in rows]) for k in _need_keys()}
    out = []
    for i, r in enumerate(rows):
        item = dict(r)
        item["ranks"] = {k: ranks[k][i] for k in _need_keys()}
        why = []
        missing = [k for k in _need_keys() if r.get(k) is None]
        if missing:
            why.append("缺区间收益:" + ",".join(missing))
        else:
            for k in YEAR_KEYS:
                if item["ranks"][k] < YEAR_CUT:
                    why.append("%s未进同类前1/4" % k)
            for k in MONTH_KEYS:
                if item["ranks"][k] < MONTH_CUT:
                    why.append("%s未进同类前1/3" % k)
        item["pass_4433"] = not why
        item["why_4433"] = "；".join(why)
        item["n_peers"] = n
        out.append(item)
    out.sort(key=lambda x: (not x["pass_4433"], -(x.get("r3y") or -1e9), x.get("code") or ""))
    return out


def evaluate_pool(rows, styles):
    """按风格分组评估。返回 {style: [rows]}。"""
    by = {s: [] for s in styles}
    for r in rows or []:
        s = r.get("style")
        if s in by:
            by[s].append(r)
    return {s: evaluate_style(by[s]) for s in styles}


def snapshot(rows, styles, official_styles=None, vacant_styles=None, limit=8):
    """生成写入 latest.json 的只读对照块。不影响正式名单。"""
    official_styles = set(official_styles or [])
    vacant_styles = list(vacant_styles or [s for s in styles if s not in official_styles])
    grouped = evaluate_pool(rows, styles)
    by_style = {}
    for s in styles:
        ranked = grouped[s]
        passed = [x for x in ranked if x.get("pass_4433")]
        by_style[s] = {
            "n_peers": len(ranked),
            "n_pass": len(passed),
            "official_vacant": s not in official_styles,
            "passes": [_public_row(x) for x in passed[:limit]],
        }
    official = []
    by_code = {r.get("code"): r for ranked in grouped.values() for r in ranked}
    for r in rows or []:
        if r.get("official"):
            hit = by_code.get(r.get("code")) or {}
            official.append({
                "style": r.get("style"),
                "code": r.get("code"),
                "name": r.get("name"),
                "pass_4433": bool(hit.get("pass_4433")),
                "why_4433": hit.get("why_4433") or "",
                "ranks": hit.get("ranks") or {},
            })
    return {
        "label": LABEL,
        "rule": "investool 4433",
        "peer": PEER,
        "affects_official": False,
        "criteria": {
            "years": "近1/2/3/5年同类排名前1/4",
            "months": "近3/6个月同类排名前1/3",
        },
        "vacant_styles": vacant_styles,
        "by_style": by_style,
        "official": official,
        "note": "只用于观察空缺方向与在任基金的同类位置，不改变四关、公司门槛、正式名单或权重。合格标的不足时成长、质量、主题继续留空，不放大其他基金权重。",
    }


def _public_row(x):
    return {
        "style": x.get("style"),
        "code": x.get("code"),
        "name": x.get("name"),
        "company": x.get("company"),
        "r3m": _pct(x.get("r3m")),
        "r6m": _pct(x.get("r6m")),
        "r1y": _pct(x.get("r1y")),
        "r2y": _pct(x.get("r2y")),
        "r3y": _pct(x.get("r3y")),
        "r5y": _pct(x.get("r5y")),
        "ranks": x.get("ranks") or {},
        "pass_4433": True,
    }


def _pct(v):
    if v is None:
        return None
    return round(float(v) * 100, 2)
