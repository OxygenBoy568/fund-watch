import gzip
import hashlib
import re
from datetime import date

from forecasting.dataset import capture
from forecasting.sample import category, levels
from market.core import months, require
from market.history import parse
from market.listing import brief, catalog
from market.storage import digest, file_hash, freeze, read, run_dir, save

TYPES = ["股票", "股票指数", "混合", "债券"]


def candidates(rows):
    groups = {}
    for r in rows:
        cat = category(r["type"])
        if cat not in TYPES:
            continue
        name = re.sub(r"\s+|[（(](?:前端|后端)[）)]", "", r["name"])
        family = re.sub("[A-Z]类?$", "", name)
        key = cat, family
        order = (not name.endswith("A"), "后端" in r["name"], r["code"])
        if key not in groups or order < groups[key][0]:
            groups[key] = (order, dict(r, category=cat, family=family))
    return [
        groups[k][1]
        for k in sorted(
            groups,
            key=lambda k: hashlib.sha256(
                ("20261101:" + ":".join(k)).encode()
            ).hexdigest(),
        )
    ]


def aligned(text, code, days):
    snap = parse(text, code)
    rows = [x for x in snap["rows"] if days[0] <= x[0] <= days[-1]]
    if snap["kind"] == "money" or [x[0] for x in rows] != days:
        raise ValueError("实际净值与基准日期轴不一致")
    return [r["total_return_index"] for r in levels(rows, "legacy")[0]]


def prepare(d, args):
    v2 = bool(args.source_run)
    src = run_dir("evaluation", args.source_run) if v2 else d
    if v2:
        require((src / "windows.json").exists(), "原实验数据不存在")
        previous = read(src / "windows.json")
        freeze(
            d / "source.json",
            dict(
                source_run=src.name,
                input_hash=digest(read(src / "series.json")),
                windows=digest(previous),
            ),
        )
        end = date.fromisoformat(previous["days"][-1])
        first = date.fromisoformat(previous["origins"][0]["date"])
        pool = read(src / "funds.json")
    else:
        end = date.fromisoformat(args.as_of)
        first = months(end, 12)
        rows = read(d / "catalog.json") or [brief(r) for r in catalog().values()]
        freeze(d / "catalog.json", rows)
        pool = candidates(rows)

    def raw(c):
        if not v2:
            return capture(d, c, False)
        path = src / "raw" / (c + ".js.gz")
        require(
            file_hash(path) == read(src / "fetches" / (c + ".json"))["sha256"],
            "原始文件校验失败",
        )
        return gzip.decompress(path.read_bytes()).decode()

    axis = [x[0] for x in parse(raw("000001"), "000001")["rows"] if x[0] <= end]
    if v2:
        start = axis.index(first) - 239
        require(start >= 0, "历史不足 240 点")
        axis = axis[start:]
        origins = [
            dict(o, index=axis.index(date.fromisoformat(o["date"])))
            for o in previous["origins"]
        ]
    else:
        axis = [x for x in axis if x >= first]
        origins = [
            dict(phase=phase, index=i, date=str(axis[i]))
            for phase, idx in [
                ("validation", range(119, 160, 5)),
                ("test", range(180, len(axis) - 20, 5)),
            ]
            for i in idx
            if i + 20 < len(axis)
        ]
    require(
        any(o["phase"] == "test" for o in origins)
        and max(o["index"] + 20 for o in origins if o["phase"] == "validation")
        < min(o["index"] for o in origins if o["phase"] == "test"),
        "验证与测试窗口不满足隔离要求",
    )
    windows = dict(days=list(map(str, axis)), origins=origins)
    freeze(d / "windows.json", windows)
    left = {
        k: args.fund_count // 4 + int(i < args.fund_count % 4)
        for i, k in enumerate(TYPES)
    }
    series, funds, rejected = {}, [], []
    for f in pool:
        if not v2 and not left[f["category"]]:
            continue
        c = f["code"]
        try:
            series[c] = aligned(raw(c), c, axis)
        except (ValueError, KeyError, TypeError) as e:
            rejected.append(dict(f, reason=str(e)))
            continue
        funds.append(f)
        left[f["category"]] -= 1
    save(d / "rejected.json", rejected)
    require(funds and (v2 or sum(left.values()) == 0), "可用样本未达到实验配额")
    freeze(d / "funds.json", funds)
    freeze(d / "series.json", series)
    return windows, funds, series
