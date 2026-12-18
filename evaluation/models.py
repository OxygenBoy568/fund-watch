import sys

import numpy as np

from market.core import require
from market.storage import ROOT, file_hash

VENDOR = ROOT / "evaluation/vendor/FinCast-fts"
CHECKPOINT = ROOT / "evaluation/models/fincast/v1.pth"
SHA = "d5ca999b02c944effa60d2b94174dc4d5a0cd2c0543ae289b2e36f37431492a8"
COMMIT = "488b19d1d85fa2b3d4b93469530cefdcf1cc97a4"


def verify():
    import subprocess

    require(
        CHECKPOINT.exists() and file_hash(CHECKPOINT) == SHA, "FinCast 权重校验失败"
    )
    require(
        subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=VENDOR, text=True
        ).strip()
        == COMMIT
        and not subprocess.check_output(
            ["git", "status", "--porcelain", "--", "src"], cwd=VENDOR
        ),
        "FinCast 源码校验失败",
    )


class FinCast:
    def __init__(self, device):
        import torch

        sys.path.insert(0, str(VENDOR / "src"))
        from ffm import FFM, FFmHparams

        torch.set_num_threads(8)
        opts = FFmHparams(
            context_len=128,
            horizon_len=20,
            num_experts=4,
            gating_top_n=2,
            load_from_compile=True,
            backend="gpu",
            point_forecast_mode="median",
            per_core_batch_size=1,
        )
        self.model = FFM(opts, str(CHECKPOINT))
        self.model._device = torch.device(device)
        self.model._model.to(device=device, dtype=torch.float32).eval()

    def predict(self, inputs, seed):
        import torch

        torch.manual_seed(seed)
        m = self.model
        m.global_batch_size = m.per_core_batch_size = m.hparams.per_core_batch_size = (
            len(inputs)
        )
        m.context_len = m.hparams.context_len = ((len(inputs[0]) + 31) // 32) * 32
        m._horizon_start = m.context_len - 32
        with torch.inference_mode():
            _, full = m.forecast(
                np.array(inputs, dtype=np.float32), freq=[0] * len(inputs)
            )
        out = full[:, :20, [1, 5, 9]]
        require(out.shape == (len(inputs), 20, 3), "FinCast 输出维度异常")
        return out.tolist()
