import re
import time
from datetime import date

from market.core import F10, fetch, literal, num, plain, upstream
from market.storage import DATA, read, save

API = "https://api.fund.eastmoney.com/f10/"
MOB = "https://fundmobapi.eastmoney.com/FundMNewApi/FundMN"


def get(endpoint, **params):
    return fetch(endpoint, params, F10, direct=True)


def mobile(c, action, **kwargs):
    data = literal(
        get(
            MOB + action,
            FCODE=c,
            deviceid="Wap",
            plat="Wap",
            product="EFund",
            version="6.3.0",
            **kwargs,
        )
    )
    upstream(data["Success"] is True)
    return data


def profile(c, a):
    path = DATA / "clustering/cache" / a / "profiles" / (c + ".json")
    if path.exists():
        return read(path)
    r = mobile(c, "DetailInformation")["Datas"]
    upstream(r["FCODE"] == c)
    out = {
        k: r.get(k) for k in "FCODE FULLNAME JJGSID INDEXCODE INDEXNAME BENCH".split()
    }
    save(path, out)
    return out


def announcements(items, a):
    result = {}
    for row in items:
        title = re.sub(r"\s+", "", row.get("TITLE") or "")
        match = re.search(
            r"(20\d\d)年(?:(?:第?([一二三四1-4])季度)|(?:中期|半年度)|(?:年?度))报告(?:[（(]更新[）)])?$",
            title,
        )
        key = row.get("ID") or ""
        pub = (row.get("PUBLISHDATE") or "")[:10]
        if not match or not re.fullmatch(r"AN\d+", key):
            continue
        try:
            date.fromisoformat(pub)
        except ValueError:
            continue
        q = match[2]
        suffix = (
            ["03-31", "06-30", "09-30", "12-31"]["一二三四1234".index(q) % 4]
            if q
            else ("06-30" if re.search("中期|半年度", title) else "12-31")
        )
        period = match[1] + "-" + suffix
        if pub > a or period > a:
            continue
        refs = result.setdefault(period, {})
        kind = "quarter" if q else "full"
        if refs.get(kind, {}).get("published", "") <= pub:
            refs[kind] = dict(
                id=key,
                title=title,
                published=pub,
                url=f"https://pdf.dfcfw.com/pdf/H2_{key}_1.pdf",
            )
    return {p: result[p] for p in sorted(result, reverse=True)[:4]}


def full_stocks(c, p):
    text = get(
        F10 + "FundArchivesDatas.aspx",
        type="jjcc",
        code=c,
        topline=10000,
        year=p[:4],
        month=int(p[5:7]),
    )
    for chunk in re.split("<h4", text)[1:]:
        if p not in chunk.split("</h4>")[0]:
            continue
        body = re.search("<tbody[^>]*>(.*?)</tbody>", chunk, re.S)
        if not body:
            continue
        rows = []
        for tr in re.findall("<tr[^>]*>(.*?)</tr>", body[1], re.S):
            cells = [plain(x) for x in re.findall("<td[^>]*>(.*?)</td>", tr, re.S)]
            if len(cells) < 4:
                continue
            weight = next((num(v) for v in cells[3:] if "%" in v), None)
            rows.append(dict(code=cells[1], name=cells[2], weight=weight))
        if rows:
            return rows
    return None


def parse_buckets(text):
    # Keep column boundaries. A PDF can split the ratio header across lines,
    # and the next table often has the same header but lists securities.
    key = "按债券品种分类的债券投资组合"
    section = text.partition(key)[2][:2300]
    section = re.split(r"前五[名大]债券|报告期末按公允价值", section)[0]
    body, marker, _ = section.partition("合计")
    head = re.sub(r"\s+", "", body[:370])
    if not marker or not re.search(r"占基金资产.{0,60}?净值比例", head):
        return []
    rows = []
    pattern = re.compile(
        r"(?<!\S)(?:(?:\d{1,2})\s*|(?=其中))"
        r"((?:其中[：:]?)?[\u4e00-\u9fff（）()、]+?)\s+"
        r"(?:[-—]|[\d,]+(?:\.\d+)?)\s+([-—]|[+-]?\d+(?:\.\d+)?)\s*[%％]?"
    )
    for match in pattern.finditer(body):
        name = re.sub(r"^其中[：:]?", "其中 · ", match[1])
        rows.append(dict(name=name, weight=num(match[2])))
    return rows


def buckets(ref):
    text = ""
    for i in range(1, 15):
        data = literal(
            get(
                "https://np-cnotice-stock.eastmoney.com/api/content/ann",
                art_code=ref["id"],
                client_source="web",
                page_index=i,
            )
        )["data"]
        content = data.get("notice_content") or ""
        if not content:
            break
        text += content
        rows = parse_buckets(text)
        if rows:
            return rows
        if i >= int(data.get("page_size") or 14):
            break
    return []


def positions(data, p):
    upstream(data.get("Expansion") == p, "持仓期末不匹配")
    data = data["Datas"]

    def rows(k, limit, a, b, w):
        return [
            dict(code=r.get(a), name=r.get(b), weight=num(r.get(w)))
            for r in (data.get(k) or [])[:limit]
        ]

    return dict(
        stocks=rows("fundStocks", 10, "GPDM", "GPJC", "JZBL"),
        bonds=rows("fundboods", 5, "ZQDM", "ZQMC", "ZJZBL"),
        target_etf=data.get("ETFSHORTNAME"),
        target_code=data.get("ETFCODE"),
    )


def holdings(c, a, t):
    path = DATA / "clustering/cache" / a / "reports-v1" / (c + ".json")
    cached = read(path)
    if cached and (
        (
            cached["periods"]
            and not cached["warnings"]
            and not any(p["warnings"] for p in cached["periods"])
        )
        or time.time() - path.stat().st_mtime < 180
    ):
        return cached
    response = literal(get(API + "JJGG", fundcode=c, pageIndex=1, pageSize=40, type=3))
    upstream(response["ErrCode"] == 0 and isinstance(response["Data"], list))
    periods = announcements(response["Data"], a)
    result = dict(
        code=c,
        as_of=a,
        index=None,
        source=F10 + "ccmx_" + c + ".html",
        warnings=[],
        periods=[],
    )

    def attempt(warnings, label, fn, fallback):
        try:
            return fn()
        except Exception:
            warnings.append("未取得" + label)
            return fallback

    warnings = result["warnings"]
    result["index"] = attempt(
        warnings, "当前跟踪指数", lambda: profile(c, a)["INDEXNAME"], None
    )
    alloc = (
        attempt(warnings, "资产配置", lambda: mobile(c, "AssetAllocation")["Datas"], [])
        if periods
        else []
    )
    industries = {}
    for p, refs in periods.items():
        w = []
        x = dict(
            period=p,
            reports=refs,
            stocks=[],
            bonds=[],
            buckets=[],
            allocations=[],
            industries=[],
            full_stocks=None,
            target_etf=None,
            target_code=None,
            warnings=w,
        )
        x.update(
            attempt(
                w,
                "当期持仓",
                lambda: positions(mobile(c, "InverstPosition", DATE=p), p),
                {},
            )
        )
        row = next((r for r in alloc if r["FSRQ"] == p), {})
        x["allocations"] = [
            dict(name=name, weight=num(row[k]))
            for k, name in zip(
                ["GP", "ZQ", "HB", "JJ"], ["股票", "债券", "现金", "基金"]
            )
            if num(row.get(k)) is not None
        ]
        if not x["allocations"]:
            w.append("未取得当期资产配置")
        year = p[:4]
        if year not in industries:
            industries[year] = attempt(
                warnings,
                year + " 年行业配置",
                lambda: literal(get(API + "HYPZ/", fundCode=c, year=year))["Data"][
                    "QuarterInfos"
                ],
                [],
            )
        sector = next((r["HYPZInfo"] for r in industries[year] if r["JZRQ"] == p), [])
        x["industries"] = [
            dict(name=r["HYMC"], weight=num(r.get("ZJZBL")))
            for r in sector
            if r.get("HYMC") and "合计" not in r["HYMC"]
        ]
        if "full" in refs:
            x["full_stocks"] = attempt(w, "完整股票表", lambda: full_stocks(c, p), None)
            if not x["full_stocks"] and "未取得完整股票表" not in w:
                w.append("未取得完整股票表")
        if "quarter" in refs and ("债" in t or "固收" in t):
            x["buckets"] = attempt(w, "券种分类", lambda: buckets(refs["quarter"]), [])
            if not x["buckets"]:
                w.append("券种表缺失或不完整")
        result["periods"].append(x)
    save(path, result)
    return result
