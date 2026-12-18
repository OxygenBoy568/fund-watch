from datetime import date, timedelta
from math import cos, sin

first, last = date(2025, 11, 20), date(2026, 11, 20)
days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
days = [d.isoformat() for d in days if d.weekday() < 5]
codes = [str(i) for i in range(990011, 990019)]
names = ["甲A", "甲C", "乙", "丙", "丁", "戊", "己", "庚"]
types = ["股票型"] * 6 + ["债券型-长债"] * 2
verified = {"990011": "p1", "990012": "p1"}
drift = [0.01, 0.01, 0.01, -0.01, 0.02, 0.03, 0.004, 0.004]
levels = {code: [100.0] for code in codes}
for j in range(1, len(days)):
    a, b = sin(j * 0.21), cos(j * 0.43)
    moves = [a, a + 0.004, a + 0.014, -a, b, -b, a * 0.035, -a * 0.04]
    for i, code in enumerate(codes):
        v = levels[code][-1] * (1 + (moves[i] + drift[i]) / 100)
        levels[code].append(round(v, 8))
import pandas as pd

from clustering.engine import Engine


def engine(period):
    meta = {
        c: dict(code=c, name=names[i], type=types[i], nav_date=days[-1])
        for i, c in enumerate(codes)
    }
    return Engine(
        pd.DataFrame(levels, index=days),
        meta,
        {c: codes[0] if c in verified else c for c in codes},
        days[-1],
        period,
    )
