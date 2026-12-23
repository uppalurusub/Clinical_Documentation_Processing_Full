# Future enhancements

What comes after the controlled pilot, ordered by horizon. Source: `config/roadmap.yaml` (edit there and run `python -m backend.deploy.enhancements`).

## Summary

| id | enhancement | area | horizon | priority | effort |
|---|---|---|---|---|---|
| FE-01 | Real clinical documents in the evaluation set | Evaluation | After pilot (0-3 months) | high | M (1-3 weeks) |
| FE-02 | Clinician feedback loop | Quality | After pilot (0-3 months) | high | S (under 1 week) |
| FE-03 | OCR for scanned PDFs | Ingestion | After pilot (0-3 months) | high | M (1-3 weeks) |
| FE-08 | Reranking and hybrid retrieval tuning on real data | Retrieval | After pilot (0-3 months) | medium | S (under 1 week) |
| FE-05 | Security and access control | Platform | Production (3-6 months) | high | L (over 3 weeks) |
| FE-04 | Clinical NER and negation models | Extraction | Production (3-6 months) | medium | M (1-3 weeks) |
| FE-06 | Database and multi-user storage | Platform | Production (3-6 months) | medium | L (over 3 weeks) |
| FE-07 | Containers and CI/CD | Operations | Production (3-6 months) | medium | M (1-3 weeks) |
| FE-09 | LLM evaluation with a second model as judge | Evaluation | Production (3-6 months) | medium | S (under 1 week) |
| FE-10 | Model routing and cost controls | LLM | Production (3-6 months) | low | S (under 1 week) |
| FE-11 | Patient timeline and cross-document summaries | Product | Longer term | medium | L (over 3 weeks) |
| FE-12 | EHR integration (FHIR) | Integration | Longer term | medium | L (over 3 weeks) |

## After pilot (0-3 months)

### FE-01 - Real clinical documents in the evaluation set

* **Why:** All KPIs are measured on synthetic documents. Accuracy on real, messier notes is the key pilot question.
* **What:** Collect de-identified pilot documents, label questions and entities with clinicians (review_sheet.csv), re-run the evaluation and tuner.
* **Priority / effort:** high / M (1-3 weeks)
* **Addresses:** known limitation - synthetic data

### FE-02 - Clinician feedback loop

* **Why:** Reviewers already see flagged answers; their verdicts are the best training and evaluation signal.
* **What:** Thumbs up/down and corrected answer on each answer (stored as JSONL), added to the evaluation set weekly.
* **Priority / effort:** high / S (under 1 week)

### FE-03 - OCR for scanned PDFs

* **Why:** Scanned faxes and photographed forms have no text layer today and are rejected.
* **What:** Tesseract/PaddleOCR fallback when a page has no text; keep per-page OCR confidence for review.
* **Priority / effort:** high / M (1-3 weeks)
* **Addresses:** known limitation - no OCR

### FE-08 - Reranking and hybrid retrieval tuning on real data

* **Why:** Higher precision of the top passages lowers cost and improves answers on long documents.
* **What:** Cross-encoder reranker over the top 20, then the tuner with the production embedding model.
* **Priority / effort:** medium / S (under 1 week)


## Production (3-6 months)

### FE-05 - Security and access control

* **Why:** Left out of the pilot by design. Required before any patient data is used beyond a controlled pilot.
* **What:** Authentication (SSO), roles, audit log of every question and document access, encryption at rest, PHI de-identification.
* **Priority / effort:** high / L (over 3 weeks)

### FE-04 - Clinical NER and negation models

* **Why:** Rules cover the pilot templates; real notes use more varied wording.
* **What:** scispaCy / medspaCy models for entities and negation, rules kept as a fallback; SNOMED CT / RxNorm codes.
* **Priority / effort:** medium / M (1-3 weeks)

### FE-06 - Database and multi-user storage

* **Why:** File stores are single-process; several users and workers need concurrent writes.
* **What:** PostgreSQL for records and runs, a vector database server (Chroma server / pgvector / Qdrant), object storage for files.
* **Priority / effort:** medium / L (over 3 weeks)
* **Addresses:** known limitation - single process

### FE-07 - Containers and CI/CD

* **Why:** Repeatable deployments and automated testing on every change.
* **What:** Docker images, test pipeline (unit, integration, e2e, evaluation gate on KPIs), staged releases.
* **Priority / effort:** medium / M (1-3 weeks)

### FE-09 - LLM evaluation with a second model as judge

* **Why:** Word-matching checks miss paraphrased answers; a judge model scores faithfulness and completeness.
* **What:** Faithfulness / answer-relevance scores per answer, cross-checked against clinician labels.
* **Priority / effort:** medium / S (under 1 week)
* **Addresses:** known limitation - lexical answer checks

### FE-10 - Model routing and cost controls

* **Why:** Simple lookups do not need a 70B model.
* **What:** Route short lookups to a smaller model, budget alerts from the cost files, provider failover.
* **Priority / effort:** low / S (under 1 week)


## Longer term

### FE-11 - Patient timeline and cross-document summaries

* **Why:** Clinicians ask about a patient, not a single PDF.
* **What:** Link documents per patient, build a timeline of diagnoses, medications and results, summarise with citations.
* **Priority / effort:** medium / L (over 3 weeks)

### FE-12 - EHR integration (FHIR)

* **Why:** Documents arrive from and answers return to clinical systems.
* **What:** FHIR DocumentReference intake, structured output as FHIR resources, SMART on FHIR app.
* **Priority / effort:** medium / L (over 3 weeks)

## Known limitations these address

* Synthetic, template-based dataset - scores are an upper bound; validate on real de-identified documents.
* English only; no OCR (scanned pages are detected and flagged, not read).
* The offline hashing embedder is lexical; semantic quality needs a Sentence Transformers model.
* The offline extractive answerer quotes sentences; it does not summarise or reason across documents.
* Questions that do not name a patient cannot be resolved across many similar documents (use doc_ids filters).
* Single-process design - file stores and the embedded ChromaDB are not built for several API processes writing at once.
* No authentication, authorisation or encryption (out of scope by design) - do not expose the API publicly.
* LLM answers depend on OpenRouter availability and provider routing; prices in config/pricing.yaml are estimates.
* Answer validation is lexical (citations, numbers, term coverage); it cannot prove clinical correctness.

## Deliberately out of scope for the pilot

Security (authentication, roles, audit, encryption), a database server and Docker were excluded on purpose so the pilot runs on one machine from files. FE-05, FE-06 and FE-07 bring them in before any production use with real patient data.
