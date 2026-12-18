import argparse

import pandas as pd

from market.core import require
from market.storage import digest, file_hash, read, run_dir

from .metrics import summarize, truth, window


def verify(d):
    for k, h in read(d / "hashes.json").items():
        require(file_hash(d / k) == h, "输入已改变")
    source = run_dir("evaluation", read(d / "source.json")["source_run"])
    old = read(source / "windows.json")
    orig = read(source / "series.json")
    windows, series = read(d / "windows.json"), read(d / "series.json")
    require(digest(orig) == read(d / "source.json")["input_hash"], "原批次输入已改变")
    import numpy as np

    for a, b in zip(old["origins"], windows["origins"]):
        require(a["date"] == b["date"] and a["phase"] == b["phase"], "起点不一致")
        for c, x in series.items():
            require(
                np.allclose(
                    window(orig[c], a["index"], 120), window(x, b["index"], 120)
                )
                and np.allclose(truth(orig[c], a["index"]), truth(x, b["index"])),
                "输入或实际标签不一致",
            )
    if (d / "summary.json").exists():
        summary = read(d / "summary.json")
        frame = pd.read_parquet(d / "predictions.parquet")
        if "error" in frame:
            frame = frame[frame.error.isna()]
        require(
            summarize(frame, summary["models"], True)["selected"]
            == summary["selected"],
            "选窗复核失败",
        )
    print("验证通过", d.name, len(series))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("run_id", nargs="?", default="20261102_context_comparison_v2")
    verify(run_dir("evaluation", p.parse_args().run_id))
