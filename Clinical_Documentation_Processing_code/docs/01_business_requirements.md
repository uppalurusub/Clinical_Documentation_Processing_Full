# Business Requirement Document

**Project:** Clinical NLP - Multi-Agent Clinical Document Review (HH_RP1)  
**Phase:** Phase 1 - Requirement Analysis and Project Planning  
**Version:** 1.0  |  **Owner:** Subrahmanyam Uppaluru  |  **Generated:** 2026-12-16

---

## 1. Problem Statement

Clinical teams spend hours reading long, unstructured documents (discharge summaries, lab reports, trial protocols, imaging reports) to find a handful of facts. Information is scattered across formats and sections, terminology varies, and manual review is slow, inconsistent and hard to audit. The project builds a file-based, five-agent AI system that ingests clinical documents, classifies them, extracts key clinical facts, and answers natural-language questions with answers grounded in the source text.

## 2. Clinical Document Processing Challenges

| ID | Challenge | Detail |
|---|---|---|
| CH-01 | Unstructured free text | Most clinical content is narrative text with no fixed schema. |
| CH-02 | Heterogeneous document types | Eight document types with different layouts, sections and vocabulary. |
| CH-03 | Mixed file formats | Documents arrive as TXT, PDF and DOCX; some PDFs have poor text layers. |
| CH-04 | Medical terminology and abbreviations | Abbreviations (BID, SOB, HbA1c), synonyms and misspellings break keyword search. |
| CH-05 | Negation and context | 'No evidence of pneumonia' must not be read as a pneumonia finding. |
| CH-06 | Long documents | Trial protocols and histories exceed what a reviewer (or an LLM prompt) can scan quickly. |
| CH-07 | Answer trust | Reviewers need every answer traced back to the exact source passage. |
| CH-08 | Slow, inconsistent manual review | Different reviewers extract different facts from the same document. |

## 3. Business Objectives

| ID | Objective |
|---|---|
| OBJ-01 | Ingest and classify the eight supported document types automatically. |
| OBJ-02 | Extract key clinical entities (diagnoses, medications, labs, procedures, dates). |
| OBJ-03 | Answer reviewer questions with cited, source-grounded answers. |
| OBJ-04 | Flag low-confidence or ungrounded answers for human review. |
| OBJ-05 | Benchmark traditional NLP vs LLM vs multi-agent approaches (later phases). |

## 4. Supported Document Types

| Type | Priority | Description | Key entities |
|---|---|---|---|
| Clinical Report | Must | Physician progress or consultation note describing assessment and plan. | diagnosis, symptom, medication, procedure, vital_sign |
| Lab Report | Must | Laboratory test results with values, units and reference ranges. | lab_test, lab_value, unit, reference_range, abnormal_flag, date |
| Discharge Summary | Must | Summary of a hospital stay, treatment given and discharge instructions. | diagnosis, procedure, medication, date, follow_up |
| Prescription | Must | Medication order with drug, dose, route, frequency and duration. | medication, dose, route, frequency, duration |
| Medical History | Should | Past medical, surgical, family and social history of a patient. | diagnosis, procedure, allergy, family_history, social_history |
| Clinical Trial Protocol | Should | Study design document with objectives, eligibility and schedule of assessments. | inclusion_criterion, exclusion_criterion, endpoint, visit, dosage_arm |
| Case Report Form | Could | Structured study data capture form for a subject visit. | subject_id, visit, adverse_event, vital_sign, medication |
| Imaging Report | Should | Radiology report describing technique, findings and impression. | modality, body_part, finding, impression |

Supported file formats: .txt, .pdf, .docx

## 5. Scope

### In scope
- Eight clinical document types (see document_types.yaml)
- TXT, PDF and DOCX input files read from a local folder
- Document classification, section detection, entity extraction
- Single-document and multi-document question answering with citations
- Five-agent orchestration (LangGraph in Phase 4)
- File-based storage (JSON, CSV, Markdown, local vector index files)
- Synthetic or publicly available de-identified sample documents

### Out of scope
- Database servers of any kind
- Containerisation and deployment infrastructure
- Authentication, authorisation and security configuration
- Integration with live EHR/EMR systems
- Clinical decision-making or diagnosis (system assists reviewers only)
- Handwritten-note OCR

## 6. Stakeholders

| Role | Interest |
|---|---|
| Clinical reviewer | Faster, consistent review with traceable answers |
| Clinical data manager | Structured extraction from CRFs and lab reports |
| Clinical research associate | Quick lookup of protocol criteria and schedules |
| AI solutions architect (project owner) | Architecture, benchmark evidence and recommendations |

## 7. Assumptions

- Only synthetic or de-identified documents are used.
- Documents are machine-readable text (no handwriting).
- English-language documents only.
- Runs locally on Windows in a Python virtual environment (.venv).


## 8. Constraints

- No database; all persistence is files on disk.
- No Docker or deployment tooling.
- Single developer, weekly phase cadence.
- LLM usage limited to a configurable provider and token budget.


## 9. Success Criteria and KPIs

| ID | KPI | Formula | Target | Better | Measured from |
|---|---|---|---|---|---|
| KPI-01 | Ingestion success rate | files_processed / files_received | 0.98 | higher | Phase 2 |
| KPI-02 | Classification macro F1 | macro-averaged F1 across eight document types | 0.9 | higher | Phase 2 |
| KPI-03 | Entity extraction F1 | micro F1 on annotated entities (exact span + label) | 0.8 | higher | Phase 2 |
| KPI-04 | Retrieval Recall@5 | questions whose gold passage is in top-5 / total questions | 0.85 | higher | Phase 3 |
| KPI-05 | QA answer accuracy | correct answers / total questions (gold QA set) | 0.8 | higher | Phase 3 |
| KPI-06 | Citation coverage | answers with at least one valid citation / total answers | 0.95 | higher | Phase 3 |
| KPI-07 | Hallucination rate | answers with unsupported statements / total answers | 0.05 | lower | Phase 4 |
| KPI-08 | End-to-end latency per document | median seconds from file read to validated output | 30 | lower | Phase 4 |
| KPI-09 | Review time saved | 1 - (assisted review minutes / manual review minutes) | 0.5 | higher | Phase 5 |
| KPI-10 | Human-review flag precision | flagged answers that were truly wrong / all flagged answers | 0.7 | higher | Phase 4 |
