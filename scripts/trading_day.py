"""A 股交易日：上证指数最近交易日，以及上交所休市日历。

最近交易日主源 push2his.eastmoney.com，备用 91.push2his.eastmoney.com。
取不到就返回 None，不编造日期。

休市判断用周末 + 上交所公布的节假日休市安排（2026、2027）。
未收录年份只按周末判断，不编造未公布的节假日。
"""
import datetime as dt
import json
import urllib.request

URLS = [
    "https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=1.000001&klt=101&fqt=1&lmt=5&end=20500101&fields1=f1&fields2=f51",
    "https://91.push2his.eastmoney.com/api/qt/stock/kline/get?secid=1.000001&klt=101&fqt=1&lmt=5&end=20500101&fields1=f1&fields2=f51",
]
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"}

# 上交所节假日休市区间（含首尾）。周末另判。来源：上交所年度休市安排。
SSE_CLOSED_RANGES = (
    # 2026 上证公告〔2025〕45号
    (dt.date(2026, 1, 1), dt.date(2026, 1, 3)),
    (dt.date(2026, 2, 15), dt.date(2026, 2, 23)),
    (dt.date(2026, 4, 4), dt.date(2026, 4, 6)),
    (dt.date(2026, 5, 1), dt.date(2026, 5, 5)),
    (dt.date(2026, 6, 19), dt.date(2026, 6, 21)),
    (dt.date(2026, 9, 25), dt.date(2026, 9, 27)),
    (dt.date(2026, 10, 1), dt.date(2026, 10, 7)),
    # 2027 上交所 2026-12-23 通知
    (dt.date(2027, 1, 1), dt.date(2027, 1, 3)),
    (dt.date(2027, 2, 5), dt.date(2027, 2, 13)),
    (dt.date(2027, 4, 3), dt.date(2027, 4, 5)),
    (dt.date(2027, 5, 1), dt.date(2027, 5, 5)),
    (dt.date(2027, 6, 9), dt.date(2027, 6, 9)),
    (dt.date(2027, 9, 15), dt.date(2027, 9, 15)),
    (dt.date(2027, 10, 1), dt.date(2027, 10, 7)),
)
CALENDAR_YEARS = (2026, 2027)
CALENDAR_SOURCE = "上交所休市安排（2026、2027）+ 周末"


def latest_trading_day():
    for url in URLS:
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=20) as r:
                payload = json.loads(r.read().decode("utf-8", "ignore"))
            klines = ((payload.get("data") or {}).get("klines") or [])
            if not klines:
                continue
            day = str(klines[-1]).split(",")[0]
            if len(day) == 10 and day[4] == "-" and day[7] == "-":
                return day
        except Exception:
            continue
    return None


def as_date(value):
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    return dt.date.fromisoformat(str(value)[:10])


def is_weekend(day):
    return as_date(day).weekday() >= 5


def is_sse_holiday(day):
    d = as_date(day)
    return any(start <= d <= end for start, end in SSE_CLOSED_RANGES)


def is_trading_day(day):
    """A 股交易日：非周末，且不在已公布的上交所节假日休市区间。"""
    d = as_date(day)
    if is_weekend(d):
        return False
    if is_sse_holiday(d):
        return False
    return True


def next_trading_day(day, inclusive=False):
    """下一个交易日。inclusive=True 且当天已是交易日时返回当天。"""
    d = as_date(day)
    if not inclusive:
        d += dt.timedelta(days=1)
    for _ in range(40):
        if is_trading_day(d):
            return d
        d += dt.timedelta(days=1)
    raise RuntimeError("40 日内找不到下一个交易日")


def roll_to_trading_day(day):
    """若当天休市，顺延至下一个交易日；已是交易日则不动。"""
    return next_trading_day(day, inclusive=True)


def last_trading_day_on_or_before(day):
    """当天或之前最近的交易日。只用于接口失败时的日历回退。"""
    d = as_date(day)
    for _ in range(40):
        if is_trading_day(d):
            return d
        d -= dt.timedelta(days=1)
    raise RuntimeError("40 日内找不到上一个交易日")
