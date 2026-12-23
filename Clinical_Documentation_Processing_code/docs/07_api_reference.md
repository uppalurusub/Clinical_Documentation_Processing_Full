# API Reference

**Clinical NLP API** v0.2.0  |  Generated 2026-12-16

---

## Running the API

```powershell
uvicorn backend.api.main:app --reload
# or
python -m backend.api.main
```

Base URL: `http://127.0.0.1:8000`  |  Interactive docs: `/docs` (Swagger UI), `/redoc` (ReDoc)

## Architecture

```text
Router (backend/api/routers)        HTTP, validation, status codes
   -> Service (backend/services)       use-case logic, file logging
      -> Implementation (backend/implementations)
            FileDocumentRepository   files in data/uploads + outputs/documents
            AgentPipelineProcessor   Phase 1 orchestrator: AG-1, AG-2
            AgentBaselineRAGEngine   Phase 1 agents: AG-3, AG-4, AG-5
            KPIBaselineEvaluator     Phase 1 KPI targets
```

## Endpoint summary

| Method | Path | Group | Summary |
|---|---|---|---|
| `GET` | `/health` | Health | Liveness check |
| `GET` | `/health/ready` | Health | Readiness check |
| `POST` | `/api/v1/documents/upload` | Documents | Upload one or more clinical documents |
| `POST` | `/api/v1/documents/load-samples` | Documents | Load the synthetic sample documents |
| `POST` | `/api/v1/documents/load-dataset` | Documents | Load the sample clinical document dataset |
| `GET` | `/api/v1/documents` | Documents | List processed documents |
| `GET` | `/api/v1/documents/types` | Documents | Supported document types |
| `GET` | `/api/v1/documents/categories` | Documents | Document category groups |
| `POST` | `/api/v1/documents/classify` | Documents | Classify raw text (not stored) |
| `GET` | `/api/v1/documents/{doc_id}/pages` | Documents | Cleaned text per page |
| `GET` | `/api/v1/documents/{doc_id}/chunks` | Documents | Chunks with document id and page references |
| `POST` | `/api/v1/documents/{doc_id}/rechunk` | Documents | Re-chunk a document with a different size or overlap |
| `GET` | `/api/v1/documents/{doc_id}` | Documents | Get a processed document |
| `DELETE` | `/api/v1/documents/{doc_id}` | Documents | Delete a document and its files |
| `POST` | `/api/v1/query` | RAG Query | Ask a question over processed documents |
| `POST` | `/api/v1/search` | Semantic Search | Semantic search over indexed chunks or documents |
| `GET` | `/api/v1/index/stats` | Vector Index | Embedding model and ChromaDB statistics |
| `GET` | `/api/v1/index/documents` | Vector Index | Documents in the vector index |
| `POST` | `/api/v1/index/documents/{doc_id}` | Vector Index | Embed and index one document |
| `DELETE` | `/api/v1/index/documents/{doc_id}` | Vector Index | Remove a document's vectors (the document itself is kept) |
| `POST` | `/api/v1/index/rebuild` | Vector Index | Index every processed document |
| `POST` | `/api/v1/index/validate` | Vector Index | Check every indexed chunk is stored correctly and can be retrieved |
| `GET` | `/api/v1/graph/structure` | Clinical RAG Graph | Nodes, edges and Mermaid diagram |
| `POST` | `/api/v1/graph/query` | Clinical RAG Graph | Run the query workflow |
| `POST` | `/api/v1/graph/ingest` | Clinical RAG Graph | Run the ingestion workflow for uploaded files |
| `POST` | `/api/v1/graph/ingest-and-query` | Clinical RAG Graph | Ingest one file and answer a question about it in a single graph run |
| `GET` | `/api/v1/graph/runs` | Clinical RAG Graph | Saved graph runs (newest first) |
| `GET` | `/api/v1/graph/runs/{run_id}` | Clinical RAG Graph | One saved graph run |
| `POST` | `/api/v1/rag/ask` | RAG + LLM | Answer a question with Llama 3.3 70B and cite the documents |
| `POST` | `/api/v1/rag/retrieve` | RAG + LLM | Top-K semantic retrieval only (no LLM) |
| `GET` | `/api/v1/rag/config` | RAG + LLM | Active LLM, prompt and retrieval settings (the API key is never returned) |
| `POST` | `/api/v1/rag/llm/test` | RAG + LLM | Send one tiny prompt to check the OpenRouter key |
| `GET` | `/api/v1/monitoring/summary` | Monitoring | One-page operational summary |
| `GET` | `/api/v1/monitoring/tokens` | Monitoring | Input/output token usage from outputs/llm_calls/*.jsonl |
| `GET` | `/api/v1/monitoring/costs` | Monitoring | LLM cost (actual when OpenRouter returns it, otherwise estimated) and projection |
| `GET` | `/api/v1/monitoring/performance` | Monitoring | Document processing time and query latency (from graph run files) |
| `GET` | `/api/v1/monitoring/requests` | Monitoring | API latency and error rates per endpoint (outputs/metrics/) |
| `GET` | `/api/v1/evaluation/kpis` | Evaluation | KPI definitions and targets |
| `POST` | `/api/v1/evaluation/score` | Evaluation | Score measured KPI values against targets |
| `POST` | `/api/v1/evaluation/qa` | Evaluation | Run a gold question set through the RAG query API |
| `GET` | `/api/v1/evaluation/runs` | Evaluation | List saved evaluation runs |
| `GET` | `/api/v1/evaluation/runs/{run_id}` | Evaluation | Get one evaluation run |
| `GET` | `/api/v1/evaluation/dataset` | Evaluation | Evaluation dataset summary (data/evaluation/) |
| `POST` | `/api/v1/evaluation/suite` | Evaluation | Run the full evaluation suite (classification, extraction, retrieval, answers, tokens, cost, timing) |
| `GET` | `/api/v1/evaluation/suite/runs` | Evaluation | Evaluation history (outputs/evaluations/history.jsonl) |
| `GET` | `/api/v1/evaluation/suite/runs/{run_id}` | Evaluation | Full metrics of one evaluation run |

## Health

### `GET /health` - Liveness check

Returns 200 while the process is running.

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `HealthResponse` |

### `GET /health/ready` - Readiness check

Checks the requirement config, writable folders and optional file parsers.

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `ReadinessResponse` |
| 503 | A required check failed | `ReadinessResponse` |

## Documents

### `POST /api/v1/documents/upload` - Upload one or more clinical documents

Checks each file (type, size; PDFs: valid header, not password-protected, page limit),
skips exact duplicates, then runs AG-1.1 text extraction & chunking (PyMuPDF),
AG-1.2 document classification and AG-2 sections & entities. Saves the document
record (JSON) and its chunks (JSONL). Each file is accepted or rejected on its own.

**Request body** (`multipart/form-data`): `Body_upload_documents_api_v1_documents_upload_post`

| Field | Type | Required | Description |
|---|---|---|---|
| `files` | list[string] | yes | TXT, PDF or DOCX files |

**Responses**

| Status | Description | Body |
|---|---|---|
| 201 | Successful Response | `UploadResponse` |
| 422 | Validation Error | `HTTPValidationError` |

### `POST /api/v1/documents/load-samples` - Load the synthetic sample documents

Processes every file in data/samples/ as if it had been uploaded.

**Responses**

| Status | Description | Body |
|---|---|---|
| 201 | Successful Response | `UploadResponse` |

### `POST /api/v1/documents/load-dataset` - Load the sample clinical document dataset

Processes every PDF/TXT/DOCX under data/dataset/ (create it with
`python -m backend.dataset.generate_dataset`).

**Responses**

| Status | Description | Body |
|---|---|---|
| 201 | Successful Response | `UploadResponse` |

### `GET /api/v1/documents` - List processed documents

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `document_type` | query | string \| null | no | Filter by type, e.g. lab_report |
| `category_group` | query | string \| null | no | clinical_care \| diagnostics \| clinical_research |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `DocumentListResponse` |
| 422 | Validation Error | `HTTPValidationError` |

### `GET /api/v1/documents/types` - Supported document types

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `list[DocumentTypeOut]` |

### `GET /api/v1/documents/categories` - Document category groups

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `list[CategoryGroupOut]` |

### `POST /api/v1/documents/classify` - Classify raw text (not stored)

Runs the Document Classification Agent's classifier on pasted text and returns the type,
confidence, category group, per-type scores and the evidence behind the decision.

**Request body** (`application/json`): `ClassifyRequest`

| Field | Type | Required | Description |
|---|---|---|---|
| `text` | string | yes | Raw document text to classify (not stored) |
| `mode` | string \| null | no | Override CNLP_CLASSIFIER_MODE |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `ClassificationOut` |
| 422 | Validation Error | `HTTPValidationError` |

### `GET /api/v1/documents/{doc_id}/pages` - Cleaned text per page

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `doc_id` | path | string | yes |  |
| `include_text` | query | boolean | no |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `PagesResponse` |
| 404 | Document not found | `ErrorResponse` |
| 422 | Validation Error | `HTTPValidationError` |

### `GET /api/v1/documents/{doc_id}/chunks` - Chunks with document id and page references

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `doc_id` | path | string | yes |  |
| `offset` | query | integer | no |  |
| `limit` | query | integer | no |  |
| `page` | query | integer \| null | no | Only chunks that touch this page |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `ChunksResponse` |
| 404 | Document not found | `ErrorResponse` |
| 422 | Validation Error | `HTTPValidationError` |

### `POST /api/v1/documents/{doc_id}/rechunk` - Re-chunk a document with a different size or overlap

Fields left empty use the CNLP_CHUNK_* settings. Replaces outputs/chunks/<doc_id>.jsonl.

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `doc_id` | path | string | yes |  |

**Request body** (`application/json`): `RechunkRequest`

| Field | Type | Required | Description |
|---|---|---|---|
| `chunk_size` | integer \| null | no |  |
| `chunk_overlap` | integer \| null | no |  |
| `unit` | string \| null | no |  |
| `respect_sections` | boolean \| null | no |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `RechunkResponse` |
| 404 | Document not found | `ErrorResponse` |
| 422 | Invalid chunk settings | `ErrorResponse` |

### `GET /api/v1/documents/{doc_id}` - Get a processed document

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `doc_id` | path | string | yes |  |
| `include_text` | query | boolean | no | Include the full normalised text |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `DocumentDetail` |
| 404 | Document not found | `ErrorResponse` |
| 422 | Validation Error | `HTTPValidationError` |

### `DELETE /api/v1/documents/{doc_id}` - Delete a document and its files

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `doc_id` | path | string | yes |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `DeleteResponse` |
| 404 | Document not found | `ErrorResponse` |
| 422 | Validation Error | `HTTPValidationError` |

## RAG Query

### `POST /api/v1/query` - Ask a question over processed documents

Runs AG-3 retrieval, AG-4 answering and AG-5 validation on each selected document,
ranks the answers and returns the best one with citations. Each query is saved to
outputs/queries/<query_id>.json.

**Request body** (`application/json`): `QueryRequest`

| Field | Type | Required | Description |
|---|---|---|---|
| `question` | string | yes |  |
| `doc_ids` | list[string] \| null | no | Limit the search to these documents. Omit to search all documents. |
| `document_types` | list[string] \| null | no | Limit the search to these document types, e.g. ['lab_report']. |
| `top_k` | integer \| null | no | Passages retrieved per document |
| `max_documents` | integer \| null | no | Documents returned |
| `include_trace` | boolean | no | Return per-agent timings |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `QueryResponse` |
| 404 | Unknown doc_ids | `ErrorResponse` |
| 409 | No documents to search | `ErrorResponse` |
| 422 | Validation Error | `HTTPValidationError` |

## Semantic Search

### `POST /api/v1/search` - Semantic search over indexed chunks or documents

Embeds the query with the same model used for indexing and returns the nearest chunks
(or document cards) from ChromaDB, with similarity score, text, doc id, pages and section.
Filter by doc_ids, document_types, category_group or page.

**Request body** (`application/json`): `SearchRequest`

| Field | Type | Required | Description |
|---|---|---|---|
| `query` | string | yes |  |
| `top_k` | integer \| null | no | Defaults to CNLP_SEARCH_TOP_K |
| `scope` | string | no | Search chunks or whole-document cards |
| `doc_ids` | list[string] \| null | no |  |
| `document_types` | list[string] \| null | no |  |
| `category_group` | string \| null | no |  |
| `page` | integer \| null | no | Only chunks that touch this page |
| `min_score` | number \| null | no | Drop hits below this similarity |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `SearchResponse` |
| 409 | Vector index is empty | `ErrorResponse` |
| 422 | Validation Error | `HTTPValidationError` |

## Vector Index

### `GET /api/v1/index/stats` - Embedding model and ChromaDB statistics

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `IndexStats` |

### `GET /api/v1/index/documents` - Documents in the vector index

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `list[IndexedDocument]` |

### `POST /api/v1/index/documents/{doc_id}` - Embed and index one document

Runs AG-3.1: embeds the document's chunks with the configured Sentence Transformers model
and stores vectors, chunk text and metadata in ChromaDB. Unchanged documents are skipped.

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `doc_id` | path | string | yes |  |
| `force` | query | boolean | no | Re-embed even if unchanged |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `IndexResult` |
| 404 | Document not found | `ErrorResponse` |
| 422 | Validation Error | `HTTPValidationError` |

### `DELETE /api/v1/index/documents/{doc_id}` - Remove a document's vectors (the document itself is kept)

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `doc_id` | path | string | yes |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `object` |
| 422 | Validation Error | `HTTPValidationError` |

### `POST /api/v1/index/rebuild` - Index every processed document

**Request body** (`application/json`): `RebuildRequest`

| Field | Type | Required | Description |
|---|---|---|---|
| `force` | boolean | no | Re-embed even unchanged documents |
| `reset` | boolean | no | Drop the current model's collections first |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `RebuildResponse` |
| 422 | Validation Error | `HTTPValidationError` |

### `POST /api/v1/index/validate` - Check every indexed chunk is stored correctly and can be retrieved

Compares ChromaDB with outputs/chunks/*.jsonl (ids, text, page metadata), then probes retrieval:
each chunk's stored vector must return itself first, and a sentence taken from the chunk is
used as a natural-language query to measure excerpt Recall@k and MRR.

**Request body** (`application/json`): `ValidationRequest`

| Field | Type | Required | Description |
|---|---|---|---|
| `k` | integer | no | Top-k used for the excerpt retrieval probe |
| `max_chunks` | integer | no | Sample size for retrieval probes |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `IndexValidationReport` |
| 422 | Validation Error | `HTTPValidationError` |

## Clinical RAG Graph

### `GET /api/v1/graph/structure` - Nodes, edges and Mermaid diagram

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `GraphStructure` |

### `POST /api/v1/graph/query` - Run the query workflow

retrieval (AG-3) -> answer (AG-4) -> validation (AG-5). If nothing is found or the answer
needs review, validation routes back to retrieval for a wider hybrid search (up to
CNLP_GRAPH_MAX_ATTEMPTS). Returns the full route, per-node timings and all passages.

**Request body** (`application/json`): `GraphQueryRequest`

| Field | Type | Required | Description |
|---|---|---|---|
| `question` | string | yes |  |
| `doc_ids` | list[string] \| null | no |  |
| `document_types` | list[string] \| null | no |  |
| `category_group` | string \| null | no |  |
| `top_k` | integer \| null | no |  |
| `max_documents` | integer \| null | no |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `GraphRunResponse` |
| 404 | Not Found | `ErrorResponse` |
| 409 | Conflict | `ErrorResponse` |
| 422 | Validation Error | `HTTPValidationError` |

### `POST /api/v1/graph/ingest` - Run the ingestion workflow for uploaded files

intake (AG-1) -> extraction (AG-2) -> retrieval/indexing (AG-3) -> validation (AG-5).
File checks and duplicate detection run first, exactly as for /documents/upload.

**Request body** (`multipart/form-data`): `Body_ingest_api_v1_graph_ingest_post`

| Field | Type | Required | Description |
|---|---|---|---|
| `files` | list[string] | yes |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 201 | Successful Response | `GraphIngestResponse` |
| 422 | Validation Error | `HTTPValidationError` |

### `POST /api/v1/graph/ingest-and-query` - Ingest one file and answer a question about it in a single graph run

Full path through all five nodes: after the ingestion quality gate passes, validation routes
the same run into the query workflow, limited to the new document.

**Request body** (`multipart/form-data`): `Body_ingest_and_query_api_v1_graph_ingest_and_query_post`

| Field | Type | Required | Description |
|---|---|---|---|
| `file` | string | yes |  |
| `question` | string | yes |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 201 | Successful Response | `GraphRunResponse` |
| 422 | Validation Error | `HTTPValidationError` |

### `GET /api/v1/graph/runs` - Saved graph runs (newest first)

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer | no |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `list[GraphRunSummary]` |
| 422 | Validation Error | `HTTPValidationError` |

### `GET /api/v1/graph/runs/{run_id}` - One saved graph run

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `run_id` | path | string | yes |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `GraphRunResponse` |
| 404 | Not Found | `ErrorResponse` |
| 422 | Validation Error | `HTTPValidationError` |

## RAG + LLM

### `POST /api/v1/rag/ask` - Answer a question with Llama 3.3 70B and cite the documents

Embeds the question, retrieves the top-K chunks from ChromaDB (Clinical Retrieval Agent),
builds a grounded prompt with numbered sources, calls Llama 3.3 70B Instruct via OpenRouter,
validates the answer (citations, numbers, sentence support) and returns it with references.
Invalid answers are regenerated once; if still invalid, a quoted answer is returned and flagged.

**Request body** (`application/json`): `AskRequest`

| Field | Type | Required | Description |
|---|---|---|---|
| `question` | string | yes |  |
| `doc_ids` | list[string] \| null | no |  |
| `document_types` | list[string] \| null | no |  |
| `category_group` | string \| null | no |  |
| `top_k` | integer \| null | no | Chunks in the prompt (default CNLP_RAG_TOP_K) |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `AskResponse` |
| 404 | Not Found | `ErrorResponse` |
| 409 | Conflict | `ErrorResponse` |
| 422 | Validation Error | `HTTPValidationError` |

### `POST /api/v1/rag/retrieve` - Top-K semantic retrieval only (no LLM)

**Request body** (`application/json`): `RetrieveRequest`

| Field | Type | Required | Description |
|---|---|---|---|
| `question` | string | yes |  |
| `top_k` | integer | no |  |
| `strategy` | string | no |  |
| `doc_ids` | list[string] \| null | no |  |
| `document_types` | list[string] \| null | no |  |
| `category_group` | string \| null | no |  |
| `page` | integer \| null | no |  |
| `min_score` | number | no |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `RetrieveResponse` |
| 409 | Conflict | `ErrorResponse` |
| 422 | Validation Error | `HTTPValidationError` |

### `GET /api/v1/rag/config` - Active LLM, prompt and retrieval settings (the API key is never returned)

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `object` |

### `POST /api/v1/rag/llm/test` - Send one tiny prompt to check the OpenRouter key

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `LLMTestResponse` |

## Monitoring

### `GET /api/v1/monitoring/summary` - One-page operational summary

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `days` | query | integer \| null | no | Only the last N days |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `object` |
| 422 | Validation Error | `HTTPValidationError` |

### `GET /api/v1/monitoring/tokens` - Input/output token usage from outputs/llm_calls/*.jsonl

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `group_by` | query | string \| null | no |  |
| `days` | query | integer \| null | no |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `object` |
| 422 | Validation Error | `HTTPValidationError` |

### `GET /api/v1/monitoring/costs` - LLM cost (actual when OpenRouter returns it, otherwise estimated) and projection

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `queries_per_day` | query | integer | no | For the monthly projection |
| `days` | query | integer \| null | no |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `object` |
| 422 | Validation Error | `HTTPValidationError` |

### `GET /api/v1/monitoring/performance` - Document processing time and query latency (from graph run files)

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer \| null | no | Only the newest N runs |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `object` |
| 422 | Validation Error | `HTTPValidationError` |

### `GET /api/v1/monitoring/requests` - API latency and error rates per endpoint (outputs/metrics/)

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `object` |

## Evaluation

### `GET /api/v1/evaluation/kpis` - KPI definitions and targets

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `list[KPIDefinition]` |

### `POST /api/v1/evaluation/score` - Score measured KPI values against targets

**Request body** (`application/json`): `ScoreRequest`

| Field | Type | Required | Description |
|---|---|---|---|
| `run_name` | string | no |  |
| `metrics` | object | yes | Measured values keyed by KPI id |

**Responses**

| Status | Description | Body |
|---|---|---|
| 201 | Successful Response | `EvaluationRun` |
| 422 | Unknown KPI id | `ErrorResponse` |

### `POST /api/v1/evaluation/qa` - Run a gold question set through the RAG query API

Measures KPI-05 (answer accuracy), KPI-06 (citation coverage) and KPI-08 (median latency).

**Request body** (`application/json`): `QAEvaluationRequest`

| Field | Type | Required | Description |
|---|---|---|---|
| `run_name` | string | no |  |
| `items` | list[QAItem] | yes |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 201 | Successful Response | `EvaluationRun` |
| 404 | Unknown doc_id | `ErrorResponse` |
| 422 | Validation Error | `HTTPValidationError` |

### `GET /api/v1/evaluation/runs` - List saved evaluation runs

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `EvaluationRunList` |

### `GET /api/v1/evaluation/runs/{run_id}` - Get one evaluation run

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `run_id` | path | string | yes |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `EvaluationRun` |
| 404 | Run not found | `ErrorResponse` |
| 422 | Validation Error | `HTTPValidationError` |

### `GET /api/v1/evaluation/dataset` - Evaluation dataset summary (data/evaluation/)

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `object` |

### `POST /api/v1/evaluation/suite` - Run the full evaluation suite (classification, extraction, retrieval, answers, tokens, cost, timing)

Runs in throw-away folders (your documents and index are untouched) and logs the results to
outputs/evaluations/suite/<run_id>/. With a real OpenRouter key the answer stage spends tokens:
use `limit`, `skip_answers` or `mock_llm` to control that.

**Request body** (`application/json`): `SuiteRequest`

| Field | Type | Required | Description |
|---|---|---|---|
| `verified_only` | boolean | no | Use only labels a person verified |
| `limit` | integer | no | Max questions for the answer stage (0 = all) |
| `skip_answers` | boolean | no | Skip the LLM stage (no tokens) |
| `mock_llm` | boolean | no | Simulated OpenRouter (offline, no cost) |
| `k` | integer | no |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 201 | Successful Response | `object` |
| 422 | Validation Error | `HTTPValidationError` |

### `GET /api/v1/evaluation/suite/runs` - Evaluation history (outputs/evaluations/history.jsonl)

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer | no |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `list[object]` |
| 422 | Validation Error | `HTTPValidationError` |

### `GET /api/v1/evaluation/suite/runs/{run_id}` - Full metrics of one evaluation run

**Parameters**

| Name | In | Type | Required | Description |
|---|---|---|---|---|
| `run_id` | path | string | yes |  |

**Responses**

| Status | Description | Body |
|---|---|---|
| 200 | Successful Response | `object` |
| 422 | Validation Error | `HTTPValidationError` |

## Schemas

### AgentStep

| Field | Type | Required | Description |
|---|---|---|---|
| `agent` | string | yes |  |
| `name` | string | yes |  |
| `seconds` | number | yes |  |
| `notes` | string | yes |  |

### AskRequest

| Field | Type | Required | Description |
|---|---|---|---|
| `question` | string | yes |  |
| `doc_ids` | list[string] \| null | no |  |
| `document_types` | list[string] \| null | no |  |
| `category_group` | string \| null | no |  |
| `top_k` | integer \| null | no | Chunks in the prompt (default CNLP_RAG_TOP_K) |

### AskResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `run_id` | string | yes |  |
| `question` | string | yes |  |
| `answer` | string | yes |  |
| `status` | string | yes | completed \| needs_review \| failed |
| `review_required` | boolean | yes |  |
| `review_reason` | string | yes |  |
| `confidence` | number | yes |  |
| `evidence_relevance` | number \| null | no | Question vs cited evidence, 0-1 |
| `references` | list[Reference] | yes |  |
| `validation` | object \| null | no |  |
| `llm` | object \| null | no | provider, model, usage, latency, cached |
| `retrieval_strategy` | string \| null | no |  |
| `retrieval_attempts` | integer | no |  |
| `generations` | integer | no |  |
| `route` | list[string] | yes |  |
| `warnings` | list[string] | no |  |
| `rejected_answer` | string \| null | no | LLM draft rejected by validation (audit) |
| `seconds` | number | yes |  |

### CategoryGroupOut

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `name` | string | yes |  |
| `description` | string | yes |  |
| `document_types` | list[string] | yes |  |

### ChunkOut

| Field | Type | Required | Description |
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

### ChunksResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `total` | integer | yes |  |
| `offset` | integer | yes |  |
| `limit` | integer | yes |  |
| `chunking` | object | yes |  |
| `chunks` | list[ChunkOut] | yes |  |

### Citation

| Field | Type | Required | Description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `section` | string | yes |  |
| `start` | integer | yes | Character offset in the normalised document text |
| `end` | integer | yes |  |
| `quote` | string | yes |  |
| `page_start` | integer \| null | no | 1-based page where the quote starts |
| `page_end` | integer \| null | no |  |

### ClassificationAlternative

| Field | Type | Required | Description |
|---|---|---|---|
| `document_type` | string | yes |  |
| `confidence` | number | yes |  |

### ClassificationOut

| Field | Type | Required | Description |
|---|---|---|---|
| `document_type` | string | yes |  |
| `confidence` | number | yes |  |
| `category_group` | string \| null | no |  |
| `method` | string | yes |  |
| `scores` | object | yes |  |
| `evidence` | list[string] | yes |  |
| `alternatives` | list[ClassificationAlternative] | no |  |

### ClassifyRequest

| Field | Type | Required | Description |
|---|---|---|---|
| `text` | string | yes | Raw document text to classify (not stored) |
| `mode` | string \| null | no | Override CNLP_CLASSIFIER_MODE |

### DeleteResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `deleted` | boolean | yes |  |

### DocumentAnswer

| Field | Type | Required | Description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `document_type` | string | yes |  |
| `answer` | string | yes |  |
| `citations` | list[Citation] | yes |  |
| `confidence` | number | yes |  |
| `review_required` | boolean | yes |  |
| `review_reason` | string | yes |  |
| `retrieval_score` | number | yes |  |
| `passages` | list[RetrievedPassage] | no |  |
| `trace` | list[AgentStep] \| null | no |  |

### DocumentDetail

| Field | Type | Required | Description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `file_name` | string | yes |  |
| `document_type` | string | yes |  |
| `type_confidence` | number | yes |  |
| `num_sections` | integer | yes |  |
| `num_entities` | integer | yes |  |
| `num_characters` | integer | yes |  |
| `uploaded_at` | string \| null | no |  |
| `status` | string | no |  |
| `errors` | list[string] | no |  |
| `num_pages` | integer | no |  |
| `num_chunks` | integer | no |  |
| `category_group` | string \| null | no |  |
| `extraction_method` | string \| null | no |  |
| `checksum` | string \| null | no | SHA-256 of the uploaded file |
| `indexed` | boolean | no | Embedded and stored in the vector index |
| `sections` | list[SectionOut] | yes |  |
| `entities` | list[EntityOut] | yes |  |
| `classification` | ClassificationOut \| null | no |  |
| `metadata` | object | no |  |
| `trace` | list[AgentStep] | no |  |
| `text` | string \| null | no | Included when include_text=true |

### DocumentListResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `total` | integer | yes |  |
| `documents` | list[DocumentSummary] | yes |  |

### DocumentSummary

| Field | Type | Required | Description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `file_name` | string | yes |  |
| `document_type` | string | yes |  |
| `type_confidence` | number | yes |  |
| `num_sections` | integer | yes |  |
| `num_entities` | integer | yes |  |
| `num_characters` | integer | yes |  |
| `uploaded_at` | string \| null | no |  |
| `status` | string | no |  |
| `errors` | list[string] | no |  |
| `num_pages` | integer | no |  |
| `num_chunks` | integer | no |  |
| `category_group` | string \| null | no |  |
| `extraction_method` | string \| null | no |  |
| `checksum` | string \| null | no | SHA-256 of the uploaded file |
| `indexed` | boolean | no | Embedded and stored in the vector index |

### DocumentTypeOut

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `name` | string | yes |  |
| `priority` | string | yes |  |
| `description` | string | yes |  |
| `typical_sections` | list[string] | yes |  |
| `key_entities` | list[string] | yes |  |

### EntityOut

| Field | Type | Required | Description |
|---|---|---|---|
| `text` | string | yes |  |
| `label` | string | yes |  |
| `start` | integer | yes |  |
| `end` | integer | yes |  |
| `negated` | boolean | no |  |

### ErrorResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `error` | string | yes |  |
| `detail` | object | no |  |
| `path` | string \| null | no |  |

### EvaluationRun

| Field | Type | Required | Description |
|---|---|---|---|
| `run_id` | string | yes |  |
| `run_name` | string | yes |  |
| `kind` | string | yes |  |
| `created_at` | string | yes |  |
| `evaluator` | string | yes |  |
| `metrics` | object | yes |  |
| `scorecard` | list[KPIScore] | yes |  |
| `summary` | object | yes |  |
| `items` | list[QAItemResult] | no |  |

### EvaluationRunList

| Field | Type | Required | Description |
|---|---|---|---|
| `total` | integer | yes |  |
| `runs` | list[EvaluationRunSummary] | yes |  |

### EvaluationRunSummary

| Field | Type | Required | Description |
|---|---|---|---|
| `run_id` | string | yes |  |
| `run_name` | string | yes |  |
| `kind` | string | yes |  |
| `created_at` | string | yes |  |
| `summary` | object | yes |  |

### GraphAnswer

| Field | Type | Required | Description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `document_type` | string | yes |  |
| `answer` | string | yes |  |
| `citations` | list[Citation] | yes |  |
| `confidence` | number | yes |  |
| `review_required` | boolean | yes |  |
| `review_reason` | string | yes |  |
| `retrieval_score` | number | yes |  |

### GraphIngestResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `received` | integer | yes |  |
| `runs` | list[GraphRunResponse] | yes |  |

### GraphPassage

| Field | Type | Required | Description |
|---|---|---|---|
| `chunk_id` | string | yes |  |
| `doc_id` | string | yes |  |
| `text` | string | yes |  |
| `section` | string | no |  |
| `score` | number | yes |  |
| `source` | string | yes | semantic \| keyword \| hybrid |
| `file_name` | string \| null | no |  |
| `document_type` | string | no |  |
| `page_start` | integer \| null | no |  |
| `page_end` | integer \| null | no |  |

### GraphQueryRequest

| Field | Type | Required | Description |
|---|---|---|---|
| `question` | string | yes |  |
| `doc_ids` | list[string] \| null | no |  |
| `document_types` | list[string] \| null | no |  |
| `category_group` | string \| null | no |  |
| `top_k` | integer \| null | no |  |
| `max_documents` | integer \| null | no |  |

### GraphRunResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `run_id` | string | yes |  |
| `mode` | string | yes |  |
| `status` | string | yes | completed \| needs_review \| failed |
| `route` | list[string] | yes | Nodes visited, in order, with their stage |
| `trace` | list[GraphStep] | yes |  |
| `seconds` | number | yes |  |
| `errors` | list[string] | no |  |
| `warnings` | list[string] | no |  |
| `doc_id` | string \| null | no |  |
| `file_name` | string \| null | no |  |
| `document_type` | string \| null | no |  |
| `type_confidence` | number \| null | no |  |
| `category_group` | string \| null | no |  |
| `num_pages` | integer \| null | no |  |
| `num_chunks` | integer \| null | no |  |
| `num_entities` | integer \| null | no |  |
| `indexed` | boolean \| null | no |  |
| `ingest_checks` | object \| null | no |  |
| `question` | string \| null | no |  |
| `retrieval_strategy` | string \| null | no |  |
| `attempts` | integer | no |  |
| `answer` | string \| null | no |  |
| `best_doc_id` | string \| null | no |  |
| `citations` | list[Citation] | no |  |
| `confidence` | number \| null | no |  |
| `review_required` | boolean \| null | no |  |
| `review_reason` | string \| null | no |  |
| `answers` | list[GraphAnswer] | no |  |
| `retrieved` | list[GraphPassage] | no |  |
| `references` | list[object] | no |  |
| `llm` | object \| null | no |  |
| `validation_report` | object \| null | no |  |
| `rejected_answer` | string \| null | no |  |

### GraphRunSummary

| Field | Type | Required | Description |
|---|---|---|---|
| `run_id` | string | yes |  |
| `mode` | string \| null | no |  |
| `status` | string \| null | no |  |
| `started_at` | string \| null | no |  |
| `finished_at` | string \| null | no |  |
| `doc_id` | string \| null | no |  |
| `file_name` | string \| null | no |  |
| `question` | string \| null | no |  |
| `best_doc_id` | string \| null | no |  |
| `attempts` | integer \| null | no |  |
| `seconds` | number \| null | no |  |
| `route` | list[string] | no |  |

### GraphStep

| Field | Type | Required | Description |
|---|---|---|---|
| `node` | string | yes |  |
| `agent` | string | yes |  |
| `stage` | string \| null | no |  |
| `seconds` | number | yes |  |
| `notes` | string | yes |  |

### GraphStructure

| Field | Type | Required | Description |
|---|---|---|---|
| `nodes` | list[object] | yes |  |
| `edges` | list[object] | yes |  |
| `mermaid` | string | yes |  |
| `settings` | object | yes |  |

### HealthResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `status` | string | no |  |
| `app_name` | string | yes |  |
| `version` | string | yes |  |
| `environment` | string | yes |  |
| `timestamp` | string | yes |  |
| `uptime_seconds` | number | yes |  |

### IndexResult

| Field | Type | Required | Description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `status` | string | yes |  |
| `vectors` | integer | yes |  |
| `seconds` | number | yes |  |
| `reason` | string \| null | no |  |

### IndexStats

| Field | Type | Required | Description |
|---|---|---|---|
| `embedding` | object | yes |  |
| `store` | object | yes |  |
| `documents_in_repository` | integer | yes |  |
| `documents_indexed` | integer | yes |  |
| `documents_not_indexed` | list[string] | yes |  |

### IndexValidationReport

| Field | Type | Required | Description |
|---|---|---|---|
| `passed` | boolean | yes |  |
| `validated_at` | string | yes |  |
| `embedding_model` | string | yes |  |
| `provider` | string | yes |  |
| `documents_checked` | integer | yes |  |
| `documents_not_indexed` | list[string] | yes |  |
| `chunks_expected` | integer | yes |  |
| `chunks_in_store` | integer | yes |  |
| `missing_chunks` | integer | yes |  |
| `unexpected_chunks` | integer | yes |  |
| `text_mismatches` | integer | yes |  |
| `metadata_mismatches` | integer | yes |  |
| `probes` | integer | yes |  |
| `exact_self_retrieval_at_1` | number \| null | yes |  |
| `probes_with_identical_vectors` | integer | no |  |
| `excerpt_probes` | integer | yes |  |
| `excerpt_mrr` | number \| null | yes |  |
| `k` | integer | yes |  |
| `seconds` | number | yes |  |

### IndexedDocument

| Field | Type | Required | Description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `file_name` | string \| null | no |  |
| `document_type` | string \| null | no |  |
| `category_group` | string \| null | no |  |
| `num_pages` | integer \| null | no |  |
| `num_chunks` | integer \| null | no |  |
| `embedding_model` | string \| null | no |  |
| `indexed_at` | string \| null | no |  |

### KPIDefinition

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `name` | string | yes |  |
| `formula` | string | yes |  |
| `target` | number | yes |  |
| `direction` | string | yes |  |
| `unit` | string | yes |  |
| `measured_from` | string | yes |  |

### KPIScore

| Field | Type | Required | Description |
|---|---|---|---|
| `kpi_id` | string | yes |  |
| `name` | string | yes |  |
| `target` | number | yes |  |
| `direction` | string | yes |  |
| `unit` | string | yes |  |
| `measured` | number \| null | no |  |
| `status` | string | yes |  |

### LLMTestResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `ok` | boolean | yes |  |
| `provider` | string | yes |  |
| `model` | string | yes |  |
| `reply` | string \| null | no |  |
| `latency_seconds` | number | yes |  |
| `usage` | object | no |  |
| `error` | object \| null | no |  |

### PageOut

| Field | Type | Required | Description |
|---|---|---|---|
| `page_number` | integer | yes |  |
| `char_start` | integer | yes |  |
| `char_end` | integer | yes |  |
| `n_chars` | integer | yes |  |
| `has_text_layer` | boolean | yes |  |
| `text` | string \| null | no |  |

### PagesResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `num_pages` | integer | yes |  |
| `pages` | list[PageOut] | yes |  |

### QAEvaluationRequest

| Field | Type | Required | Description |
|---|---|---|---|
| `run_name` | string | no |  |
| `items` | list[QAItem] | yes |  |

### QAItem

| Field | Type | Required | Description |
|---|---|---|---|
| `question` | string | yes |  |
| `expected_answer` | string | yes | Text that a correct answer must contain (case-insensitive) |
| `doc_id` | string \| null | no | Restrict this question to one document |

### QAItemResult

| Field | Type | Required | Description |
|---|---|---|---|
| `question` | string | yes |  |
| `expected_answer` | string | yes |  |
| `answer` | string | yes |  |
| `best_doc_id` | string \| null | yes |  |
| `correct` | boolean | yes |  |
| `has_citation` | boolean | yes |  |
| `review_required` | boolean | yes |  |
| `seconds` | number | yes |  |

### QueryRequest

| Field | Type | Required | Description |
|---|---|---|---|
| `question` | string | yes |  |
| `doc_ids` | list[string] \| null | no | Limit the search to these documents. Omit to search all documents. |
| `document_types` | list[string] \| null | no | Limit the search to these document types, e.g. ['lab_report']. |
| `top_k` | integer \| null | no | Passages retrieved per document |
| `max_documents` | integer \| null | no | Documents returned |
| `include_trace` | boolean | no | Return per-agent timings |

### QueryResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `query_id` | string | yes |  |
| `question` | string | yes |  |
| `answer` | string | yes | Best answer across the searched documents |
| `best_doc_id` | string \| null | no |  |
| `review_required` | boolean | yes |  |
| `documents_searched` | integer | yes |  |
| `results` | list[DocumentAnswer] | yes |  |
| `elapsed_seconds` | number | yes |  |
| `engine` | string | yes |  |
| `graph_run_id` | string \| null | no |  |
| `graph_route` | list[string] | no |  |
| `retrieval_attempts` | integer | no |  |

### ReadinessCheck

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes |  |
| `ok` | boolean | yes |  |
| `detail` | string | no |  |

### ReadinessResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `status` | string | yes |  |
| `checks` | list[ReadinessCheck] | yes |  |
| `documents_indexed` | integer | yes | Documents available for querying |

### RebuildRequest

| Field | Type | Required | Description |
|---|---|---|---|
| `force` | boolean | no | Re-embed even unchanged documents |
| `reset` | boolean | no | Drop the current model's collections first |

### RebuildResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `total` | integer | yes |  |
| `indexed` | integer | yes |  |
| `skipped` | integer | yes |  |
| `failed` | integer | yes |  |
| `seconds` | number | yes |  |
| `results` | list[IndexResult] | yes |  |

### RechunkRequest

| Field | Type | Required | Description |
|---|---|---|---|
| `chunk_size` | integer \| null | no |  |
| `chunk_overlap` | integer \| null | no |  |
| `unit` | string \| null | no |  |
| `respect_sections` | boolean \| null | no |  |

### RechunkResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `doc_id` | string | yes |  |
| `chunking` | object | yes |  |
| `num_chunks` | integer | yes |  |
| `avg_size` | number | yes |  |
| `min_size` | integer | yes |  |
| `max_size` | integer | yes |  |
| `preview` | list[ChunkOut] | yes |  |

### Reference

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `doc_id` | string | yes |  |
| `file_name` | string \| null | no |  |
| `document_type` | string \| null | no |  |
| `section` | string \| null | no |  |
| `page_start` | integer \| null | no |  |
| `page_end` | integer \| null | no |  |
| `chunk_id` | string | yes |  |
| `score` | number | yes |  |
| `char_start` | integer | yes | Offset of the supporting sentence in the document text |
| `char_end` | integer | yes |  |
| `quote` | string | yes | The sentence in the chunk that supports the answer |
| `chunk_pages` | string \| null | no | Pages covered by the whole retrieved chunk |
| `evidence_heading` | string \| null | no | Heading the supporting sentence sits under |
| `cited` | boolean | yes | True if the answer cites this source |

### RetrieveRequest

| Field | Type | Required | Description |
|---|---|---|---|
| `question` | string | yes |  |
| `top_k` | integer | no |  |
| `strategy` | string | no |  |
| `doc_ids` | list[string] \| null | no |  |
| `document_types` | list[string] \| null | no |  |
| `category_group` | string \| null | no |  |
| `page` | integer \| null | no |  |
| `min_score` | number | no |  |

### RetrieveResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `question` | string | yes |  |
| `strategy` | string | yes |  |
| `k` | integer | yes |  |
| `embedding_model` | string | yes |  |
| `query_embedding_dim` | integer | yes |  |
| `took_ms` | number | yes |  |
| `warnings` | list[string] | no |  |
| `passages` | list[object] | yes |  |

### RetrievedPassage

| Field | Type | Required | Description |
|---|---|---|---|
| `chunk_id` | string | yes |  |
| `section` | string | yes |  |
| `text` | string | yes |  |
| `score` | number | yes |  |

### ScoreRequest

| Field | Type | Required | Description |
|---|---|---|---|
| `run_name` | string | no |  |
| `metrics` | object | yes | Measured values keyed by KPI id |

### SearchHitOut

| Field | Type | Required | Description |
|---|---|---|---|
| `rank` | integer | yes |  |
| `score` | number | yes | Similarity, higher is better (cosine: 1 - distance) |
| `id` | string | yes |  |
| `doc_id` | string | yes |  |
| `text` | string | yes |  |
| `file_name` | string \| null | no |  |
| `document_type` | string \| null | no |  |
| `category_group` | string \| null | no |  |
| `section` | string \| null | no |  |
| `chunk_index` | integer \| null | no |  |
| `page_start` | integer \| null | no |  |
| `page_end` | integer \| null | no |  |

### SearchRequest

| Field | Type | Required | Description |
|---|---|---|---|
| `query` | string | yes |  |
| `top_k` | integer \| null | no | Defaults to CNLP_SEARCH_TOP_K |
| `scope` | string | no | Search chunks or whole-document cards |
| `doc_ids` | list[string] \| null | no |  |
| `document_types` | list[string] \| null | no |  |
| `category_group` | string \| null | no |  |
| `page` | integer \| null | no | Only chunks that touch this page |
| `min_score` | number \| null | no | Drop hits below this similarity |

### SearchResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `query` | string | yes |  |
| `scope` | string | yes |  |
| `embedding_model` | string | yes |  |
| `provider` | string | yes |  |
| `total` | integer | yes |  |
| `took_ms` | number | yes |  |
| `hits` | list[SearchHitOut] | yes |  |

### SectionOut

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes |  |
| `start` | integer | yes |  |
| `end` | integer | yes |  |
| `text` | string | yes |  |

### SuiteRequest

| Field | Type | Required | Description |
|---|---|---|---|
| `verified_only` | boolean | no | Use only labels a person verified |
| `limit` | integer | no | Max questions for the answer stage (0 = all) |
| `skip_answers` | boolean | no | Skip the LLM stage (no tokens) |
| `mock_llm` | boolean | no | Simulated OpenRouter (offline, no cost) |
| `k` | integer | no |  |

### UploadResponse

| Field | Type | Required | Description |
|---|---|---|---|
| `received` | integer | yes |  |
| `accepted` | integer | yes |  |
| `rejected` | integer | yes |  |
| `results` | list[UploadResult] | yes |  |

### UploadResult

| Field | Type | Required | Description |
|---|---|---|---|
| `file_name` | string | yes |  |
| `accepted` | boolean | yes |  |
| `document` | DocumentSummary \| null | no |  |
| `reason` | string \| null | no |  |
| `duplicate_of` | string \| null | no | Existing doc_id with identical content |
| `graph_run_id` | string \| null | no | LangGraph run file: outputs/graph_runs/<id>.json |
| `graph_route` | list[string] | no |  |

### ValidationRequest

| Field | Type | Required | Description |
|---|---|---|---|
| `k` | integer | no | Top-k used for the excerpt retrieval probe |
| `max_chunks` | integer | no | Sample size for retrieval probes |

## Error format

All errors return `ErrorResponse`:

```json
{"error": "not_found", "detail": "Document 'abc' not found", "path": "/api/v1/documents/abc"}
```

| Status | error | When |
|---|---|---|
| 404 | not_found | Unknown document, doc_id or evaluation run |
| 409 | no_documents | Query with no processed documents to search |
| 422 | validation_error | Request body or parameters fail schema validation |
| 422 | invalid_input | Unknown KPI id in a scorecard request |

## Configuration (environment variables)

| Variable | Default |
|---|---|
| `CNLP_APP_NAME` | `Clinical NLP API` |
| `CNLP_APP_VERSION` | `0.2.0` |
| `CNLP_ENVIRONMENT` | `local` |
| `CNLP_API_PREFIX` | `/api/v1` |
| `CNLP_LOG_LEVEL` | `INFO` |
| `CNLP_HOST` | `127.0.0.1` |
| `CNLP_PORT` | `8000` |
| `CNLP_RELOAD` | `False` |
| `CNLP_CONFIG_DIR` | `config` |
| `CNLP_UPLOADS_DIR` | `data/uploads` |
| `CNLP_SAMPLES_DIR` | `data/samples` |
| `CNLP_OUTPUTS_DIR` | `outputs` |
| `CNLP_DOCS_DIR` | `docs` |
| `CNLP_MAX_UPLOAD_MB` | `10.0` |
| `CNLP_ALLOWED_EXTENSIONS` | `.txt, .pdf, .docx` |
| `CNLP_MAX_PDF_PAGES` | `500` |
| `CNLP_DEDUPLICATE_UPLOADS` | `True` |
| `CNLP_DATASET_DIR` | `data/dataset` |
| `CNLP_CHUNK_SIZE` | `800` |
| `CNLP_CHUNK_OVERLAP` | `120` |
| `CNLP_CHUNK_UNIT` | `chars` |
| `CNLP_CHUNK_RESPECT_SECTIONS` | `True` |
| `CNLP_CLASSIFIER_MODE` | `hybrid` |
| `CNLP_CLASSIFIER_MODEL_PATH` | `outputs/models/document_classifier.pkl` |
| `CNLP_ML_WEIGHT` | `0.5` |
| `CNLP_EMBEDDING_PROVIDER` | `sentence_transformers` |
| `CNLP_EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` |
| `CNLP_EMBEDDING_DEVICE` | `cpu` |
| `CNLP_EMBEDDING_BATCH_SIZE` | `32` |
| `CNLP_EMBEDDING_NORMALIZE` | `True` |
| `CNLP_EMBEDDING_QUERY_PREFIX` | `` |
| `CNLP_EMBEDDING_DOCUMENT_PREFIX` | `` |
| `CNLP_EMBEDDING_CACHE_DIR` | `models/embeddings` |
| `CNLP_EMBEDDING_FALLBACK` | `True` |
| `CNLP_HASHING_DIM` | `1024` |
| `CNLP_VECTOR_STORE_DIR` | `outputs/vector_store` |
| `CNLP_CHROMA_COLLECTION_PREFIX` | `clinical` |
| `CNLP_VECTOR_DISTANCE` | `cosine` |
| `CNLP_AUTO_INDEX` | `True` |
| `CNLP_SEARCH_TOP_K` | `5` |
| `CNLP_SEARCH_MIN_SCORE` | `0.0` |
| `CNLP_ORCHESTRATOR` | `langgraph` |
| `CNLP_GRAPH_RETRIEVAL` | `semantic` |
| `CNLP_GRAPH_MAX_ATTEMPTS` | `2` |
| `CNLP_GRAPH_RECURSION_LIMIT` | `25` |
| `CNLP_GRAPH_FLAG_ABSTENTIONS` | `False` |
| `CNLP_GRAPH_MIN_TERM_COVERAGE` | `0.5` |
| `CNLP_GRAPH_MIN_EVIDENCE` | `0.3` |
| `CNLP_GRAPH_SAVE_RUNS` | `True` |
| `CNLP_ANSWER_MODE` | `llm` |
| `CNLP_LLM_PROVIDER` | `openrouter` |
| `CNLP_OPENROUTER_API_KEY` | `` |
| `CNLP_OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` |
| `CNLP_OPENROUTER_SITE_URL` | `` |
| `CNLP_OPENROUTER_APP_NAME` | `Clinical NLP RAG` |
| `CNLP_LLM_MODEL` | `meta-llama/llama-3.3-70b-instruct` |
| `CNLP_LLM_TEMPERATURE` | `0.1` |
| `CNLP_LLM_TOP_P` | `1.0` |
| `CNLP_LLM_MAX_TOKENS` | `600` |
| `CNLP_LLM_SEED` | `42` |
| `CNLP_LLM_TIMEOUT_SECONDS` | `60.0` |
| `CNLP_LLM_MAX_RETRIES` | `3` |
| `CNLP_LLM_BACKOFF_SECONDS` | `2.0` |
| `CNLP_LLM_FALLBACK_EXTRACTIVE` | `True` |
| `CNLP_LLM_CACHE` | `True` |
| `CNLP_LLM_LOG_CALLS` | `True` |
| `CNLP_LLM_MAX_GENERATION_ATTEMPTS` | `2` |
| `CNLP_LLM_REQUEST_USAGE` | `True` |
| `CNLP_METRICS_LOG_REQUESTS` | `True` |
| `CNLP_EVALUATION_DIR` | `data/evaluation` |
| `CNLP_RAG_TOP_K` | `6` |
| `CNLP_RAG_CONTEXT_CHAR_BUDGET` | `6000` |
| `CNLP_RAG_MIN_SUPPORT` | `0.5` |
| `CNLP_DOCUMENT_PROCESSOR` | `ingestion_pipeline` |
| `CNLP_RAG_ENGINE` | `agent_baseline` |
| `CNLP_EVALUATOR` | `kpi_baseline` |
| `CNLP_TOP_K` | `3` |
| `CNLP_MAX_DOCUMENTS_PER_QUERY` | `5` |
| `CNLP_MIN_ANSWER_CONFIDENCE` | `0.6` |

Set them in the shell or in a `.env` file (see `.env.example`).
