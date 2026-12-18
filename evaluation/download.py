"""Fetch only the pinned model artifacts. Verify before atomic installation."""

import os
import subprocess

from forecasting.model import MODEL, REV, WEIGHT
from market.core import require
from market.storage import file_hash

from .models import CHECKPOINT, SHA, verify


def install(base, target, expected):
    if target.exists():
        require(
            file_hash(target) == expected,
            f"{target.name} 已存在但校验失败，请移走旧文件后重试",
        )
        return
    endpoint = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    subprocess.run(
        [
            "curl",
            "-fL",
            "--retry",
            "3",
            "--connect-timeout",
            "20",
            endpoint + "/" + base + "/" + target.name,
            "-o",
            str(tmp),
        ],
        check=True,
    )
    require(file_hash(tmp) == expected, f"{target.name} 文件校验失败")
    tmp.replace(target)


if __name__ == "__main__":
    chronos = "amazon/chronos-2/resolve/" + REV
    fincast = "Vincent05R/FinCast/resolve/2d7d90b159db8961d27c2cf165d51195902ef92b"
    install(
        chronos,
        MODEL / "config.json",
        "ef1143bfdc9c0376d9a056eefca46cb4b1ec3d0ffacd541ff56feb40fb708031",
    )
    install(chronos, MODEL / "model.safetensors", WEIGHT)
    install(fincast, CHECKPOINT, SHA)
    CHECKPOINT.with_name("checksum_f.txt").write_text(SHA + "  v1.pth\n")
    verify()
    print("模型与源码校验完成")
