import os
import subprocess
import uuid
from datetime import datetime

from forecasting.model import identity
from market.core import Problem, now, require
from market.storage import (
    DATA,
    PYTHON,
    ROOT,
    load,
    lock,
    progress,
    published,
    read,
    run_dir,
    save,
    valid_run,
)


def current(kind):
    root = DATA / kind
    job = read(root / "web-job.json")
    d = published(kind)
    summary = load(d / "summary.json") if d else {}
    count = summary.get("catalog") or summary.get("dataset", {}).get("catalog_count")
    if job:
        folder = run_dir(kind, job["run_id"])
        try:
            with lock(folder / ".worker.lock"):
                job["active"] = False
        except Problem:
            job["active"] = True
        status = read(folder / "status.json", {})
        if not job["active"] and status.get("state") not in (
            "complete",
            "complete_with_errors",
            "failed",
        ):
            status.update(state="interrupted", message="后台进程已中断，请重新发起任务")
        job["status"] = status
        if status.get("as_of"):
            job["as_of"] = status["as_of"]
        count = status.get("catalog_count") or count
    return dict(job=job, catalog_count=count)


def launch(kind, body):
    cluster = kind == "clustering"
    require(
        body.keys()
        <= (
            {"sample_percent", "cluster_period", "target_groups", "base_run"}
            if cluster
            else {"sample_percent"}
        ),
        "未知任务字段",
    )
    pct = body.get("sample_percent", 20)
    require(type(pct) == int and 1 <= pct <= 100, "抽样率应为 1～100 的整数")
    params = dict(sample_percent=pct)
    extra = []
    if cluster:
        n = body.get("target_groups", 50)
        period = body.get("cluster_period", "6m")
        require(
            type(n) == int and n > 0 and period in ("6m", "1y"),
            "类目数须为正整数，区间须为半年或一年",
        )
        params.update(target_groups=n, cluster_period=period)
        extra = ["--target-groups", str(n), "--cluster-period", period]
        if "base_run" in body:
            base = valid_run(body["base_run"])
            d = published(kind, base)
            require(d, "来源批次不存在")
            s = load(d / "summary.json")
            require(s["sample_percent"] == pct, "抽样率与原批次不一致")
            bounds = (
                s["target_range"]
                if period == s.get("cluster_period", "1y")
                else dict(min=len(s["types"]), max=s["products"])
            )
            require(
                bounds["min"] <= n <= bounds["max"],
                f"本批次可设范围为 {bounds['min']}～{bounds['max']} 类",
            )
            params.update(base_run=base)
            extra += ["--base-run", base]
    root = DATA / kind
    with lock(root / ".web-launch.lock", True):
        job = current(kind)["job"]
        if job and job["active"]:
            return dict(created=False, job=job)
        require(PYTHON.exists(), "请先安装计算环境", 503)
        if not cluster:
            identity()
        name = datetime.now().strftime("%Y%m%d_%H%M%S_web_") + uuid.uuid4().hex[:10]
        d = run_dir(kind, name)
        cmd = [
            str(PYTHON),
            "-u",
            "-m",
            kind + ".run",
            "--run-id",
            name,
            "--sample-fraction",
            str(pct / 100),
            *extra,
        ]
        with lock(d / ".worker.lock") as handle, (d / "worker.log").open("ab") as log:
            progress(d, "queued", "prepare", "等待启动")
            save(root / "web-job.json", dict(run_id=name, started_at=now(), **params))
            fd = handle.fileno()
            try:
                subprocess.Popen(
                    cmd,
                    cwd=ROOT,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                    start_new_session=True,
                    pass_fds=(fd,),
                    env=dict(os.environ, FUND_WORKER_LOCK=str(fd)),
                )
            except OSError:
                raise Problem("无法启动计算进程", 503)
        return dict(created=True, job=current(kind)["job"])
