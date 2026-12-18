import math
import re
from collections import Counter
from datetime import date

from .core import (
    BASE,
    Problem,
    cache,
    code_ok,
    decimal,
    fetch,
    literal,
    months,
    now,
    num,
    plain,
    require,
    today,
    upstream,
)

CAT = BASE + "js/fundcode_search.js"
GUIDE = BASE + "daogou/"
MONEY = "https://api.fund.eastmoney.com/FundRank/GetHbRankList"
RANK = BASE + "data/FundGuideapi.aspx"
TYPES = dict(gp="股票", hh="混合", zq="债券", zs="指数", qdii="QDII", fof="FOF")
SCALES = ["2", "10", "50", "100", "1001"]
AGES = ["1", "2", "3", "5", "7", "71"]
RATINGS = {
    f"{k}_{n}": f"{name} {n}星"
    for k, name in zip(("cx", "sz", "zs", "ja"), ("晨星", "上证", "招商", "济安"))
    for n in range(1, 6)
}
SORT = {
    "1d": "r",
    "1w": "z",
    "1m": "1y",
    "3m": "3y",
    "ytd": "jn",
    "inception": "ln",
    "min_purchase": "minsg",
}
MSORT = {"1m": "SYL_Y", "annualized_7d": "LJJZ", "income": "DWJZ"}


def integer(p, key, default, lo=1, hi=10**9):
    s = str(p.get(key, default))
    require(
        re.fullmatch("[0-9]{1,12}", s) and lo <= int(s) <= hi, f"{key} 超出有效范围"
    )
    return int(s)


def period(p):
    v = p.get("period", "1y")
    require(v in ("1y", "6m"), "区间应为半年或一年")
    return v


def cutoff(p):
    if "as_of" not in p:
        return None
    try:
        d = date.fromisoformat(p["as_of"])
        require(str(d) == p["as_of"] and d <= today(), "截止日不能晚于今天")
        return d
    except ValueError:
        raise Problem("日期无效")


def brief(row):
    return {k: row[k] for k in ("code", "name", "type")}


def broad(t):
    return t.split("-")[0] or "未分类"


def catalog(refresh=False):
    def load():
        rows = literal(fetch(CAT, timeout=25), "r")
        upstream(isinstance(rows, list) and rows)
        items = {}
        for r in rows:
            upstream(
                isinstance(r, list)
                and len(r) >= 5
                and code_ok(r[0])
                and all(isinstance(x, str) for x in r[:5])
            )
            items[r[0]] = dict(zip(("code", "abbr", "name", "type", "pinyin"), r))
        return dict(sorted(items.items()))

    return cache.get("catalog", load, refresh)


def search(p, suggest=False):
    q = p.get("q", "").strip().casefold()
    kind = p.get("type", "")
    require(
        (2 if suggest else 0) <= len(q) <= 60 and len(kind) <= 30, "请输入有效的关键词"
    )
    rows = catalog()
    categories = Counter(broad(r["type"]) for r in rows.values())
    require(not kind or kind in categories, "无效目录类型")
    matches = []
    for code, row in rows.items():
        if kind and broad(row["type"]) != kind:
            continue
        name = row["name"].casefold()
        if q in (code, name):
            priority = 0
        elif code.startswith(q) or name.startswith(q):
            priority = 1
        elif q in name or (not suggest and q in code):
            priority = 2
        elif q in row["abbr"].casefold() or q in row["pinyin"].casefold():
            priority = 3
        else:
            continue
        matches.append((priority, code))
    if suggest:
        return dict(
            results=[brief(rows[c]) for _, c in sorted(matches)[:12]], source_url=CAT
        )
    size = integer(p, "page_size", 12, 1, 24)
    total = len(matches)
    pages = math.ceil(total / size)
    page = min(integer(p, "page", 1), max(1, pages))
    return dict(
        items=[brief(rows[c]) for _, c in matches[(page - 1) * size : page * size]],
        page=page,
        page_size=size,
        total=total,
        total_pages=pages,
        catalog_total=len(rows),
        source_url=CAT,
        categories=[dict(name=k, count=v) for k, v in categories.items()],
    )


def options():
    def opts(data):
        return [dict(value=k, label=v) for k, v in data.items()]

    def load():
        text = fetch(GUIDE, timeout=25)

        def links(pattern):
            pairs = {
                k: plain(v)
                for k, v in re.findall(
                    r'<a\b[^>]*\bid=["\']' + pattern + r'["\'][^>]*>(.*?)</a>',
                    text,
                    re.S,
                )
            }
            upstream(
                10 <= len(pairs) <= 5000
                and all(0 < len(v) <= 80 for v in pairs.values()),
                "基金公司或主题列表异常",
            )
            return opts(pairs)

        return dict(
            types=opts(TYPES),
            companies=links(r"cp_([0-9]{8})(?:_hot)?"),
            themes=links(r"tp_(BK[0-9]{6})"),
            scales=opts(
                {k: "≤ " + k + " 亿元" if k != "1001" else "> 100 亿元" for k in SCALES}
            ),
            ages=opts({k: "≤ " + k + " 年" if k != "71" else "> 7 年" for k in AGES}),
            ratings=opts(RATINGS),
            source_url=GUIDE,
        )

    return cache.get("options", load)


def parameters(p):
    view = p.get("view", "rank")
    per = period(p)
    money = view == "money"
    page = integer(p, "page", 1, 1, 100000)
    size = integer(p, "page_size", 12)
    sort, order = p.get("sort", "return"), p.get("order", "desc")
    common = set("view period page page_size sort order refresh".split())
    extra = set(
        "types company theme scale age rating min_return max_return as_of".split()
    )
    require(
        view in ("money", "rank")
        and size in (12, 24)
        and order in ("asc", "desc")
        and p.keys() <= common.union(set() if money else extra),
        "榜单参数无效",
    )
    require(sort == "return" or sort in (MSORT if money else SORT), "排序字段无效")
    info = dict(
        view=view,
        page=page,
        page_size=size,
        sort=sort,
        order=order,
        period=per,
        range_start_date=None,
        range_end_date=None,
    )
    if money:
        col = MSORT.get(sort, "SYL_1N" if per == "1y" else "SYL_6Y")
        return info, dict(
            intCompany=0,
            IsSale=1,
            MinsgType="",
            pageIndex=page,
            pageSize=size,
            orderType=order,
            strSortCol=col,
        )
    args = dict(
        dt=4,
        pi=page,
        pn=size,
        sc=SORT.get(sort, "1n" if per == "1y" else "6y"),
        st=order,
    )
    if "types" in p:
        types = set(p["types"].split(","))
        require(types <= TYPES.keys(), "基金类型无效")
        args["ft"] = ",".join(sorted(types))
    for key, field, valid in [
        ("company", "cp", r"[0-9]{8}"),
        ("theme", "tp", r"BK[0-9]{6}"),
        ("scale", "se", SCALES),
        ("age", "nx", AGES),
        ("rating", "rt", RATINGS),
    ]:
        if key in p:
            v = p[key]
            require(
                re.fullmatch(valid, v) if isinstance(valid, str) else v in valid,
                key + " 无效",
            )
            args[field] = v.replace("_", ",")
    low, high = [p.get(k, "") for k in ("min_return", "max_return")]
    require(low or high or "as_of" not in p, "需提供收益范围")
    if low or high:
        for val in (low, high):
            require(
                not val
                or (
                    len(val) <= 16
                    and re.fullmatch(
                        r"[+-]?(?:[0-9]+(?:\.[0-9]{1,2})?|\.[0-9]{1,2})", val
                    )
                    and abs(decimal(val)) <= 100000
                ),
                "涨幅最多两位小数，绝对值不超过 100000",
            )
        require(
            not (low and high) or decimal(low) <= decimal(high),
            "最低涨幅不能高于最高涨幅",
        )
        end = cutoff(p) or today()
        start = months(end, 12 if per == "1y" else 6)
        args.update(sd=str(start), ed=str(end), pr=low + "," + high, zf="diy")
        info.update(range_start_date=str(start), range_end_date=str(end))
        if sort == "return":
            args["sc"] = "diy"
    return info, args


def parse_list(data, info, args):
    money = info["view"] == "money"
    if money:
        upstream(data["ErrCode"] == 0)
    total, page, size, rows = [
        data[k]
        for k in (
            ("TotalCount", "PageIndex", "PageSize", "Data")
            if money
            else ("datacount", "pageIndex", "pageNum", "datas")
        )
    ]
    total, page, size = map(int, (total, page, size))
    upstream(
        isinstance(rows, list)
        and 0 <= len(rows) <= min(total, size)
        and size == info["page_size"]
    )
    pages = math.ceil(total / size)
    if pages and info["page"] > pages:
        return pages
    upstream(page == info["page"], "上游页码变化，请刷新列表")
    items = []
    for j, row in enumerate(rows, 1):
        if money:
            item = dict(
                code=row["FCODE"],
                name=row["SHORTNAME"],
                type="货币型",
                kind="money",
                nav_date=row["FSRQ"],
                unit_nav=None,
                return_1d_pct=None,
            )
            fields = dict(
                return_1m_pct="SYL_Y",
                return_6m_pct="SYL_6Y",
                return_1y_pct="SYL_1N",
                annualized_7d_pct="LJJZ",
                income_per_10k="DWJZ",
                min_purchase="MINSG",
                fee_pct="RATE",
            )
            item.update({k: num(row.get(v)) for k, v in fields.items()})
        else:
            row = row.split(",")
            upstream(len(row) >= 25)
            item = dict(
                code=row[0], name=row[1], type=row[3], nav_date=row[15], kind="nav"
            )
            fields = dict(
                return_ytd_pct=4,
                return_1w_pct=5,
                return_1m_pct=6,
                return_3m_pct=7,
                return_6m_pct=8,
                return_1y_pct=9,
                custom_return_pct=13,
                unit_nav=16,
                return_1d_pct=17,
                fee_pct=19,
                min_purchase=20,
                return_inception_pct=24,
            )
            item.update({k: num(row[v]) for k, v in fields.items()})
        upstream(
            code_ok(item["code"])
            and item["name"]
            and item["code"] not in [i["code"] for i in items]
        )
        item["nav_date"] = (
            str(date.fromisoformat(item["nav_date"][:10]))
            if item["nav_date"] not in (None, "", "--")
            else None
        )
        item["rank"] = (page - 1) * size + j
        item["period_return_pct"] = item["return_" + info["period"] + "_pct"]
        if "pr" in args:
            lo, hi = map(decimal, args["pr"].split(","))
            ret = decimal(item["custom_return_pct"])
            upstream(
                ret is not None
                and (lo is None or lo <= ret)
                and (hi is None or hi >= ret),
                "上游未按指定收益范围筛选，请调整条件",
            )
            item["period_return_pct"] = num(ret)
        items.append(item)
    return dict(
        **info,
        total=total,
        total_pages=pages,
        items=items,
        source_url=MONEY if money else RANK,
        source_label="天天基金 · 货币基金排行" if money else "天天基金 · 基金导购",
        fetched_at_utc=now(),
    )


def listing(p):
    info, args = parameters(p)
    money = info["view"] == "money"

    def load():
        for _ in range(2):
            raw = fetch(
                MONEY if money else RANK,
                args,
                BASE + "data/hbxfundranking.html" if money else GUIDE,
                25,
            )
            parsed = parse_list(literal(raw), info, args)
            if isinstance(parsed, dict):
                return parsed
            info["page"] = args["pageIndex" if money else "pi"] = parsed
        raise Problem("上游总页数变化，请刷新", 502)

    return cache.get(
        ("list", tuple(info.items()), tuple(args.items())),
        load,
        p.get("refresh") == "1",
    )
