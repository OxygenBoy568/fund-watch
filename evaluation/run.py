import argparse
import gc
import platform
import time
from importlib.metadata import version

import numpy as np
import pandas as pd

from forecasting.model import Chronos, identity
from market.core import require
from market.storage import ROOT, digest, file_hash, freeze, lock, read, run_dir, save

from . import models
from .metrics import baseline, metrics, seed, summarize, truth, window
from .samples import prepare


def experiment(args):
    require(args.batch_size > 0 and args.fund_count > 0, "样本量和批量须为正整数")
    v2 = bool(args.source_run)
    methods = (
        ["zero", "chronos2_120", "chronos2_240", "fincast_120", "fincast_240"]
        if v2
        else ["zero", "drift", "momentum", "bootstrap", "chronos2", "fincast"]
    )
    d = run_dir("evaluation", args.run_id)
    with lock(d / ".worker.lock"):
        config = {k: v for k, v in vars(args).items() if k != "prepare_only"}
        freeze(d / "config.json", config)
        if (d / "series.json").exists():
            windows, funds, series = [
                read(d / (k + ".json")) for k in ("windows", "funds", "series")
            ]
        else:
            windows, funds, series = prepare(d, args)
        files = [
            "windows.json",
            "funds.json",
            "series.json",
            "config.json",
            "source.json" if v2 else "catalog.json",
        ]
        hashes = {k: file_hash(d / k) for k in files}
        freeze(d / "hashes.json", hashes)
        if args.prepare_only:
            return
        models.verify()
        provenance = dict(
            inputs=hashes,
            chronos=identity(),
            fincast=models.SHA,
            commit=models.COMMIT,
            python=platform.python_version(),
            versions={
                k: version(k)
                for k in (
                    "torch",
                    "numpy",
                    "pandas",
                    "chronos-forecasting",
                    "transformers",
                )
            },
            scripts={
                p.name: file_hash(p) for p in sorted((ROOT / "evaluation").glob("*.py"))
            },
        )
        freeze(d / "provenance.json", provenance)
        signature = digest(provenance)
        model = None
        current = None
        rows = []
        profiles = read(d / "profiles.json", {})
        for method in methods:
            name = method.split("_")[0]
            context = 240 if method.endswith("_240") else 120
            for o in windows["origins"]:
                t, day = o["index"], o["date"]
                path = d / "predictions" / method / (day + ".json")
                if path.exists():
                    shard = read(path)
                    require(
                        shard["signature"] == signature
                        and digest(shard["items"]) == shard["hash"],
                        "实验分片不一致",
                    )
                    rows.extend(shard["items"])
                    continue
                if name != current:
                    model = None
                    gc.collect()
                    if name == "chronos2":
                        model = Chronos(args.device)
                    if name == "fincast":
                        model = models.FinCast(args.device)
                    current = name
                started = time.monotonic()
                records = []
                for off in range(0, len(funds), args.batch_size):
                    batch = funds[off : off + args.batch_size]
                    inputs = [window(series[f["code"]], t, context) for f in batch]
                    try:
                        raw = (
                            model.predict(inputs, seed(day + ":" + str(off)))
                            if model
                            else [
                                baseline(name, x, f["code"], day)
                                for f, x in zip(batch, inputs)
                            ]
                        )
                        require(len(raw) == len(batch), "预测条数不一致")
                        error = None
                    except Exception as e:
                        raw = [None] * len(batch)
                        error = str(e)
                    for f, pred in zip(batch, raw):
                        c = f["code"]
                        y = truth(series[c], t)
                        row = dict(
                            code=c,
                            category=f["category"],
                            model=method,
                            phase=o["phase"],
                            origin=day,
                            actual=y,
                            context=context,
                        )
                        values = np.asarray(pred, dtype=float)
                        if values.shape != (20, 3) or not np.isfinite(values).all():
                            row["error"] = error or "分位数无效"
                        else:
                            q = np.sort(values, axis=1)
                            row.update(
                                raw=values.tolist(),
                                quantiles=q.tolist(),
                                crossed=(np.diff(values, axis=1) < 0)
                                .any(axis=1)
                                .tolist(),
                                **metrics(y, q - 100),
                            )
                        records.append(row)
                profiles[method + "_" + day] = dict(
                    seconds=time.monotonic() - started,
                    success=sum("error" not in r for r in records),
                )
                save(d / "profiles.json", profiles)
                save(
                    path, dict(signature=signature, items=records, hash=digest(records))
                )
                rows.extend(records)
                print(method, day, profiles[method + "_" + day])
        frame = pd.DataFrame(rows)
        frame.to_parquet(d / "predictions.parquet", index=False)
        valid = frame if "error" not in frame else frame[frame.error.isna()]
        require(not valid.empty, "全部预测失败")
        summary = summarize(valid, methods, v2)
        pd.DataFrame(summary["metrics"]).to_csv(d / "metrics.csv", index=False)
        save(
            d / "summary.json",
            dict(
                summary,
                models=methods,
                funds=len(funds),
                windows=len(rows),
                failures=len(frame) - len(valid),
            ),
        )
        require(summary["common_count"] > 0, "无共同成功窗口，请检查模型推理日志")


def main(compare=False):
    p = argparse.ArgumentParser()
    p.add_argument("--run-id", required=True)
    p.add_argument("--source-run", required=compare)
    p.add_argument("--as-of", default="2026-10-30")
    p.add_argument("--fund-count", type=int, default=1000)
    p.add_argument("--device", choices=["cpu", "mps", "cuda"], default="mps")
    p.add_argument("--batch-size", type=int, default=32)
    p.add_argument("--prepare-only", action="store_true")
    experiment(p.parse_args())


if __name__ == "__main__":
    main()
