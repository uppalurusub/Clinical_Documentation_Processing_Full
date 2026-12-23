# API documentation

**Clinical NLP API** version 1.0.0 - REST/JSON over HTTP, no authentication (controlled pilot on a trusted machine or network). Base URL: `http://localhost:8000`.

* Interactive docs (try requests in the browser): `http://localhost:8000/docs` (Swagger UI), `/redoc`.
* Machine-readable spec: `docs/openapi.json` (import into Postman, Insomnia or code generators).
* Demo page: `http://localhost:8000/demo`.

## Conventions

* All business endpoints are under `/api/v1`. Health checks are at `/health` and `/health/ready`.
* Errors have one shape: `{"error": "<code>", "detail": ..., "path": "..."}` with HTTP 404 (not found), 409 (conflict, e.g. document not indexed), 413 (file too large), 415 (file type), 422 (invalid request), 502 (LLM provider error when no fallback), 503 (not ready).
* Every response carries `X-Process-Time-ms`; every request is logged to `<storage>/outputs/metrics/requests-<date>.jsonl`.
* Answers (`/rag/ask`) always include `references` (file, page, section, exact quote and character offsets) and `review_required` with a `review_reason`.

## Quick start

Upload a document and ask a question:

```bash
curl -F "files=@lab_report.pdf" http://localhost:8000/api/v1/documents/upload
curl -X POST http://localhost:8000/api/v1/rag/ask -H "Content-Type: application/json" \
     -d '{"question": "What is the Creatinine result?"}'
```

Windows PowerShell:

```powershell
curl.exe -F "files=@lab_report.pdf" http://localhost:8000/api/v1/documents/upload
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/rag/ask `
  -ContentType 'application/json' -Body '{"question": "What is the Creatinine result?"}'
```

Python:

```python
import httpx
api = httpx.Client(base_url="http://localhost:8000/api/v1", timeout=120)
with open("lab_report.pdf", "rb") as f:
    doc = api.post("/documents/upload", files={"files": ("lab_report.pdf", f, "application/pdf")}).json()
doc_id = doc["results"][0]["document"]["doc_id"]
a = api.post("/rag/ask", json={"question": "What is the Creatinine result?", "doc_ids": [doc_id]}).json()
print(a["answer"], a["review_required"], [(r["file_name"], r["page_start"]) for r in a["references"]])
```

## Endpoints

### Health

Liveness and readiness checks.

| method | path | summary | request | response |
|---|---|---|---|---|
| GET | `/health` | Liveness check |  | 200 HealthResponse |
| GET | `/health/ready` | Readiness check |  | 200 ReadinessResponse |

### Documents

Upload, list, inspect and delete documents.

| method | path | summary | request | response |
|---|---|---|---|---|
| POST | `/api/v1/documents/upload` | Upload one or more clinical documents | multipart files | 201 UploadResponse |
| POST | `/api/v1/documents/load-samples` | Load the synthetic sample documents |  | 201 UploadResponse |
| POST | `/api/v1/documents/load-dataset` | Load the sample clinical document dataset |  | 201 UploadResponse |
| GET | `/api/v1/documents` | List processed documents | `document_type`, `category_group` | 200 DocumentListResponse |
| GET | `/api/v1/documents/types` | Supported document types |  | 200 list[DocumentTypeOut] |
| GET | `/api/v1/documents/categories` | Document category groups |  | 200 list[CategoryGroupOut] |
| POST | `/api/v1/documents/classify` | Classify raw text (not stored) | JSON `ClassifyRequest` | 200 ClassificationOut |
| GET | `/api/v1/documents/{doc_id}/pages` | Cleaned text per page | `doc_id`*, `include_text` | 200 PagesResponse |
| GET | `/api/v1/documents/{doc_id}/chunks` | Chunks with document id and page references | `doc_id`*, `offset`, `limit`, `page` | 200 ChunksResponse |
| POST | `/api/v1/documents/{doc_id}/rechunk` | Re-chunk a document with a different size or overlap | `doc_id`*; JSON `RechunkRequest` | 200 RechunkResponse |
| GET | `/api/v1/documents/{doc_id}` | Get a processed document | `doc_id`*, `include_text` | 200 DocumentDetail |
| DELETE | `/api/v1/documents/{doc_id}` | Delete a document and its files | `doc_id`* | 200 DeleteResponse |

### RAG Query

Question answering with citations.

| method | path | summary | request | response |
|---|---|---|---|---|
| POST | `/api/v1/query` | Ask a question over processed documents | JSON `QueryRequest` | 200 QueryResponse |

### Semantic Search

Nearest-neighbour search over the ChromaDB index.

| method | path | summary | request | response |
|---|---|---|---|---|
| POST | `/api/v1/search` | Semantic search over indexed chunks or documents | JSON `SearchRequest` | 200 SearchResponse |

### Vector Index

Embedding, indexing, statistics and validation.

| method | path | summary | request | response |
|---|---|---|---|---|
| GET | `/api/v1/index/stats` | Embedding model and ChromaDB statistics |  | 200 IndexStats |
| GET | `/api/v1/index/documents` | Documents in the vector index |  | 200 list[IndexedDocument] |
| POST | `/api/v1/index/documents/{doc_id}` | Embed and index one document | `doc_id`*, `force` | 200 IndexResult |
| DELETE | `/api/v1/index/documents/{doc_id}` | Remove a document's vectors (the document itself is kept) | `doc_id`* | 200 object |
| POST | `/api/v1/index/rebuild` | Index every processed document | JSON `RebuildRequest` | 200 RebuildResponse |
| POST | `/api/v1/index/validate` | Check every indexed chunk is stored correctly and can be retrieved | JSON `ValidationRequest` | 200 IndexValidationReport |

### Clinical RAG Graph

LangGraph orchestration of the five agents.

| method | path | summary | request | response |
|---|---|---|---|---|
| GET | `/api/v1/graph/structure` | Nodes, edges and Mermaid diagram |  | 200 GraphStructure |
| POST | `/api/v1/graph/query` | Run the query workflow | JSON `GraphQueryRequest` | 200 GraphRunResponse |
| POST | `/api/v1/graph/ingest` | Run the ingestion workflow for uploaded files | multipart files | 201 GraphIngestResponse |
| POST | `/api/v1/graph/ingest-and-query` | Ingest one file and answer a question about it in a single graph run | multipart files | 201 GraphRunResponse |
| GET | `/api/v1/graph/runs` | Saved graph runs (newest first) | `limit` | 200 list[GraphRunSummary] |
| GET | `/api/v1/graph/runs/{run_id}` | One saved graph run | `run_id`* | 200 GraphRunResponse |

### RAG + LLM

Answers from Llama 3.3 70B (OpenRouter) with document references.

| method | path | summary | request | response |
|---|---|---|---|---|
| POST | `/api/v1/rag/ask` | Answer a question with Llama 3.3 70B and cite the documents | JSON `AskRequest` | 200 AskResponse |
| POST | `/api/v1/rag/retrieve` | Top-K semantic retrieval only (no LLM) | JSON `RetrieveRequest` | 200 RetrieveResponse |
| GET | `/api/v1/rag/config` | Active LLM, prompt and retrieval settings (the API key is never returned) |  | 200 object |
| POST | `/api/v1/rag/llm/test` | Send one tiny prompt to check the OpenRouter key |  | 200 LLMTestResponse |

### Monitoring

Token usage, LLM cost, processing time, latency, API metrics.

| method | path | summary | request | response |
|---|---|---|---|---|
| GET | `/api/v1/monitoring/summary` | One-page operational summary | `days` | 200 object |
| GET | `/api/v1/monitoring/tokens` | Input/output token usage from outputs/llm_calls/*.jsonl | `group_by`, `days` | 200 object |
| GET | `/api/v1/monitoring/costs` | LLM cost (actual when OpenRouter returns it, otherwise estimated) and projection | `queries_per_day`, `days` | 200 object |
| GET | `/api/v1/monitoring/performance` | Document processing time and query latency (from graph run files) | `limit` | 200 object |
| GET | `/api/v1/monitoring/requests` | API latency and error rates per endpoint (outputs/metrics/) |  | 200 object |

### Evaluation

KPI scorecards and QA evaluation runs.

| method | path | summary | request | response |
|---|---|---|---|---|
| GET | `/api/v1/evaluation/kpis` | KPI definitions and targets |  | 200 list[KPIDefinition] |
| POST | `/api/v1/evaluation/score` | Score measured KPI values against targets | JSON `ScoreRequest` | 201 EvaluationRun |
| POST | `/api/v1/evaluation/qa` | Run a gold question set through the RAG query API | JSON `QAEvaluationRequest` | 201 EvaluationRun |
| GET | `/api/v1/evaluation/runs` | List saved evaluation runs |  | 200 EvaluationRunList |
| GET | `/api/v1/evaluation/runs/{run_id}` | Get one evaluation run | `run_id`* | 200 EvaluationRun |
| GET | `/api/v1/evaluation/dataset` | Evaluation dataset summary (data/evaluation/) |  | 200 object |
| POST | `/api/v1/evaluation/suite` | Run the full evaluation suite (classification, extraction, retrieval, answers, tokens, cost, timing) | JSON `SuiteRequest` | 201 object |
| GET | `/api/v1/evaluation/suite/runs` | Evaluation history (outputs/evaluations/history.jsonl) | `limit` | 200 list[object] |
| GET | `/api/v1/evaluation/suite/runs/{run_id}` | Full metrics of one evaluation run | `run_id`* | 200 object |

### System

Version, effective configuration (no secrets) and storage health.

| method | path | summary | request | response |
|---|---|---|---|---|
| GET | `/api/v1/system/info` | Version, models, storage summary and latest KPI results |  | 200 object |
| GET | `/api/v1/system/config` | Effective configuration (API key hidden) |  | 200 object |
| GET | `/api/v1/system/storage` | Storage folders, sizes, counts; ?verify=true cross-checks documents and vectors | `verify` | 200 object |
| GET | `/demo/scenarios` | Demonstration scenarios (config/demo.yaml) |  | 200 object |

`*` = required parameter.

## Request and response schemas

#### AgentStep

| field | type | required | description |
|---|---|---|---|
| `agent` | string | yes |  |
| `name` | string | yes |  |
| `seconds` | number | yes |  |
| `notes` | string | yes |  |

#### AskRequest

| field | type | required | description |
|---|---|---|---|
| `question` | string | yes |  |
| `doc_ids` | list[string] / null |  |  |
| `document_types` | list[string] / null |  |  |
| `category_group` | string / null |  |  |
| `top_k` | integer / null |  | Chunks in the prompt (default CNLP_RAG_TOP_K) |

#### AskResponse

| field | type | required | description |
|---|---|---|---|
| `run_id` | string | yes |  |
| `question` | string | yes |  |
| `answer` | string | yes |  |
| `status` | string | yes | completed / needs_review / failed |
| `review_required` | boolean | yes |  |
| `review_reason` | string | yes |  |
| `confidence` | number | yes |  |
| `evidence_relevance` | number / null |  | Question vs cited evidence, 0-1 |
| `references` | array | yes |  |
| `validation` | object / null |  |  |
| `llm` | object / null |  | provider, model, usage, latency, cached |
| `retrieval_strategy` | string / null |  |  |
| `retrieval_attempts` | integer |  |  |
| `generations` | integer |  |  |
| `route` | array | yes |  |
| `warnings` | array |  |  |
| `rejected_answer` | string / null |  | LLM draft rejected by validation (audit) |
| `seconds` | number | yes |  |

#### CategoryGroupOut

| field | type | required | description |
|---|---|---|---|
| `id` | string | yes |  |
| `name` | string | yes |  |
| `description` | string | yes |  |
| `document_types` | array | yes |  |

#### ChunkOut

| field | type | required | description |
|---|---|---|---|
| `chunk_id` | string | yes |  |
| `doc_id` | string | yes |  |
| `chunk_index` | integer | yes |  |
| `text` | string | yes |  |
| `char_start` | integer | yes |  |
| `char_end` | integer | yes |  |
| `page_start` | integer | yes |  |
| `page_end` | integer | yes |  |
| `section` | string | yes |  |
| `document_type` | string | yes |  |
| `n_chars` | integer | yes |  |
| `n_words` | integer | yes |  |

#### ChunksResponse

| field | type | required | description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `total` | integer | yes |  |
| `offset` | integer | yes |  |
| `limit` | integer | yes |  |
| `chunking` | object | yes |  |
| `chunks` | array | yes |  |

#### Citation

| field | type | required | description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `section` | string | yes |  |
| `start` | integer | yes | Character offset in the normalised document text |
| `end` | integer | yes |  |
| `quote` | string | yes |  |
| `page_start` | integer / null |  | 1-based page where the quote starts |
| `page_end` | integer / null |  |  |

#### ClassificationAlternative

| field | type | required | description |
|---|---|---|---|
| `document_type` | string | yes |  |
| `confidence` | number | yes |  |

#### ClassificationOut

| field | type | required | description |
|---|---|---|---|
| `document_type` | string | yes |  |
| `confidence` | number | yes |  |
| `category_group` | string / null |  |  |
| `method` | string | yes |  |
| `scores` | object | yes |  |
| `evidence` | array | yes |  |
| `alternatives` | array |  |  |

#### ClassifyRequest

| field | type | required | description |
|---|---|---|---|
| `text` | string | yes | Raw document text to classify (not stored) |
| `mode` | string / null |  | Override CNLP_CLASSIFIER_MODE |

#### DeleteResponse

| field | type | required | description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `deleted` | boolean | yes |  |

#### DocumentAnswer

| field | type | required | description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `document_type` | string | yes |  |
| `answer` | string | yes |  |
| `citations` | array | yes |  |
| `confidence` | number | yes |  |
| `review_required` | boolean | yes |  |
| `review_reason` | string | yes |  |
| `retrieval_score` | number | yes |  |
| `passages` | array |  |  |
| `trace` | list[AgentStep] / null |  |  |

#### DocumentDetail

| field | type | required | description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `file_name` | string | yes |  |
| `document_type` | string | yes |  |
| `type_confidence` | number | yes |  |
| `num_sections` | integer | yes |  |
| `num_entities` | integer | yes |  |
| `num_characters` | integer | yes |  |
| `uploaded_at` | string / null |  |  |
| `status` | string |  |  |
| `errors` | array |  |  |
| `num_pages` | integer |  |  |
| `num_chunks` | integer |  |  |
| `category_group` | string / null |  |  |
| `extraction_method` | string / null |  |  |
| `checksum` | string / null |  | SHA-256 of the uploaded file |
| `indexed` | boolean |  | Embedded and stored in the vector index |
| `sections` | array | yes |  |
| `entities` | array | yes |  |
| `classification` | ClassificationOut / null |  |  |
| `metadata` | object |  |  |
| `trace` | array |  |  |
| `text` | string / null |  | Included when include_text=true |

#### DocumentListResponse

| field | type | required | description |
|---|---|---|---|
| `total` | integer | yes |  |
| `documents` | array | yes |  |

#### DocumentSummary

| field | type | required | description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `file_name` | string | yes |  |
| `document_type` | string | yes |  |
| `type_confidence` | number | yes |  |
| `num_sections` | integer | yes |  |
| `num_entities` | integer | yes |  |
| `num_characters` | integer | yes |  |
| `uploaded_at` | string / null |  |  |
| `status` | string |  |  |
| `errors` | array |  |  |
| `num_pages` | integer |  |  |
| `num_chunks` | integer |  |  |
| `category_group` | string / null |  |  |
| `extraction_method` | string / null |  |  |
| `checksum` | string / null |  | SHA-256 of the uploaded file |
| `indexed` | boolean |  | Embedded and stored in the vector index |

#### DocumentTypeOut

| field | type | required | description |
|---|---|---|---|
| `id` | string | yes |  |
| `name` | string | yes |  |
| `priority` | string | yes |  |
| `description` | string | yes |  |
| `typical_sections` | array | yes |  |
| `key_entities` | array | yes |  |

#### EntityOut

| field | type | required | description |
|---|---|---|---|
| `text` | string | yes |  |
| `label` | string | yes |  |
| `start` | integer | yes |  |
| `end` | integer | yes |  |
| `negated` | boolean |  |  |

#### ErrorResponse

| field | type | required | description |
|---|---|---|---|
| `error` | string | yes |  |
| `detail` |  |  |  |
| `path` | string / null |  |  |

#### EvaluationRun

| field | type | required | description |
|---|---|---|---|
| `run_id` | string | yes |  |
| `run_name` | string | yes |  |
| `kind` | string | yes |  |
| `created_at` | string | yes |  |
| `evaluator` | string | yes |  |
| `metrics` | object | yes |  |
| `scorecard` | array | yes |  |
| `summary` | object | yes |  |
| `items` | array |  |  |

#### EvaluationRunList

| field | type | required | description |
|---|---|---|---|
| `total` | integer | yes |  |
| `runs` | array | yes |  |

#### EvaluationRunSummary

| field | type | required | description |
|---|---|---|---|
| `run_id` | string | yes |  |
| `run_name` | string | yes |  |
| `kind` | string | yes |  |
| `created_at` | string | yes |  |
| `summary` | object | yes |  |

#### GraphAnswer

| field | type | required | description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `document_type` | string | yes |  |
| `answer` | string | yes |  |
| `citations` | array | yes |  |
| `confidence` | number | yes |  |
| `review_required` | boolean | yes |  |
| `review_reason` | string | yes |  |
| `retrieval_score` | number | yes |  |

#### GraphIngestResponse

| field | type | required | description |
|---|---|---|---|
| `received` | integer | yes |  |
| `runs` | array | yes |  |

#### GraphPassage

| field | type | required | description |
|---|---|---|---|
| `chunk_id` | string | yes |  |
| `doc_id` | string | yes |  |
| `text` | string | yes |  |
| `section` | string |  |  |
| `score` | number | yes |  |
| `source` | string | yes | semantic / keyword / hybrid |
| `file_name` | string / null |  |  |
| `document_type` | string |  |  |
| `page_start` | integer / null |  |  |
| `page_end` | integer / null |  |  |

#### GraphQueryRequest

| field | type | required | description |
|---|---|---|---|
| `question` | string | yes |  |
| `doc_ids` | list[string] / null |  |  |
| `document_types` | list[string] / null |  |  |
| `category_group` | string / null |  |  |
| `top_k` | integer / null |  |  |
| `max_documents` | integer / null |  |  |

#### GraphRunResponse

| field | type | required | description |
|---|---|---|---|
| `run_id` | string | yes |  |
| `mode` | string | yes |  |
| `status` | string | yes | completed / needs_review / failed |
| `route` | array | yes | Nodes visited, in order, with their stage |
| `trace` | array | yes |  |
| `seconds` | number | yes |  |
| `errors` | array |  |  |
| `warnings` | array |  |  |
| `doc_id` | string / null |  |  |
| `file_name` | string / null |  |  |
| `document_type` | string / null |  |  |
| `type_confidence` | number / null |  |  |
| `category_group` | string / null |  |  |
| `num_pages` | integer / null |  |  |
| `num_chunks` | integer / null |  |  |
| `num_entities` | integer / null |  |  |
| `indexed` | boolean / null |  |  |
| `ingest_checks` | object / null |  |  |
| `question` | string / null |  |  |
| `retrieval_strategy` | string / null |  |  |
| `attempts` | integer |  |  |
| `answer` | string / null |  |  |
| `best_doc_id` | string / null |  |  |
| `citations` | array |  |  |
| `confidence` | number / null |  |  |
| `review_required` | boolean / null |  |  |
| `review_reason` | string / null |  |  |
| `answers` | array |  |  |
| `retrieved` | array |  |  |
| `references` | array |  |  |
| `llm` | object / null |  |  |
| `validation_report` | object / null |  |  |
| `rejected_answer` | string / null |  |  |

#### GraphRunSummary

| field | type | required | description |
|---|---|---|---|
| `run_id` | string | yes |  |
| `mode` | string / null |  |  |
| `status` | string / null |  |  |
| `started_at` | string / null |  |  |
| `finished_at` | string / null |  |  |
| `doc_id` | string / null |  |  |
| `file_name` | string / null |  |  |
| `question` | string / null |  |  |
| `best_doc_id` | string / null |  |  |
| `attempts` | integer / null |  |  |
| `seconds` | number / null |  |  |
| `route` | array |  |  |

#### GraphStep

| field | type | required | description |
|---|---|---|---|
| `node` | string | yes |  |
| `agent` | string | yes |  |
| `stage` | string / null |  |  |
| `seconds` | number | yes |  |
| `notes` | string | yes |  |

#### GraphStructure

| field | type | required | description |
|---|---|---|---|
| `nodes` | array | yes |  |
| `edges` | array | yes |  |
| `mermaid` | string | yes |  |
| `settings` | object | yes |  |

#### HealthResponse

| field | type | required | description |
|---|---|---|---|
| `status` | string |  |  |
| `app_name` | string | yes |  |
| `version` | string | yes |  |
| `environment` | string | yes |  |
| `timestamp` | string | yes |  |
| `uptime_seconds` | number | yes |  |

#### IndexResult

| field | type | required | description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `status` | string | yes |  |
| `vectors` | integer | yes |  |
| `seconds` | number | yes |  |
| `reason` | string / null |  |  |

#### IndexStats

| field | type | required | description |
|---|---|---|---|
| `embedding` | object | yes |  |
| `store` | object | yes |  |
| `documents_in_repository` | integer | yes |  |
| `documents_indexed` | integer | yes |  |
| `documents_not_indexed` | array | yes |  |

#### IndexValidationReport

| field | type | required | description |
|---|---|---|---|
| `passed` | boolean | yes |  |
| `validated_at` | string | yes |  |
| `embedding_model` | string | yes |  |
| `provider` | string | yes |  |
| `documents_checked` | integer | yes |  |
| `documents_not_indexed` | array | yes |  |
| `chunks_expected` | integer | yes |  |
| `chunks_in_store` | integer | yes |  |
| `missing_chunks` | integer | yes |  |
| `unexpected_chunks` | integer | yes |  |
| `text_mismatches` | integer | yes |  |
| `metadata_mismatches` | integer | yes |  |
| `probes` | integer | yes |  |
| `exact_self_retrieval_at_1` | number / null | yes |  |
| `probes_with_identical_vectors` | integer |  |  |
| `excerpt_probes` | integer | yes |  |
| `excerpt_mrr` | number / null | yes |  |
| `k` | integer | yes |  |
| `seconds` | number | yes |  |

#### IndexedDocument

| field | type | required | description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `file_name` | string / null |  |  |
| `document_type` | string / null |  |  |
| `category_group` | string / null |  |  |
| `num_pages` | integer / null |  |  |
| `num_chunks` | integer / null |  |  |
| `embedding_model` | string / null |  |  |
| `indexed_at` | string / null |  |  |

#### KPIDefinition

| field | type | required | description |
|---|---|---|---|
| `id` | string | yes |  |
| `name` | string | yes |  |
| `formula` | string | yes |  |
| `target` | number | yes |  |
| `direction` | string | yes |  |
| `unit` | string | yes |  |
| `measured_from` | string | yes |  |

#### KPIScore

| field | type | required | description |
|---|---|---|---|
| `kpi_id` | string | yes |  |
| `name` | string | yes |  |
| `target` | number | yes |  |
| `direction` | string | yes |  |
| `unit` | string | yes |  |
| `measured` | number / null |  |  |
| `status` | string | yes |  |

#### LLMTestResponse

| field | type | required | description |
|---|---|---|---|
| `ok` | boolean | yes |  |
| `provider` | string | yes |  |
| `model` | string | yes |  |
| `reply` | string / null |  |  |
| `latency_seconds` | number | yes |  |
| `usage` | object |  |  |
| `error` | object / null |  |  |

#### PageOut

| field | type | required | description |
|---|---|---|---|
| `page_number` | integer | yes |  |
| `char_start` | integer | yes |  |
| `char_end` | integer | yes |  |
| `n_chars` | integer | yes |  |
| `has_text_layer` | boolean | yes |  |
| `text` | string / null |  |  |

#### PagesResponse

| field | type | required | description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `num_pages` | integer | yes |  |
| `pages` | array | yes |  |

#### QAEvaluationRequest

| field | type | required | description |
|---|---|---|---|
| `run_name` | string |  |  |
| `items` | array | yes |  |

#### QAItem

| field | type | required | description |
|---|---|---|---|
| `question` | string | yes |  |
| `expected_answer` | string | yes | Text that a correct answer must contain (case-insensitive) |
| `doc_id` | string / null |  | Restrict this question to one document |

#### QAItemResult

| field | type | required | description |
|---|---|---|---|
| `question` | string | yes |  |
| `expected_answer` | string | yes |  |
| `answer` | string | yes |  |
| `best_doc_id` | string / null | yes |  |
| `correct` | boolean | yes |  |
| `has_citation` | boolean | yes |  |
| `review_required` | boolean | yes |  |
| `seconds` | number | yes |  |

#### QueryRequest

| field | type | required | description |
|---|---|---|---|
| `question` | string | yes |  |
| `doc_ids` | list[string] / null |  | Limit the search to these documents. Omit to search all documents. |
| `document_types` | list[string] / null |  | Limit the search to these document types, e.g. ['lab_report']. |
| `top_k` | integer / null |  | Passages retrieved per document |
| `max_documents` | integer / null |  | Documents returned |
| `include_trace` | boolean |  | Return per-agent timings |

#### QueryResponse

| field | type | required | description |
|---|---|---|---|
| `query_id` | string | yes |  |
| `question` | string | yes |  |
| `answer` | string | yes | Best answer across the searched documents |
| `best_doc_id` | string / null |  |  |
| `review_required` | boolean | yes |  |
| `documents_searched` | integer | yes |  |
| `results` | array | yes |  |
| `elapsed_seconds` | number | yes |  |
| `engine` | string | yes |  |
| `graph_run_id` | string / null |  |  |
| `graph_route` | array |  |  |
| `retrieval_attempts` | integer |  |  |

#### ReadinessCheck

| field | type | required | description |
|---|---|---|---|
| `name` | string | yes |  |
| `ok` | boolean | yes |  |
| `detail` | string |  |  |

#### ReadinessResponse

| field | type | required | description |
|---|---|---|---|
| `status` | string | yes |  |
| `checks` | array | yes |  |
| `documents_indexed` | integer | yes | Documents available for querying |

#### RebuildRequest

| field | type | required | description |
|---|---|---|---|
| `force` | boolean |  | Re-embed even unchanged documents |
| `reset` | boolean |  | Drop the current model's collections first |

#### RebuildResponse

| field | type | required | description |
|---|---|---|---|
| `total` | integer | yes |  |
| `indexed` | integer | yes |  |
| `skipped` | integer | yes |  |
| `failed` | integer | yes |  |
| `seconds` | number | yes |  |
| `results` | array | yes |  |

#### RechunkRequest

| field | type | required | description |
|---|---|---|---|
| `chunk_size` | integer / null |  |  |
| `chunk_overlap` | integer / null |  |  |
| `unit` | string / null |  |  |
| `respect_sections` | boolean / null |  |  |

#### RechunkResponse

| field | type | required | description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `chunking` | object | yes |  |
| `num_chunks` | integer | yes |  |
| `avg_size` | number | yes |  |
| `min_size` | integer | yes |  |
| `max_size` | integer | yes |  |
| `preview` | array | yes |  |

#### Reference

| field | type | required | description |
|---|---|---|---|
| `id` | string | yes |  |
| `doc_id` | string | yes |  |
| `file_name` | string / null |  |  |
| `document_type` | string / null |  |  |
| `section` | string / null |  |  |
| `page_start` | integer / null |  |  |
| `page_end` | integer / null |  |  |
| `chunk_id` | string | yes |  |
| `score` | number | yes |  |
| `char_start` | integer | yes | Offset of the supporting sentence in the document text |
| `char_end` | integer | yes |  |
| `quote` | string | yes | The sentence in the chunk that supports the answer |
| `chunk_pages` | string / null |  | Pages covered by the whole retrieved chunk |
| `evidence_heading` | string / null |  | Heading the supporting sentence sits under |
| `cited` | boolean | yes | True if the answer cites this source |

#### RetrieveRequest

| field | type | required | description |
|---|---|---|---|
| `question` | string | yes |  |
| `top_k` | integer |  |  |
| `strategy` | string |  |  |
| `doc_ids` | list[string] / null |  |  |
| `document_types` | list[string] / null |  |  |
| `category_group` | string / null |  |  |
| `page` | integer / null |  |  |
| `min_score` | number |  |  |

#### RetrieveResponse

| field | type | required | description |
|---|---|---|---|
| `question` | string | yes |  |
| `strategy` | string | yes |  |
| `k` | integer | yes |  |
| `embedding_model` | string | yes |  |
| `query_embedding_dim` | integer | yes |  |
| `took_ms` | number | yes |  |
| `warnings` | array |  |  |
| `passages` | array | yes |  |

#### RetrievedPassage

| field | type | required | description |
|---|---|---|---|
| `chunk_id` | string | yes |  |
| `section` | string | yes |  |
| `text` | string | yes |  |
| `score` | number | yes |  |

#### ScoreRequest

| field | type | required | description |
|---|---|---|---|
| `run_name` | string |  |  |
| `metrics` | object | yes | Measured values keyed by KPI id |

#### SearchHitOut

| field | type | required | description |
|---|---|---|---|
| `rank` | integer | yes |  |
| `score` | number | yes | Similarity, higher is better (cosine: 1 - distance) |
| `id` | string | yes |  |
| `doc_id` | string | yes |  |
| `text` | string | yes |  |
| `file_name` | string / null |  |  |
| `document_type` | string / null |  |  |
| `category_group` | string / null |  |  |
| `section` | string / null |  |  |
| `chunk_index` | integer / null |  |  |
| `page_start` | integer / null |  |  |
| `page_end` | integer / null |  |  |

#### SearchRequest

| field | type | required | description |
|---|---|---|---|
| `query` | string | yes |  |
| `top_k` | integer / null |  | Defaults to CNLP_SEARCH_TOP_K |
| `scope` | string |  | Search chunks or whole-document cards |
| `doc_ids` | list[string] / null |  |  |
| `document_types` | list[string] / null |  |  |
| `category_group` | string / null |  |  |
| `page` | integer / null |  | Only chunks that touch this page |
| `min_score` | number / null |  | Drop hits below this similarity |

#### SearchResponse

| field | type | required | description |
|---|---|---|---|
| `query` | string | yes |  |
| `scope` | string | yes |  |
| `embedding_model` | string | yes |  |
| `provider` | string | yes |  |
| `total` | integer | yes |  |
| `took_ms` | number | yes |  |
| `hits` | array | yes |  |

#### SectionOut

| field | type | required | description |
|---|---|---|---|
| `name` | string | yes |  |
| `start` | integer | yes |  |
| `end` | integer | yes |  |
| `text` | string | yes |  |

#### SuiteRequest

| field | type | required | description |
|---|---|---|---|
| `verified_only` | boolean |  | Use only labels a person verified |
| `limit` | integer |  | Max questions for the answer stage (0 = all) |
| `skip_answers` | boolean |  | Skip the LLM stage (no tokens) |
| `mock_llm` | boolean |  | Simulated OpenRouter (offline, no cost) |
| `k` | integer |  |  |

#### UploadResponse

| field | type | required | description |
|---|---|---|---|
| `received` | integer | yes |  |
| `accepted` | integer | yes |  |
| `rejected` | integer | yes |  |
| `results` | array | yes |  |

#### UploadResult

| field | type | required | description |
|---|---|---|---|
| `file_name` | string | yes |  |
| `accepted` | boolean | yes |  |
| `document` | DocumentSummary / null |  |  |
| `reason` | string / null |  |  |
| `duplicate_of` | string / null |  | Existing doc_id with identical content |
| `graph_run_id` | string / null |  | LangGraph run file: outputs/graph_runs/<id>.json |
| `graph_route` | array |  |  |

#### ValidationRequest

| field | type | required | description |
|---|---|---|---|
| `k` | integer |  | Top-k used for the excerpt retrieval probe |
| `max_chunks` | integer |  | Sample size for retrieval probes |

## Examples (recorded from a real run)

Recorded in-process with the synthetic dataset and a simulated OpenRouter; long lists are cut to two items.

### Liveness

`GET /health` -> HTTP 200

Response:

```json
{
  "status": "ok",
  "app_name": "Clinical NLP API",
  "version": "1.0.0",
  "environment": "pilot",
  "timestamp": "2026-12-16T11:44:29.872592Z",
  "uptime_seconds": 0.02
}
```

### Upload a PDF

`POST /api/v1/documents/upload` -> HTTP 201

Request: multipart form, field `files` = `lab_report_001.pdf`

Response:

```json
{
  "received": 1,
  "accepted": 1,
  "rejected": 0,
  "results": [
    {
      "file_name": "lab_report_001.pdf",
      "accepted": true,
      "document": {
        "doc_id": "lab_report_001_5d51369c",
        "file_name": "lab_report_001.pdf",
        "document_type": "lab_report",
        "type_confidence": 0.9612,
        "num_sections": 5,
        "num_entities": 6,
        "num_characters": 412,
        "uploaded_at": "2026-12-16T11:44:29.963705Z",
        "status": "processed",
        "errors": [],
        "num_pages": 1,
        "num_chunks": 1,
        "category_group": "diagnostics",
        "extraction_method": "pymupdf",
        "checksum": "9dd76dde3cfb2bd4871fc95f0526812b0f1f9d16f840aed7f6498d32263b9f8a",
        "indexed": true
      },
      "reason": null,
      "duplicate_of": null,
      "graph_run_id": "run_20261216114429_141267",
      "graph_route": [
        "intake[ingest]",
        "extraction[ingest]",
        "... 2 more"
      ]
    }
  ]
}
```

### List documents

`GET /api/v1/documents` -> HTTP 200

Response:

```json
{
  "total": 8,
  "documents": [
    {
      "doc_id": "case_report_form_001_0a683c25",
      "file_name": "case_report_form_001.pdf",
      "document_type": "case_report_form",
      "type_confidence": 0.9431,
      "num_sections": 8,
      "num_entities": 4,
      "num_characters": 396,
      "uploaded_at": "2026-12-16T11:44:30.359519Z",
      "status": "processed",
      "errors": [],
      "num_pages": 1,
      "num_chunks": 1,
      "category_group": "clinical_research",
      "extraction_method": "pymupdf",
      "checksum": "20eeb6a20c890ea2086e4d09333115e658ae2a71a44735bc1379b275a6ff5d4c",
      "indexed": true
    },
    {
      "doc_id": "clinical_report_001_12ed05e6",
      "file_name": "clinical_report_001.pdf",
      "document_type": "clinical_report",
      "type_confidence": 0.8316,
      "num_sections": 7,
      "num_entities": 4,
      "num_characters": 488,
      "uploaded_at": "2026-12-16T11:44:30.542938Z",
      "status": "processed",
      "errors": [],
      "num_pages": 1,
      "num_chunks": 1,
      "category_group": "clinical_care",
      "extraction_method": "pymupdf",
      "checksum": "8ca7f3b527e72ed947ea6d9987f3c431b757de12eb0337b786f1bf17b9ba710c",
      "indexed": true
    },
    "... 6 more"
  ]
}
```

### One document with entities

`GET /api/v1/documents/lab_report_001_5d51369c` -> HTTP 200

Response:

```json
{
  "doc_id": "lab_report_001_5d51369c",
  "file_name": "lab_report_001.pdf",
  "document_type": "lab_report",
  "type_confidence": 0.9612,
  "num_sections": 5,
  "num_entities": 6,
  "num_characters": 412,
  "uploaded_at": "2026-12-16T11:44:29.963705Z",
  "status": "processed",
  "errors": [],
  "num_pages": 1,
  "num_chunks": 1,
  "category_group": "diagnostics",
  "extraction_method": "pymupdf",
  "checksum": "9dd76dde3cfb2bd4871fc95f0526812b0f1f9d16f840aed7f6498d32263b9f8a",
  "indexed": true,
  "sections": [
    {
      "name": "Header",
      "start": 0,
      "end": 18,
      "text": "LABORATORY REPORT"
    },
    {
      "name": "Patient Details",
      "start": 18,
      "end": 78,
      "text": "Patient ID: SYN-3415\nCollected: 2025-02-03"
    },
    "... 3 more"
  ],
  "entities": [
    {
      "text": "2025-02-03",
      "label": "date",
      "start": 67,
      "end": 77,
      "negated": false
    },
    {
      "text": "Creatinine 1.0 mg/dL",
      "label": "lab_value",
      "start": 124,
      "end": 144,
      "negated": false
    },
    "... 4 more"
  ],
  "classification": {
    "document_type": "lab_report",
    "confidence": 0.9612,
    "category_group": "diagnostics",
    "method": "rules",
    "scores": {
      "clinical_report": 0.0,
      "lab_report": 24.75,
      "discharge_summary": 0.0,
      "prescription": 1.0,
      "medical_history": 0.0,
      "clinical_trial_protocol": 0.0,
      "case_report_form": 0.0,
      "imaging_report": 0.0
    },
    "evidence": [
      "title: 'LABORATORY REPORT'",
      "section: Patient Details",
      "... 10 more"
    ],
    "alternatives": [
      {
        "document_type": "prescription",
        "confidence": 0.0388
      }
    ]
  },
  "metadata": {
    "extraction_method": "pymupdf",
    "page_count": 1,
    "pages_without_text": [],
    "pdf_metadata": {
      "format": "PDF 1.7",
      "title": "LABORATORY REPORT",
      "author": "Synthetic data generator",
      "subject": "lab_report",
      "creator": "Clinical_NLP dataset"
    },
    "cleaning": {
      "header_footer_lines": [],
      "page_number_lines_removed": 1,
      "boilerplate_lines_removed": 1,
      "hyphen_joins": 0,
      "chars_before": 498,
      "chars_after": 412
    },
    "chunking": {
      "size": 800,
      "overlap": 120,
      "unit": "chars",
      "respect_sections": true
    },
    "num_chunks": 1,
    "file_name": "lab_report_001.pdf",
    "checksum": "9dd76dde3cfb2bd4871fc95f0526812b0f1f9d16f840aed7f6498d32263b9f8a"
  },
  "trace": [
    {
      "agent": "AG-1.1",
      "name": "Text Extraction and Chunking Agent",
      "seconds": 0.0102,
      "notes": "ok"
    },
    {
      "agent": "AG-1.2",
      "name": "Document Classification Agent",
      "seconds": 0.0023,
      "notes": "ok"
    },
    "... 1 more"
  ],
  "text": null
}
```

### Chunks of a document

`GET /api/v1/documents/lab_report_001_5d51369c/chunks?limit=2` -> HTTP 200

Response:

```json
{
  "doc_id": "lab_report_001_5d51369c",
  "total": 1,
  "offset": 0,
  "limit": 2,
  "chunking": {
    "size": 800,
    "overlap": 120,
    "unit": "chars",
    "respect_sections": true
  },
  "chunks": [
    {
      "chunk_id": "lab_report_001_5d51369c::c0000",
      "doc_id": "lab_report_001_5d51369c",
      "chunk_index": 0,
      "text": "LABORATORY REPORT\nPatient Details:\nPatient ID: SYN-3415\nCollected: 2025-02-03\nSpecimen:\nVenous blood, random.\nTest Results:\nCreatinine 1.0 mg/dL (Reference Rang...",
      "char_start": 0,
      "char_end": 412,
      "page_start": 1,
      "page_end": 1,
      "section": "Header | Patient Details | Specimen | Test Results | Interpretation",
      "document_type": "lab_report",
      "n_chars": 412,
      "n_words": 61
    }
  ]
}
```

### Semantic search

`POST /api/v1/search` -> HTTP 200

Request:

```json
{
  "query": "creatinine reference range",
  "top_k": 3
}
```

Response:

```json
{
  "query": "creatinine reference range",
  "scope": "chunks",
  "embedding_model": "hashing-v2-1024",
  "provider": "hashing",
  "total": 3,
  "took_ms": 5.2,
  "hits": [
    {
      "rank": 1,
      "score": 0.3522,
      "id": "lab_report_001_5d51369c::c0000",
      "doc_id": "lab_report_001_5d51369c",
      "text": "LABORATORY REPORT\nPatient Details:\nPatient ID: SYN-3415\nCollected: 2025-02-03\nSpecimen:\nVenous blood, random.\nTest Results:\nCreatinine 1.0 mg/dL (Reference Rang...",
      "file_name": "lab_report_001.pdf",
      "document_type": "lab_report",
      "category_group": "diagnostics",
      "section": "Header | Patient Details | Specimen | Test Results | Interpretation",
      "chunk_index": 0,
      "page_start": 1,
      "page_end": 1
    },
    {
      "rank": 2,
      "score": 0.1015,
      "id": "discharge_summary_001_fb7cd0fd::c0000",
      "doc_id": "discharge_summary_001_fb7cd0fd",
      "text": "DISCHARGE SUMMARY\nPatient Details:\nPatient ID: SYN-4373\nAge: 28 Sex: M\nAdmission Date:\n2025-12-05\nDischarge Date:\n2025-12-13\nDiagnosis:\nAsthma, moderate persist...",
      "file_name": "discharge_summary_001.pdf",
      "document_type": "discharge_summary",
      "category_group": "clinical_care",
      "section": "Header | Patient Details | Admission Date | Discharge Date | Diagnosis | Hospital Course",
      "chunk_index": 0,
      "page_start": 1,
      "page_end": 1
    },
    "... 1 more"
  ]
}
```

### Ask a question (RAG + LLM)

`POST /api/v1/rag/ask` -> HTTP 200

Request:

```json
{
  "question": "What is the Creatinine result?",
  "doc_ids": [
    "lab_report_001_5d51369c"
  ]
}
```

Response:

```json
{
  "run_id": "run_20261216114431_dcd14b",
  "question": "What is the Creatinine result?",
  "answer": "Creatinine 1.0 mg/dL (Reference Range 0.7 - 1.3). [S1]",
  "status": "completed",
  "review_required": false,
  "review_reason": "passed checks",
  "confidence": 0.8154,
  "evidence_relevance": 0.4596,
  "references": [
    {
      "id": "S1",
      "doc_id": "lab_report_001_5d51369c",
      "file_name": "lab_report_001.pdf",
      "document_type": "lab_report",
      "section": "Header | Patient Details | Specimen | Test Results | Interpretation",
      "page_start": 1,
      "page_end": 1,
      "chunk_id": "lab_report_001_5d51369c::c0000",
      "score": 0.0463,
      "char_start": 124,
      "char_end": 172,
      "quote": "Creatinine 1.0 mg/dL (Reference Range 0.7 - 1.3)",
      "chunk_pages": "1",
      "evidence_heading": "Test Results",
      "cited": true
    }
  ],
  "validation": {
    "valid": true,
    "answerable": true,
    "confidence": 0.8154,
    "problems": [],
    "cited_ids": [
      "S1"
    ],
    "invalid_ids": [],
    "unsupported_numbers": [],
    "support_ratio": 1.0,
    "sentences": [
      {
        "sentence": "Creatinine 1.0 mg/dL (Reference Range 0.7 - 1.3).",
        "cited": [
          "S1"
        ],
        "support": 1.0,
        "supported": true,
        "unsupported_numbers": []
      }
    ],
    "checks": {
      "non_empty": true,
      "has_citations": true,
      "citations_valid": true,
      "numbers_supported": true,
      "sentence_support": true
    }
  },
  "llm": {
    "text": "Creatinine 1.0 mg/dL (Reference Range 0.7 - 1.3). [S1]",
    "provider": "openrouter",
    "model": "meta-llama/llama-3.3-70b-instruct",
    "usage": {
      "prompt_tokens": 224,
      "completion_tokens": 9,
      "total_tokens": 233
    },
    "latency_seconds": 0.002,
    "attempts": 1,
    "cached": false,
    "finish_reason": "stop",
    "response_id": "gen-mock-1"
  },
  "retrieval_strategy": "semantic",
  "retrieval_attempts": 1,
  "generations": 1,
  "route": [
    "retrieval[query]",
    "answer[query]",
    "... 1 more"
  ],
  "warnings": [],
  "rejected_answer": null,
  "seconds": 0.0182
}
```

### Question the documents cannot answer

`POST /api/v1/rag/ask` -> HTTP 200

Request:

```json
{
  "question": "What is the patient's blood type?",
  "doc_ids": [
    "lab_report_001_5d51369c"
  ]
}
```

Response:

```json
{
  "run_id": "run_20261216114431_abab6f",
  "question": "What is the patient's blood type?",
  "answer": "Venous blood, random. [S1]",
  "status": "needs_review",
  "review_required": true,
  "review_reason": "weak evidence (relevance 0.2676, term coverage 0.5): the cited text may not answer this question",
  "confidence": 0.8055,
  "evidence_relevance": 0.2676,
  "references": [
    {
      "id": "S1",
      "doc_id": "lab_report_001_5d51369c",
      "file_name": "lab_report_001.pdf",
      "document_type": "lab_report",
      "section": "Header | Patient Details | Specimen | Test Results | Interpretation",
      "page_start": 1,
      "page_end": 1,
      "chunk_id": "lab_report_001_5d51369c::c0000",
      "score": 0.0164,
      "char_start": 88,
      "char_end": 109,
      "quote": "Venous blood, random.",
      "chunk_pages": "1",
      "evidence_heading": "Specimen",
      "cited": true
    }
  ],
  "validation": {
    "valid": true,
    "answerable": true,
    "confidence": 0.8055,
    "problems": [
      "weak evidence (relevance 0.2676, term coverage 0.5): the cited text may not answer this question"
    ],
    "cited_ids": [
      "S1"
    ],
    "invalid_ids": [],
    "unsupported_numbers": [],
    "support_ratio": 1.0,
    "sentences": [
      {
        "sentence": "Venous blood, random.",
        "cited": [
          "S1"
        ],
        "support": 1.0,
        "supported": true,
        "unsupported_numbers": []
      }
    ],
    "checks": {
      "non_empty": true,
      "has_citations": true,
      "citations_valid": true,
      "numbers_supported": true,
      "sentence_support": true
    }
  },
  "llm": {
    "text": "Venous blood, random. [S1]",
    "provider": "openrouter",
    "model": "meta-llama/llama-3.3-70b-instruct",
    "usage": {
      "prompt_tokens": 252,
      "completion_tokens": 4,
      "total_tokens": 256
    },
    "latency_seconds": 0.002,
    "attempts": 1,
    "cached": false,
    "finish_reason": "stop",
    "response_id": "gen-mock-3"
  },
  "retrieval_strategy": "hybrid",
  "retrieval_attempts": 2,
  "generations": 2,
  "route": [
    "retrieval[query]",
    "answer[query]",
    "... 4 more"
  ],
  "warnings": [],
  "rejected_answer": null,
  "seconds": 0.0367
}
```

### Monitoring summary

`GET /api/v1/monitoring/summary` -> HTTP 200

Response:

```json
{
  "tokens_and_cost": {
    "calls": 3,
    "billable_calls": 3,
    "cached_calls": 0,
    "prompt_tokens": 701,
    "completion_tokens": 17,
    "total_tokens": 718,
    "tokens_saved_by_cache": 0,
    "cost": 0.0001,
    "cost_high": 0.0004,
    "actual_cost_calls": 0,
    "estimated_token_calls": 0,
    "avg_prompt_tokens": 233.7,
    "avg_completion_tokens": 5.7,
    "avg_latency": 0.002
  },
  "document_processing": {
    "documents": 8,
    "seconds_per_document": {
      "count": 8,
      "mean": 0.1882,
      "min": 0.1716,
      "max": 0.2349,
      "p50": 0.1736,
      "p90": 0.2299,
      "p95": 0.2324,
      "p99": 0.2344
    },
    "status": {
      "completed": 8
    }
  },
  "query_latency": {
    "queries": 2,
    "seconds": {
      "count": 2,
      "mean": 0.0275,
      "min": 0.0182,
      "max": 0.0367,
      "p50": 0.0275,
      "p90": 0.0349,
      "p95": 0.0358,
      "p99": 0.0365
    },
    "status": {
      "completed": 1,
      "needs_review": 1
    }
  },
  "api": {
    "requests": 9,
    "error_rate_5xx": 0.0,
    "client_error_rate_4xx": 0.0
  },
  "documents_stored": 8,
  "vectors": 15,
  "llm": "meta-llama/llama-3.3-70b-instruct",
  "last_evaluation": null
}
```

### System information

`GET /api/v1/system/info` -> HTTP 200

Response:

```json
{
  "app_name": "Clinical NLP API",
  "version": "1.0.0",
  "environment": "pilot",
  "python": "3.12.10",
  "platform": "Windows-11",
  "uptime_seconds": 2.3,
  "embedding": {
    "provider": "hashing",
    "model": "hashing-v2-1024",
    "dim": 1024
  },
  "llm": {
    "answer_mode": "llm",
    "provider": "openrouter",
    "model": "meta-llama/llama-3.3-70b-instruct",
    "configured_model": "meta-llama/llama-3.3-70b-instruct",
    "openrouter_base_url": "https://openrouter.ai/api/v1",
    "api_key_configured": true,
    "fallback": "extractive",
    "setup_note": null,
    "temperature": 0.1,
    "max_tokens": 600,
    "top_k": 6,
    "context_char_budget": 6000,
    "min_support": 0.5,
    "max_generation_attempts": 2,
    "prompt_version": "rag-v1",
    "cache": false,
    "retrieval_strategy": "semantic",
    "api_key_set": true
  },
  "storage": {
    "storage_dir": "C:\\Users\\Uppaluru\\AppData\\Local\\Temp\\cnlp_apidocs_dicke_k6\\storage",
    "documents": 8,
    "indexed_documents": 8,
    "vectors": 15,
    "folders": {
      "uploads": "C:\\Users\\Uppaluru\\AppData\\Local\\Temp\\cnlp_apidocs_dicke_k6\\storage\\uploads",
      "outputs": "C:\\Users\\Uppaluru\\AppData\\Local\\Temp\\cnlp_apidocs_dicke_k6\\storage\\outputs",
      "vector_store": "C:\\Users\\Uppaluru\\AppData\\Local\\Temp\\cnlp_apidocs_dicke_k6\\storage\\vector_store"
    }
  },
  "latest_evaluation": null
}
```

### Storage health

`GET /api/v1/system/storage?verify=true` -> HTTP 200

Response:

```json
{
  "storage_dir": "C:\\Users\\Uppaluru\\AppData\\Local\\Temp\\cnlp_apidocs_dicke_k6\\storage",
  "backup_dir": "C:\\Users\\Uppaluru\\AppData\\Local\\Temp\\cnlp_apidocs_dicke_k6\\storage\\backups",
  "folders": {
    "uploads": {
      "path": "C:\\Users\\Uppaluru\\AppData\\Local\\Temp\\cnlp_apidocs_dicke_k6\\storage\\uploads",
      "exists": true,
      "files": 8,
      "bytes": 47094
    },
    "outputs": {
      "path": "C:\\Users\\Uppaluru\\AppData\\Local\\Temp\\cnlp_apidocs_dicke_k6\\storage\\outputs",
      "exists": true,
      "files": 28,
      "bytes": 113475
    },
    "vector_store": {
      "path": "C:\\Users\\Uppaluru\\AppData\\Local\\Temp\\cnlp_apidocs_dicke_k6\\storage\\vector_store",
      "exists": true,
      "files": 10,
      "bytes": 1325660
    }
  },
  "lock": {
    "owner": "api 127.0.0.1:8000",
    "pid": 5012,
    "host": "DESKTOP-C923NS9",
    "since": "2026-12-16T11:44:28.994293+00:00",
    "alive": true
  },
  "documents": 8,
  "chunk_files": 8,
  "indexed_documents": 8,
  "disk_free_bytes": 44565356544,
  "verify": {
    "ok": true,
    "documents": 8,
    "chunks": 15,
    "vectors": 15,
    "embedding": "hashing:hashing-v2-1024:1024",
    "problems": []
  }
}
```

### KPI definitions

`GET /api/v1/evaluation/kpis` -> HTTP 200

Response:

```json
[
  {
    "id": "KPI-01",
    "name": "Ingestion success rate",
    "formula": "files_processed / files_received",
    "target": 0.98,
    "direction": "higher",
    "unit": "ratio",
    "measured_from": "Phase 2"
  },
  {
    "id": "KPI-02",
    "name": "Classification macro F1",
    "formula": "macro-averaged F1 across eight document types",
    "target": 0.9,
    "direction": "higher",
    "unit": "ratio",
    "measured_from": "Phase 2"
  },
  "... 8 more"
]
```
