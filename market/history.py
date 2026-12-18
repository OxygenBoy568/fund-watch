import re
from datetime import date, datetime
from decimal import Decimal as D
from xml.sax.saxutils import escape

from .core import (
    BASE,
    SH,
    Problem,
    cache,
    decimal,
    fetch,
    literal,
    months,
    now,
    num,
    plain,
    upstream,
)


def url(code):
    return BASE + "pingzhongdata/" + code + ".js"


def parse(text, code, trim=False):
    get = lambda key: literal(text, key)
    name = get("fS_name")
    upstream(
        get("fS_code") == code and isinstance(name, str) and name, "净值历史身份不符"
    )
    money = get("ishb") is True
    values = get("Data_millionCopiesIncome" if money else "Data_netWorthTrend")
    upstream(isinstance(values, list) and len(values) >= 2, "可用净值历史不足两条")
    rows = []
    for item in values:
        if money:
            stamp, inc = item[:2]
            inc = decimal(inc)
            upstream(inc is not None and inc > -10000)
            nav, rate, event = D(1), inc / 100, ""
        else:
            stamp = item["x"]
            nav, rate, event = (
                decimal(item["y"]),
                decimal(item["equityReturn"]),
                item.get("unitMoney") or "",
            )
        day = datetime.fromtimestamp(stamp / 1000, SH).date()
        upstream(
            nav is not None
            and nav > 0
            and rate is not None
            and (not rows or day > rows[-1][0]),
            "净值缺失或披露日顺序异常",
        )
        rows.append((day, nav, rate, event))
    day, nav, rate, _ = rows[-1]
    if trim:
        start = months(day, 12)
        i = next(i for i, v in enumerate(rows) if v[0] >= start)
        rows = rows[max(i - 1, 0) :]
    annual = get("Data_sevenDaysYearIncome") if money else None
    q = dict(
        code=code,
        name=name,
        nav_date=str(day),
        unit_nav=None if money else str(nav),
        daily_return_pct=None if money else str(rate),
        accumulated_nav=None,
        return_1m_pct=num(get("syl_1y")),
        return_6m_pct=num(get("syl_6y")),
        return_1y_pct=num(get("syl_1n")),
        income_per_10k=str(rate * 100) if money else None,
        annualized_7d_pct=num(annual[-1][1])
        if annual and annual[-1][0] == stamp
        else None,
        source="天天基金",
        source_url=url(code),
        page_attribution=None,
        fetched_at_utc=now(),
    )
    return dict(quote=q, kind="money" if money else "nav", rows=rows)


def snapshot(code, refresh=False, timeout=12):
    return cache.get(
        ("history", code),
        lambda: parse(fetch(url(code), direct=True, timeout=timeout), code, True),
        refresh,
    )


def page_quote(code, timeout=12):
    uri = BASE + code + ".html"
    text = fetch(uri, timeout=timeout)
    title = re.search(r"<title>\s*([^<]+?)\s*[(（]([0-9]{6})[)）]", text)
    upstream(title and title[2] == code, "未找到匹配的基金详情")
    a, b, c = [
        re.sub(
            r"\s+",
            " ",
            plain(
                re.search(
                    "dataItem0" + str(i) + r"[^>]*>(.*?)</dl>",
                    re.sub("<!--.*?-->", "", text, flags=re.S),
                    re.S,
                )[1]
            ),
        )
        for i in (1, 2, 3)
    ]
    m = re.search(
        r"单位净值\s*[(（]\s*(\d{4}-\d\d-\d\d)\s*[)）]\s*([\d.]+)\s*([+\-.\d]*%?)", a
    )
    total = re.search(r"累计净值\s*([\d.]+)", b)
    upstream(m and total and decimal(m[2]) and decimal(total[1]), "页面未披露完整净值")

    def pct(block, label):
        p = re.search(label + r"\s*[：:]\s*([+\-.\d]+)%", block)
        return num(p[1]) if p else None

    return dict(
        code=code,
        name=title[1].strip(),
        nav_date=date.fromisoformat(m[1]).isoformat(),
        unit_nav=num(m[2]),
        accumulated_nav=num(total[1]),
        daily_return_pct=num(m[3]),
        return_1m_pct=pct(a, "近1月"),
        return_1y_pct=pct(a, "近1年"),
        return_6m_pct=pct(c, "近6月"),
        fetched_at_utc=now(),
        source="天天基金",
        source_url=uri,
        page_attribution="东方财富 Choice" if "choice" in text.lower() else None,
    )


def quote(code, refresh=False, timeout=12):
    try:
        return cache.get(("quote", code), lambda: page_quote(code, timeout), refresh)
    except Problem:
        snap = snapshot(code, refresh, timeout)
        if snap["kind"] == "money":
            return snap["quote"]
        raise


def factor(prev, row, mode="market", money=False):
    _, nav, rate, event = row
    ratio, reported = nav / prev, 1 + rate / 100
    event = re.sub(r"\s", "", event)
    method = "净值比"
    if money:
        return reported, "万份收益"
    match = re.search(r"每([\d.]*)份(?:基金份额)?派现金([\d.]+)元", event)
    if match and (mode == "model" or "每份派现金" in event):
        count = D(match[1] or 1)
        if count <= 0:
            raise ValueError("派现份数无效")
        ratio = (nav + D(match[2]) / count) / prev
        method = "分红复权"
    elif event or abs(ratio - reported) > D("0.002"):
        if mode != "market" and not re.search(
            "拆分|折算" + ("|分红|派现|红利" if mode == "model" else ""), event
        ):
            raise ValueError("净值变动或分红事件无法核实")
        ratio, method = reported, "披露日收益"
    if not ratio.is_finite() or ratio <= 0:
        raise ValueError("收益因子无效")
    return ratio, method


def series(snap, period="1y", as_of=None):
    rows = snap["rows"]
    q = snap["quote"]
    end = as_of or rows[-1][0]
    start = months(end, 6 if period == "6m" else 12)
    rows = [r for r in rows if r[0] <= end]
    i = max((j for j, r in enumerate(rows) if r[0] <= start), default=0)
    rows = rows[i:]
    upstream(len(rows) > 1, "该区间内历史观测不足")
    current = peak = D(1)
    peak_day = rows[0][0]
    draw = D(0)
    high = low = None
    points = []
    for i, row in enumerate(rows):
        day = row[0]
        if i:
            current *= factor(rows[i - 1][1], row, money=snap["kind"] == "money")[0]
        if current >= peak:
            peak, peak_day = current, day
        loss = (peak - current) / peak
        if loss > draw:
            draw, high, low = loss, str(peak_day), str(day)
        points.append(dict(date=str(day), return_pct=f"{(current - 1) * 100:.4f}"))
    return dict(
        code=q["code"],
        name=q["name"],
        period=period,
        requested_start_date=str(start),
        requested_end_date=str(end),
        actual_start_date=str(rows[0][0]),
        latest_nav_date=str(day),
        complete_window=rows[0][0] <= start,
        end_return_pct=f"{(current - 1) * 100:.2f}",
        max_drawdown_pct=f"{draw * 100:.2f}",
        max_drawdown_start_date=high,
        max_drawdown_end_date=low,
        published_period_return_pct=q["return_" + period + "_pct"]
        if str(day) == q["nav_date"]
        else None,
        source_url=q["source_url"],
        points=points,
    )


def combined(code, period, refresh=False, timeout=12):
    q = quote(code, refresh, timeout)
    try:
        s = snapshot(code, refresh, timeout)
        other = s["quote"]
        upstream(
            q["nav_date"] == other["nav_date"]
            and decimal(q["unit_nav"]) == decimal(other["unit_nav"]),
            "网页与历史的日期或净值不一致",
        )
        return dict(quote=q, series=series(s, period), series_error=None)
    except (ValueError, Problem) as e:
        return dict(quote=q, series=None, series_error=str(e))


def svg(s):
    points = s["points"]
    y = [float(p["return_pct"]) for p in points]
    lo, hi = min(y), max(y)
    xy = " ".join(
        f"{40 + i * 800 / (len(y) - 1):.2f},{310 - 240 * (v - lo) / max(hi - lo, 0.0001):.2f}"
        for i, v in enumerate(y)
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 370"><rect width="100%" height="100%" fill="white"/>
    <text x="40" y="36" font-size="20">{escape(s["name"])} ({s["code"]}) · 累计收益 {s["end_return_pct"]}%</text>
    <polyline points="{xy}" stroke="#285a80" stroke-width="2.3" fill="none"/>
    <text x="40" y="350">{points[0]["date"]} — {points[-1]["date"]}　最大回撤 {s["max_drawdown_pct"]}%</text></svg>"""
