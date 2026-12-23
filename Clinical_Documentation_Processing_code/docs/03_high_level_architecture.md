# High-Level Architecture

**Project:** Clinical NLP - Multi-Agent Clinical Document Review (HH_RP1)  
**Phase:** Phase 1 - Requirement Analysis and Project Planning  
**Version:** 1.0  |  **Owner:** Subrahmanyam Uppaluru  |  **Generated:** 2026-12-16

---

## 1. Architecture Overview

A file-based pipeline of five specialised agents sharing one state object. Documents are read from `data/inbox/`, processed by the agents in order, and every intermediate and final result is written to `outputs/` as JSON/CSV. No database or container infrastructure is used.

```mermaid
flowchart LR
    IN[(data/inbox<br/>TXT / PDF / DOCX)] --> A1
    subgraph Agents[Five-Agent Pipeline]
        A1[AG-1 Intake &<br/>Classification] --> A2[AG-2 Section &<br/>Entity Extraction]
        A2 --> A3[AG-3 Retrieval]
        Q([Reviewer question]) --> A3
        A3 --> A4[AG-4 Question<br/>Answering]
        A4 --> A5[AG-5 Validation<br/>& Review]
        A5 -. low confidence .-> HR{{Human review flag}}
    end
    A2 --> F1[(outputs/documents/*.json<br/>text, type, sections, entities)]
    A3 --> F3[(outputs/index/*<br/>from Phase 3)]
    A5 --> F4[(outputs/answers/*.json)]
```

## 2. Five-Agent Architecture

| ID | Agent | Responsibility | Inputs | Outputs | Tools (baseline -> advanced) |
|---|---|---|---|---|---|
| AG-1 | Intake & Classification Agent | Read files, clean text, chunk with page references, classify document type. Implemented as AG-1.1 TextExtractionChunkingAgent and AG-1.2 DocumentClassificationAgent. | file_path | raw_text, pages, chunks, document_type, type_confidence, classification | PyMuPDF, python-docx, text cleaner, configurable chunker, rules + TF-IDF/LogReg hybrid classifier |
| AG-2 | Section & Entity Extraction Agent | Detect sections and extract clinical entities with negation. | raw_text, document_type | sections, entities | regex rules, spaCy/scispaCy, negspacy, LLM extraction |
| AG-3 | Retrieval Agent | Embed and index chunks, then retrieve passages for a question. Indexing is AG-3.1 EmbeddingIndexingAgent; querying is the ClinicalRetrievalAgent (question embedding, top-K semantic retrieval in ChromaDB, keyword/hybrid fallback). | chunks, question | vector index, retrieved_chunks | Sentence Transformers, ChromaDB (persistent files), keyword baseline |
| AG-4 | Question Answering Agent | Compose an answer from retrieved passages with citations. LLM mode: AnswerGenerationValidationAgent prompts Llama 3.3 70B Instruct (OpenRouter) with numbered sources and attaches document references. | question, retrieved_chunks, entities | answer, citations | extractive baseline, Llama 3.3 70B Instruct via OpenRouter, prompt templates (config/prompts.yaml) |
| AG-5 | Validation & Review Agent | Check grounding and confidence; decide if human review is needed. | answer, citations, retrieved_chunks | confidence, review_required, review_reason | citation and number checks, sentence support, regenerate-once policy, confidence thresholds |

## 3. Orchestration

- **direct**: Plain Python services call the agents in sequence (CNLP_ORCHESTRATOR=direct)
- **langgraph**: Clinical RAG graph (backend/graph) - one LangGraph StateGraph with five nodes (intake, extraction, retrieval, answer, validation), a shared TypedDict state and conditional routing (default)

## 4. Two Main Flows

**Ingestion flow (offline):** AG-1 -> AG-2 -> AG-3 builds document records, entities and the retrieval index.

**Question flow (on request):** question -> AG-3 retrieve -> AG-4 answer with citations -> AG-5 validate -> answer JSON with `review_required`.

## 5. Folder Layout

```text
Clinical_NLP/
|-- config/            YAML: requirements, agents, KPIs, plan (source of truth)
|-- docs/              Generated Phase 1 deliverables (Markdown)
|-- data/
|   |-- samples/       Synthetic sample documents
|   `-- inbox/         Files to process
|-- outputs/           All run outputs (JSON / CSV / index files)
|-- backend/
|   |-- core/          Paths, config loader, models, file store
|   |-- planning/      Validator, traceability, KPI evaluator, doc generator
|   |-- agents/        Agent contracts, five agents, orchestrator
|   `-- run_phase1.py  Phase 1 command-line entry point
`-- tests/             pytest suite
```
