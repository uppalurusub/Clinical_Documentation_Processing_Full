#!/usr/bin/env bash
# Start the pilot server (demo page: http://localhost:8000/demo). Stop with Ctrl+C.
set -euo pipefail
cd "$(dirname "$0")/.."
source .venv/bin/activate
exec python -m backend.deploy.serve "$@"
