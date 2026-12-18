import argparse

import numpy as np

from market.history import svg
from market.storage import DATA, read, run_dir, save

from .metrics import seed, window


def main(kind):
    p = argparse.ArgumentParser()
    p.add_argument("--run-id", default="20261101_1000_v1")
    p.add_argument("--code")
    p.add_argument("--device", default="mps")
    args = p.parse_args()
    d = run_dir("evaluation", args.run_id)
    output = DATA / "evaluation/diagnostics/flat_curve_v1" / d.name
    output.mkdir(parents=True, exist_ok=True)
    series = read(d / "series.json")
    c = args.code or next(iter(series))
    x = series[c]
    w = read(d / "windows.json")
    o = w["origins"][0]
    if kind == "data_plot":
        points = [
            dict(date=k, return_pct=100 * v / x[0] - 100) for k, v in zip(w["days"], x)
        ]
        value = np.array(x)
        report = dict(
            code=c,
            low=min(x),
            high=max(x),
            max_drawdown=float(max(1 - value / np.maximum.accumulate(value)) * 100),
        )
        (output / (c + ".svg")).write_text(
            svg(
                dict(
                    code=c,
                    name="复权走势",
                    points=points,
                    end_return_pct=round(points[-1]["return_pct"], 2),
                    max_drawdown_pct=round(report["max_drawdown"], 2),
                )
            )
        )
    elif kind == "flat":
        report = {}
        for path in (d / "predictions").glob("*/*.json"):
            for r in read(path)["items"]:
                if r["code"] != c or "error" in r:
                    continue
                q = np.array(r["quantiles"])
                xx = window(x, w["days"].index(r["origin"]), r["context"])
                report[str(path.relative_to(d))] = dict(
                    flat=bool(np.ptp(q[:, 1]) < 1e-4),
                    spread=float(np.ptp(q[:, 1])),
                    width=float((q[:, 2] - q[:, 0]).mean()),
                    context=len(xx),
                    last=xx[-1],
                    input_range=float(np.ptp(xx)),
                )
    else:
        from .models import FinCast, verify

        verify()
        m = FinCast(args.device)
        report = {}
        for n in (120, 240):
            values = window(x, max(o["index"], n - 1), n)
            raw = m.predict([values], seed(o["date"] + ":0"))
            mask = m.model._preprocess([np.asarray(values)], [0])[1][0]
            report[n] = dict(
                input_size=len(values),
                padding=int(mask[: m.model.context_len].sum()),
                quantiles=raw[0],
            )
    save(output / (kind + "_" + c + ".json"), report)
    print(output)
