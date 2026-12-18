#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv-tools
.venv-tools/bin/python -m pip install 'uv==0.13.6'
export UV_SYSTEM_CERTS=true
uv=.venv-tools/bin/uv
if [ ! -x .venv-eval/bin/python ]; then "$uv" venv --python 3.12 .venv-eval; fi
"$uv" pip sync --python .venv-eval/bin/python evaluation/requirements.lock
if [ "$#" -gt 0 ] && [ "$1" = "--compute-only" ]; then exit 0; fi
if [ ! -d evaluation/vendor/FinCast-fts/.git ]; then
 git clone --filter=blob:none --no-checkout https://github.com/vincent05r/FinCast-fts.git evaluation/vendor/FinCast-fts
 git -C evaluation/vendor/FinCast-fts checkout --detach 488b19d1d85fa2b3d4b93469530cefdcf1cc97a4
fi
.venv-eval/bin/python -m evaluation.download
