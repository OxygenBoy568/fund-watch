import hashlib
import itertools

import numpy as np
import pandas as pd
from scipy.stats import rankdata

SEED = 20261101


def seed(key):
    return int(hashlib.sha256(f"{SEED}:{key}".encode()).hexdigest()[:8], 16)


def window(levels, t, n):
    x = np.array(levels[t - n + 1 : t + 1], dtype=float)
    if len(x) != n:
        raise ValueError("历史长度不足")
    return (x * 100 / x[-1]).tolist()


def truth(levels, t):
    return ((np.array(levels[t + 1 : t + 21]) / levels[t] - 1) * 100).tolist()


def baseline(key, x, code, day):
    values = np.asarray(x)
    returns = np.diff(np.log(values))
    if key == "bootstrap":
        rng = np.random.default_rng(seed(code + ":" + day))
        block = (rng.integers(len(returns), size=(512, 4, 1)) + np.arange(5)) % len(
            returns
        )
        paths = 100 * np.exp(np.cumsum(returns[block].reshape(512, 20), axis=1))
        return np.quantile(paths, [0.1, 0.5, 0.9], axis=0).T.tolist()
    mu = {
        "zero": 0,
        "drift": returns.mean(),
        "momentum": np.log(values[-1] / values[-21]) / 20,
    }[key]
    return np.repeat((100 * np.exp(mu * np.arange(1, 21)))[:, None], 3, axis=1).tolist()


def metrics(y, q):
    actual = np.asarray(y)
    q = np.asarray(q)
    lo, mid, hi = q.T
    err = mid - actual
    cover = (lo <= actual) & (actual <= hi)
    diff = actual[:, None] - q
    loss = np.maximum(diff * [0.1, 0.5, 0.9], diff * [-0.9, -0.5, -0.1])
    return dict(
        endpoint_mae=float(abs(err[-1])),
        path_mae=float(abs(err).mean()),
        bias=float(err[-1]),
        direction_correct=int((mid[-1] > 0) == (actual[-1] > 0)),
        coverage80=float(cover.mean()),
        endpoint_coverage80=int(cover[-1]),
        width80=float((hi - lo).mean()),
        pinball=float(loss.mean()),
        actual_end=float(actual[-1]),
        predicted_end=float(mid[-1]),
    )


def rank_ic(x, y):
    if len(x) < 2 or np.ptp(x) == 0 or np.ptp(y) == 0:
        return None
    return float(np.corrcoef(rankdata(x), rankdata(y))[0, 1])


def paired(left, right):
    data = left.merge(right, on=["code", "origin", "category"], suffixes=("_l", "_r"))
    if data.empty:
        return dict(mean=None, interval=None, origins=0)
    means = (
        (data.endpoint_mae_l - data.endpoint_mae_r)
        .groupby([data.origin, data.category])
        .mean()
        .groupby(level=0)
        .mean()
        .to_numpy()
    )
    n = len(means)
    interval = None
    if n >= 4:
        start = np.random.default_rng(SEED).integers(n, size=(1000, (n + 3) // 4, 1))
        ix = ((start + np.arange(4)) % n).reshape(1000, -1)[:, :n]
        interval = np.quantile(means[ix].mean(axis=1), [0.025, 0.975]).tolist()
    return dict(mean=float(means.mean()), interval=interval, origins=n)


def common_rows(frame, models):
    valid = frame.groupby(["code", "origin"]).model.transform("nunique") == len(models)
    return frame[valid]


def summarize(frame, models, v2):
    common = common_rows(frame, models)
    result = []
    cols = [
        "endpoint_mae",
        "path_mae",
        "bias",
        "direction_correct",
        "coverage80",
        "endpoint_coverage80",
        "width80",
        "pinball",
    ]
    for scope, rows in [("available", frame), ("common", common)]:
        for (phase, model), data in rows.groupby(["phase", "model"]):
            cells = []
            for (origin, category), cell in data.groupby(["origin", "category"]):
                cell_means = cell[cols].mean().to_dict()
                cells.append(
                    dict(
                        origin=origin,
                        category=category,
                        n=len(cell),
                        **cell_means,
                        rank_ic=rank_ic(
                            cell.actual_end.to_numpy(), cell.predicted_end.to_numpy()
                        ),
                        up_recall=cell.loc[
                            cell.actual_end > 0, "direction_correct"
                        ].mean(),
                        down_recall=cell.loc[
                            cell.actual_end <= 0, "direction_correct"
                        ].mean(),
                    )
                )
            cells = pd.DataFrame(cells)
            for kind in ["all", "category", "origin"]:
                for value, group in (
                    [("all", cells)] if kind == "all" else cells.groupby(kind)
                ):
                    avg = group.mean(numeric_only=True).to_dict()
                    avg["balanced_accuracy"] = (
                        avg.pop("up_recall") + avg.pop("down_recall")
                    ) / 2
                    avg.update(
                        n=int(group.n.sum()),
                        scope=scope,
                        model=model,
                        phase=phase,
                        dimension=kind,
                        value=value,
                    )
                    result.append(
                        {k: None if pd.isna(v) else v for k, v in avg.items()}
                    )
    chosen = {}
    sets = (
        {
            "chronos2": ["chronos2_120", "chronos2_240"],
            "fincast": ["fincast_120", "fincast_240"],
        }
        if v2
        else {"baseline": ["zero", "drift", "momentum", "bootstrap"]}
    )
    for k, methods in sets.items():
        valid = [
            r
            for r in result
            if r["phase"] == "validation"
            and r["dimension"] == "all"
            and r["scope"] == "common"
            and r["model"] in methods
        ]
        chosen[k] = (
            min(valid, key=lambda r: (r["endpoint_mae"], r["path_mae"]))["model"]
            if valid
            else None
        )
    pairs = {}
    for phase, group in common.groupby("phase"):
        pairs[phase] = {
            a + " - " + b: paired(group[group.model == a], group[group.model == b])
            for a, b in itertools.combinations(models, 2)
        }
    return dict(
        metrics=result,
        selected=chosen,
        pairs=pairs,
        common_count=len(common) // len(models),
    )
