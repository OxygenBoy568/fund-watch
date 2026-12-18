from concurrent.futures import ThreadPoolExecutor

from forecasting.detail import detail, queue

from . import history, jobs, results
from . import listing as lists
from .core import Problem, cache, code_ok, now, require

requests = ThreadPoolExecutor(4)


def codes(p, limit):
    values = list(dict.fromkeys(p.get("codes", "").split(",")))
    require(
        1 <= len(values) <= limit and all(map(code_ok, values)),
        f"请输入 1～{limit} 个六位基金代码",
    )
    return values


def post(parts, body):
    require(isinstance(body, dict), "请求须为 JSON 对象")
    if len(parts) == 2 and parts[0] == "fund-details" and code_ok(parts[1]):
        require(
            body.keys() <= {"refresh"} and type(body.get("refresh", False)) == bool,
            "refresh 应为布尔值",
        )
        return 200, detail(parts[1], body.get("refresh", False))
    if parts in (["forecast", "jobs"], ["clusters", "jobs"]):
        out = jobs.launch(
            "forecasting" if parts[0] == "forecast" else "clustering", body
        )
        return (202 if out["created"] else 200), out
    raise Problem("接口不存在", 404)


def get(parts, p):
    refresh = p.get("refresh") == "1"
    if parts == ["health"]:
        return dict(status="ok", cache_seconds=cache.ttl, server_time_utc=now())
    if parts == ["search"]:
        return lists.search(p, True)
    if parts == ["catalog"]:
        return lists.search(p)
    if parts == ["catalog", "types"]:
        keys = codes(p, 256)
        table = lists.catalog()
        return dict(types={k: table.get(k, {}).get("type") or "未分类" for k in keys})
    if parts == ["list", "options"]:
        return lists.options()
    if parts == ["list"]:
        return lists.listing(p)
    if parts == ["quotes"]:
        q, e = [], []
        tasks = [(c, requests.submit(history.quote, c, refresh)) for c in codes(p, 12)]
        for c, t in tasks:
            try:
                q.append(t.result())
            except Problem as exc:
                e.append(dict(code=c, error=str(exc)))
        return dict(quotes=q, errors=e)
    if len(parts) == 2 and code_ok(parts[1]):
        c = parts[1]
        per = lists.period(p)
        if parts[0] == "overview":
            end = lists.cutoff(p)
            entry = lists.catalog().get(c)
            require(entry, "基金不在目录中", 404)
            out = dict(
                lists.brief(entry),
                period=per,
                source_url=history.url(c),
                series=None,
                error=None,
                fetched_at_utc=now(),
            )
            money = "货币" in entry["type"]
            try:
                snap = history.snapshot(c, refresh)
                money = snap["kind"] == "money"
                s = history.series(snap, per, end)
                out.update(
                    series=s,
                    latest_nav_date=s["latest_nav_date"],
                    fetched_at_utc=snap["quote"]["fetched_at_utc"],
                )
            except (Problem, ValueError) as e:
                out["error"] = str(e)
            return dict(
                out,
                return_basis="money_income_estimate" if money else "adjusted_nav",
                basis_label="万份收益复利估算" if money else "复权累计收益",
            )
        if parts[0] == "funds":
            return history.combined(c, per, refresh)
        if parts[0] == "chart":
            s = history.series(history.snapshot(c), per)
            return (history.svg(s).encode(), "image/svg+xml", f"{c}_{per}.svg")
    if len(parts) == 4 and parts[0] == "fund-details" and parts[2] == "jobs":
        return queue.get(parts[1], parts[3])
    if parts[0] in ("forecast", "clusters"):
        if parts[1:] == ["jobs"]:
            return jobs.current(
                "forecasting" if parts[0] == "forecast" else "clustering"
            )
        return (results.forecast if parts[0] == "forecast" else results.clusters)(
            parts[1:], p
        )
    raise Problem("接口不存在", 404)
