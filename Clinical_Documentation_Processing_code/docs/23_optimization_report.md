# Optimization report

Run `tune_20261216072432_9db2f9` (2026-12-16T07:24:46.046671+00:00), 555.4 s. Embedding: `hashing`; LLM: simulated OpenRouter (offline).

Each trial is a complete evaluation run (all dataset PDFs ingested through the graph, every evaluation question asked through `/rag/ask`).

## Result: defaults vs optimized

| metric | defaults | optimized |
|---|---|---|
| quality | 0.8714 | 0.8747 |
| answer_accuracy | 0.9928 | 0.9928 |
| abstention_accuracy | 0.625 | 0.625 |
| list_accuracy | 0.9167 | 0.9167 |
| mrr | 0.9511 | 0.9644 |
| recall@5 | 0.9928 | 0.971 |
| flag_precision | 1.0 | 1.0 |
| flag_recall | 0.7895 | 0.9474 |
| flag_f1 | 0.8824 | 0.973 |
| review_rate | 0.0806 | 0.0968 |
| avg_prompt_tokens | 361.5 | 271.7 |
| chunks | 113 | 168 |
| cost | 0.009121 | 0.007126 |

## Chosen settings

| setting | default | optimized |
|---|---|---|
| `CNLP_CHUNK_SIZE` | 800 | **500** |
| `CNLP_CHUNK_OVERLAP` | 120 | **60** |
| `CNLP_RAG_TOP_K` | 6 | **3** |
| `CNLP_RAG_CONTEXT_CHAR_BUDGET` | 6000 | **3000** |
| `CNLP_GRAPH_RETRIEVAL` | semantic | **semantic** |
| `CNLP_GRAPH_MIN_EVIDENCE` | 0.3 | **0.3** |
| `CNLP_GRAPH_MIN_TERM_COVERAGE` | 0.5 | **0.6** |

Written to `config/optimized.env` (not applied automatically).

## Stage: chunking (15 trials)

Chosen: `chunk_size=500`, `chunk_overlap=60`

| chunk_size | chunk_overlap | quality | answer_accuracy | abstention_accuracy | list_accuracy | mrr | avg_prompt_tokens | chunks |
|---|---|---|---|---|---|---|---|---|
| 300 | 0 | 0.8672 | 0.9928 | 0.625 | 0.9167 | 0.9344 | 307.3 | 250 |
| 300 | 60 | 0.8667 | 0.9928 | 0.625 | 0.9167 | 0.9322 | 314.0 | 269 |
| 300 | 120 | 0.8634 | 0.9928 | 0.625 | 0.9167 | 0.919 | 323.1 | 327 |
| 500 | 0 | 0.8733 | 0.9928 | 0.625 | 0.9167 | 0.9589 | 322.7 | 160 |
| 500 | 60 | 0.8747 | 0.9928 | 0.625 | 0.9167 | 0.9644 | 327.6 | 168 |
| 500 | 120 | 0.8729 | 0.9928 | 0.625 | 0.9167 | 0.957 | 333.2 | 170 |
| 500 | 200 | 0.8724 | 0.9928 | 0.625 | 0.9167 | 0.9552 | 335.6 | 187 |
| 800 | 0 | 0.8722 | 0.9928 | 0.625 | 0.9167 | 0.9543 | 358.6 | 111 |
| 800 | 60 | 0.8742 | 0.9928 | 0.625 | 0.9167 | 0.9622 | 358.9 | 112 |
| 800 | 120 | 0.8714 | 0.9928 | 0.625 | 0.9167 | 0.9511 | 359.5 | 113 |
| 800 | 200 | 0.8734 | 0.9928 | 0.625 | 0.9167 | 0.9592 | 363.7 | 115 |
| 1200 | 0 | 0.8791 | 0.9928 | 0.625 | 0.9167 | 0.9819 | 382.5 | 86 |
| 1200 | 60 | 0.8791 | 0.9928 | 0.625 | 0.9167 | 0.9819 | 384.9 | 86 |
| 1200 | 120 | 0.8791 | 0.9928 | 0.625 | 0.9167 | 0.9819 | 385.2 | 87 |
| 1200 | 200 | 0.8746 | 0.9928 | 0.625 | 0.9167 | 0.9638 | 385.3 | 88 |

## Stage: retrieval (16 trials)

Chosen: `rag_top_k=3`, `rag_context_char_budget=3000`, `graph_retrieval=semantic`

| rag_top_k | rag_context_char_budget | graph_retrieval | quality | answer_accuracy | abstention_accuracy | list_accuracy | mrr | avg_prompt_tokens | chunks |
|---|---|---|---|---|---|---|---|---|---|
| 3 | 3000 | semantic | 0.8747 | 0.9928 | 0.625 | 0.9167 | 0.9644 | 271.5 | 168 |
| 3 | 3000 | hybrid | 0.8764 | 0.9928 | 0.625 | 0.9167 | 0.971 | 278.1 | 168 |
| 3 | 6000 | semantic | 0.8747 | 0.9928 | 0.625 | 0.9167 | 0.9644 | 274.2 | 168 |
| 3 | 6000 | hybrid | 0.8764 | 0.9928 | 0.625 | 0.9167 | 0.971 | 281.0 | 168 |
| 4 | 3000 | semantic | 0.8747 | 0.9928 | 0.625 | 0.9167 | 0.9644 | 293.3 | 168 |
| 4 | 3000 | hybrid | 0.8764 | 0.9928 | 0.625 | 0.9167 | 0.971 | 294.6 | 168 |
| 4 | 6000 | semantic | 0.8747 | 0.9928 | 0.625 | 0.9167 | 0.9644 | 296.3 | 168 |
| 4 | 6000 | hybrid | 0.8764 | 0.9928 | 0.625 | 0.9167 | 0.971 | 298.6 | 168 |
| 6 | 3000 | semantic | 0.8747 | 0.9928 | 0.625 | 0.9167 | 0.9644 | 324.7 | 168 |
| 6 | 3000 | hybrid | 0.8764 | 0.9928 | 0.625 | 0.9167 | 0.971 | 328.3 | 168 |
| 6 | 6000 | semantic | 0.8747 | 0.9928 | 0.625 | 0.9167 | 0.9644 | 328.0 | 168 |
| 6 | 6000 | hybrid | 0.8764 | 0.9928 | 0.625 | 0.9167 | 0.971 | 332.9 | 168 |
| 8 | 3000 | semantic | 0.8747 | 0.9928 | 0.625 | 0.9167 | 0.9644 | 346.7 | 168 |
| 8 | 3000 | hybrid | 0.8764 | 0.9928 | 0.625 | 0.9167 | 0.971 | 358.0 | 168 |
| 8 | 6000 | semantic | 0.8747 | 0.9928 | 0.625 | 0.9167 | 0.9644 | 356.8 | 168 |
| 8 | 6000 | hybrid | 0.8764 | 0.9928 | 0.625 | 0.9167 | 0.971 | 366.6 | 168 |

## Stage: validation (12 trials)

Chosen: `graph_min_evidence=0.3`, `graph_min_term_coverage=0.6`

| graph_min_evidence | graph_min_term_coverage | flag_f1 | flag_precision | flag_recall | review_rate | answer_accuracy |
|---|---|---|---|---|---|---|
| 0.2 | 0.4 | 0.0 | 0.0 | 0.0 | 0.0 | 0.9855 |
| 0.2 | 0.5 | 0.0 | 0.0 | 0.0 | 0.0 | 0.9855 |
| 0.2 | 0.6 | 0.973 | 1.0 | 0.9474 | 0.0968 | 0.9928 |
| 0.3 | 0.4 | 0.8824 | 1.0 | 0.7895 | 0.0806 | 0.9928 |
| 0.3 | 0.5 | 0.8824 | 1.0 | 0.7895 | 0.0806 | 0.9928 |
| 0.3 | 0.6 | 0.973 | 1.0 | 0.9474 | 0.0968 | 0.9928 |
| 0.4 | 0.4 | 0.8372 | 0.75 | 0.9474 | 0.129 | 0.9928 |
| 0.4 | 0.5 | 0.8372 | 0.75 | 0.9474 | 0.129 | 0.9928 |
| 0.4 | 0.6 | 0.8372 | 0.75 | 0.9474 | 0.129 | 0.9928 |
| 0.5 | 0.4 | 0.4419 | 0.2836 | 1.0 | 0.3602 | 0.9928 |
| 0.5 | 0.5 | 0.4419 | 0.2836 | 1.0 | 0.3602 | 0.9928 |
| 0.5 | 0.6 | 0.4419 | 0.2836 | 1.0 | 0.3602 | 0.9928 |

## How the choice is made

* Chunking and retrieval: highest quality = mean(answer accuracy, abstention accuracy, list accuracy, MRR). Trials within 0.005 of the best count as equal; the one with the fewest prompt tokens (lowest cost) wins.
* Validation thresholds: highest F1 of the review flag, without lowering answer accuracy; ties go to the lower review rate, then to the values closest to the current settings.

## Caveats

* Tuned on the synthetic evaluation set (8 document types). Real documents can favour other values.
* With the offline hashing embedder and simulated LLM, retrieval and answer numbers are a proxy. Re-run `python -m backend.optimization.tune` with Sentence Transformers and an OpenRouter key before adopting the values in production.
