#!/usr/bin/env bash
# Clinical NLP - one-time setup on Linux / macOS (no Docker, no database).
# Usage:  scripts/setup.sh [storage folder]
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PYTHON:-python3}
[ -d .venv ] || $PY -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if [ $# -ge 1 ]; then python -m backend.deploy.configure --storage "$1"; else python -m backend.deploy.configure; fi
[ -d data/dataset ] || python -m backend.dataset.generate_dataset
echo "Training the document classifier ..."
python -m backend.ingestion.train_classifier
echo "Downloading the embedding model once (needs internet) and checking the machine ..."
python -m backend.deploy.preflight --load-model || true
echo "Next: add OPENROUTER_API_KEY to .env if it is not set, then run scripts/start.sh"
