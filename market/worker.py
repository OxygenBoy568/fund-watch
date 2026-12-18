import argparse
import os
import traceback
from contextlib import nullcontext

from market.core import Problem, require
from market.storage import DATA, lock, progress, read, run_dir, save


def parser():
    p = argparse.ArgumentParser()
    p.add_argument("--run-id", required=True)
    p.add_argument("--sample-fraction", type=float, default=0.2)
    p.add_argument("--sample-seed", type=int, default=20261102)
    p.add_argument("--fetch-workers", type=int, choices=range(1, 9), default=8)
    return p


def execute(kind, args, run):
    require(0 < args.sample_fraction <= 1, "抽样比例应在 (0,1] 之间")
    d = run_dir(kind, args.run_id)
    with nullcontext() if os.getenv("FUND_WORKER_LOCK") else lock(d / ".worker.lock"):
        if (d / "summary.json").exists():
            # A resume must not change the published pointer or the original status.
            from forecasting.dataset import validate
            from market.storage import source_path

            require(
                read(d / "arguments.json") == vars(args),
                "已发布批次参数不同，请使用新 ID",
            )
            validate(source_path(d), deep=True)
            if kind == "forecasting":
                from forecasting.model import identity

                require(
                    read(d / "config.json")["model_identity"] == identity(),
                    "模型已改变",
                )
            print(d.name, "已完成，校验通过")
            return
        progress(d, "running", "prepare", "正在准备数据")
        try:
            summary = run(d, args)
            if not summary:
                return
            save(d / "arguments.json", vars(args))
            save(d / "summary.json", summary)
            save(DATA / kind / "latest.json", dict(run_id=d.name))
            partial = summary.get("inference_error_count", 0)
            progress(
                d,
                "complete_with_errors" if partial else "complete",
                "result",
                "部分完成" if partial else "计算完成",
                as_of=summary.get("as_of") or summary["dataset"]["as_of"],
            )
            print(d.name, "已发布")
        except Exception as e:
            progress(
                d,
                "failed",
                "failed",
                str(e)
                if isinstance(e, Problem)
                else "任务失败，请检查计算环境和任务日志",
            )
            traceback.print_exc()
            raise SystemExit(1)
