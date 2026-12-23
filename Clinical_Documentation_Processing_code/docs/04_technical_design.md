# Technical Design Document

**Project:** Clinical NLP - Multi-Agent Clinical Document Review (HH_RP1)  
**Phase:** Phase 1 - Requirement Analysis and Project Planning  
**Version:** 1.0  |  **Owner:** Subrahmanyam Uppaluru  |  **Generated:** 2026-12-16

---

## 1. Technology Stack

| Layer | Choice | Reason | Phase |
|---|---|---|---|
| Language & runtime | Python 3.11+ in a local .venv | Rich NLP/LLM ecosystem; matches existing projects | 1 |
| Configuration | YAML (PyYAML) | Human-readable single source of truth for requirements and settings | 1 |
| Storage | Local files - JSON, CSV, Markdown, Parquet (optional) | No database required; easy to inspect and version | 1 |
| File parsing | pdfplumber, pypdf, python-docx | Reliable text extraction for PDF and DOCX | 2 |
| Traditional NLP | spaCy, scispaCy, negspacy, NLTK, scikit-learn | Fast, explainable baseline for classification and NER | 2 |
| Embeddings & retrieval | Sentence Transformers (default all-MiniLM-L6-v2) + ChromaDB PersistentClient | Local embeddings; embedded vector store persisted as files, no server process | 4 |
| LLM | Llama 3.3 70B Instruct via OpenRouter (OpenAI-compatible API, httpx client) | Strong open-weight model for grounded answers; one key, provider fallback handled by OpenRouter | 6 |
| API framework | FastAPI + Uvicorn | Typed endpoints, automatic OpenAPI docs, async file uploads | 2 |
| Schemas and settings | Pydantic v2 + pydantic-settings (environment variables, .env) | Validated requests/responses and configuration without code changes | 2 |
| Agent orchestration | LangGraph (StateGraph, TypedDict state, conditional edges) | Explicit state graph for the five agents; retry and hand-over routing; matches pilot experience | 5 |
| Evaluation | Labelled evaluation set (data/evaluation) + metric suite (backend/evaluation), KPI scorecard | Classification, extraction, retrieval and answer quality measured against verified labels | 7 |
| Monitoring | File-based logs (llm_calls, graph_runs, metrics JSONL) + /monitoring endpoints, config/pricing.yaml | Token usage, LLM cost, processing time and latency without a database or external service | 7 |
| User interface (optional) | Streamlit | Quick reviewer-facing demo | 5 |
| Testing | pytest | Unit tests per agent and for configuration validation; unit/integration/regression markers and JUnit XML reports | 1 |
| Performance testing | httpx + uvicorn subprocess (standard library threads) | Latency and throughput of the real HTTP server without extra tools | 8 |
| Deployment | Zip package with SHA-256 manifest + setup/start/backup scripts (bat/sh), one uvicorn process | Controlled pilot on one machine without Docker or a database; repeatable and verifiable | 9 |
| Reporting | python-pptx | Final presentation generated from the evaluation and KPI result files, with native charts | 9 |

## 2. Module Design

| Module | Purpose |
|---|---|
| backend/core/paths.py | All folder paths, created on demand |
| backend/core/config_loader.py | Loads config/*.yaml into typed dataclasses |
| backend/core/models.py | Dataclasses: DocumentType, UseCase, FR, AgentSpec, KPI, ... |
| backend/core/file_store.py | JSON/CSV/Markdown persistence under outputs/ |
| backend/planning/validator.py | Completeness and consistency checks for M1 |
| backend/planning/traceability.py | FR -> use case -> agent -> KPI matrix |
| backend/planning/kpi_evaluator.py | Scores measured metrics against KPI targets |
| backend/planning/project_planner.py | Dated schedule and Mermaid Gantt |
| backend/planning/doc_generator.py | Renders the Phase 1 documents |
| backend/agents/contracts.py | Shared DocumentState and BaseAgent interface |
| backend/agents/*_agent.py | One class per agent (baseline logic in Phase 1) |
| backend/agents/orchestrator.py | Sequential runner; replaced by LangGraph in Phase 4 |

## 3. Shared State Contract

All agents read and write one `DocumentState` dataclass (this maps 1:1 to the LangGraph state in Phase 4).

| Field | Type | Written by |
|---|---|---|
| doc_id, file_path, raw_text | str | AG-1 |
| document_type, type_confidence | str, float | AG-1 |
| sections | list[Section] | AG-2 |
| entities | list[Entity] | AG-2 |
| question | str \| None | caller |
| retrieved_chunks | list[Chunk] | AG-3 |
| answer, citations | str, list[Citation] | AG-4 |
| confidence, review_required, review_reason | float, bool, str | AG-5 |
| trace | list[dict] (agent, seconds, notes) | every agent |

## 4. Agent Interface

```python
class BaseAgent(ABC):
    agent_id: str
    name: str

    def __call__(self, state: DocumentState) -> DocumentState:
        # times the step and appends to state.trace
        ...

    @abstractmethod
    def run(self, state: DocumentState) -> DocumentState: ...
```

## 5. File Storage Design

| Path | Format | Content |
|---|---|---|
| outputs/documents/<doc_id>.json | JSON | Text, type, sections, entities |
| outputs/answers/<doc_id>_<n>.json | JSON | Question, answer, citations, review flag |
| outputs/index/ | FAISS/TF-IDF files | Retrieval index (Phase 3) |
| outputs/phase1/traceability_matrix.csv | CSV | Requirement traceability |
| outputs/phase1/validation_report.json | JSON | M1 validation result |
| outputs/phase1/project_schedule.json | JSON | Dated plan |
| outputs/phase1/kpi_scorecard_template.csv | CSV | KPI scorecard used in later phases |

## 6. Error Handling and Logging

- Unreadable files are skipped and logged with a reason; the run continues (KPI-01).
- Every agent step appends {agent, seconds, notes} to `state.trace` for timing (KPI-08).
- Python `logging` writes to console and `outputs/run.log`.


## 7. Testing Strategy

- Config validation tests: ids unique, references resolve, coverage complete.
- Agent unit tests on synthetic samples, one per agent.
- End-to-end smoke test: sample file -> validated answer JSON.
- KPI evaluation tests for 'higher' and 'lower is better' targets.
