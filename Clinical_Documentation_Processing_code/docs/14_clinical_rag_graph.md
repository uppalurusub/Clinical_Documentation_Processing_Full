# Clinical RAG Graph (LangGraph)

**Generated:** 2026-12-16

---

## Diagram

```mermaid
graph TD
    START([START]):::terminal
    END([END]):::terminal
    intake["intake<br/><small>AG-1</small>"]
    extraction["extraction<br/><small>AG-2</small>"]
    retrieval["retrieval<br/><small>AG-3</small>"]
    answer["answer<br/><small>AG-4</small>"]
    validation["validation<br/><small>AG-5</small>"]
    START -->|ingest| intake
    START -->|query| retrieval
    intake -->|ok| extraction
    intake -->|failed| validation
    extraction -->|ok| retrieval
    extraction -->|failed| validation
    retrieval -->|validate / give_up| validation
    retrieval -->|answer| answer
    retrieval -->|retry| retrieval
    answer --> validation
    validation -->|end| END
    validation -->|start_query / retry_retrieval| retrieval
    validation -->|regenerate| answer
    classDef terminal fill:#eeeeee,stroke:#999999
```

## Five processing nodes

| Node | Agent | Responsibility |
|---|---|---|
| `intake` | AG-1 | Text extraction, cleaning, chunking (AG-1.1) and document classification (AG-1.2) |
| `extraction` | AG-2 | Sections and clinical entities; writes the document record and chunk files |
| `retrieval` | AG-3 | Ingest: embed + index in ChromaDB (AG-3.1). Query: semantic, keyword or hybrid search |
| `answer` | AG-4 | LLM answer (Llama 3.3 70B via OpenRouter) from the top-K chunks, or extractive answer |
| `validation` | AG-5 | Ingest quality gate, or answer validation; decides end, query, retry or regenerate |

## Workflows

| Mode | Path |
|---|---|
| ingest | START -> intake -> extraction -> retrieval (index) -> validation -> END |
| query | START -> retrieval -> answer -> validation -> END (or -> retrieval to retry) |
| ingest_and_query | ingest path, then validation -> retrieval -> answer -> validation -> END |

## Conditional routing

| From | Condition | To |
|---|---|---|
| START | ingest | intake |
| START | query | retrieval |
| intake | ok | extraction |
| intake | failed | validation |
| extraction | ok | retrieval |
| extraction | failed | validation |
| retrieval | validate | validation |
| retrieval | answer | answer |
| retrieval | retry | retrieval |
| retrieval | give_up | validation |
| answer | (always) | validation |
| validation | end | END |
| validation | start_query | retrieval |
| validation | retry_retrieval | retrieval |
| validation | regenerate | answer |

Retry policy: attempt 1 uses `CNLP_GRAPH_RETRIEVAL` (`semantic`); later attempts use **hybrid** retrieval (semantic + keyword, reciprocal-rank fusion) with twice the passages. The graph retries when nothing is found or when validation flags the answer, up to `CNLP_GRAPH_MAX_ATTEMPTS` (2). An answer is flagged when AG-5's grounding check fails or the best evidence score is below `CNLP_GRAPH_MIN_EVIDENCE` (0.3).

## Shared state (`backend/graph/state.py`)

| Key | Type | Update rule |
|---|---|---|
| `run_id` | <class 'str'> | replace |
| `mode` | Literal['ingest', 'query', 'ingest_and_query'] | replace |
| `stage` | Literal['ingest', 'query'] | replace |
| `started_at` | <class 'str'> | replace |
| `status` | Literal['running', 'completed', 'needs_review', 'failed'] | replace |
| `next_action` | Literal['end', 'start_query', 'retry_retrieval', 'regenerate'] | replace |
| `doc_id` | <class 'str'> | replace |
| `file_path` | <class 'str'> | replace |
| `file_name` | <class 'str'> | replace |
| `checksum` | <class 'str'> | replace |
| `size_bytes` | <class 'int'> | replace |
| `document` | <class 'DocumentState'> | replace |
| `document_type` | <class 'str'> | replace |
| `type_confidence` | <class 'float'> | replace |
| `category_group` | Optional[str] | replace |
| `num_pages` | <class 'int'> | replace |
| `num_chunks` | <class 'int'> | replace |
| `num_entities` | <class 'int'> | replace |
| `indexed` | <class 'bool'> | replace |
| `index_result` | dict[str, Any] | replace |
| `ingest_checks` | dict[str, Any] | replace |
| `question` | <class 'str'> | replace |
| `doc_ids` | Optional[list[str]] | replace |
| `document_types` | Optional[list[str]] | replace |
| `category_group_filter` | Optional[str] | replace |
| `top_k` | <class 'int'> | replace |
| `max_documents` | <class 'int'> | replace |
| `retrieval_strategy` | Literal['semantic', 'keyword', 'hybrid'] | replace |
| `attempts` | <class 'int'> | replace |
| `max_attempts` | <class 'int'> | replace |
| `retrieved` | list[dict[str, Any]] | replace |
| `answer_states` | list[DocumentState] | replace |
| `answers` | list[dict[str, Any]] | replace |
| `answer` | <class 'str'> | replace |
| `best_doc_id` | Optional[str] | replace |
| `citations` | list[dict[str, Any]] | replace |
| `confidence` | <class 'float'> | replace |
| `review_required` | <class 'bool'> | replace |
| `review_reason` | <class 'str'> | replace |
| `generation` | dict[str, Any] | replace |
| `prompt_messages` | list[dict[str, str]] | replace |
| `gen_attempts` | <class 'int'> | replace |
| `llm` | dict[str, Any] | replace |
| `validation_report` | dict[str, Any] | replace |
| `references` | list[dict[str, Any]] | replace |
| `evidence_relevance` | <class 'float'> | replace |
| `rejected_answer` | Optional[str] | replace |
| `route` | Annotated[list[str], <built-in function add>] | append (operator.add) |
| `trace` | Annotated[list[dict[str, Any]], <built-in function add>] | append (operator.add) |
| `errors` | Annotated[list[str], <built-in function add>] | append (operator.add) |
| `warnings` | Annotated[list[str], <built-in function add>] | append (operator.add) |

`document` and `answer_states` are working objects passed between nodes; they are not written to the run files. Every run is saved as `outputs/graph_runs/<run_id>.json` (route, trace, checks, answer, citations).

## FastAPI connection

| Endpoint | Graph mode |
|---|---|
| POST /api/v1/documents/upload, /load-dataset, /load-samples | ingest (when CNLP_ORCHESTRATOR=langgraph) |
| POST /api/v1/query | query (when CNLP_ORCHESTRATOR=langgraph) |
| POST /api/v1/graph/ingest | ingest |
| POST /api/v1/graph/query | query |
| POST /api/v1/graph/ingest-and-query | ingest_and_query |
| GET /api/v1/graph/structure, /runs, /runs/{run_id} | - |
