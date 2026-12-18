import csv
import io

from market.core import require

COLUMNS = "rank code name category nav_date target_date context_length current_nav predicted_nav delta_nav predicted_return_pct lower_nav upper_nav".split()


def ranked(rows, sort="delta_nav", order="desc"):
    require(sort in COLUMNS[7:11] and order in ("asc", "desc"), "无效的排序参数")
    sign = 1 if order == "asc" else -1
    return [
        dict(r, rank=i)
        for i, r in enumerate(
            sorted(rows, key=lambda x: (sign * x[sort], x["code"])), 1
        )
    ]


def csv_bytes(rows, fields=COLUMNS):
    f = io.StringIO(newline="")
    writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return f.getvalue().encode("utf-8-sig")
