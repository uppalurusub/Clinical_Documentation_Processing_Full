# Clinical NLP – Multi-Agent Clinical Document Review (HH_RP1)

> **Running the pilot?** Start with `docs/27_deployment_guide.md` and the section *Deployment and Pilot Readiness* at the end of this file.

**Phase 1 – Requirement Analysis and Project Planning (Week 1)**
File-based only: no database, no Docker, no security configuration.

## What Phase 1 delivers

| Deliverable | Where it lives |
|---|---|
| Business requirement document | `docs/01_business_requirements.md` |
| Functional requirements (+ traceability) | `docs/02_functional_requirements.md` |
| High-level architecture | `docs/03_high_level_architecture.md` |
| Technical design document | `docs/04_technical_design.md` |
| Initial project plan | `docs/05_project_plan.md` |
| Milestone M1 sign-off | `docs/06_milestone_M1_signoff.md` |

The docs are **generated from `config/*.yaml`**, the single source of truth.
Edit the YAML, re-run, and every document, matrix and checklist updates together.

| Activity (Week 1) | Config file |
|---|---|
| 1. Clinical document processing challenges | `config/project.yaml` → `challenges` |
| 2. Supported document types (8) | `config/document_types.yaml` |
| 3. Ingestion and question-answering use cases | `config/use_cases.yaml` |
| 4. Five-agent architecture | `config/agents.yaml` |
| 5. Technology stack | `config/tech_stack.yaml` |
| 6. Success criteria and KPIs | `config/kpis.yaml` |
| Functional / non-functional requirements | `config/requirements.yaml` |
| Weekly plan and milestones | `config/plan.yaml` |

## Setup (Windows, PowerShell)

```powershell
cd Clinical_NLP
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Run

```powershell
python -m backend.run_phase1             # validate + artefacts + docs + agent demo
python -m backend.run_phase1 --validate  # check the requirement set only
python -m backend.run_phase1 --docs      # regenerate docs/ and outputs/phase1/
python -m backend.run_phase1 --demo      # run the five-agent skeleton on data/samples/
python -m pytest -q                      # all tests
```

Exit code `0` means the requirement set passed validation and M1 is ready for approval.

---

# API (Week 2 – Project Setup and API Development)

## Start the API

```powershell
copy .env.example .env                       # optional: change port, limits, folders
uvicorn backend.api.main:app --reload        # or: python -m backend.api.main
```

Open **http://127.0.0.1:8000/docs** (Swagger UI) or **/redoc**.

## Try it

```powershell
# load the 3 synthetic samples, then ask a question
curl -X POST http://127.0.0.1:8000/api/v1/documents/load-samples
curl -X POST http://127.0.0.1:8000/api/v1/query -H "Content-Type: application/json" `
     -d '{\"question\": \"What medications was the patient discharged on?\"}'

# upload your own files (TXT, PDF, DOCX)
curl -X POST http://127.0.0.1:8000/api/v1/documents/upload -F "files=@report.pdf" -F "files=@note.txt"
```

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness |
| GET | `/health/ready` | Config valid, folders writable, PDF/DOCX parsers present |
| POST | `/api/v1/documents/upload` | Upload one or more files → AG-1 + AG-2 |
| POST | `/api/v1/documents/load-samples` | Process `data/samples/` |
| GET | `/api/v1/documents` | List (filter `?document_type=lab_report`) |
| GET | `/api/v1/documents/types` | The 8 supported types |
| GET / DELETE | `/api/v1/documents/{doc_id}` | Detail (`?include_text=true`) / delete |
| POST | `/api/v1/query` | RAG question → AG-3 + AG-4 + AG-5, answer with citations |
| GET | `/api/v1/evaluation/kpis` | KPI definitions and targets |
| POST | `/api/v1/evaluation/score` | Score measured KPI values |
| POST | `/api/v1/evaluation/qa` | Run a gold Q&A set → KPI-05, KPI-06, KPI-08 |
| GET | `/api/v1/evaluation/runs[/{run_id}]` | Saved evaluation runs |

Full reference: `docs/07_api_reference.md` (generated) and `docs/openapi.json`.

## Structure: router → service → implementation

```text
backend/
├── api/
│   ├── main.py              create_app(), middleware, error handlers, Uvicorn entry
│   ├── dependencies.py      hands each router its service
│   ├── export_docs.py       writes API reference + M2 check
│   └── routers/             health.py, documents.py, query.py, evaluation.py  (HTTP only)
├── services/                document_service.py, query_service.py, evaluation_service.py,
│                            container.py (wiring), errors.py (mapped to HTTP codes)
├── implementations/         base.py (interfaces) + registry in __init__.py
│   ├── file_repository.py   files in data/uploads/ and outputs/documents/
│   ├── agent_processor.py   uses the Phase 1 Orchestrator (AG-1, AG-2)
│   ├── agent_rag_engine.py  uses the Phase 1 agents (AG-3, AG-4, AG-5)
│   └── kpi_evaluator.py     uses the Phase 1 KPI scorer
├── schemas/                 Pydantic request/response models
├── core/settings.py         environment-variable configuration (CNLP_*)
└── agents/, planning/, core/ (unchanged from Phase 1)
```

To add a new engine later (embeddings, LLM, LangGraph), write a class that implements
`RAGEngine` in `implementations/`, register it in `implementations/__init__.py`, and set
`CNLP_RAG_ENGINE=<name>`. Routers and services do not change.

## Files written by the API (no database)

```text
data/uploads/<doc_id>.<ext>          uploaded originals
outputs/documents/<doc_id>.json      processed record (type, sections, entities, metadata)
outputs/queries/<query_id>.json      every RAG query and its answers
outputs/evaluations/<run_id>.json    scorecards and QA runs
outputs/api.log                      request log with timings
```

## Milestone M2 check

```powershell
python -m backend.api.export_docs    # writes docs/openapi.json, 07_api_reference.md, 08_milestone_M2_signoff.md
python -m pytest -q                  # all tests
```

---

# Document Ingestion (Weeks 3–4 – Classification and Text Extraction)

## Run it

```powershell
pip install -r requirements.txt                  # adds pymupdf and scikit-learn
python -m backend.dataset.generate_dataset       # 48 synthetic PDFs -> data/dataset/ (already included)
python -m backend.ingestion.evaluate             # trains the classifier, evaluates, writes the M3 report
uvicorn backend.api.main:app --reload
```

Then in Swagger (`/docs`): `POST /api/v1/documents/load-dataset`, open a document's
`/pages` and `/chunks`, try `/rechunk` with another size, or paste text into `/classify`.

## Pipeline

```text
upload (PDF checks: real PDF, not password-protected, page limit, SHA-256 duplicate check)
  -> AG-1.1 Text Extraction and Chunking Agent   backend/agents/text_extraction_chunking_agent.py
       PyMuPDF page text  ->  cleaning  ->  page map  ->  structural sections  ->  chunks
  -> AG-1.2 Document Classification Agent        backend/agents/classification_agent.py
       rules (title, headers, keywords, regex)  +  TF-IDF/LogReg model  =  hybrid
       -> document type, confidence, category group, evidence
  -> AG-2 Section & Entity Extraction Agent      (Phase 1, reused)
saved: outputs/documents/<doc_id>.json   outputs/chunks/<doc_id>.jsonl
```

| Module (`backend/ingestion/`) | What it does |
|---|---|
| `pdf_handler.py` | PDF validation, PyMuPDF page extraction (pdfplumber fallback), DOCX/TXT, SHA-256 |
| `text_cleaner.py` | Unicode NFKC, control chars, headers/footers (same position on most pages), page numbers, boilerplate, de-hyphenation, bullets, whitespace |
| `sections.py` | Configured section names + generic headings, used as chunk boundaries |
| `chunker.py` | Size/overlap in chars or words, sentence-aware cuts, section packing, page map |
| `classifier.py` | Rule classifier with evidence, ML classifier (pickle file), hybrid facade |
| `pipeline.py` | Runs the three agents; `rechunk()` for new settings |
| `train_classifier.py` / `evaluate.py` | Train the model; metrics + M3 report |

## Categories

| Group | Document types |
|---|---|
| clinical_care | clinical_report, discharge_summary, prescription, medical_history |
| diagnostics | lab_report, imaging_report |
| clinical_research | clinical_trial_protocol, case_report_form |

Anything that scores below the thresholds in `config/ingestion.yaml` is classified as `unknown`.

## Chunk record (one line in `outputs/chunks/<doc_id>.jsonl`)

```json
{"chunk_id": "discharge_summary_003_1a2b3c4d::c0005", "doc_id": "discharge_summary_003_1a2b3c4d",
 "chunk_index": 5, "text": "...", "char_start": 3410, "char_end": 4202,
 "page_start": 1, "page_end": 2, "section": "Hospital Course",
 "document_type": "discharge_summary", "n_chars": 792, "n_words": 121}
```

`char_start/char_end` point into the document text, so every chunk, citation and answer can be
traced back to its page. RAG query citations now include `page_start` / `page_end`.

## New endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/documents/load-dataset` | Process everything in `data/dataset/` |
| GET | `/api/v1/documents/categories` | Category groups |
| POST | `/api/v1/documents/classify` | Classify pasted text (not stored); `mode` = rules / ml / hybrid |
| GET | `/api/v1/documents/{doc_id}/pages` | Cleaned text per page |
| GET | `/api/v1/documents/{doc_id}/chunks` | Chunks (`?page=2`, `offset`, `limit`) |
| POST | `/api/v1/documents/{doc_id}/rechunk` | New `chunk_size` / `chunk_overlap` / `unit` |
| GET | `/api/v1/documents?category_group=diagnostics` | Filter by group |

## Settings (`.env`)

`CNLP_CHUNK_SIZE=800`, `CNLP_CHUNK_OVERLAP=120`, `CNLP_CHUNK_UNIT=chars|words`,
`CNLP_CHUNK_RESPECT_SECTIONS=true`, `CNLP_CLASSIFIER_MODE=hybrid|rules|ml`, `CNLP_ML_WEIGHT=0.5`,
`CNLP_MAX_PDF_PAGES=500`, `CNLP_DEDUPLICATE_UPLOADS=true`.
Classification rules, category groups and cleaning options: `config/ingestion.yaml`.

## Milestone M3 check

```powershell
python -m backend.ingestion.evaluate    # docs/09_document_processing.md, docs/10_milestone_M3_signoff.md
python -m pytest -q                     # all tests
```

---

# Embedding and Vector Indexing (Week 5)

ChromaDB runs **embedded** (`PersistentClient`): no server, no Docker. Everything it stores is
files under `outputs/vector_store/` (a SQLite file plus HNSW index files), next to a plain
`index_manifest.json`.

## Run it

```powershell
pip install -r requirements.txt                      # adds sentence-transformers and chromadb
python -m backend.vectorstore.select_model           # compare models -> docs/11_embedding_model_selection.md
python -m backend.vectorstore.evaluate               # M4 checks -> docs/12_vector_indexing.md, docs/13_milestone_M4_signoff.md
uvicorn backend.api.main:app --reload
```

The first run downloads the embedding model (about 90 MB for the default) into `models/embeddings/`.
After that it works offline. If no model can be loaded, the API logs a warning and uses an offline
**hashing** embedder. That fallback is keyword-based, not semantic, and `/health/ready` reports it.

## Flow

```text
upload -> AG-1.1 extract + chunk -> AG-1.2 classify -> AG-2 sections/entities
       -> AG-3.1 Embedding and Indexing Agent (backend/agents/embedding_indexing_agent.py)
            Sentence Transformers -> vectors
            ChromaDB  <prefix>_chunks__<model>     vector + chunk text + doc id, pages, section, type, file
                      <prefix>_documents__<model>  vector of a document card + document metadata
search -> POST /api/v1/search   (embed query with the same model, cosine similarity, metadata filters)
query  -> POST /api/v1/query    (CNLP_RAG_ENGINE=semantic retrieves from ChromaDB, then AG-4 + AG-5)
```

The collection names include the model, so changing `CNLP_EMBEDDING_MODEL` never mixes vector spaces.
Run `POST /api/v1/index/rebuild` afterwards to fill the new collections.

| Module | What it does |
|---|---|
| `backend/vectorstore/embeddings.py` | Sentence Transformers embedder (HF id or local folder), hashing fallback, query/passage prefixes |
| `backend/vectorstore/chroma_store.py` | Persistent ChromaDB collections, upsert/delete/reset, filters, similarity scores |
| `backend/services/indexing_service.py` | Index, re-index (skips unchanged), rebuild, delete, stats, validation |
| `backend/services/search_service.py` | Semantic search over chunks or documents |
| `backend/implementations/semantic_rag_engine.py` | RAG engine using vector retrieval |
| `backend/vectorstore/select_model.py` / `evaluate.py` | Model comparison; M4 report |

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/search` | `query`, `top_k`, `scope` (chunks / documents), `doc_ids`, `document_types`, `category_group`, `page`, `min_score` |
| GET | `/api/v1/index/stats` | Model, dimensions, collections, counts, size on disk, documents not yet indexed |
| GET | `/api/v1/index/documents` | Documents in the index, with their metadata |
| POST | `/api/v1/index/documents/{doc_id}` | Index one document (`?force=true` to re-embed) |
| DELETE | `/api/v1/index/documents/{doc_id}` | Remove its vectors (the document is kept) |
| POST | `/api/v1/index/rebuild` | Index everything (`force`, `reset`) |
| POST | `/api/v1/index/validate` | Compare ChromaDB with the chunk files, then probe retrieval (self@1, excerpt Recall@k, MRR) |

Uploads are indexed automatically (`CNLP_AUTO_INDEX=true`). Re-chunking re-indexes the document,
and deleting a document removes its vectors.

## Choosing the model

Candidates are listed in `config/embeddings.yaml`: MiniLM (the default, fast on CPU), BGE-small,
E5-small (needs `query: ` / `passage: ` prefixes), and two PubMedBERT-based biomedical models.
`select_model` indexes the dataset with each one and ranks them on the gold Q&A. Put the winner
in `.env`:

```env
CNLP_EMBEDDING_MODEL=NeuML/pubmedbert-base-embeddings
```

---

# LangGraph Agent Orchestration (Week 6)

The five agents are connected as one **Clinical RAG graph** (`backend/graph/`). Uploads and
`/api/v1/query` run through it by default (`CNLP_ORCHESTRATOR=langgraph`). Set `direct` to go
back to the plain service calls from earlier weeks.

```mermaid
graph TD
    START([START]) -->|ingest| intake["intake (AG-1)"]
    START -->|query| retrieval["retrieval (AG-3)"]
    intake -->|ok| extraction["extraction (AG-2)"]
    intake -->|failed| validation["validation (AG-5)"]
    extraction -->|ok| retrieval
    extraction -->|failed| validation
    retrieval -->|validate / give_up| validation
    retrieval -->|answer| answer["answer (AG-4)"]
    retrieval -->|retry| retrieval
    answer --> validation
    validation -->|end| END([END])
    validation -->|start_query / retry_retrieval| retrieval
```

| Node | Agent | Ingest stage | Query stage |
|---|---|---|---|
| `intake` | AG-1 | PyMuPDF text, cleaning, chunking, classification | - |
| `extraction` | AG-2 | Sections, entities; writes document + chunk files | - |
| `retrieval` | AG-3 | Embed + index in ChromaDB (AG-3.1) | Semantic, keyword or hybrid search |
| `answer` | AG-4 | - | Best sentences in the retrieved chunks, then an extractive answer with citations |
| `validation` | AG-5 | Quality gate: text, chunks, class, sections, indexed | Grounding + evidence score; decides end / retry |

**Routing.** A failed intake or extraction step goes straight to validation, which marks the run
failed. If retrieval finds nothing, it retries itself. If validation flags an answer, it sends the
run back to retrieval. Retries use **hybrid** retrieval (semantic + keyword merged by reciprocal-rank
fusion) with twice as many passages, up to `CNLP_GRAPH_MAX_ATTEMPTS`. In `ingest_and_query` mode,
validation hands the new document over to the query workflow within the same run.

**Shared state.** `ClinicalRAGState` (TypedDict, `backend/graph/state.py`) holds the run's inputs,
working objects and results. Each node returns only the keys it changes. `route`, `trace`, `errors`
and `warnings` use `operator.add`, so every node appends to them without overwriting earlier entries.
Every run is saved as `outputs/graph_runs/<run_id>.json`.

## Endpoints

| Method | Path | Graph mode |
|---|---|---|
| POST | `/api/v1/graph/ingest` | ingest (one run per file, same checks as upload) |
| POST | `/api/v1/graph/query` | query: returns route, per-node trace, attempts, passages, answers |
| POST | `/api/v1/graph/ingest-and-query` | file + question in a single run |
| GET | `/api/v1/graph/structure` | nodes, edges, Mermaid diagram |
| GET | `/api/v1/graph/runs`, `/runs/{run_id}` | saved runs |
| POST | `/api/v1/documents/upload`, `/query` | through the graph; responses include `graph_run_id` and `graph_route` |

## Run and check

```powershell
pip install -r requirements.txt                 # adds langgraph
python -m backend.graph.evaluate                # M5 checks -> docs/15_milestone_M5_signoff.md
python -m backend.graph.evaluate --design       # only docs/14_clinical_rag_graph.md
```

The M5 report tests both paths end to end and makes sure every conditional edge is taken at least
once. It also compares the graph with the direct keyword and semantic engines on the gold Q&A, and
includes a calibration table for `CNLP_GRAPH_MIN_EVIDENCE` (the score below which an answer is
flagged for review).

---

# RAG Retrieval and LLM Integration (Weeks 7–8)

Answers are now written by **Llama 3.3 70B Instruct** (`meta-llama/llama-3.3-70b-instruct`) through
the **OpenRouter** API, using only the retrieved clinical chunks, and come back with document references.

## Set up

```powershell
copy .env.example .env      # then paste your key:  OPENROUTER_API_KEY=sk-or-...
pip install -r requirements.txt
uvicorn backend.api.main:app --reload
```

Call `POST /api/v1/rag/llm/test` to check the key, credits and model (it costs a few tokens).
Without a key the app still runs: answers come from the offline extractive answerer, and
`/health/ready` and `/rag/config` say so. The key is read from `.env` only. It is never logged,
returned by the API or written to the run files.

## Flow (inside the Clinical RAG graph)

```text
question
 -> retrieval  Clinical Retrieval Agent: embed question -> top-K semantic search in ChromaDB (CNLP_RAG_TOP_K)
 -> answer     Answer Generation and Validation Agent:
                 numbered sources [S1..Sn] (within CNLP_RAG_CONTEXT_CHAR_BUDGET) -> prompt (config/prompts.yaml)
                 -> OpenRouter chat/completions (Llama 3.3 70B) -> draft with [S#] tags
 -> validation citations exist | every number appears in the cited text | sentences supported by their sources
               | evidence relevance >= CNLP_GRAPH_MIN_EVIDENCE
                 invalid             -> regenerate once with the problems listed (validation -> answer)
                 still invalid       -> quoted (extractive) answer, LLM draft kept as rejected_answer, flagged
                 "not enough info" / weak evidence -> retry retrieval with hybrid search, then flag
 -> answer + references: doc id, file, page of the supporting sentence, section, quote
```

| Module | What it does |
|---|---|
| `backend/agents/clinical_retrieval_agent.py` | Question embedding, top-K semantic / keyword / hybrid retrieval with filters |
| `backend/agents/answer_generation_agent.py` | Prompt, LLM call, fallback, validation, references; cache + call log |
| `backend/llm/openrouter.py` | OpenRouter client: retries with backoff for 429/5xx/timeouts (honours Retry-After); no retry on 401/402/403/400 |
| `backend/llm/validation.py` | Citation, number and sentence-support checks |
| `backend/llm/prompts.py` + `config/prompts.yaml` | Versioned prompt templates and source formatting |
| `backend/llm/extractive.py` | Offline answerer (no key, fallback after errors) |
| `backend/llm/mock_openrouter.py` | Local stand-in for the OpenRouter API (tests, `--mock`) |

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/rag/ask` | Question -> LLM answer, references, validation report, LLM usage, route |
| POST | `/api/v1/rag/retrieve` | Top-K retrieval only (no LLM) |
| GET | `/api/v1/rag/config` | Active model, provider, prompt version, limits (never the key) |
| POST | `/api/v1/rag/llm/test` | One tiny completion to check the key |
| POST | `/api/v1/query`, `/api/v1/graph/query` | Same flow; LLM answers when `CNLP_ANSWER_MODE=llm` |

## Files (no database)

```text
outputs/llm_calls/<date>.jsonl   every LLM call: prompt, answer, model, tokens, latency (no key)
outputs/llm_cache/<hash>.json    identical prompts are answered from the cache (CNLP_LLM_CACHE)
outputs/graph_runs/<run>.json    route, validation report, references, rejected draft
```

## Milestone M6 check

```powershell
python -m backend.llm.evaluate             # real Llama 3.3 via OpenRouter (uses tokens: 66 questions)
python -m backend.llm.evaluate --limit 20  # cheaper
python -m backend.llm.evaluate --mock      # simulated OpenRouter, no key needed
```

Writes `docs/16_rag_llm.md` and `docs/17_milestone_M6_signoff.md`: accuracy, citation coverage,
unsupported-content rate (KPI-07), latency, tokens, cost, and the error-handling scenarios
(429, 401, hallucinated value, persistent hallucination).

Tip: `CNLP_GRAPH_RETRIEVAL=hybrid` adds keyword matching to the first search. On the sample
dataset this helped questions that name a section, such as "discharge medications".

---

# Evaluation, Cost Tracking and Monitoring (Week 9)

## Evaluation dataset (`data/evaluation/`)

| File | Content |
|---|---|
| `evaluation_set.json` | 48 documents with type labels, 180 entity labels (medications, lab values, dates, diagnoses, vital signs) and 186 questions (lookup, numeric, date, list, unanswerable), each with evidence text, page and section |
| `review_sheet.csv` | One row per label for manual verification |
| `README.md` | How labels were made and how to verify them |

Labels come from the values the generator wrote into each PDF, not from the pipeline being
evaluated. Each label's evidence was found in its PDF with PyMuPDF (`auto_checked`, with page).
**Manual verification:** open `review_sheet.csv`, check rows against the PDFs, set `status` to
`verified` or `rejected`, add your name, then run:

```powershell
python -m backend.evaluation.dataset import-review
python -m backend.evaluation.run --verified-only      # evaluate on verified labels only
```

## Run the evaluation suite

```powershell
python -m backend.evaluation.run --mock-llm     # offline, no cost
python -m backend.evaluation.run --limit 60     # real Llama 3.3 via OpenRouter, 60 questions
python -m backend.evaluation.run                # everything
```

It ingests every dataset PDF through the Clinical RAG graph in throw-away folders, then measures:

| Area | Metrics |
|---|---|
| Classification | accuracy, macro F1, per-class P/R/F1, confusion, untitled-document accuracy |
| Extraction | P/R/F1 per entity type, micro F1 (types the extractor supports / all labelled types), section recall |
| Retrieval | precision@1/3/k, recall@k, hit@k, MRR, nDCG for semantic and hybrid, in-document and corpus-wide |
| Answers | accuracy, list-item recall, token F1, answer relevance, abstention on unanswerable questions, groundedness, citation coverage / right document / right page, hallucination rate, review flags and flag precision |
| Tokens and cost | input/output tokens per call, cost (actual from OpenRouter or estimated from `config/pricing.yaml`) |
| Performance | seconds per document and per page, query latency p50/p90/p95, time per graph node, API latency per endpoint |

Results are logged to `outputs/evaluations/suite/<run_id>/` (`metrics.json`, per-item CSVs,
`report.md`) and appended to `outputs/evaluations/history.jsonl`. The latest run also writes
`docs/18_evaluation_report.md` and `docs/19_milestone_M7_signoff.md`, and fills in the KPI
scorecard from `config/kpis.yaml`.

## Monitoring (live API, read from files)

| Endpoint | Content |
|---|---|
| `GET /api/v1/monitoring/summary` | tokens, cost, processing time, latency, API error rates, last evaluation |
| `GET /api/v1/monitoring/tokens?group_by=day\|model\|provider\|run_id\|prompt_version` | token usage |
| `GET /api/v1/monitoring/costs?queries_per_day=500` | cost by day and model, monthly projection (low-high) |
| `GET /api/v1/monitoring/performance` | document processing and query latency, per node |
| `GET /api/v1/monitoring/requests` | API latency and errors per endpoint |
| `POST /api/v1/evaluation/suite`, `GET /evaluation/suite/runs[/{id}]`, `GET /evaluation/dataset` | evaluation from the API |

Sources: `outputs/llm_calls/*.jsonl` (every LLM call), `outputs/graph_runs/*.json` (every
ingestion and query, with per-node timing) and `outputs/metrics/requests-*.jsonl` (every API
request). Prices are in `config/pricing.yaml`; update them, since OpenRouter prices vary by
provider and over time.

## Outputs (all files)

```text
outputs/
├── phase1/
│   ├── validation_report.json        M1 checks: errors, warnings, counts
│   ├── traceability_matrix.csv       FR → use case → agent → KPI → document types
│   ├── project_schedule.json         dated weekly plan
│   └── kpi_scorecard_template.csv    reused by later phases to score KPIs
├── documents/<doc_id>.json           AG-1 + AG-2 output per document
├── answers/<doc_id>_<n>.json         AG-3/4/5 output per question, with citations
└── run.log
```

## Five-agent skeleton

Phase 1 includes a runnable baseline of every agent so the architecture is proven
before later phases swap in stronger components behind the same interface.

| Agent | Phase 1 baseline | Upgraded in |
|---|---|---|
| AG-1 Intake & Classification | file reader + keyword/section scoring | Phase 2 (scikit-learn), Phase 3 (LLM) |
| AG-2 Section & Entity Extraction | header sections + regex entities + negation | Phase 2 (spaCy/scispaCy/negspacy) |
| AG-3 Retrieval | sentence + section chunks, IDF overlap | Phase 3 (sentence-transformers + FAISS file index) |
| AG-4 Question Answering | extractive passages with citations | Phase 3 (grounded LLM prompt) |
| AG-5 Validation & Review | grounding + confidence → `review_required` | Phase 4 (LLM-as-judge) |

All agents share `DocumentState` (`backend/agents/contracts.py`), which maps
directly to the LangGraph state in Phase 4.

## Using the KPI evaluator in later phases

```python
from backend.core import load_project_config, FileStore
from backend.planning import evaluate_kpis, kpi_summary

cfg = load_project_config()
rows = evaluate_kpis(cfg, {"KPI-01": 0.99, "KPI-02": 0.87, "KPI-03": 0.81})
FileStore().save_csv(rows, "metrics", "kpi_scorecard_phase2.csv")
print(kpi_summary(rows))   # {'met': 2, 'not met': 1, 'not measured': 7}
```

Sample documents in `data/samples/` are synthetic and contain no real patient data.

---

# Testing and Optimization (Weeks 10–11)

Objective: verify that all project components work correctly together. Everything still runs on
files only (no database, no Docker, no security layer).

## One command for the whole milestone

```bash
python -m backend.testing.system_test --mock-llm            # offline, ~3 minutes
python -m backend.testing.system_test                       # evaluation + load test call the real OpenRouter
python -m backend.testing.system_test --mock-llm --tune     # also re-tune parameters (~10 minutes)
```

It runs the tests, the evaluation suite, the load test and (with `--tune`) the tuner, then writes:

| deliverable | file |
|---|---|
| Unit test results | `docs/20_unit_test_results.md` (+ JUnit XML in `outputs/test_results/<run>/`) |
| Integration test results | `docs/21_integration_test_results.md` |
| Evaluation report (before vs after fixes) | `docs/22_evaluation_report.md` |
| Optimization report | `docs/23_optimization_report.md` |
| Performance report (latency, throughput) | `docs/24_performance_report.md` |
| Defect resolution report + known limitations | `docs/25_defect_resolution_report.md` |
| Optimized configuration | `config/optimized.env` |
| Milestone M8 check | `docs/26_milestone_M8_signoff.md` |

## Tests

```bash
pytest                       # everything
pytest -m unit               # tests/unit         - individual agents and helpers
pytest -m integration        # tests/integration  - the API end to end
pytest -m regression         # tests/*.py         - suites from earlier stages
python -m backend.testing.run_tests                 # same groups + JUnit XML + reports 20/21
```

| file | what it checks |
|---|---|
| `tests/unit/test_agents.py` | every agent on its own: intake, extraction rules (medications vs lab values, two-word drugs, negation, diagnoses, vitals), chunking, classification, keyword retrieval, indexing, query expansion, answer agent and fallback, extractive answerer |
| `tests/unit/test_evaluation_dataset.py` | evaluation labels complete, retrieval metrics count each chunk once |
| `tests/unit/test_testing_tools.py` | tuner choice rules, percentiles, defect verification |
| `tests/integration/test_api_workflows.py` | upload → pages → chunks → search → answer → run file → monitoring; re-chunk; errors; restart |
| `tests/integration/test_document_types.py` | all 8 clinical document types end to end |
| `tests/integration/test_qa_scenarios.py` | lookup, numeric, abbreviations (BP), lists, unanswerable, type filter, corpus-wide |
| `tests/integration/test_source_references.py` | each reference's quote equals the document text at its offsets, page and chunk are right |
| `tests/integration/test_llm_failures.py` | missing / null usage, truncated and filtered answers, timeouts, 5xx, malformed JSON, 429, 401 |

No test calls the network: OpenRouter is simulated (`MockOpenRouter`) and the hashing embedder is used.

## Tuning (chunk size, overlap, retrieval parameters, review thresholds)

```bash
python -m backend.optimization.tune --mock-llm        # offline
python -m backend.optimization.tune                   # real Llama 3.3 (a few cents per trial)
python -m backend.optimization.tune --quick --mock-llm
```

Each trial is a full evaluation run in throw-away folders. Stages: chunking (size × overlap), retrieval
(`rag_top_k` × context budget × first strategy), validation thresholds (`graph_min_evidence` ×
`graph_min_term_coverage`). Results: `outputs/optimization/<run>/*.csv`, `config/optimized.env`,
`docs/23_optimization_report.md`. **`config/optimized.env` is not applied automatically**: copy its lines
into `.env`. Re-run the tuner with your real embedding model and OpenRouter key before adopting values.

## Latency and throughput

```bash
python -m backend.optimization.load_test                    # fake OpenRouter with 0.8 s delay
python -m backend.optimization.load_test --llm-delay 2      # slower LLM
python -m backend.optimization.load_test --real-llm         # real OpenRouter (costs)
```

Starts a real uvicorn server on a free port with temporary folders, uploads the dataset, then measures
`/search`, `/rag/ask` and `/query` at concurrency 1, 2, 4 and 8 (p50/p90/p95, throughput, errors).

## Defects and known limitations

`config/defects.yaml` is the defect register (id, severity, root cause, fix, tests that verify it).
The defect report marks each fix *verified* only when those tests passed in the same run.
New settings from the fixes:

| setting | default | meaning |
|---|---|---|
| `CNLP_GRAPH_MIN_TERM_COVERAGE` | 0.5 | cited evidence must cover this share of the question's terms |
| `CNLP_GRAPH_FLAG_ABSTENTIONS` | false | also flag correct "not in the documents" answers for review |

`config/abbreviations.yaml` maps clinical abbreviations (BP ↔ blood pressure …) used for query expansion
and answer checking; add your own.

## Milestone M8 check

`docs/26_milestone_M8_signoff.md` is READY FOR APPROVAL when unit, integration and regression tests pass,
the evaluation ran, every fixed defect is verified by a passing test, no critical/major defect is open,
known limitations are documented, `config/optimized.env` exists and the load test ran without errors.

---

# Deployment and Pilot Readiness (Week 12)

Objective: prepare the solution for a controlled pilot demonstration. Still files only - no database,
no Docker, no security layer (see `docs/32_future_enhancements.md`).

## Pilot in five commands (Windows)

```bat
scripts\setup.bat D:\ClinicalNLP\storage     :: .venv, packages, .env from config\pilot.env, classifier, model
notepad .env                                 :: add OPENROUTER_API_KEY=sk-or-...
.venv\Scripts\activate
python -m backend.deploy.pilot_readiness     :: all checks -> docs\33 report + docs\34 M9 sign-off
scripts\start.bat                            :: http://localhost:8000/demo
```

Linux/macOS: `scripts/setup.sh <storage>`, `scripts/start.sh`. Full instructions: `docs/27_deployment_guide.md`.

## What was added

| activity | how |
|---|---|
| Final application configuration | `config/pilot.env` (tuned values, pilot environment); `python -m backend.deploy.configure [--storage DIR] [--set K=V] [--show]` writes and validates `.env`, keeps the API key, backs up the old file; `GET /api/v1/system/config` shows effective settings (key hidden); version in `VERSION` |
| Deployment packaging | `python -m backend.deploy.package` -> `dist/clinical_nlp_<version>.zip` with `PACKAGE_MANIFEST.json` (SHA-256 per file, tested package versions); never contains `.env` or data; `--verify <zip>`; `scripts/setup`, `start`, `backup` (.bat and .sh) |
| Persistent document and vector storage | `CNLP_STORAGE_DIR` puts uploads, outputs, ChromaDB vectors, models and backups in one folder outside the code; atomic file writes; storage lock (one server per storage); `python -m backend.deploy.storage status / verify / repair / backup / restore / list-backups`; `GET /api/v1/system/storage?verify=true` |
| Environment configuration | `.env.example` (new storage settings), `python -m backend.deploy.preflight [--load-model] [--online]` checks Python, packages, config, folders, disk, port, model, OpenRouter key; `python -m backend.deploy.serve` runs it before starting |
| Final end-to-end tests | `tests/e2e/` starts a real uvicorn server with `config/pilot.env`: ingest all types, demo scenarios, gold answers, storage lock, restart persistence, backup -> wipe -> restore, monitoring (`pytest -m e2e`) |
| API documentation | `python -m backend.deploy.api_docs` -> `docs/28_api_documentation.md` (every endpoint, schemas, curl/PowerShell/Python, recorded examples) + `docs/openapi.json` |
| Technical documentation | `python -m backend.deploy.tech_docs` -> `docs/29_technical_documentation.md` (architecture, agents, graph, module map, storage formats, full settings reference, operations, testing) |
| Project demonstration | demo page `http://localhost:8000/demo`; scenarios in `config/demo.yaml`; `python -m backend.deploy.demo --url http://localhost:8000` -> `docs/30_demo_script.md` (run-sheet + transcript) |
| Evaluation and KPI results | `python -m backend.deploy.presentation` -> `docs/presentation/Clinical_NLP_Final_Presentation.pptx` (13 slides, native charts, speaker notes) + `docs/31_final_presentation.md`, built from the result files |
| Future enhancements | `config/roadmap.yaml` -> `docs/32_future_enhancements.md` |
| Pilot readiness | `python -m backend.deploy.pilot_readiness [--mock-llm] [--skip-tests]` -> `docs/33_pilot_readiness_report.md`, `docs/34_milestone_M9_signoff.md` (GO / GO with conditions / NO-GO) |

## New API endpoints

| endpoint | what |
|---|---|
| `GET /api/v1/system/info` | version, environment, models, storage counts, latest KPI results |
| `GET /api/v1/system/config` | effective configuration, API key hidden |
| `GET /api/v1/system/storage?verify=true` | storage folders, sizes, document/chunk/vector consistency |
| `GET /demo`, `GET /demo/scenarios` | demonstration page and its scenarios |

## New settings

| setting | default | meaning |
|---|---|---|
| `CNLP_STORAGE_DIR` | (not set) | one folder for uploads, outputs, vector store, models, backups |
| `CNLP_BACKUP_DIR` | `<storage>/backups` | where backups are written |
| `CNLP_STORAGE_LOCK` | `true` | refuse a second server on the same storage |
| `CNLP_ENVIRONMENT` | `local` | `pilot` in `config/pilot.env` |
