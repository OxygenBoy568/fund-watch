from datetime import timedelta

from market.core import Problem

SOURCES = {
    2026: "https://investor.szse.cn/disclosure/notice/general/t20251222_618087.html",
    2027: "https://www.gov.cn/zhengce/content/202611/content_7085101.htm",
}
# Closed intervals in MMDD. Weekend make-up work days stay closed.
HOLIDAYS = {
    2026: (
        (101, 103),
        (215, 223),
        (404, 406),
        (501, 505),
        (619, 621),
        (925, 927),
        (1001, 1007),
    ),
    2027: (
        (101, 103),
        (205, 213),
        (403, 405),
        (501, 505),
        (609, 609),
        (915, 915),
        (1001, 1007),
    ),
}


def is_open(day):
    if day.year not in HOLIDAYS:
        raise Problem(f"{day.year} 年交易日历尚未配置")
    return day.weekday() < 5 and not any(
        a <= day.month * 100 + day.day <= b for a, b in HOLIDAYS[day.year]
    )


def trading_days(day, count=20):
    dates = []
    while len(dates) < abs(count):
        day += timedelta(days=1 if count > 0 else -1)
        if is_open(day):
            dates.append(day)
    return dates


def targets(day):
    return list(map(str, trading_days(day)))


def note(days):
    return "跨境基金按境内交易日估计。" + (
        "2027 年按国务院节假日安排估算，待沪深交易所公告复核。"
        if any(d.startswith("2027") for d in days)
        else ""
    )
