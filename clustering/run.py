import hashlib
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from forecasting.dataset import build, validate
from forecasting.sample import RULES, reference
from market.core import Problem, now, require
from market.storage import (
    DATA,
    file_hash,
    freeze,
    progress,
    published,
    read,
    run_dir,
    save,
    source_path,
)
from market.worker import execute, parser

from .engine import Engine
from .reports import profile


def primary_map(meta, a, notify):
    groups = defaultdict(list)
    for c, f in sorted(meta.items()):
        stem = re.sub(
            r"(?<=[\u4e00-\u9fff）)A-Za-z0-9])[A-IK-Y](?:类|份额)?$", "", f["name"]
        )
        groups[(f["type"], stem)].append(c)
    jobs = [(k, c) for k, codes in groups.items() if len(codes) > 1 for c in codes]
    ids = {c: c for c in meta}

    def verify(job):
        k, c = job
        try:
            r = profile(c, a)
            if all(
                (r.get(key) or "").strip() not in ("", "--")
                for key in ("JJGSID", "FULLNAME")
            ):
                return hashlib.sha256(
                    json.dumps(
                        [*k, r["JJGSID"], r["FULLNAME"]], ensure_ascii=False
                    ).encode()
                ).hexdigest()
        except Exception:
            pass
        return c

    verified = defaultdict(list)
    with ThreadPoolExecutor(8) as pool:
        for i, (key, (_, c)) in enumerate(zip(pool.map(verify, jobs), jobs), 1):
            verified[key].append(c)
            if i % 20 == 0 or i == len(jobs):
                notify(i, len(jobs))
    for codes in verified.values():
        main = min(
            codes,
            key=lambda c: (
                not meta[c]["name"].endswith("A"),
                -meta[c]["context_length"],
                c,
            ),
        )
        ids.update(dict.fromkeys(codes, main))
    return ids


def select(d, args):
    if args.base_run:
        base = published("clustering", args.base_run)
        require(base, "来源批次未发布")
        src = source_path(base)
        data = validate(src)
        require(
            data["sample_fraction"] == args.sample_fraction,
            "沿用批次的抽样比例必须一致",
        )
        return src, data, read(base / "summary.json")
    a = reference()
    for kind in ("clustering", "forecasting"):
        latest = published(kind)
        if not latest:
            continue
        try:
            src = source_path(latest)
            data = validate(src)
            if (
                data["as_of"],
                data["sample_seed"],
                data["sample_fraction"],
                data["rules"],
            ) == (str(a), args.sample_seed, args.sample_fraction, RULES):
                return src, data, None
        except (Problem, OSError, KeyError):
            pass
    return d, build(d, args, False), None


def run(d, args):
    src, data, base = select(d, args)
    a = data["as_of"]
    freeze(
        d / "input.json",
        dict(
            path=str(src.relative_to(DATA)),
            hash=file_hash(src / "nav.parquet"),
            base_run=args.base_run,
            cluster_period=args.cluster_period,
            target=args.target_groups,
        ),
    )
    meta = {f["code"]: f for f in read(src / "funds.json")}
    df = pd.read_parquet(
        src / "nav.parquet", columns=["date", "code", "total_return_index"]
    ).pivot(index="date", columns="code", values="total_return_index")

    def notify(i, n):
        progress(d, "running", "profiles", "正在核实份额档案", done=i, total=n)

    if base:
        fine = run_dir("clustering", base["fine_run_id"])
        groups = read(fine / "groups.json")
        members = {
            g["id"]: read(fine / "members" / (g["id"] + ".json")) for g in groups
        }
        primary = {m["code"]: m["primary"] for rows in members.values() for m in rows}
        thresholds = base["thresholds"]
    else:
        primary = primary_map(meta, a, notify)
    engine = Engine(df, meta, primary, a, args.cluster_period)
    if not base or base.get("cluster_period", "1y") != args.cluster_period:
        fine = d
        groups, members, thresholds = engine.fine(
            lambda i, n: progress(
                d, "running", "fine", "正在计算基础组", done=i, total=n
            )
        )
        save(d / "groups.json", groups)
        for k, v in members.items():
            save(d / "members" / (k + ".json"), v)
    progress(
        d, "running", "major", "正在归并主要走势", done=0, total=args.target_groups
    )
    major, rows, limits = engine.major(groups, members, args.target_groups)
    for k, v in rows.items():
        save(d / "major-members" / (k + ".json"), v)
    save(d / "major-groups.json", major)
    progress(
        d, "running", "major", "正在校验成员", done=len(major), total=args.target_groups
    )
    return dict(
        run_id=d.name,
        as_of=a,
        sample_percent=round(100 * args.sample_fraction, 8),
        catalog=data["catalog_count"],
        sampled=data["requested_count"],
        excluded=data["excluded_count"],
        codes=len(meta),
        products=len(set(primary.values())),
        groups=len(groups),
        singletons=sum(g["count"] == 1 for g in groups),
        types=dict(Counter(g["type"] for g in major)),
        thresholds=thresholds,
        generated_at=now(),
        fine_run_id=fine.name,
        target_groups=args.target_groups,
        target_range=limits,
        major_groups=len(major),
        cluster_period=args.cluster_period,
        reused_run_id=args.base_run,
    )


if __name__ == "__main__":
    p = parser()
    p.add_argument("--base-run")
    p.add_argument("--cluster-period", choices=["1y", "6m"], default="6m")
    p.add_argument("--target-groups", type=int, default=50)
    execute("clustering", p.parse_args(), run)
