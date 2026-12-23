# Milestone M9 - Pilot readiness sign-off

**Generated:** 2026-12-16  
**Readiness run:** `readiness_20261216113634_06b4`  
**Automated decision:** **NO-GO**

---

## Activities

| activity | evidence | result |
|---|---|---|
| 1. Finalize application configuration | `config/pilot.env`, `backend/deploy/configure.py`, `/api/v1/system/config` | WARN |
| 2. Prepare deployment packaging | `backend/deploy/package.py`, `scripts/`, `dist/*.zip` with manifest | PASS |
| 3. Configure persistent document and vector storage | `CNLP_STORAGE_DIR`, atomic writes, storage lock, `backend/deploy/storage.py` | PASS |
| 4. Prepare environment configuration | `.env.example`, `backend/deploy/preflight.py`, `scripts/setup` | WARN |
| 5. Run final end-to-end tests | `tests/e2e/` against a real server with the pilot configuration | FAIL |
| 6. Prepare API and technical documentation | `docs/28_api_documentation.md`, `docs/29_technical_documentation.md` | PASS |
| 7. Prepare project demonstration | `/demo`, `config/demo.yaml`, `docs/30_demo_script.md` | PASS |
| 8. Present evaluation and KPI results | `docs/presentation/*.pptx`, `docs/22_evaluation_report.md` | FAIL |
| 9. Document future enhancements | `config/roadmap.yaml`, `docs/32_future_enhancements.md` | PASS |

## Automated checks

| check | result | evidence |
|---|---|---|
| Pilot configuration loads and validates | PASS | config/pilot.env + .env: environment=pilot, chunks 500/60, top-k 3, model meta-llama/llama-3.3-70b-instruct |
| Environment set to pilot | PASS | pilot |
| Storage outside the code folder | WARN | E:\Resumepoints_Projects\EN_RP4_NEW\Clinical_Documentation_Processing\storage (set with python -m backend.deploy.configure --storage <folder>) |
| Preflight | WARN | {'PASS': 34, 'WARN': 1, 'FAIL': 0}; WARN: storage outside code folder |
| Semantic embedding model | PASS | sentence_transformers:sentence-transformers/all-MiniLM-L6-v2 |
| OpenRouter key for live answers | PASS | set |
| Document classifier trained | PASS | E:\Resumepoints_Projects\EN_RP4_NEW\Clinical_Documentation_Processing\storage\models\document_classifier.pkl |
| Unit tests | PASS | 34/34 passed |
| API integration tests | PASS | 44/44 passed |
| Final end-to-end tests (real server, pilot configuration) | PASS | 9/9 passed |
| Regression tests | FAIL | 98/107 passed |
| KPI targets met (pilot configuration) | FAIL | 8/9 measured KPIs met; not met: KPI-10 - run eval_20261216113850_a5bf4f |
| KPIs that need the pilot itself | WARN | KPI-09 (review time saved) |
| Evaluated with production models | PASS | LLM meta-llama/llama-3.3-70b-instruct, embeddings sentence-transformers/all-MiniLM-L6-v2 |
| Pilot storage consistent | PASS | empty storage at E:\Resumepoints_Projects\EN_RP4_NEW\Clinical_Documentation_Processing\storage (documents are loaded on pilot day) |
| Restart, lock and backup/restore drill | PASS | data_survives_restart: passed, backup_and_restore: passed, second_server_on_same_storage_is_refused: passed |
| Fixed defects verified by passing tests | PASS | 22/22 |
| No open critical or major defects | PASS | none |
| Demo scenarios rehearsed | PASS | 8/8 scenarios answered (openrouter) - docs/30_demo_script.md |
| All pilot documents present | PASS | 10/10 |
| Pilot package built and verified | PASS | dist/clinical_nlp_1.0.0.zip - 274 files, 0.7 MB, manifest ok=True, no .env/data inside |

## Conditions agreed for the pilot

| # | condition | owner | due |
|---|---|---|---|
| 1 | Storage outside the code folder: E:\Resumepoints_Projects\EN_RP4_NEW\Clinical_Documentation_Processing\storage (set with python -m backend.deploy.configure --storage <folder>) |  |  |
| 2 | Preflight: {'PASS': 34, 'WARN': 1, 'FAIL': 0}; WARN: storage outside code folder |  |  |
| 3 | KPIs that need the pilot itself: KPI-09 (review time saved) |  |  |

## Sign-off

By signing, the reviewers confirm the system is ready for a controlled pilot with synthetic or de-identified documents under the operating rules in `docs/33_pilot_readiness_report.md`.

| role | name | decision (go / go with conditions / no-go) | signature | date |
|---|---|---|---|---|
| Project sponsor |  |  |  |  |
| Clinical lead |  |  |  |  |
| Technical lead |  |  |  |  |
| QA |  |  |  |  |
