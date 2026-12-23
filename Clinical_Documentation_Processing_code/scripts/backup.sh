#!/usr/bin/env bash
# Back up documents, chunks, run files and the vector store. Stop the server first.
set -euo pipefail
cd "$(dirname "$0")/.."
source .venv/bin/activate
exec python -m backend.deploy.storage backup "$@"
