# Pilot readiness report

Run `readiness_20261216113634_06b4` (2026-12-16T11:45 UTC) - `python -m backend.deploy.pilot_readiness`.

## Decision: **NO-GO**  (16 pass, 3 warnings, 2 failures)

* **GO** - every check passes.
* **GO with conditions** - no failures; each warning is a condition to close before or during the pilot.
* **NO-GO** - at least one failure; fix and re-run.

## Checks

| area | check | result | evidence |
|---|---|---|---|
| Configuration | Pilot configuration loads and validates | PASS | config/pilot.env + .env: environment=pilot, chunks 500/60, top-k 3, model meta-llama/llama-3.3-70b-instruct |
| Configuration | Environment set to pilot | PASS | pilot |
| Configuration | Storage outside the code folder | WARN | E:\Resumepoints_Projects\EN_RP4_NEW\Clinical_Documentation_Processing\storage (set with python -m backend.deploy.configure --storage <folder>) |
| Environment | Preflight | WARN | {'PASS': 34, 'WARN': 1, 'FAIL': 0}; WARN: storage outside code folder |
| Environment | Semantic embedding model | PASS | sentence_transformers:sentence-transformers/all-MiniLM-L6-v2 |
| Environment | OpenRouter key for live answers | PASS | set |
| Application | Document classifier trained | PASS | E:\Resumepoints_Projects\EN_RP4_NEW\Clinical_Documentation_Processing\storage\models\document_classifier.pkl |
| Testing | Unit tests | PASS | 34/34 passed |
| Testing | API integration tests | PASS | 44/44 passed |
| Testing | Final end-to-end tests (real server, pilot configuration) | PASS | 9/9 passed |
| Testing | Regression tests | FAIL | 98/107 passed |
| Quality | KPI targets met (pilot configuration) | FAIL | 8/9 measured KPIs met; not met: KPI-10 - run eval_20261216113850_a5bf4f |
| Quality | KPIs that need the pilot itself | WARN | KPI-09 (review time saved) |
| Quality | Evaluated with production models | PASS | LLM meta-llama/llama-3.3-70b-instruct, embeddings sentence-transformers/all-MiniLM-L6-v2 |
| Storage | Pilot storage consistent | PASS | empty storage at E:\Resumepoints_Projects\EN_RP4_NEW\Clinical_Documentation_Processing\storage (documents are loaded on pilot day) |
| Storage | Restart, lock and backup/restore drill | PASS | data_survives_restart: passed, backup_and_restore: passed, second_server_on_same_storage_is_refused: passed |
| Quality | Fixed defects verified by passing tests | PASS | 22/22 |
| Quality | No open critical or major defects | PASS | none |
| Demonstration | Demo scenarios rehearsed | PASS | 8/8 scenarios answered (openrouter) - docs/30_demo_script.md |
| Documentation | All pilot documents present | PASS | 10/10 |
| Packaging | Pilot package built and verified | PASS | dist/clinical_nlp_1.0.0.zip - 274 files, 0.7 MB, manifest ok=True, no .env/data inside |

## Conditions (warnings to close)

* **Storage outside the code folder** - E:\Resumepoints_Projects\EN_RP4_NEW\Clinical_Documentation_Processing\storage (set with python -m backend.deploy.configure --storage <folder>). Action: `python -m backend.deploy.configure --storage <data folder>`.
* **Preflight** - {'PASS': 34, 'WARN': 1, 'FAIL': 0}; WARN: storage outside code folder. Action: see `python -m backend.deploy.preflight` output.
* **KPIs that need the pilot itself** - KPI-09 (review time saved). Action: measure review time with and without the system during the pilot.

## KPI results (pilot configuration)

_Evaluation eval_20261216113850_a5bf4f - 48 synthetic documents, 186 questions; LLM openrouter/meta-llama/llama-3.3-70b-instruct, embeddings sentence-transformers/all-MiniLM-L6-v2_

| KPI | name | target | measured | status |
|---|---|---|---|---|
| KPI-01 | Ingestion success rate | 0.98 | 1.0 | met |
| KPI-02 | Classification macro F1 | 0.9 | 1.0 | met |
| KPI-03 | Entity extraction F1 | 0.8 | 0.9909 | met |
| KPI-04 | Retrieval Recall@5 | 0.85 | 0.9855 | met |
| KPI-05 | QA answer accuracy | 0.8 | 0.971 | met |
| KPI-06 | Citation coverage | 0.95 | 1.0 | met |
| KPI-07 | Hallucination rate | 0.05 | 0.0 | met |
| KPI-08 | End-to-end latency per document | 30 | 0.2157 | met |
| KPI-09 | Review time saved | 0.5 | None | not measured |
| KPI-10 | Human-review flag precision | 0.7 | 0.0 | not met |

Answer accuracy 0.971, citation coverage 1.0, review-flag precision 0.0, estimated LLM cost per 1,000 questions $0.3. Full report: `docs/22_evaluation_report.md`.

## Deliverables

| deliverable | where |
|---|---|
| Pilot-ready application package | `dist/clinical_nlp_<version>.zip` (+ `PACKAGE_MANIFEST.json`) |
| Deployment instructions | `docs/27_deployment_guide.md`, `scripts/` |
| API documentation | `docs/28_api_documentation.md`, `docs/openapi.json`, `/docs` on the server |
| Technical documentation | `docs/29_technical_documentation.md` |
| Final project presentation | `docs/presentation/Clinical_NLP_Final_Presentation.pptx`, `docs/31_final_presentation.md` |
| Pilot readiness report | this file; sign-off: `docs/34_milestone_M9_signoff.md` |
| Demonstration | `/demo` page, `docs/30_demo_script.md`, `python -m backend.deploy.demo` |
| Future enhancements | `docs/32_future_enhancements.md` |

## Pilot operating rules

* Synthetic or de-identified documents only; trusted machine or network (no security layer).
* One server per storage folder; back up the storage folder daily (`scripts/backup`).
* Every answer shows its sources; answers flagged `needs review` are checked by a clinician.
* Re-run this check after any configuration or model change.
