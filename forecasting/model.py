import contextlib
import json
import math
import sys
from decimal import Decimal as D
from functools import lru_cache

from forecasting.calendar import note
from market.core import require
from market.storage import ROOT, digest, file_hash

MODEL = ROOT / "evaluation/models/chronos2"
REV = "95a9710e2596287d08352589f42634fa5abdf0a7"
WEIGHT = "ddcda3c7508bf2528087723e98a20707cc04b7f370ae275a9fd88078ddba4f42"


@lru_cache(8)
def hashed(path, stamp):
    return file_hash(path)


def identity():
    def check(p):
        require(p.is_file(), "请先安装 Chronos-2 权重和配置", 503)
        return hashed(p, p.stat().st_mtime_ns)

    weight = check(MODEL / "model.safetensors")
    require(weight == WEIGHT, "Chronos-2 权重校验未通过", 503)
    return dict(
        model="amazon/chronos-2",
        revision=REV,
        weight=weight,
        model_config=check(MODEL / "config.json"),
        adapter=check(ROOT / "forecasting/model.py"),
        quantile_levels=[0.1, 0.5, 0.9],
        cross_learning=False,
        prediction_length=20,
        seed=20261102,
    )


def cache_key(p, config):
    f = p["fund"]
    return digest(
        [
            f["code"],
            f["current_nav_text"],
            p["input"],
            [o["date"] for o in p["observations"]],
            p["target_dates"],
            config,
        ]
    )


class Chronos:
    def __init__(self, device="auto"):
        import torch
        from chronos import Chronos2Pipeline

        torch.set_num_threads(8)
        torch.manual_seed(20261102)
        if device == "auto":
            device = "mps" if torch.backends.mps.is_available() else "cpu"
        self.device = device
        self.pipe = Chronos2Pipeline.from_pretrained(
            str(MODEL), device_map=device, dtype=torch.float32, local_files_only=True
        )
        self.pipe.model.eval()

    def predict(self, inputs, seed=20261102):
        import torch

        torch.manual_seed(seed)
        with torch.inference_mode():
            x = torch.tensor(inputs, dtype=torch.float32)
            q, _ = self.pipe.predict_quantiles(
                x[:, None, :],
                context_length=x.shape[1],
                prediction_length=20,
                quantile_levels=[0.1, 0.5, 0.9],
                batch_size=len(inputs),
                cross_learning=False,
            )
            values = torch.cat(q, dim=0) if isinstance(q, list) else q
            if tuple(values.shape) != (len(inputs), 20, 3):
                raise RuntimeError("模型输出维度无效")
            return values.cpu().tolist()


def convert(v, dates, raw):
    if len(raw) != 20 or len(dates) != 20:
        raise ValueError("预测长度异常")
    out = []
    for day, row in zip(dates, raw):
        if len(row) != 3 or not all(math.isfinite(x) and x > 0 for x in row):
            raise ValueError("预测分位数必须为有限正值")
        q = sorted(D(str(x)) for x in row)
        out.append(
            dict(
                date=day,
                nav=[float(D(v) * x / 100) for x in q],
                return_pct=[float(x - 100) for x in q],
            )
        )
    return out


def record(p, raw, config):
    v = p["fund"]["current_nav_text"]
    forecast = convert(v, p["target_dates"], raw)
    end = forecast[-1]
    lo, mid, hi = end["nav"]
    delta = D(v) * (D(str(sorted(raw[-1])[1])) - 100) / 100
    fund = dict(
        p["fund"],
        target_date=end["date"],
        lower_nav=lo,
        upper_nav=hi,
        predicted_nav=mid,
        delta_nav=float(delta),
        predicted_return_pct=end["return_pct"][1],
        calendar_note=note(p["target_dates"]),
    )
    history = [
        dict(date=o["date"], unit_nav=o["unit_nav"], return_pct=x - 100)
        for o, x in zip(p["observations"], p["input"])
    ]
    return dict(
        fund=fund,
        history=history,
        input=p["input"],
        forecast=forecast,
        raw_quantile_levels=raw,
        cache_key=cache_key(p, config),
    )


if __name__ == "__main__":
    with contextlib.redirect_stdout(sys.stderr):
        identity()
        model = Chronos()
    for line in sys.stdin:
        with contextlib.redirect_stdout(sys.stderr):
            result = model.predict([json.loads(line)])[0]
        print(json.dumps(result, allow_nan=False), flush=True)
