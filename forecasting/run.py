import platform
import time
from collections import Counter, defaultdict

from market.core import now, require
from market.storage import atomic, digest, freeze, progress, read, save
from market.worker import execute, parser

from .dataset import build
from .model import Chronos, cache_key, identity, record
from .ranking import csv_bytes, ranked


def run(d, args):
    require(args.batch_size > 0, "批大小必须为正整数")
    if not args.prepare_only:
        identity()
    data = build(d, args)
    if args.prepare_only:
        return
    import torch

    model_id = identity()
    config = dict(
        model_identity=model_id,
        batch_size=args.batch_size,
        device=args.device,
        data_hash=digest(data),
    )
    freeze(d / "config.json", config)
    h = digest(config)
    save(
        d / "provenance.json",
        dict(torch=torch.__version__, python=platform.python_version(), **model_id),
    )
    started = time.monotonic()
    groups = defaultdict(list)
    success, errors = [], []
    for f in read(d / "funds.json"):
        groups[f["context_length"]].append(f)
    model = None

    def update():
        progress(
            d,
            "running",
            "inference",
            "Chronos-2 正在推理",
            predicted_count=len(success),
            inference_error_count=len(errors),
        )

    update()
    for funds in groups.values():
        for i in range(0, len(funds), args.batch_size):
            pending = []
            for f in funds[i : i + args.batch_size]:
                c = f["code"]
                x = read(d / "prepared" / (c + ".json.gz"))
                old = read(d / "funds" / (c + ".json"))
                if old:
                    require(
                        old["config_hash"] == h
                        and old["cache_key"] == cache_key(x, model_id)
                        and old["payload_hash"]
                        == digest(
                            {k: v for k, v in old.items() if k != "payload_hash"}
                        ),
                        "预测分片不匹配",
                    )
                    success.append(old["fund"])
                else:
                    pending.append(x)
            if not pending:
                continue
            if model is None:
                model = Chronos(args.device)
            out = model.predict([x["input"] for x in pending])
            for x, raw in zip(pending, out):
                try:
                    r = record(x, raw, model_id)
                except ValueError as e:
                    errors.append(
                        dict(x["fund"], reason=str(e), reason_code="invalid_prediction")
                    )
                    continue
                r["config_hash"] = h
                save(
                    d / "funds" / (r["fund"]["code"] + ".json"),
                    dict(r, payload_hash=digest(r)),
                )
                success.append(r["fund"])
            update()
    update()
    save(d / "errors.json", errors)
    require(
        success and len(success) + len(errors) == data["fund_count"],
        "推理结果不完整，未发布",
    )
    rows = ranked(success)
    save(d / "ranking.json", rows)
    atomic(d / "ranking.csv", csv_bytes(rows))
    profile = dict(
        seconds=time.monotonic() - started,
        device=args.device,
        batch_size=args.batch_size,
    )
    save(d / "profile.json", profile)
    return dict(
        run_id=d.name,
        ready=True,
        generated_at=now(),
        dataset=data,
        config=config,
        forecast_count=len(rows),
        inference_error_count=len(errors),
        profile=profile,
        categories=dict(Counter(r["category"] for r in rows)),
        positive_count=sum(r["delta_nav"] > 0 for r in rows),
    )


if __name__ == "__main__":
    p = parser()
    p.add_argument("--source-pool", default="all")
    p.add_argument("--device", default="mps", choices=["cpu", "mps", "cuda"])
    p.add_argument("--batch-size", type=int, default=32)
    p.add_argument("--prepare-only", action="store_true")
    execute("forecasting", p.parse_args(), run)
