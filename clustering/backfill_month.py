import pandas as pd

from market.storage import DATA, read, save, source_path

from .engine import clean


def backfill(d):
    out = d / "major-1m.json"
    groups = read(d / "major-groups.json")
    if not groups or out.exists() or all("1m" in g for g in groups):
        return
    a = pd.Timestamp(read(d / "summary.json")["as_of"])
    nav = pd.read_parquet(
        source_path(d) / "nav.parquet", columns=["date", "code", "total_return_index"]
    ).pivot(index="date", columns="code", values="total_return_index")
    nav.index = pd.to_datetime(nav.index)
    grid = nav.sort_index().loc[a - pd.DateOffset(months=1) : a].ffill(limit=3)
    end = (grid.iloc[-1] / grid.iloc[:4].bfill().iloc[0] - 1) * 100
    patch = {}
    for g in groups:
        rows = read(d / "major-members" / (g["id"] + ".json"))
        patch[g["id"]] = clean(
            end[[x["code"] for x in rows if x["primary"] == x["code"]]].median()
        )
    save(out, patch)


if __name__ == "__main__":
    for f in (DATA / "clustering/runs").glob("*/major-groups.json"):
        backfill(f.parent)
