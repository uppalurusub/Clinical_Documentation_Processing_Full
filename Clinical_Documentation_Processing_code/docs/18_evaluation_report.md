# Evaluation, Cost and Performance Report

**Run:** `eval_20261216065304_aaaa17`  |  **Generated:** 2026-12-16  |  **Duration:** 11.87 s

**LLM:** openrouter / meta-llama/llama-3.3-70b-instruct (simulated)  |  **Embeddings:** hashing-1024 (hashing)  |  **Labels:** verified + auto_checked

---

## KPI scorecard

| KPI | Name | Target | Better | Measured | Status |
|---|---|---|---|---|---|
| KPI-01 | Ingestion success rate | 0.98 | higher | 1.0 | met |
| KPI-02 | Classification macro F1 | 0.9 | higher | 1.0 | met |
| KPI-03 | Entity extraction F1 | 0.8 | higher | 0.9909 | met |
| KPI-04 | Retrieval Recall@5 | 0.85 | higher | 0.9783 | met |
| KPI-05 | QA answer accuracy | 0.8 | higher | 0.9855 | met |
| KPI-06 | Citation coverage | 0.95 | higher | 1.0 | met |
| KPI-07 | Hallucination rate | 0.05 | lower | 0.0 | met |
| KPI-08 | End-to-end latency per document | 30 | lower | 0.0332 | met |
| KPI-09 | Review time saved | 0.5 | higher | - | not measured |
| KPI-10 | Human-review flag precision | 0.7 | higher | 0.2759 | not met |

## Evaluation dataset

| Item | Count / status |
|---|---|
| Documents | 48 |
| Entity labels | 327 |
| Questions | 186 ({'lookup': 102, 'unanswerable': 48, 'numeric': 12, 'date': 12, 'list': 12}) |
| Label status (questions) | {'auto_checked': 186} |
| Label status (entities) | {'auto_checked': 327} |

## Document classification (48 documents)

| Metric | Value |
|---|---|
| Accuracy | 1.0 |
| Macro F1 | 1.0 |
| Category group accuracy | 1.0 |
| Accuracy on untitled documents | 1.0 |
| Unknown rate | 0.0 |

| Type | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| case_report_form | 1.0 | 1.0 | 1.0 | 6 |
| clinical_report | 1.0 | 1.0 | 1.0 | 6 |
| clinical_trial_protocol | 1.0 | 1.0 | 1.0 | 6 |
| discharge_summary | 1.0 | 1.0 | 1.0 | 6 |
| imaging_report | 1.0 | 1.0 | 1.0 | 6 |
| lab_report | 1.0 | 1.0 | 1.0 | 6 |
| medical_history | 1.0 | 1.0 | 1.0 | 6 |
| prescription | 1.0 | 1.0 | 1.0 | 6 |

## Extraction against labelled information

| Entity type | Precision | Recall | F1 | TP | FP | FN |
|---|---|---|---|---|---|---|
| date | 1.0 | 1.0 | 1.0 | 57 | 0 | 0 |
| diagnosis | 1.0 | 1.0 | 1.0 | 36 | 0 | 0 |
| lab_value | 1.0 | 1.0 | 1.0 | 43 | 0 | 0 |
| medication | 0.8636 | 1.0 | 0.9268 | 38 | 6 | 0 |
| vital_sign | 1.0 | 1.0 | 1.0 | 153 | 0 | 0 |
| **micro, supported types** | 0.982 | 1.0 | 0.9909 |  |  |  |
| **micro, all labelled types** | 0.982 | 1.0 | 0.9909 |  |  |  |

Supported by the baseline AG-2 extractor: date, diagnosis, lab_value, medication, vital_sign. Diagnoses and vital signs are labelled but not yet extracted, so their recall is 0 by design - they show what the next extractor must add. Section recall: 0.9184.

## Retrieval precision and recall (k = 5, 138 questions, 0 skipped: evidence split across chunks)

| Strategy / scope | P@1 | P@3 | P@5 | R@5 | Hit@5 | MRR | nDCG@5 |
|---|---|---|---|---|---|---|---|
| semantic/in_document | 0.8623 | 0.3333 | 0.213 | 0.9783 | 0.9855 | 0.9079 | 0.92 |
| semantic/corpus | 0.0652 | 0.0628 | 0.0594 | 0.2766 | 0.2971 | 0.1421 | 0.1703 |
| hybrid/in_document | 0.8623 | 0.314 | 0.2 | 0.9263 | 0.942 | 0.885 | 0.8835 |
| hybrid/corpus | 0.0652 | 0.0435 | 0.0391 | 0.1824 | 0.1957 | 0.1012 | 0.1172 |

Relevant = chunks of the question's document that contain the labelled evidence. *in_document* filters to that document; *corpus* searches everything (questions do not name a patient, so this is a lower bound). Precision@k is low by construction when a document has one relevant chunk.

## Answer correctness and relevance (186 questions)

| Metric | Value |
|---|---|
| Accuracy (answerable) | 0.9855 |
| Mean score (lists: share of items) | 0.9855 |
| Mean token F1 vs label | 0.4303 |
| Mean answer relevance (0-1) | 0.1846 |
| Abstains on unanswerable questions | 0.625 |
| Unanswerable: abstained or flagged | 0.9375 |
| Grounded (passed validation) | 1.0 |
| Cites a source | 1.0 |
| Cites the right document | 1.0 |
| Cites the labelled page | 0.9928 |
| Unsupported content (hallucination) | 0.0 |
| Flagged for review | 0.0942 |
| Wrong answers flagged | 16/20 |
| Flag precision | 0.2759 |
| Accuracy by question type | {'date': 1.0, 'list': 0.9167, 'lookup': 0.9902, 'numeric': 1.0, 'unanswerable': 0.625} |

## Token usage and cost

| Item | Value |
|---|---|
| LLM calls (billable / cached) | 248 (248 / 0) |
| Input tokens | 93,800 |
| Output tokens | 2,613 |
| Avg tokens per call (in / out) | 378.2 / 10.5 |
| Cost (USD, estimate low - high) | 0.010216 - 0.057406 |
| Calls with actual cost from OpenRouter | 0 |
| Cost per billable call | 0.00004119 |
| Prices as of | 2026-12-16 |

Prices: `config/pricing.yaml`. Estimates are used when OpenRouter does not return the actual cost.

## Execution and performance

| Measure | p50 | p90 | p95 | max | count |
|---|---|---|---|---|---|
| Document processing, s/document | 0.0332 | 0.0435 | 0.0465 | 0.0565 | 48 |
| Query latency, s/query | 0.0085 | 0.014 | 0.0198 | 0.0303 | 186 |

Documents per minute: 1778.9  |  seconds per page: 0.0289  |  ingest wall time: 1.843 s

### Time per node

| Stage | Node | p50 s | p95 s | calls |
|---|---|---|---|---|
| ingest | intake | 0.0029 | 0.0086 | 48 |
| ingest | extraction | 0.0009 | 0.0019 | 48 |
| ingest | retrieval | 0.0294 | 0.0389 | 48 |
| ingest | validation | 0.0 | 0.0 | 48 |
| query | retrieval | 0.0031 | 0.0055 | 248 |
| query | answer | 0.001 | 0.0034 | 248 |
| query | validation | 0.0007 | 0.0011 | 248 |

### API endpoints

| Endpoint | p50 ms | p95 ms | count | errors |
|---|---|---|---|---|
| POST /api/v1/documents/load-dataset | 1841.09 | 1841.09 | 1 | 0 |
| POST /api/v1/rag/ask | 10.1 | 22.1225 | 186 | 0 |
