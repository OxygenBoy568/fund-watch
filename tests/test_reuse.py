from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch

from clustering.reports import parse_buckets
from forecasting.detail import Queue
from forecasting.model import cache_key
from market.core import Problem
from market.storage import load, save


class Reuse(TestCase):
    def test_detail_queue(self):
        q = Queue()
        snap = {"kind": "nav"}
        gate = Event()

        def resolve(*args):
            gate.wait(2)
            return dict(state="complete")

        with patch.object(q, "resolve", resolve):
            j = q.submit("000001", snap)
            self.assertEqual(j["id"], q.submit("000001", snap)["id"])
            self.assertNotEqual(j["id"], q.submit("000001", snap.copy())["id"])
            with self.assertRaises(Problem):
                q.get("000002", j["id"])
            gate.set()
            q.close()
        self.assertEqual(q.submit("000001", dict(kind="money"))["state"], "unavailable")

    def test_identity(self):
        snapshot = dict(
            fund=dict(code="000001", current_nav_text="1.1000"),
            input=[98, 100],
            observations=[dict(date="2026-12-17"), dict(date="2026-12-18")],
            target_dates=["2026-12-21"],
        )
        key = cache_key(snapshot, {"version": 1})
        self.assertNotEqual(
            key, cache_key(dict(snapshot, input=[99, 100]), {"version": 1})
        )
        self.assertNotEqual(key, cache_key(snapshot, {"version": 2}))
        self.assertNotEqual(
            key, cache_key(dict(snapshot, target_dates=["2026-12-22"]), {"version": 1})
        )

    def test_bonds(self):
        table = "按债券品种分类的债券投资组合\n占基金资产\n序号 债券品种 公允价值(元)\n净值比例(％)\n1 国家债券 1,000.20 2.00\n2 金融债券 3,000.00 6.00\n其中：政策性金融债 1,000.00 2.00\n3 可转债（可交换债） 4,000.20 8.00\n4 合计 8,000.40 16.00"
        rows = parse_buckets(table + "\n前五名债券 1 样本券 2,000.00 4.00")
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[-1]["weight"], "8.00")
        self.assertIn("其中", rows[2]["name"])
        self.assertFalse(
            parse_buckets(
                table.split("合计")[0] + "前五名债券 1 样本券 2,000.00 4.00 合计"
            )
        )

    def test_atomic(self):
        with TemporaryDirectory() as tmp:
            f = Path(tmp) / "state.json"
            save(f, {"a": 1})
            self.assertEqual(load(f), {"a": 1})
            save(f, {"a": 2})
            self.assertEqual(load(f), {"a": 2})
