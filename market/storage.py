import fcntl
import gzip
import hashlib
import json
import os
import re
import tempfile
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from market.core import Problem, now, require

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.getenv("FUND_DATA_ROOT", str(ROOT))).resolve()
PYTHON = ROOT / ".venv-eval/bin/python"


def digest(x):
    return hashlib.sha256(
        json.dumps(x, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def file_hash(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(2**20), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name, path)


def save(path, obj):
    b = json.dumps(
        obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()
    atomic(path, gzip.compress(b, mtime=0) if path.suffix == ".gz" else b)


def read(path, default=None):
    if not path.is_file():
        return default
    return json.loads(
        gzip.decompress(path.read_bytes())
        if path.suffix == ".gz"
        else path.read_bytes()
    )


@lru_cache(24)
def _cached(path, stamp):
    return read(path)


def load(path, default=None):
    try:
        return _cached(path, path.stat().st_mtime_ns)
    except FileNotFoundError:
        return default


def valid_run(name):
    require(
        isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", name),
        "批次名无效",
    )
    return name


def run_dir(kind, name):
    return DATA / kind / "runs" / valid_run(name)


def published(kind, name=None):
    if name is None:
        name = load(DATA / kind / "latest.json", {}).get("run_id")
    if not name:
        return None
    d = run_dir(kind, name)
    return d if (d / "summary.json").is_file() else None


def source_path(d):
    ref = read(d / "input.json")
    if not ref:
        return d
    path = (DATA / ref["path"]).resolve()
    require(
        path.parent
        in [(DATA / k / "runs").resolve() for k in ("forecasting", "clustering")],
        "净值来源无效",
    )
    return path


@contextmanager
def lock(path, wait=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            raise Problem("任务正在运行", 409)
        yield f


def progress(d, state, phase, message, **counts):
    prev = read(d / "status.json", {})
    save(
        d / "status.json",
        dict(
            prev, state=state, phase=phase, updated_at=now(), message=message, **counts
        ),
    )


def freeze(path, data):
    if path.exists():
        require(read(path) == data, "冻结数据或配置不一致，请使用新批次 ID")
    else:
        save(path, data)
