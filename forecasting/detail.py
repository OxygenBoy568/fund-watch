import json
import select
import subprocess
import threading
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from market.core import Problem, require
from market.history import quote, series, snapshot
from market.storage import digest, DATA, PYTHON, ROOT, load, read, save

from .calendar import note
from .model import cache_key, convert, identity
from .sample import Excluded, prepare, reference


class Queue:
    def __init__(self):
        self.pool = ThreadPoolExecutor(1)
        self.jobs = OrderedDict()
        self.lock = threading.Lock()
        self.proc = None
        self.config = None

    def reset(self):
        p = self.proc
        if p:
            if p.poll() is None:
                p.kill()
            p.wait()
            p.stdin.close()
            p.stdout.close()
            self.proc = None

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
        if self.proc:
            self.proc.kill()
        self.pool.shutdown()
        self.reset()

    def predict(self, inputs, config):
        require(PYTHON.exists(), "请先安装计算环境", 503)
        if not self.proc or self.proc.poll() is not None or self.config != config:
            self.reset()
            self.proc = subprocess.Popen(
                [str(PYTHON), "-um", "forecasting.model"],
                cwd=ROOT,
                text=True,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
            )
            self.config = config
        p = self.proc
        try:
            p.stdin.write(json.dumps(inputs) + "\n")
            p.stdin.flush()
            require(select.select([p.stdout], [], [], 150)[0], "推理超时，请重试", 503)
            return json.loads(p.stdout.readline())
        except Exception:
            self.reset()
            raise

    def resolve(self, c, snap):
        p = prepare(
            snap, reference(), dict(code=c, name=snap["quote"]["name"], type="")
        )
        cfg = identity()
        key = cache_key(p, cfg)
        path = DATA / "forecasting/detail-cache" / c / (key + ".json")
        result = read(path)
        if result:
            return result
        dirs = (DATA / "forecasting/runs").glob("*/summary.json")
        source = "single"
        forecast = None
        for file in sorted(dirs, key=lambda f: f.stat().st_mtime_ns, reverse=True):
            d = file.parent
            config = load(d / "config.json", {})
            if config.get("model_identity") != cfg:
                continue
            r = load(d / "funds" / (c + ".json"))
            if (
                r
                and r.get("cache_key") == key
                and r.get("config_hash") == digest(config)
                and r.get("payload_hash")
                == digest({k: v for k, v in r.items() if k != "payload_hash"})
                and r.get("input") == p["input"]
                and [o["date"] for o in r["history"]]
                == [o["date"] for o in p["observations"]]
                and [o["date"] for o in r["forecast"]] == p["target_dates"]
            ):
                forecast, source = r["forecast"], d.name
                break
        if forecast is None:
            forecast = convert(
                p["fund"]["current_nav_text"],
                p["target_dates"],
                self.predict(p["input"], cfg),
            )
        result = dict(
            state="complete",
            message="预测完成",
            nav_date=p["fund"]["nav_date"],
            context_length=len(p["input"]),
            source=source,
            forecast=forecast,
            calendar_note=note(p["target_dates"]),
        )
        save(path, result)
        return result

    def compute(self, j, c, snap):
        with self.lock:
            self.jobs[j][0].update(state="running", message="正在检查数据并计算")
        try:
            result = self.resolve(c, snap)
        except Excluded as e:
            result = dict(state="unavailable", message=str(e), reason_code=e.code)
        except Problem as e:
            result = dict(
                state="failed" if e.status >= 500 else "unavailable", message=str(e)
            )
        except Exception:
            result = dict(state="failed", message="模型推理失败，请重试")
        with self.lock:
            self.jobs[j][0].update(result)

    def get(self, c, j):
        with self.lock:
            require(
                j in self.jobs and self.jobs[j][0]["code"] == c,
                "任务不存在或已过期",
                404,
            )
            return self.jobs[j][0].copy()

    def submit(self, c, snap):
        if snap["kind"] == "money":
            return dict(state="unavailable", message="固定净值货币基金不适用预测模型")
        with self.lock:
            for job, source in self.jobs.values():
                if source is snap and job["state"] in ("queued", "running"):
                    return job.copy()
            while len(self.jobs) >= 128:
                old = next(
                    (
                        k
                        for k, (job, _) in self.jobs.items()
                        if job["state"] not in ("queued", "running")
                    ),
                    None,
                )
                if not old:
                    break
                del self.jobs[old]
            j = uuid.uuid4().hex
            job = dict(id=j, code=c, state="queued", message="等待模型推理")
            self.jobs[j] = (job, snap)
            self.pool.submit(self.compute, j, c, snap)
            return job.copy()


queue = Queue()


def detail(c, refresh):
    try:
        s = snapshot(c, refresh)
    except Problem as e:
        return dict(
            quote=quote(c, refresh),
            kind="nav",
            series={},
            job=dict(state="failed", message=str(e)),
        )
    data = {}
    for period in ("6m", "1y"):
        try:
            data[period] = series(s, period)
        except (Problem, ValueError):
            pass
    return dict(quote=s["quote"], kind=s["kind"], series=data, job=queue.submit(c, s))
