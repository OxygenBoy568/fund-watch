"""Missing-aware pair statistics, star cover and constrained major groups."""

import warnings
from collections import defaultdict

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from threadpoolctl import threadpool_limits

from market.core import require


def pool(t):
    if t.startswith("债券型"):
        if any(k in t for k in ("利率", "信用", "混合二级", "可转债", "中短")):
            return t
        return "债券型-混合一级" if "混合一级" in t else "债券型-其他纯债"
    if t.startswith("混合型") and any(k in t for k in ("偏股", "灵活", "平衡")):
        return "混合型-权益与灵活配置"
    return t


def section(g):
    t, p = g["type"], g["pool"]
    if t == "指数型":
        return p.removeprefix("指数型-") + "指数"
    if t == "QDII":
        if "债" in p:
            return "QDII 债券"
        if "商品" in p:
            return "QDII 商品"
    if t == "混合型" and "偏债" in p:
        return "偏债混合"
    return t


def base(t):
    if t.startswith(("债券型", "指数型-固收", "QDII-纯债")):
        return (0.82, 0.45) if "混合" in t or "可转债" in t else (0.72, 0.22)
    if "偏债" in t or t.startswith("FOF"):
        return 0.85, 1.0
    return 0.88, 2.0


def clean(x):
    return round(float(x), 6) if np.isfinite(x) else None


def gaps(x, y, minimum):
    z = np.abs(x - y)
    n = np.isfinite(z).sum(axis=1)
    return np.where(n >= minimum, np.nansum(z, axis=1) / np.maximum(n, 1), np.nan)


def corrs(x, y, minimum):
    mask = np.isfinite(x) & np.isfinite(y)
    n = mask.sum(axis=1)

    def center(z):
        a = np.where(mask, z, 0.0)
        return np.where(mask, a - (a.sum(axis=1) / np.maximum(n, 1))[:, None], 0.0)

    a, b = center(x), center(y)
    den = np.sqrt((a * a).sum(axis=1) * (b * b).sum(axis=1))
    return np.where(
        (n >= minimum) & (den > 1e-12),
        np.clip((a * b).sum(axis=1) / np.maximum(den, 1e-12), -1, 1),
        np.nan,
    )


def thresholds(t, d, m):
    n = len(d)
    b, c = base(t)
    result = dict(corr_min=b, gap_max=c, validation_pairs=0, validation_pass_rate=None)
    if n < 4 or m.shape[1] < 9:
        return result
    pairs = np.sort(
        np.random.default_rng(20261102).integers(n, size=(min(8000, n * n), 2)), axis=1
    )
    i, j = np.unique(pairs[pairs[:, 0] != pairs[:, 1]], axis=0).T
    early = corrs(d[i, :-63], d[j, :-63], 110)
    late = corrs(d[i, -63:], d[j, -63:], 42)
    g = gaps(m[i, :-3], m[j, :-3], 5)
    h = gaps(m[i, -3:], m[j, -3:], 2)
    for low, high in [(b, c), (min(0.97, b + 0.04), 0.8 * c)]:
        selected = (early >= low) & (g <= high) & np.isfinite(late) & np.isfinite(h)
        if selected.sum() < 12:
            break
        rate = float(((late[selected] >= b - 0.08) & (h[selected] <= 1.5 * c)).mean())
        result = dict(
            corr_min=low,
            gap_max=high,
            validation_pairs=int(selected.sum()),
            validation_pass_rate=round(rate, 4),
        )
        if rate >= 0.8:
            break
    return result


def stars(d, m, limits, minimum):
    """Accumulate pairwise sufficient statistics in bounded row blocks."""
    n = len(d)
    mask = np.isfinite(d).astype(float)
    x = np.nan_to_num(d)
    square = x * x
    adj = np.zeros((n, n), dtype=bool)
    for lo in range(0, n, 96):
        sl = slice(lo, lo + 96)
        count = mask[sl] @ mask.T
        total = np.maximum(1, count)
        left = x[sl] @ mask.T
        right = mask[sl] @ x.T
        cov = x[sl] @ x.T - left * right / total
        den = np.sqrt(
            np.maximum(0, square[sl] @ mask.T - left**2 / total)
            * np.maximum(0, mask[sl] @ square.T - right**2 / total)
        )
        i, j = np.where(
            (count >= minimum[0]) & (den > 1e-12) & (cov >= limits["corr_min"] * den)
        )
        i += lo
        for off in range(0, len(i), 24000):
            ix = slice(off, off + 24000)
            adj[i[ix], j[ix]] = (
                gaps(m[i[ix]], m[j[ix]], minimum[1]) <= limits["gap_max"]
            )
    adj &= adj.T
    np.fill_diagonal(adj, True)
    remaining = np.ones(n, dtype=bool)
    deg = adj.sum(axis=1)
    while remaining.any():
        winner = int(deg.argmax())
        group = np.flatnonzero(adj[winner] & remaining)
        remaining[group] = False
        deg -= adj[group].sum(axis=0)
        deg[~remaining] = -1
        yield winner, group


class Engine:
    def __init__(self, grid, meta, primary, as_of, period):
        self.meta = meta
        self.primary = primary
        self.period = period
        self.children = defaultdict(list)
        self.codes = sorted(meta)
        require(
            sorted(primary) == self.codes
            and all(primary.get(p) == p for p in primary.values()),
            "主份额身份与样本不匹配",
        )
        self.ix = {c: i for i, c in enumerate(self.codes)}
        for c in self.codes:
            self.children[primary[c]].append(c)
        grid = grid[self.codes].sort_index()
        grid.index = pd.to_datetime(grid.index)
        a = pd.Timestamp(as_of)
        window = lambda n: grid.loc[a - pd.DateOffset(months=n) : a]
        self.display = {}
        for key, n in [("1m", 1), ("6m", 6), ("1y", 12)]:
            w = window(n).ffill(limit=3)
            initial = w.iloc[:4].bfill().iloc[0]
            self.display[key] = ((w / initial - 1) * 100).to_numpy().T
        w = window(6 if period == "6m" else 12)
        self.minimum = (80, 4) if period == "6m" else (160, 8)
        self.d = ((w / w.shift() - 1) * 100).iloc[1:].to_numpy().T
        w = w.loc[w.count(axis=1) >= max(1, len(meta) // 2)]
        months = w.index.to_period("M")
        w = w.loc[~months.duplicated(keep="last") & (months != a.to_period("M"))]
        m = ((w / w.shift() - 1) * 100).iloc[1:].copy()
        m.loc[np.diff(w.index.to_period("M").asi8) != 1] = np.nan
        self.m = m.to_numpy().T

    def assemble(self, rep, products, children=None):
        codes = sorted(c for p in products for c in self.children[p])
        indices = [self.ix[c] for c in codes]
        j = self.ix[rep]
        corr = corrs(self.d[indices], self.d[j], self.minimum[0])
        gap = gaps(self.m[indices], self.m[j], self.minimum[1])
        members = []
        for i, c in enumerate(codes):
            f = self.meta[c]
            members.append(
                dict(
                    code=c,
                    name=f["name"],
                    type=f["type"],
                    nav_date=f["nav_date"],
                    primary=self.primary[c],
                    corr=clean(corr[i]),
                    gap=clean(gap[i]),
                    **{k: clean(v[indices[i], -1]) for k, v in self.display.items()},
                )
            )
        f = self.meta[rep]
        g = dict(
            id=rep,
            name=f["name"],
            type=f["type"].split("-")[0],
            pool=pool(f["type"]),
            count=len(products),
            codes=len(codes),
            charts={},
        )
        for k, v in self.display.items():
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                curve = np.nanmedian(v[[self.ix[p] for p in products]], axis=0)
            g[k] = clean(curve[-1])
            if k != "1m":
                g["charts"][k] = [
                    clean(curve[i])
                    for i in np.unique(
                        np.linspace(0, len(curve) - 1, min(72, len(curve)), dtype=int)
                    )
                ]
        if children:
            g.update(
                children=children, subgroups=len(children), representative=g["name"]
            )
            g["name"] = title(g, self.period)
        return g, members

    def fine(self, notify=lambda i, n: None):
        pools = defaultdict(list)
        for c in sorted(self.children):
            pools[pool(self.meta[c]["type"])].append(c)
        groups, members, limits = [], {}, {}
        with threadpool_limits(limits=1):
            for i, (t, cs) in enumerate(pools.items(), 1):
                idx = [self.ix[c] for c in cs]
                d, m = self.d[idx], self.m[idx]
                limits[t] = thresholds(t, d, m)
                for rep, ix in stars(d, m, limits[t], self.minimum):
                    g, rows = self.assemble(cs[rep], [cs[j] for j in ix])
                    groups.append(g)
                    members[g["id"]] = rows
                notify(i, len(pools))
        return sorted(groups, key=lambda g: g["id"]), members, limits

    def major(self, groups, members, target):
        valid = defaultdict(list)
        invalid = defaultdict(list)
        for g in sorted(groups, key=lambda x: x["id"]):
            vec = feature(g, self.period)
            if vec is None:
                invalid[section(g)].append(g)
            else:
                valid[section(g)].append((g, vec))
        distinct = {k: len(set(tuple(x) for _, x in rows)) for k, rows in valid.items()}
        weights = {k: sum(g["count"] for g, _ in rows) for k, rows in valid.items()}
        lo = len(valid) + len(invalid)
        hi = sum(distinct.values()) + len(invalid)
        require(lo <= target <= hi, f"本批次可设范围为 {lo}～{hi} 类")
        quota = dict.fromkeys(valid, 1)
        for _ in range(target - lo):
            best = max(
                (k for k in valid if quota[k] < distinct[k]),
                key=lambda k: weights[k] / (quota[k] * (quota[k] + 1)),
            )
            quota[best] += 1
        merged = []
        for key, rows in valid.items():
            x = np.array([v for _, v in rows])
            w = np.array([g["count"] for g, _ in rows])
            z = standardize(x, w)
            k = quota[key]
            if k == 1:
                labels = np.zeros(len(rows))
            elif k == distinct[key]:
                labels = np.unique(x, axis=0, return_inverse=True)[1]
            else:
                with threadpool_limits(limits=1):
                    labels = KMeans(
                        n_clusters=k, n_init=8, random_state=19
                    ).fit_predict(z, sample_weight=w)
            for label in range(k):
                ix = np.flatnonzero(labels == label)
                center = np.average(z[ix], axis=0, weights=w[ix])
                winner = ix[np.argmin(np.sum((z[ix] - center) ** 2, axis=1))]
                merged.append((rows[winner][0], [rows[i][0] for i in ix]))
        merged.extend((v[0], v) for v in invalid.values())
        result, items = [], {}
        for rep, gs in merged:
            ids = [g["id"] for g in gs]
            products = [
                m["code"] for k in ids for m in members[k] if m["primary"] == m["code"]
            ]
            g, records = self.assemble(rep["id"], products, ids)
            result.append(g)
            items[g["id"]] = records
        require(
            len(result) == len(items) == target
            and sorted(m["code"] for rows in items.values() for m in rows) == self.codes
            and sum(g["count"] for g in result) == len(self.children),
            "类目或成员计数校验失败",
        )
        return result, items, dict(min=lo, max=hi)


def interpolate(g, period, m):
    curve = np.array(g["charts"][period], dtype=float)
    i = np.flatnonzero(np.isfinite(curve))
    if len(i) >= 2:
        return np.interp(np.linspace(0, len(curve) - 1, m + 1), i, curve[i])


def feature(g, period):
    r = interpolate(g, period, 6 if period == "6m" else 12)
    if r is None or np.any(r <= -100):
        return None
    z = 100 * np.log1p(r / 100)
    return np.r_[z[1:], np.diff(z)]


def title(g, period):
    r = interpolate(g, period, 2)
    prefix = section(g) + " · "
    if r is None:
        return prefix + "走势数据不足"

    def move(a, b):
        x = 100 * ((100 + b) / (100 + a) - 1)
        return "持平" if abs(x) < 0.05 else ("涨" if x > 0 else "跌") + f"{abs(x):.1f}%"

    return prefix + "前段" + move(*r[:2]) + "、后段" + move(*r[1:])


def standardize(x, w):
    def iqr(v):
        i = np.argsort(v, kind="stable")
        p = (np.cumsum(w[i]) - 0.5 * w[i]) / w.sum()
        a, b = np.interp([0.25, 0.75], p, v[i])
        return max(b - a, 0.15)

    return (x - np.average(x, axis=0, weights=w)) / np.apply_along_axis(iqr, 0, x)
