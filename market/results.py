from clustering.reports import holdings
from forecasting.ranking import csv_bytes, ranked
from market.core import code_ok, require
from market.jobs import current
from market.listing import integer, period
from market.storage import load, published, run_dir


def window(rows, p):
    i = integer(p, "offset", 0, 0)
    n = integer(p, "limit", 30, 1, 100)
    return dict(
        items=rows[i : i + n],
        total=len(rows),
        next=i + n if i + n < len(rows) else None,
    )


def orderby(rows, key, order, id):
    require(order in ("asc", "desc"), "排序方向无效")
    return sorted(
        rows,
        key=lambda r: (
            r.get(key) is None,
            (r.get(key) or 0) * (1 if order == "asc" else -1),
            r[id],
        ),
    )


def forecast(parts, p):
    d = published("forecasting", p.get("run"))
    if parts == ["summary"]:
        if d:
            return load(d / "summary.json")
        return dict(
            ready=False, status=(current("forecasting")["job"] or {}).get("status")
        )
    export = len(parts) == 2 and parts[0] == "export"
    if export:
        require(
            d
            and parts[1]
            in ("ranking.csv", "dataset.json", "config.json", "rejected.json")
            and (d / parts[1]).is_file(),
            "无此导出",
            404,
        )
        if parts[1] != "ranking.csv":
            return ((d / parts[1]).read_bytes(), "application/json", parts[1])
    require(
        export
        or parts == ["excluded"]
        or parts == ["funds"]
        or (len(parts) == 2 and parts[0] == "funds" and code_ok(parts[1])),
        "无此接口",
        404,
    )
    require(d, "尚无已发布的预测结果", 409)
    if parts == ["excluded"]:
        return dict(items=load(d / "rejected.json", []) + load(d / "errors.json", []))
    sort, order = p.get("sort", "delta_nav"), p.get("order", "desc")
    rows = ranked(load(d / "ranking.json"), sort, order)
    if export:
        header = (
            (d / "ranking.csv").open(encoding="utf-8-sig").readline().strip().split(",")
        )
        return (csv_bytes(rows, header), "text/csv", "ranking.csv")
    if len(parts) == 2:
        f = next((r for r in rows if r["code"] == parts[1]), None)
        require(f, "该基金无预测结果", 404)
        detail = load(d / "funds" / (parts[1] + ".json"))
        return dict(
            run_id=d.name,
            fund=f,
            history=detail["history"],
            forecast=detail["forecast"],
        )
    q = p.get("q", "").strip().casefold()
    cat = p.get("category", "all")
    require(
        len(q) <= 60 and (cat == "all" or any(r["category"] == cat for r in rows)),
        "名称或类别无效",
    )
    rows = [
        r
        for r in rows
        if (cat == "all" or r["category"] == cat)
        and (q in r["name"].casefold() or q in r["code"])
    ]
    out = dict(run_id=d.name, total=len(rows), sort=sort, order=order)
    if "offset" in p:
        n = integer(p, "limit", 100, 1, 200)
        i = integer(p, "offset", 0, 0)
        out.update(offset=i, next_offset=i + n if i + n < len(rows) else None)
    else:
        n = integer(p, "page_size", 20, 1, 50)
        pages = max(1, (len(rows) + n - 1) // n)
        page = min(pages, integer(p, "page", 1))
        i = (page - 1) * n
        out.update(page=page, pages=pages)
    return dict(out, items=rows[i : i + n])


def clusters(parts, p):
    d = published("clustering", p.get("run"))
    if parts == ["summary"]:
        return load(d / "summary.json") if d else dict(run_id=None)
    require(d, "归类结果未发布", 404)
    level = p.get("level", "fine")
    require(level in ("major", "fine"), "层级无效")
    major = level == "major"
    prefix = "major-" if major else ""
    if not major:
        d = run_dir("clustering", load(d / "summary.json")["fine_run_id"])
    if (
        len(parts) == 3
        and parts[0] == "groups"
        and code_ok(parts[1])
        and parts[2] in ("members", "holdings")
    ):
        rows = load(d / (prefix + "members") / (parts[1] + ".json"))
        require(rows, "类目不存在", 404)
        if parts[2] == "holdings":
            member = next((m for m in rows if m["code"] == p.get("code")), None)
            require(member, "非本类成员", 404)
            return holdings(
                member["code"], load(d / "summary.json")["as_of"], member["type"]
            )
        key = p.get("sort", "6m" if major else "corr")
        require(key in ("6m", "1y", "corr", "gap"), "排序字段无效")
        return window(
            orderby(
                rows, key, p.get("order", "asc" if key == "gap" else "desc"), "code"
            ),
            p,
        )
    rows = load(d / (prefix + "groups.json"))
    if major:
        patch = load(d / "major-1m.json", {})
        rows = [dict(r, **{"1m": r.get("1m", patch.get(r["id"]))}) for r in rows]
    if parts == ["group-metrics"]:
        require(major, "评分仅支持主要类目")
        return dict(
            items=[
                {k: r.get(k) for k in ("id", "type", "count", "1m", "6m", "1y")}
                for r in rows
            ]
        )
    require(parts == ["groups"], "无此接口", 404)
    per = period(p)
    if "parent" in p:
        require(not major and code_ok(p["parent"]), "parent 仅用于基础组")
        main = published("clustering", p.get("run"))
        parent = next(
            (g for g in load(main / "major-groups.json") if g["id"] == p["parent"]),
            None,
        )
        require(parent, "类目不存在", 404)
        rows = [r for r in rows if r["id"] in parent["children"]]
    rows = [
        r
        for r in rows
        if ("type" not in p or r["type"] in p["type"])
        and (p.get("multi") != "1" or r["count"] > 1)
    ]
    if "ids" in p:
        ids = p["ids"].split(",")
        require(len(ids) <= 100 and all(map(code_ok, ids)), "类目编号无效")
        table = {r["id"]: r for r in rows}
        rows = [table[k] for k in dict.fromkeys(ids) if k in table]
    else:
        rows = orderby(rows, per, p.get("order", "desc"), "id")
    out = window(rows, p)
    out["items"] = [
        dict(
            {k: v for k, v in g.items() if k not in ("charts", "children")},
            chart=g["charts"][per],
        )
        for g in out["items"]
    ]
    return out
