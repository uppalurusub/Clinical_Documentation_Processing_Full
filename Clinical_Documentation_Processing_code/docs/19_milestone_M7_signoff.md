# Milestone M7 - Evaluation and Monitoring Ready

**Generated:** 2026-12-16  |  **Run:** `eval_20261216065304_aaaa17`

---

## Automated checks: **READY FOR APPROVAL** (10/10 passed)

| Deliverable | Check | Result | Detail |
|---|---|---|---|
| Evaluation dataset | Labels for all 8 types, entities and questions (incl. unanswerable) | PASS | 48 docs, 327 entities, 186 questions |
| Evaluation dataset | Every label checked against its PDF (auto) and open for manual review | PASS | questions {'auto_checked': 186} |
| Evaluation metrics | Classification accuracy and macro F1 | PASS | acc 1.0, F1 1.0 |
| Evaluation metrics | Extraction precision / recall / F1 per entity type | PASS | F1 (supported) 0.9909 |
| Evaluation metrics | Retrieval precision@k, recall@k, MRR, nDCG | PASS | R@5 0.9783 |
| Evaluation metrics | Answer correctness, relevance, groundedness, citations | PASS | acc 0.9855, relevance 0.1846 |
| Token usage tracking | Input/output tokens captured per LLM call | PASS | 93,800 in / 2,613 out over 248 calls |
| Cost calculation | Cost per call and total (actual or estimated from config/pricing.yaml) | PASS | 0.010216 - 0.057406 USD |
| Execution and performance reports | Document processing time and query latency captured | PASS | p50 0.0332 s/doc, 0.0085 s/query |
| Execution and performance reports | Results logged (metrics.json, CSVs, report, history) | PASS | eval_20261216065304_aaaa17 |

## KPI attainment (informational)

{'met': 8, 'not met': 1, 'not measured': 1}

See `docs/18_evaluation_report.md` for every metric.


## Deliverables

- [x] Evaluation dataset
- [x] Evaluation metrics
- [x] Token usage tracking
- [x] Cost calculation
- [x] Execution and performance reports

## Approval

| Role | Name | Decision | Date |
|---|---|---|---|
| Project owner |  |  |  |
| Reviewer |  |  |  |
