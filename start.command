#!/bin/bash
set -e
cd "$(dirname "$0")"
if [[ ! -f frontend/dist/index.html ]]; then
  (cd frontend && npm ci --cache ../work/npm-cache && npm run build)
fi
exec python3 server.py --open
