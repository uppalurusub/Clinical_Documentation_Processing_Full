# Deployment guide - controlled pilot

How to install, configure, run, back up and upgrade Clinical NLP for a pilot on one machine.
Files only: no database server, no Docker, no security layer. Use synthetic or de-identified documents,
on a trusted machine or network.

## 1. What you need

| item | requirement |
|---|---|
| Operating system | Windows 10/11, Linux or macOS |
| Python | 3.10 - 3.13 (64-bit) |
| Memory / disk | 8 GB RAM recommended; 2 GB free disk + space for documents and backups |
| Network | Internet once, to install packages and download the embedding model (~90 MB); then only `openrouter.ai` for answers |
| OpenRouter | an API key with credit (`https://openrouter.ai/keys`) for Llama 3.3 70B Instruct. Without a key, answers fall back to extractive quotes |

## 2. The package

`dist/clinical_nlp_<version>.zip` (built with `python -m backend.deploy.package`) contains:

| folder / file | content |
|---|---|
| `backend/` | the application (FastAPI API, agents, LangGraph graph, tools) |
| `config/` | configuration, incl. `pilot.env` (final pilot settings), `demo.yaml`, `kpis.yaml` |
| `scripts/` | `setup`, `start` and `backup` scripts for Windows (`.bat`) and Linux/macOS (`.sh`) |
| `data/` | synthetic demo dataset and the labelled evaluation set |
| `docs/` | all documentation, incl. this guide, API and technical documentation, presentation |
| `tests/` | automated tests (unit, integration, end-to-end, regression) |
| `PACKAGE_MANIFEST.json` | every file with its SHA-256; check with `python -m backend.deploy.package --verify <zip>` |

Never in the package: `.env` (your API key), stored documents, vectors, logs or backups.

## 3. Install (Windows)

```bat
:: 1. unzip, e.g. to C:\ClinicalNLP\app  (the code)  and pick a data folder, e.g. D:\ClinicalNLP\storage
cd C:\ClinicalNLP\app\Clinical_NLP

:: 2. one-time setup: .venv, packages, .env from config\pilot.env, demo dataset, classifier, embedding model
scripts\setup.bat D:\ClinicalNLP\storage

:: 3. add your key to .env (Notepad):   OPENROUTER_API_KEY=sk-or-...
notepad .env

:: 4. check the machine, including the key (uses no tokens)
.venv\Scripts\activate
python -m backend.deploy.preflight --online
```

Linux / macOS: the same with `scripts/setup.sh /srv/clinical_nlp/storage`, then `source .venv/bin/activate`.

Manual equivalent of `setup`:

```bat
py -3 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m backend.deploy.configure --storage D:\ClinicalNLP\storage
python -m backend.dataset.generate_dataset          (only if data\dataset is missing)
python -m backend.ingestion.train_classifier
python -m backend.deploy.preflight --load-model
```

## 4. Configuration

* `config/pilot.env` holds the final pilot settings (tuned chunking and retrieval, review thresholds, model
  names). `python -m backend.deploy.configure` turns it into `.env`, keeps an existing `OPENROUTER_API_KEY`,
  validates every value and backs up the previous `.env`.
* Change a value: `python -m backend.deploy.configure --set CNLP_PORT=8080` (or edit `.env` and restart).
* See what the server uses: `python -m backend.deploy.configure --show`, or `GET /api/v1/system/config`
  (key hidden).
* Every setting is listed in `docs/29_technical_documentation.md`, section 7.

Most relevant settings:

| setting | pilot value | meaning |
|---|---|---|
| `CNLP_STORAGE_DIR` | your data folder | uploads, outputs, vector store, models, backups - keep outside the code folder |
| `CNLP_HOST` / `CNLP_PORT` | `127.0.0.1` / `8000` | `0.0.0.0` makes it reachable from other machines (trusted network only) |
| `OPENROUTER_API_KEY` | your key | answers from Llama 3.3 70B; never printed or packaged |
| `CNLP_LLM_MODEL` | `meta-llama/llama-3.3-70b-instruct` | any OpenRouter model id |
| `CNLP_EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | changing it requires re-indexing (`storage repair`) |
| `CNLP_RAG_TOP_K`, `CNLP_CHUNK_SIZE` ... | tuned | see `docs/23_optimization_report.md` |

## 5. Persistent storage

With `CNLP_STORAGE_DIR=D:\ClinicalNLP\storage`:

```
storage/
  uploads/        original uploaded files
  outputs/        documents/*.json, chunks/*.jsonl, graph_runs/, llm_calls/, metrics/, evaluations/, api.log
  vector_store/   embedded ChromaDB (chroma.sqlite3 + segments) and index_manifest.json
  models/         trained classifier, embedding model cache
  backups/        backup_<time>.zip
```

* Writes are atomic (temporary file + rename): a crash or power cut never leaves half a record.
* Only one server may use a storage folder; a second one refuses to start (`outputs/.storage.lock`).
* Commands (stop the server first for backup, restore and repair):

```bat
python -m backend.deploy.storage status
python -m backend.deploy.storage verify            :: documents <-> uploads <-> chunks <-> vectors
python -m backend.deploy.storage repair            :: re-index missing or stale vectors
scripts\backup.bat                                  :: = python -m backend.deploy.storage backup
python -m backend.deploy.storage list-backups
python -m backend.deploy.storage restore D:\ClinicalNLP\storage\backups\backup_20260101_180000.zip
```

`restore` checks every file's SHA-256 first and moves the current data aside
(`uploads.before_restore_<time>` ...) instead of deleting it.

Recommended: a daily backup after the pilot day (Windows Task Scheduler running `scripts\backup.bat`
while the server is stopped), and a copy of `backups/` on another disk.

## 6. Start, use, stop

```bat
scripts\start.bat               :: = python -m backend.deploy.serve (preflight, then the server)
```

| URL | what |
|---|---|
| `http://localhost:8000/demo` | demonstration page: upload, ask, sources, KPI panel |
| `http://localhost:8000/docs` | interactive API documentation |
| `http://localhost:8000/health/ready` | readiness: folders, vector store, embedding model, LLM key |

Stop with Ctrl+C. The server runs as one process (no `--workers`): file stores are single-process.

## 7. Verify the installation

```bat
python -m pytest -m "unit or integration or e2e" -q      :: ~1-2 minutes, no network needed
python -m backend.deploy.demo --url http://localhost:8000 --load-dataset
python -m backend.deploy.pilot_readiness                  :: full check + reports (server stopped)
```

`pilot_readiness` runs the preflight, all tests, the evaluation with the pilot configuration, a storage
check, builds and verifies the package, and writes `docs/33_pilot_readiness_report.md` and
`docs/34_milestone_M9_signoff.md`. Use `--mock-llm` to avoid LLM cost on a re-run.

## 8. Upgrade and rollback

1. Stop the server; `scripts\backup.bat`.
2. Unzip the new package into a new folder (e.g. `C:\ClinicalNLP\app-1.1.0`); keep the old one.
3. Copy `.env` from the old folder; run `scripts\setup.bat D:\ClinicalNLP\storage` (same storage).
4. `python -m backend.deploy.storage verify` - if the embedding model changed, `storage repair`.
5. `scripts\start.bat`; run the demo scenarios.

Rollback: stop, start the old folder's `scripts\start.bat`; if data changed shape, `storage restore` the
backup from step 1.

## 9. Troubleshooting

| symptom | cause / fix |
|---|---|
| `Storage ... is in use by api (pid ...)` | another server uses the same storage - stop it; if that process is gone the lock is taken over automatically on the same machine |
| Answers say "offline" / provider `extractive` | no `OPENROUTER_API_KEY`, no credit, or network blocked - `preflight --online` |
| `/health/ready` shows `embedding_model` false | model not downloaded - `preflight --load-model` once while online |
| Search finds nothing after changing the embedding model | vectors from the old model - `storage repair` |
| Empty document list after restart | `.env` points to a different `CNLP_STORAGE_DIR` |
| Upload rejected 413 / 415 | file larger than `CNLP_MAX_UPLOAD_MB` / type not in `CNLP_ALLOWED_EXTENSIONS` |
| Port in use | another program on 8000 - `configure --set CNLP_PORT=8080` |
| Scanned PDF has no text | no OCR in the pilot (known limitation) |

Logs: `<storage>/outputs/api.log`; each answer's full trace: `GET /api/v1/graph/runs/{run_id}`.

## 10. Uninstall

Stop the server, delete the code folder. The storage folder holds all data - keep or delete it as your
data-retention rules require.
