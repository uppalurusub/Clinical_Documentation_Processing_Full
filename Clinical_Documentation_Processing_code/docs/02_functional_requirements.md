# Functional Requirements

**Project:** Clinical NLP - Multi-Agent Clinical Document Review (HH_RP1)  
**Phase:** Phase 1 - Requirement Analysis and Project Planning  
**Version:** 1.0  |  **Owner:** Subrahmanyam Uppaluru  |  **Generated:** 2026-12-16

---

## Document Ingestion Use Cases

| ID | Title | Actor | Priority | Document types | Flow | Output |
|---|---|---|---|---|---|---|
| UC-ING-01 | Load documents from a folder | Clinical reviewer | Must | all | Reviewer drops TXT/PDF/DOCX files into data/inbox; system reads and normalises text. | One JSON record per document in outputs/documents/ |
| UC-ING-02 | Classify document type | System | Must | all | System assigns one of the eight document types with a confidence score. | document_type and confidence added to the document record |
| UC-ING-03 | Detect sections | System | Must | all | System splits the text into the type's typical sections. | Ordered list of sections with character offsets |
| UC-ING-04 | Extract clinical entities | System | Must | clinical_report, lab_report, discharge_summary, prescription, medical_history, imaging_report | System extracts the type's key entities with negation status. | Entities JSON with text, label, offsets, negated flag |
| UC-ING-05 | Chunk and index for retrieval | System | Must | all | System chunks sections and stores embeddings in a local file-based index. | Index files in outputs/index/ |

## Question-Answering Use Cases

| ID | Title | Actor | Priority | Document types | Flow | Output |
|---|---|---|---|---|---|---|
| UC-QA-01 | Ask a question about one document | Clinical reviewer | Must | all | Example: 'What medications was the patient discharged on?' | Answer with cited source passages |
| UC-QA-02 | Ask a question across many documents | Clinical reviewer | Should | all | Example: 'Which patients had HbA1c above 7%?' | Answer listing documents and citations |
| UC-QA-03 | Look up protocol criteria | Clinical research associate | Should | clinical_trial_protocol, case_report_form | Example: 'Is a patient with eGFR 40 eligible?' | Matching inclusion/exclusion criteria with citations |
| UC-QA-04 | Summarise a document | Clinical reviewer | Should | discharge_summary, clinical_report, imaging_report, medical_history | Reviewer requests a structured summary. | Section-wise summary with citations |
| UC-QA-05 | Flag answers for human review | System | Must | all | Answers with low confidence or missing citations are flagged. | review_required flag and reason on every answer |

## Functional Requirements

| ID | Title | Description | Priority | Use cases | Agent | Acceptance criterion |
|---|---|---|---|---|---|---|
| FR-01 | File ingestion | Read .txt, .pdf and .docx files from a configured input folder. | Must | UC-ING-01 | AG-1 | Ingestion success rate meets KPI-01; failures are logged with a reason. |
| FR-02 | Text normalisation | Normalise whitespace, encoding and line breaks; keep character offsets. | Must | UC-ING-01 | AG-1 | Normalised text stored with original file name and checksum. |
| FR-03 | Document classification | Classify each document into one of the eight supported types. | Must | UC-ING-02 | AG-1 | Macro F1 meets KPI-02 target on the labelled test set. |
| FR-04 | Section detection | Split documents into typical sections for their type. | Must | UC-ING-03 | AG-2 | Section boundaries match annotation for at least 85% of sections. |
| FR-05 | Entity extraction | Extract diagnoses, medications, doses, labs, procedures and dates. | Must | UC-ING-04 | AG-2 | Entity F1 meets KPI-03 target. |
| FR-06 | Negation detection | Mark entities that are negated or hypothetical. | Should | UC-ING-04 | AG-2 | Negation accuracy of at least 85% on annotated entities. |
| FR-07 | Chunking and local index | Chunk sections and persist a retrieval index as files. | Must | UC-ING-05 | AG-3 | Index rebuilds from files only; Recall@5 meets KPI-04 target. |
| FR-08 | Single-document QA | Answer a question about one document. | Must | UC-QA-01 | AG-4 | Answer accuracy meets KPI-05 target. |
| FR-09 | Multi-document QA | Answer a question across a set of documents. | Should | UC-QA-02, UC-QA-03 | AG-4 | Answer lists every contributing document. |
| FR-10 | Citations | Every answer cites document id, section and character span. | Must | UC-QA-01, UC-QA-02, UC-QA-03, UC-QA-04 | AG-4 | Citation coverage meets KPI-06 target. |
| FR-11 | Summarisation | Produce a section-wise summary of a document. | Should | UC-QA-04 | AG-4 | Reviewer rates at least 80% of summaries as usable. |
| FR-12 | Grounding validation | Check that answer statements are supported by cited text. | Must | UC-QA-05 | AG-5 | Hallucination rate meets KPI-07 target. |
| FR-13 | Human-review flag | Flag low-confidence or ungrounded answers with a reason. | Must | UC-QA-05 | AG-5 | Every answer carries review_required and review_reason; flag precision meets KPI-10. |
| FR-14 | Run outputs as files | Save every run's inputs, outputs and timings as JSON/CSV files. | Must | UC-ING-01, UC-QA-01 | AG-5 | A run can be re-inspected from outputs/ without re-running. |

## Non-Functional Requirements

| ID | Category | Requirement |
|---|---|---|
| NFR-01 | Performance | Process a 5-page document end-to-end in under 30 seconds on a laptop (KPI-08). |
| NFR-02 | Storage | All persistence uses local files (JSON, CSV, Markdown, index files). No database. |
| NFR-03 | Reproducibility | Configuration in YAML; runs are repeatable with a fixed random seed. |
| NFR-04 | Traceability | Each requirement traces to a use case, an agent and a KPI. |
| NFR-05 | Maintainability | Each agent is a separate class behind a common interface; unit tests per agent. |
| NFR-06 | Portability | Runs on Windows and Linux with Python 3.11+ in a virtual environment. |

## Traceability Matrix

| Requirement | Use cases | Agent | KPIs | Document types |
|---|---|---|---|---|
| FR-01 | UC-ING-01 | Intake & Classification Agent | KPI-01 | all |
| FR-02 | UC-ING-01 | Intake & Classification Agent | - | all |
| FR-03 | UC-ING-02 | Intake & Classification Agent | KPI-02 | all |
| FR-04 | UC-ING-03 | Section & Entity Extraction Agent | - | all |
| FR-05 | UC-ING-04 | Section & Entity Extraction Agent | KPI-03 | clinical_report; discharge_summary; imaging_report; lab_report; medical_history; prescription |
| FR-06 | UC-ING-04 | Section & Entity Extraction Agent | - | clinical_report; discharge_summary; imaging_report; lab_report; medical_history; prescription |
| FR-07 | UC-ING-05 | Retrieval Agent | KPI-04 | all |
| FR-08 | UC-QA-01 | Question Answering Agent | KPI-05 | all |
| FR-09 | UC-QA-02; UC-QA-03 | Question Answering Agent | - | all |
| FR-10 | UC-QA-01; UC-QA-02; UC-QA-03; UC-QA-04 | Question Answering Agent | KPI-06 | all |
| FR-11 | UC-QA-04 | Question Answering Agent | - | clinical_report; discharge_summary; imaging_report; medical_history |
| FR-12 | UC-QA-05 | Validation & Review Agent | KPI-07 | all |
| FR-13 | UC-QA-05 | Validation & Review Agent | KPI-10 | all |
| FR-14 | UC-ING-01; UC-QA-01 | Validation & Review Agent | - | all |

Priorities use MoSCoW: Must / Should / Could / Won't.
