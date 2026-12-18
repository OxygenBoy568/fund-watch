import argparse
import json
import sys
from pathlib import Path

from market.core import Problem, code_ok
from market.history import combined, quote, svg
from market.storage import ROOT


def main():
    p = argparse.ArgumentParser()
    p.add_argument("codes", nargs="+")
    p.add_argument("--timeout", type=float, default=12)
    p.add_argument("--plot", choices=["6m", "1y"])
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    if (
        not (
            0 < a.timeout < float("inf")
            and len(a.codes) <= 20
            and all(map(code_ok, a.codes))
        )
        or (a.plot and len(a.codes) != 1)
        or (a.output and (not a.plot or a.output.suffix != ".svg"))
    ):
        p.error("代码、超时或绘图参数不合法")
    funds, errors = [], []
    for c in a.codes:
        try:
            if not a.plot:
                funds.append(quote(c, timeout=a.timeout))
                continue
            result = combined(c, a.plot, timeout=a.timeout)
            q = result["quote"]
            funds.append(q)
            if not result["series"]:
                raise Problem(result["series_error"])
            s = result["series"]
            path = a.output or ROOT / f"{c}_{a.plot}.svg"
            path.write_text(svg(s), encoding="utf8")
            s.update(point_count=len(s.pop("points")), path=str(path.resolve()))
            q["chart"] = s
        except (Problem, OSError) as e:
            errors.append(dict(code=c, error=str(e)))
    print(json.dumps(dict(funds=funds, errors=errors), ensure_ascii=False))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
