# Evaluation report (Testing and Optimization)

Run `eval_20261216113850_a5bf4f` (2026-12-16T11:44:28.207962+00:00). LLM: `openrouter/meta-llama/llama-3.3-70b-instruct`; embedding: `sentence-transformers/all-MiniLM-L6-v2`.

## Before vs after defect fixes

Before = `eval_20261216064756_239814` (the system as delivered before this stage, same offline setup); after = this run.

| metric | before | after |
|---|---|---|
| Answer accuracy (answerable) | 0.8913 | 0.971 |
| Lookup questions | 0.9314 | 0.9608 |
| List questions | 0.3333 | 1.0 |
| Numeric questions | 1.0 | 1.0 |
| Date questions | 1.0 | 1.0 |
| Unanswerable: correct abstention | 0.2083 | 1.0 |
| Unanswerable: abstained or flagged | 0.875 | 1.0 |
| Citation coverage | 1.0 | 1.0 |
| Hallucination rate (lower is better) | 0.0 | 0.0 |
| Review rate, all answers (lower is better) | n/a | 0.0376 |
| Wrong answers flagged | 7/15 | 0/4 |
| Review flag precision (KPI-10) | 0.1842 | 0.0 |
| Retrieval MRR (semantic, in document) | 0.9079 | 0.9278 |
| Retrieval recall@5 (semantic, in document) | 0.9783 | 0.9855 |
| Extraction F1 (supported types, micro) | 0.911 | 0.9909 |
|   medication F1 | 0.7174 | 0.9268 |
|   diagnosis F1 | 0.0 | 1.0 |
|   vital_sign F1 | 0.0 | 1.0 |
|   lab_value F1 | 1.0 | 1.0 |
|   date F1 | 1.0 | 1.0 |
| Classification macro F1 | 1.0 | 1.0 |
| Avg prompt tokens per LLM call | 397.7 | 481.5 |
| LLM calls | 270 | 272 |

Notes:
* Before the fixes, diagnoses and vital signs were not extracted at all (D-03), and only 6 vital signs were labelled (D-13): the 'after' extraction scores use the completed labels (327 entities).
* 'Wrong answers flagged' now also counts unanswerable questions that were answered (D-13), so the denominator grew; precision is the share of flagged answers that were really wrong.
* Unanswerable questions are scored strictly: a correct abstention counts; an answer from a related sentence that is flagged for review counts in 'abstained or flagged' only.

## KPI scorecard

| KPI | name | target | before | after | status |
|---|---|---|---|---|---|
| KPI-01 | Ingestion success rate | 0.98 | 1.0 | 1.0 | met |
| KPI-02 | Classification macro F1 | 0.9 | 1.0 | 1.0 | met |
| KPI-03 | Entity extraction F1 | 0.8 | 0.911 | 0.9909 | met |
| KPI-04 | Retrieval Recall@5 | 0.85 | 0.9783 | 0.9855 | met |
| KPI-05 | QA answer accuracy | 0.8 | 0.8913 | 0.971 | met |
| KPI-06 | Citation coverage | 0.95 | 1.0 | 1.0 | met |
| KPI-07 | Hallucination rate | 0.05 | 0.0 | 0.0 | met |
| KPI-08 | End-to-end latency per document | 30 | 0.0314 | 0.2157 | met |
| KPI-09 | Review time saved | 0.5 | None | None | not measured |
| KPI-10 | Human-review flag precision | 0.7 | 0.1842 | 0.0 | not met |

## Full evaluation (after)


**Run:** `eval_20261216113850_a5bf4f`  |  **Generated:** 2026-12-16  |  **Duration:** 338.11 s

**LLM:** openrouter / meta-llama/llama-3.3-70b-instruct  |  **Embeddings:** sentence-transformers/all-MiniLM-L6-v2 (sentence_transformers)  |  **Labels:** verified + auto_checked

---

## KPI scorecard

| KPI | Name | Target | Better | Measured | Status |
|---|---|---|---|---|---|
| KPI-01 | Ingestion success rate | 0.98 | higher | 1.0 | met |
| KPI-02 | Classification macro F1 | 0.9 | higher | 1.0 | met |
| KPI-03 | Entity extraction F1 | 0.8 | higher | 0.9909 | met |
| KPI-04 | Retrieval Recall@5 | 0.85 | higher | 0.9855 | met |
| KPI-05 | QA answer accuracy | 0.8 | higher | 0.971 | met |
| KPI-06 | Citation coverage | 0.95 | higher | 1.0 | met |
| KPI-07 | Hallucination rate | 0.05 | lower | 0.0 | met |
| KPI-08 | End-to-end latency per document | 30 | lower | 0.2157 | met |
| KPI-09 | Review time saved | 0.5 | higher | - | not measured |
| KPI-10 | Human-review flag precision | 0.7 | higher | 0.0 | not met |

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
| semantic/in_document | 0.8913 | 0.3502 | 0.2217 | 0.9855 | 0.9855 | 0.9278 | 0.9426 |
| semantic/corpus | 0.1377 | 0.1014 | 0.0942 | 0.4487 | 0.471 | 0.2482 | 0.293 |
| hybrid/in_document | 0.8913 | 0.3696 | 0.2217 | 0.9946 | 1.0 | 0.9457 | 0.9583 |
| hybrid/corpus | 0.1377 | 0.1256 | 0.1 | 0.4771 | 0.4928 | 0.2696 | 0.3184 |

Relevant = chunks of the question's document that contain the labelled evidence. *in_document* filters to that document; *corpus* searches everything (questions do not name a patient, so this is a lower bound). Precision@k is low by construction when a document has one relevant chunk.

## Answer correctness and relevance (186 questions)

| Metric | Value |
|---|---|
| Accuracy (answerable) | 0.971 |
| Mean score (lists: share of items) | 0.971 |
| Mean token F1 vs label | 0.3025 |
| Mean answer relevance (0-1) | 0.7443 |
| Abstains on unanswerable questions | 1.0 |
| Unanswerable: abstained or flagged | 1.0 |
| Grounded (passed validation) | 1.0 |
| Cites a source | 1.0 |
| Cites the right document | 1.0 |
| Cites the labelled page | 1.0 |
| Unsupported content (hallucination) | 0.0 |
| Flagged for review | 0.0507 |
| Wrong answers flagged | 0/4 |
| Flag precision | 0.0 |
| Accuracy by question type | {'date': 1.0, 'list': 1.0, 'lookup': 0.9608, 'numeric': 1.0, 'unanswerable': 1.0} |

## Token usage and cost

| Item | Value |
|---|---|
| LLM calls (billable / cached) | 272 (272 / 0) |
| Input tokens | 130,977 |
| Output tokens | 10,517 |
| Avg tokens per call (in / out) | 481.5 / 38.7 |
| Cost (USD, estimate low - high) | 0.080296 - 0.080296 |
| Calls with actual cost from OpenRouter | 272 |
| Cost per billable call | 0.00029521 |
| Prices as of | 2026-12-16 |

Prices: `config/pricing.yaml`. Estimates are used when OpenRouter does not return the actual cost.

## Execution and performance

| Measure | p50 | p90 | p95 | max | count |
|---|---|---|---|---|---|
| Document processing, s/document | 0.2157 | 0.3806 | 0.4165 | 0.6271 | 48 |
| Query latency, s/query | 1.0876 | 2.9339 | 3.9415 | 10.7519 | 186 |

Documents per minute: 260.4  |  seconds per page: 0.1975  |  ingest wall time: 11.55 s

### Time per node

| Stage | Node | p50 s | p95 s | calls |
|---|---|---|---|---|
| ingest | intake | 0.0183 | 0.0487 | 48 |
| ingest | extraction | 0.0271 | 0.0414 | 48 |
| ingest | retrieval | 0.1674 | 0.343 | 48 |
| ingest | validation | 0.0 | 0.0 | 48 |
| query | retrieval | 0.0263 | 0.041 | 242 |
| query | answer | 0.707 | 2.0935 | 272 |
| query | validation | 0.0178 | 0.0558 | 272 |

### API endpoints

| Endpoint | p50 ms | p95 ms | count | errors |
|---|---|---|---|---|
| POST /api/v1/documents/load-dataset | 11544.35 | 11544.35 | 1 | 0 |
| POST /api/v1/rag/ask | 1098.81 | 3951.695 | 186 | 0 |
