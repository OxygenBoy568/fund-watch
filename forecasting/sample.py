import hashlib
import math
from collections import defaultdict
from decimal import Decimal

from forecasting.calendar import targets, trading_days
from market.core import Problem, months, today
from market.history import factor, snapshot

SEED = 20261102
RULES = {
    "lookback_months": 12,
    "min_observations": 200,
    "max_gap_days": 21,
    "max_lag_sessions": 3,
    "tolerance": 0.002,
    "version": 1,
}


def category(t):
    if t == "股票型":
        return "股票"
    if t.startswith("指数型-股票"):
        return "股票指数"
    if t.startswith("混合型"):
        return "混合"
    if t.startswith(("债券型", "指数型-固收")):
        return "债券"
    if t.startswith("QDII") or "海外" in t:
        return "QDII/海外"
    if t.startswith("FOF"):
        return "FOF"
    return t.split("-")[0] or "未分类"


def sample(rows, p, seed=SEED):
    rows = sorted(rows, key=lambda r: r["code"])
    if p == 1:
        return rows
    layers = defaultdict(list)
    for r in rows:
        layers[r["type"]].append(r)
    target = max(len(layers), round(len(rows) * p))
    quota = {k: max(1, math.floor(len(v) * p)) for k, v in layers.items()}
    diff = target - sum(quota.values())
    while diff < 0:
        quota[max(quota, key=quota.get)] -= 1
        diff += 1
    order = sorted(layers, key=lambda k: (-(len(layers[k]) * p % 1), k))
    while diff > 0:
        for k in order:
            if diff and quota[k] < len(layers[k]):
                quota[k] += 1
                diff -= 1

    def key(r):
        return hashlib.sha256(f"{seed}:{r['code']}".encode()).hexdigest()

    return sorted(
        [r for k, v in layers.items() for r in sorted(v, key=key)[: quota[k]]],
        key=lambda r: r["code"],
    )


class Excluded(ValueError):
    def __init__(self, code, reason):
        super().__init__(reason)
        self.code = code


def reference(refresh=False):
    a = snapshot("000001", refresh)["rows"][-1][0]
    if not trading_days(today(), -1)[0] <= a <= today():
        raise Problem("市场基准净值日过期或晚于今天，请稍后重试", 503)
    return a


def levels(rows, mode="model"):
    value = Decimal(100)
    out = []
    actions = []
    for i, row in enumerate(rows):
        d, v, r, event = row
        if i:
            try:
                f, method = factor(rows[i - 1][1], row, mode)
            except (ValueError, ArithmeticError) as e:
                raise Excluded("invalid_nav_event", "无法解释净值变动或分红事件") from e
            value *= f
            if event:
                actions.append(dict(date=str(d), event=event, method=method))
        out.append(
            dict(
                date=str(d),
                unit_nav=float(v),
                reported_return_pct=float(r),
                event=event,
                total_return_index=float(value),
            )
        )
    return out, actions


def normalize(values):
    return [100 * x / values[-1] for x in values[:-1]] + [100.0]


def prepare(snap, a, meta, forecast=True, axis=None):
    rows = snap["rows"]
    if snap["kind"] == "money":
        raise Excluded("fixed_nav_money", "固定净值货币基金不适用预测模型")
    d = rows[-1][0]
    start = months(d, 12)
    if axis:
        rows = [r for r in rows if axis[0] <= r[0] <= axis[-1]]
        if [r[0] for r in rows] != axis:
            raise Excluded("sparse_history", "与基准日期轴不一致")
        d = axis[-1]
    else:
        if d > a:
            raise Excluded("future_nav", "净值晚于基准日")
        if d < trading_days(a, -3)[-1]:
            raise Excluded("stale_nav", "最新净值落后超过三个交易日")
        if rows[0][0] > start:
            raise Excluded("insufficient_history", "历史不足完整一年")
        rows = [r for r in rows if r[0] >= start]
        if len(rows) < 200:
            raise Excluded("sparse_history", "近一年有效观测不足 200 个")
    if any((y[0] - x[0]).days > 21 for x, y in zip(rows, rows[1:])):
        raise Excluded("long_data_gap", "净值观测间隔超过 21 天")
    obs, actions = levels(rows)
    name = snap["quote"].get("name") or meta["name"]
    fund = dict(
        meta,
        name=name,
        family=meta.get("family", name),
        category=category(meta["type"]),
        nav_date=str(d),
        lookback_start=obs[0]["date"],
        context_length=len(obs),
        current_nav_text=str(rows[-1][1]),
        current_nav=float(rows[-1][1]),
    )
    return dict(
        fund=fund,
        observations=obs,
        actions=actions,
        input=normalize([o["total_return_index"] for o in obs]),
        target_dates=targets(d) if forecast else [],
    )
