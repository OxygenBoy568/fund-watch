import unittest
from datetime import date
from decimal import Decimal as D

import numpy as np
import pandas as pd

from clustering.reports import announcements, parse_buckets, positions
from evaluation.metrics import common_rows, metrics, paired, rank_ic, window
from forecasting.calendar import is_open, targets
from forecasting.model import convert
from forecasting.ranking import csv_bytes, ranked
from forecasting.sample import normalize, sample
from market.core import Problem, literal, months
from market.history import factor, series
from market.listing import parameters, parse_list
from tests.fixture import engine


class Domain(unittest.TestCase):
    def test_T01(self):
        opts, args = parameters(dict(period="6m", types="gp", sort="return"))
        self.assertEqual(args["sc"], "6y")
        data = dict(
            datacount="1",
            pageIndex="1",
            pageNum=12,
            datas=[
                "990001,示例成长A,,股票型,6,2,3,4,10,12,,,,,,2026-11-20,1.1000,1.0,,0.15,10,,,,35"
            ],
        )
        r = parse_list(data, opts, args)["items"][0]
        self.assertEqual(
            [
                r[k]
                for k in "rank code unit_nav period_return_pct return_1m_pct return_1y_pct min_purchase fee_pct custom_return_pct".split()
            ],
            [1, "990001", "1.1000", "10", "3", "12", "10", "0.15", None],
        )
        with self.assertRaises(Problem):
            parse_list(dict(data, datacount=0), opts, args)
        with self.assertRaises(ValueError):
            literal("var x = []; alert(42)")

    def test_T02(self):
        opts, args = parameters(dict(view="money", sort="income"))
        self.assertEqual(args["strSortCol"], "DWJZ")
        data = dict(
            ErrCode=0,
            TotalCount=1,
            PageIndex=1,
            PageSize=12,
            Data=[
                dict(
                    FCODE="990001",
                    SHORTNAME="货币",
                    FSRQ="2026-11-20",
                    DWJZ="0.3405",
                    LJJZ="1.1990",
                    SYL_Y=".09",
                    SYL_6Y=".50",
                    SYL_1N="1.2",
                )
            ],
        )
        r = parse_list(data, opts, args)["items"][0]
        self.assertEqual(r["period_return_pct"], "1.2")
        self.assertEqual(r["annualized_7d_pct"], "1.1990")
        self.assertIsNone(r["unit_nav"])
        self.assertIsNone(r["return_1d_pct"])

    def test_T03(self):
        x = [D(v) for v in ("1", "1.2", "1.2", ".96", "1.1")]
        days = [
            date(2026, m, d) for m, d in [(5, 20), (6, 12), (8, 6), (9, 18), (11, 20)]
        ]
        rows = [
            (d, v, (v / x[max(0, i - 1)] - 1) * 100, "")
            for i, (v, d) in enumerate(zip(x, days))
        ]
        s = dict(
            kind="nav",
            rows=rows,
            quote=dict(
                code="990001",
                name="测试",
                nav_date="2026-11-20",
                source_url="",
                return_6m_pct=None,
            ),
        )
        a = series(s, "6m")
        self.assertEqual(
            [float(p["return_pct"]) for p in a["points"]], [0, 20, 20, -4, 10]
        )
        self.assertEqual(
            (
                a["max_drawdown_pct"],
                a["max_drawdown_start_date"],
                a["max_drawdown_end_date"],
            ),
            ("20.00", "2026-08-06", "2026-09-18"),
        )
        b = series(dict(s, rows=rows[:3]), "6m")
        self.assertEqual(
            (
                b["max_drawdown_pct"],
                b["max_drawdown_start_date"],
                b["max_drawdown_end_date"],
            ),
            ("0.00", None, None),
        )
        self.assertEqual(months(date(2026, 9, 30), 6), date(2026, 3, 31))

    def test_T04_T05(self):
        prev = D("1.20")
        row = (None, D("1.14"), D(0), "每10份派现金0.60元")
        self.assertEqual(factor(prev, row, "model")[0], 1)
        bare = (*row[:3], "")
        with self.assertRaises(ValueError):
            factor(prev, bare, "model")
        self.assertEqual(factor(prev, bare)[0], 1)
        a, b = [
            factor(D(1), (None, D(1), D(i) / 100, ""), money=True)[0] for i in (1, 2)
        ]
        self.assertEqual(a * b, D("1.00030002"))

    def test_T08(self):
        rows = [
            dict(code=f"{i:06}", type="股票型" if i <= 5 else "债券型-长债")
            for i in range(1, 11)
        ]
        self.assertEqual(
            [r["code"] for r in sample(rows, 0.4)],
            ["000001", "000003", "000007", "000009"],
        )

    def test_T09(self):
        self.assertTrue(
            np.allclose(normalize([90, 100, 110]), [900 / 11, 1000 / 11, 100])
        )
        values = convert("2.5000", targets(date(2026, 11, 20)), [[102, 95, 108]] * 20)
        self.assertEqual(
            values[-1],
            dict(date="2026-12-18", nav=[2.375, 2.55, 2.7], return_pct=[-5, 2, 8]),
        )
        with self.assertRaises(ValueError):
            convert("2", list(range(20)), [[102, 0, 108]] * 20)

    def test_T10(self):
        rows = [
            dict(code="99010" + str(i), delta_nav=x, predicted_return_pct=r)
            for i, x, r in [(3, 0.1, 1), (1, 0.1, 2), (2, 0.05, 5)]
        ]
        self.assertEqual(
            [r["code"] for r in ranked(rows)], ["990101", "990103", "990102"]
        )
        self.assertEqual(
            [r["code"] for r in ranked(rows, "predicted_return_pct")],
            ["990102", "990101", "990103"],
        )
        self.assertTrue(csv_bytes(rows).startswith(b"\xef\xbb\xbf"))
        self.assertEqual(len(csv_bytes(rows).splitlines()[0].split(b",")), 13)

    def test_T11(self):
        s = metrics([1] * 20, [[-1, 0, 2]] * 20)
        self.assertAlmostEqual(s.pop("pinball"), 0.2666667, 6)
        self.assertEqual(
            s,
            dict(
                endpoint_mae=1,
                path_mae=1,
                bias=-1,
                direction_correct=0,
                coverage80=1,
                endpoint_coverage80=1,
                width80=3,
                actual_end=1,
                predicted_end=0,
            ),
        )
        x = list(range(1, 201))
        self.assertEqual(window(x, 119, 120), window(x[:120] + [80] * 80, 119, 120))
        self.assertIsNone(rank_ic([1, 1], [2, 3]))
        d = pd.DataFrame(
            dict(
                code=["1", "1", "2"],
                origin=[0] * 3,
                model=["a", "b", "a"],
                category=["股票"] * 3,
                endpoint_mae=[0, 1, 2],
            )
        )
        self.assertEqual(len(common_rows(d, ["a", "b"])), 2)
        self.assertIsNone(paired(d[:1], d[1:])["interval"])

    def test_T12(self):
        expected = {
            "6m": [
                (11, [11, 12, 13], 5.473191, -0.027450, 9.246682),
                (15, [14, 15, 16], -3.077662, 2.704658, 2.684415),
            ],
            "1y": [
                (11, [11, 12, 13, 15, 16], 4.776605, 1.800476, 8.390879),
                (14, [14], -5.141310, 0.307938, -7.972282),
            ],
        }
        for period in expected:
            e = engine(period)
            groups, members, _ = e.fine()
            self.assertEqual(len(groups), 6)
            for n in (1, 7):
                with self.assertRaises(Problem):
                    e.major(groups, members, n)
            for n in (2, 4, 6):
                g, m, r = e.major(groups, members, n)
                self.assertEqual(
                    (len(g), sum(x["count"] for x in g), r), (n, 7, dict(min=2, max=6))
                )
                if n != 4:
                    continue
                for i, codes, *stats in expected[period] + [
                    (17, [17], 0.267032, 0.460345, 1.227186),
                    (18, [18], -0.107740, 0.607369, 0.844725),
                ]:
                    gid = str(990000 + i)
                    row = next(x for x in g if x["id"] == gid)
                    self.assertEqual([int(x["code"][-2:]) for x in m[gid]], codes)
                    self.assertEqual([row[k] for k in ("1m", "6m", "1y")], stats)
                    if i == 11:
                        self.assertEqual(
                            row["name"],
                            "股票型 · "
                            + (
                                "前段涨3.5%、后段跌3.4%"
                                if period == "6m"
                                else "前段涨6.9%、后段涨1.4%"
                            ),
                        )
                        x = m[gid][1 if period == "6m" else 3]
                        self.assertEqual(
                            (x["corr"], x["gap"]),
                            (1, 0.08739) if period == "6m" else (0.002423, 4.523906),
                        )

    def test_calendar(self):
        days = targets(date(2026, 12, 18))
        self.assertEqual((days[9], days[-1]), ("2027-01-04", "2027-01-18"))
        for day in (
            "2027-01-31",
            "2027-02-14",
            "2027-05-08",
            "2027-09-26",
            "2027-10-09",
        ):
            self.assertFalse(is_open(date.fromisoformat(day)))
        for a, b in [
            ("02-04", "02-15"),
            ("04-02", "04-06"),
            ("04-30", "05-06"),
            ("06-08", "06-10"),
            ("09-14", "09-16"),
            ("09-30", "10-08"),
        ]:
            self.assertEqual(targets(date.fromisoformat("2027-" + a))[0], "2027-" + b)
        with self.assertRaises(Problem):
            targets(date(2027, 12, 30))

    def test_reports(self):
        items = [
            dict(
                ID=f"AN{i}",
                TITLE="基金2026年" + t + "报告（更新）",
                PUBLISHDATE="2026-08-0" + str(i),
            )
            for i, t in enumerate(
                ["第二季度", "2季度", "中期", "半年度", "年度", "中期"], 1
            )
        ]
        refs = announcements(items, "2026-08-05")["2026-06-30"]
        self.assertEqual((refs["quarter"]["id"], refs["full"]["id"]), ("AN2", "AN4"))
        with self.assertRaises(Problem):
            positions(dict(Expansion="2026-06-30"), "2026-09-30")
        self.assertEqual(
            parse_buckets(
                "按债券品种分类的债券投资组合占基金资产净值比例1国债103.201.23"
            ),
            [],
        )

    def test_filters(self):
        for params in [
            dict(view="money", company="80000222"),
            dict(types="xx"),
            dict(age="9"),
            dict(as_of="2026-10-12"),
            dict(min_return="-1.002"),
            dict(min_return="5", max_return="4"),
            dict(page_size="20"),
        ]:
            with self.assertRaises(Problem):
                parameters(params)
        _, a = parameters(
            dict(
                types="hh,gp,gp",
                rating="cx_5",
                min_return="0",
                as_of="2026-09-30",
                period="6m",
            )
        )
        self.assertEqual(
            (a["ft"], a["rt"], a["sd"], a["pr"], a["sc"]),
            ("gp,hh", "cx,5", "2026-03-31", "0,", "diy"),
        )
