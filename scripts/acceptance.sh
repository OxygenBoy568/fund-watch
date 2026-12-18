#!/bin/bash
# Integration run with real public data in a separate set of run directories.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p work
export FUND_DATA_ROOT="$(mktemp -d "$PWD/work/check.XXXXXX")"
echo "验收数据 $FUND_DATA_ROOT"
py=.venv-eval/bin/python
port="${PORT:-8876}"
export BASE_URL="http://127.0.0.1:$port"
"$py" -m unittest discover -s tests
(cd frontend && npm test && npm run build)
"$py" -um forecasting.run --run-id check --sample-fraction .01 --device "${DEVICE:-mps}"
"$py" -um clustering.run --run-id groups --sample-fraction .01 --target-groups 60
python3 server.py --port "$port" >"$FUND_DATA_ROOT/web.log" 2>&1 &
pid=$!
trap 'kill -TERM "$pid" 2>/dev/null || true' EXIT
for i in {1..30}; do
  if curl --noproxy '*' -fs "$BASE_URL/api/health" >/dev/null; then break; fi
  sleep 0.2
done
kill -0 "$pid"
"$py" -m forecasting.verify check --base "$BASE_URL"
(cd frontend && npm run e2e)
if [ "$#" -gt 0 ] && [ "$1" = "--experiments" ]; then
  "$py" -um evaluation.run --run-id v1 --fund-count 4 --batch-size 4 --device "${DEVICE:-mps}"
  "$py" -um evaluation.compare_contexts --run-id v2 --source-run v1 --batch-size 4 --device "${DEVICE:-mps}"
  "$py" -m evaluation.verify_comparison v2
fi
