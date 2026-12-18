import argparse
import json
from urllib.request import ProxyHandler, build_opener

from market.core import require
from market.storage import read, run_dir

from .dataset import validate
from .ranking import csv_bytes, ranked


def verify(name, base):
    d = run_dir("forecasting", name)
    data = validate(d)

    def get(route):
        return (
            build_opener(ProxyHandler({}))
            .open(
                base.rstrip("/")
                + "/api/forecast/"
                + route
                + ("&" if "?" in route else "?")
                + "run="
                + name,
                timeout=30,
            )
            .read()
        )

    summary = read(d / "summary.json")
    require(json.loads(get("summary")) == summary, "批次摘要不一致")
    require(
        data["fund_count"] + data["excluded_count"] == data["requested_count"]
        and summary["forecast_count"] + summary["inference_error_count"]
        == data["fund_count"],
        "数量不匹配",
    )
    rows = read(d / "ranking.json")
    for sort in ("current_nav", "predicted_nav", "predicted_return_pct", "delta_nav"):
        for order in ["asc", "desc"]:
            ranked_rows = ranked(rows, sort, order)
            params = "?sort=" + sort + "&order=" + order
            require(
                get("export/ranking.csv" + params) == csv_bytes(ranked_rows),
                "CSV 排名不一致",
            )
            first = json.loads(get("funds" + params + "&offset=0"))["items"]
            require(first == ranked_rows[:100], "接口排名不一致")
    for row in rows:
        x = read(d / "funds" / (row["code"] + ".json"))
        require(
            len(x["forecast"]) == 20
            and x["forecast"][-1]["nav"][1] == row["predicted_nav"]
            and x["input"][-1] == 100,
            "分片无效",
        )
    print("预测验证通过", name, len(rows))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("run")
    p.add_argument("--base", default="http://127.0.0.1:8765")
    args = p.parse_args()
    verify(args.run, args.base)
