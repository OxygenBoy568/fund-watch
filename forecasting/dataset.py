import gzip
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from market.core import Problem, fetch, months, require
from market.history import parse, url
from market.listing import brief, catalog
from market.storage import (
    ROOT,
    atomic,
    digest,
    file_hash,
    freeze,
    progress,
    read,
    run_dir,
    save,
)

from .calendar import SOURCES, targets
from .sample import RULES, Excluded, prepare, reference, sample


def capture(d, c, direct=True):
    file = d / "raw" / f"{c}.js.gz"
    info = d / "fetches" / f"{c}.json"
    if file.exists() and info.exists():
        require(file_hash(file) == read(info)["sha256"], "原始净值文件已改变")
        return gzip.decompress(file.read_bytes()).decode()
    for attempt in range(3):
        try:
            meta = {}
            text = fetch(url(c), timeout=15, direct=direct, meta=meta)
            atomic(file, gzip.compress(text.encode(), mtime=0))
            save(info, dict(meta, sha256=file_hash(file)))
            return text
        except Problem:
            if attempt == 2:
                raise Excluded("fetch_failed", "三次请求净值均失败")
            time.sleep(attempt + 1)


def validate(d, deep=False):
    meta = read(d / "dataset.json")
    require(
        meta
        and all(
            (d / k).is_file() and file_hash(d / k) == v
            for k, v in meta["hashes"].items()
        ),
        "冻结样本校验失败",
    )
    require(
        all(meta.get(k) == v for k, v in read(d / "request.json").items()),
        "数据摘要与冻结请求不符",
    )
    if deep:
        for c, expected in read(d / "prepared_hashes.json").items():
            file = d / "prepared" / (c + ".json.gz")
            require(
                file.is_file() and file_hash(file) == expected, "净值预处理结果已改变"
            )
        for info in (d / "fetches").glob("*.json"):
            raw = d / "raw" / (info.stem + ".js.gz")
            require(
                raw.is_file() and file_hash(raw) == read(info)["sha256"],
                "原始净值已改变",
            )
    return meta


def parquet(d, funds):
    import pyarrow as pa
    import pyarrow.parquet as pq

    tmp = d / "nav.tmp"
    writer = None
    try:
        for i in range(0, len(funds), 100):
            rows = []
            for f in funds[i : i + 100]:
                base = {k: f[k] for k in ("code", "name", "category", "family")}
                rows.extend(
                    dict(base, **o)
                    for o in read(d / "prepared" / (f["code"] + ".json.gz"))[
                        "observations"
                    ]
                )
            table = pa.Table.from_pylist(rows)
            if not writer:
                writer = pq.ParquetWriter(tmp, table.schema)
            writer.write_table(table)
    finally:
        if writer:
            writer.close()
    tmp.replace(d / "nav.parquet")


def build(d, args, forecast=True):
    request = read(d / "request.json")
    a = date.fromisoformat(request["as_of"]) if request else reference()
    source = getattr(args, "source_pool", "all")
    dates = targets(a) if forecast else []
    manifest = dict(
        as_of=str(a),
        sample_fraction=args.sample_fraction,
        sample_seed=args.sample_seed,
        source_pool=source,
        rules=RULES,
        implementation=[
            file_hash(ROOT / k)
            for k in (
                "market/history.py",
                "forecasting/sample.py",
                "forecasting/calendar.py",
            )
        ],
    )
    freeze(d / "request.json", manifest)
    if (d / "dataset.json").is_file():
        data = validate(d, deep=True)
        progress(
            d,
            "ready",
            "ready",
            "已核实冻结数据",
            as_of=str(a),
            **{
                k: data[k]
                for k in (
                    "attempted",
                    "requested_count",
                    "fund_count",
                    "excluded_count",
                    "catalog_count",
                )
            },
        )
        return data
    axis = None
    if source != "all":
        old = run_dir("evaluation", source)
        rows = read(old / "funds.json")
        require(rows, "旧实验样本不存在")
        snap = parse(capture(d, "000001"), "000001")
        axis = [o[0] for o in snap["rows"] if months(a, 12) <= o[0] <= a]
        require(len(axis) >= 220 and axis[-1] == a, "基准日期不足或日期不符")
    else:
        rows = read(d / "catalog.json") or [brief(r) for r in catalog().values()]
    freeze(d / "catalog.json", rows)
    candidates = (
        sample(rows, args.sample_fraction, args.sample_seed)
        if source == "all"
        else rows
    )
    freeze(d / "candidates.json", candidates)
    freeze(d / "selection.json", dict(catalog=digest(rows), sample=digest(candidates)))
    old_hash = read(d / "prepared_hashes.json", {})
    counts = dict(
        attempted=0,
        requested_count=len(candidates),
        fund_count=0,
        excluded_count=0,
        catalog_count=len(rows),
    )
    progress(d, "running", "checking", "正在检查历史净值", **counts)

    def check(r):
        c = r["code"]
        file = d / "prepared" / (c + ".json.gz")
        flag = d / "checks" / (c + ".json")
        check = read(flag)
        if check and check.get("sha256"):
            h = file_hash(file)
            require(h == check["sha256"] == old_hash.get(c, h), "预处理文件校验失败")
            return check
        if check and check.get("reason_code") != "fetch_failed":
            return check
        try:
            text = capture(d, c)
            try:
                snap = parse(text, c)
            except Exception:
                raise Excluded("no_daily_nav", "没有可验证的日净值")
            data = prepare(snap, a, r, forecast, axis)
            save(file, data)
            result = dict(
                fund=data["fund"], actions=data["actions"], sha256=file_hash(file)
            )
        except Excluded as e:
            result = dict(r, reason=str(e), reason_code=e.code)
        save(flag, result)
        return result

    funds, rejected, actions, hashes = [], [], {}, {}
    with ThreadPoolExecutor(args.fetch_workers) as pool:
        for i, x in enumerate(pool.map(check, candidates), 1):
            if "fund" in x:
                c = x["fund"]["code"]
                funds.append(x["fund"])
                hashes[c] = x["sha256"]
                if x["actions"]:
                    actions[c] = x["actions"]
            else:
                rejected.append(x)
            counts.update(
                attempted=i, fund_count=len(funds), excluded_count=len(rejected)
            )
            if i % 100 == 0 or i == len(candidates):
                progress(d, "running", "checking", "正在检查历史净值", **counts)
    for key, obj in [
        ("funds", funds),
        ("rejected", rejected),
        ("actions", actions),
        ("prepared_hashes", hashes),
    ]:
        save(d / (key + ".json"), obj)
    require(
        funds and len(funds) + len(rejected) == len(candidates),
        "没有符合完整一年净值要求的基金",
    )
    parquet(d, funds)
    lens = [r["context_length"] for r in funds]
    meta = dict(
        manifest,
        **counts,
        context_min=min(lens),
        context_max=max(lens),
        target_dates=dates,
        calendar_sources={str(k): v for k, v in SOURCES.items()},
        hashes={
            k: file_hash(d / k)
            for k in [
                "request.json",
                "catalog.json",
                "candidates.json",
                "prepared_hashes.json",
                "funds.json",
                "rejected.json",
                "nav.parquet",
            ]
        },
    )
    save(d / "dataset.json", meta)
    progress(d, "ready", "ready", "数据就绪", as_of=str(a), **counts)
    return meta
