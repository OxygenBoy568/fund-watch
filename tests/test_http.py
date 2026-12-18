import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from forecasting.ranking import ranked
from market import jobs, storage
from server import Handler, ThreadingHTTPServer


class Quiet(Handler):
    def log_message(self, *args):
        pass


class Protocol(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for mod in (jobs, storage):
            p = patch.object(mod, "DATA", self.root)
            p.start()
            self.addCleanup(p.stop)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
        threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.02},
            daemon=True,
        ).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_port
        self.origin = f"http://127.0.0.1:{self.port}"

    def call(self, path, status=200, body=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        conn.request(
            "POST" if body != None else "GET",
            path,
            body,
            {"Content-Type": "application/json", "Origin": self.origin, **headers},
        )
        r = conn.getresponse()
        self.assertEqual(r.status, status, (path, r.status))
        self.assertEqual(r.getheader("Cache-Control"), "no-store")
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
        if status == 302:
            self.assertEqual(r.getheader("Location"), "/overview")
        raw = r.read()
        conn.close()
        return (
            json.loads(raw)
            if r.getheader("Content-Type").startswith("application/json")
            else raw
        )

    def test_errors(self):
        self.call("/evaluation?old=demo", 302)
        self.call("/evaluation/?model=foo", 302)
        self.call("/api/evaluation/results", 404)
        self.call("/market/core.py", 404)
        self.call("/api/list?sort=1m&sort=3m", 400)
        self.call("/api/list?" + ("&".join(f"x{k}=q" for k in range(21))), 400)
        self.call("/api/list?fake=true", 400)
        self.call("/api/forecast/summary?run=../bad", 400)
        self.call("/api/fund-details/000001/jobs/" + "1" * 32, 404)
        self.call("/api/forecast/export/secret.json", 404)
        self.call("/api/forecast/funds", 409)
        self.call("/api/clusters/groups", 404)
        self.assertFalse(self.call("/api/forecast/summary")["ready"])
        self.assertIsNone(self.call("/api/clusters/summary")["run_id"])
        self.assertEqual(self.call("/api/health")["status"], "ok")

    def test_posts(self):
        for body in ["[]", "null", '{"x":true}', "{" + " " * 1024 + "}"]:
            self.call("/api/forecast/jobs", 400, body)
        for x in [0, 101, 5.0, True, "1", None]:
            self.call("/api/forecast/jobs", 400, json.dumps(dict(sample_percent=x)))
        self.call("/api/forecast/jobs", 403, "{}", Origin="https://localhost")
        self.call("/api/forecast/jobs", 403, "{}", Host="unknown")
        self.call("/api/forecast/jobs", 415, "{}", **{"Content-Type": "text/plain"})
        self.call("/api/fund-details/000001", 400, '{"refresh":1}')
        self.call("/api/clusters/jobs", 400, '{"target_groups":false}')
        self.assertFalse(any(self.root.rglob("web-job.json")))

    def test_recovery_and_locks(self):
        path = "/api/forecast/jobs"
        with (
            patch.object(jobs, "identity", return_value={}),
            patch.object(jobs, "PYTHON", self.root),
            patch.object(jobs.subprocess, "Popen"),
        ):
            for n in [1, 20, 100]:
                j = self.call(path, 202, json.dumps(dict(sample_percent=n)))["job"]
                self.assertEqual(j["sample_percent"], n)
                self.assertEqual(
                    self.call(path)["job"]["status"]["state"], "interrupted"
                )
                with storage.lock(
                    storage.run_dir("forecasting", j["run_id"]) / ".worker.lock"
                ):
                    other = self.call(path, 200, '{"sample_percent":5}')
                    self.assertFalse(other["created"])
                    self.assertEqual(other["job"]["run_id"], j["run_id"])
                    self.assertTrue(other["job"]["active"])

    def test_ranking_consistency(self):
        rows = [
            dict(
                code="99010" + str(i),
                name="测试" + str(i),
                category=cat,
                delta_nav=x,
                predicted_return_pct=r,
            )
            for i, cat, x, r in [
                (3, "股票", 0.1, 1),
                (1, "股票", 0.1, 2),
                (2, "混合", 0.05, 5),
            ]
        ]
        for run in ["old", "new"]:
            folder = storage.run_dir("forecasting", run)
            storage.save(folder / "summary.json", dict(run_id=run))
            storage.save(folder / "ranking.json", ranked(rows))
            storage.save(self.root / "forecasting/latest.json", dict(run_id=run))
        ranking = self.call(
            "/api/forecast/funds?category=%E6%B7%B7%E5%90%88&run=old&offset=0"
        )
        self.assertEqual(ranking["items"][0]["rank"], 3)
        self.assertEqual(ranking["run_id"], "old")
        self.assertEqual(self.call("/api/forecast/summary")["run_id"], "new")

    def test_nonmember(self):
        d = storage.run_dir("clustering", "old")
        storage.save(d / "summary.json", dict(as_of="2026-11-20", fine_run_id="old"))
        storage.save(d / "major-members/990001.json", [dict(code="990001")])
        self.call(
            "/api/clusters/groups/990001/holdings?run=old&level=major&code=990002", 404
        )
