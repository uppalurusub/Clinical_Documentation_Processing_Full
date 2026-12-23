# Defect resolution report

Generated 2026-12-16 11:44 UTC from `config/defects.yaml`; each fix is verified by the tests named in `verified_by` (results from the test run of this system test).

**22 defects**: 22 fixed, 0 mitigated, 0 accepted as known limitations. Fixes verified by passing tests: 22/22.

| id | severity | component | title | status | verified |
|---|---|---|---|---|---|
| D-01 | major | AG-2 extraction (backend/agents/extraction_agent.py) | Medication pattern matches lab values | fixed | yes |
| D-03 | major | AG-2 extraction | Diagnoses and vital signs not extracted | fixed | yes |
| D-04 | major | AG-3 Clinical Retrieval Agent, answer scoring | Clinical abbreviations break retrieval ("BP" vs "blood pressure") | fixed | yes |
| D-05 | major | Offline extractive answerer (LLM fallback), relevance gate | Unanswerable questions answered from partial word overlap | fixed | yes |
| D-07 | major | OpenRouter client, token/cost tracking | Missing usage metadata recorded as zero tokens and zero cost | fixed | yes |
| D-08 | major | Answer Generation and Validation Agent | Truncated or filtered LLM answers accepted | fixed | yes |
| D-09 | major | Validation (AG-5) | Review-flag precision below target (KPI-10) | fixed | yes |
| D-10 | major | Text cleaning (Phase 3) | Body text removed as page header/footer | fixed | yes |
| D-12 | major | Configuration (Phase 6) | API key read from an inline comment in .env | fixed | yes |
| D-14 | major | AG-2 extraction | Negation word captured as part of the drug name | fixed | yes |
| D-19 | major | Ingestion processor (save_document) / POST /documents/{id}/rechunk | Re-chunking erased the document's upload and index metadata | fixed | yes |
| D-21 | major | AG-4 Answer agent (references) / Validation | Correct answers flagged because the reference quoted the wrong copy of a fact | fixed | yes |
| D-02 | minor | AG-2 extraction | Two-word drug names missed | fixed | yes |
| D-06 | minor | Offline extractive answerer | List answers truncated to two items | fixed | yes |
| D-11 | minor | Section detection (Phase 3) | Sentences starting with a section name treated as headings | fixed | yes |
| D-13 | minor | Evaluation (backend/evaluation) | Evaluation labels incomplete for vital signs; flag precision ignored unanswerable questions | fixed | yes |
| D-15 | minor | Hashing embedder (offline fallback) | Offline hashing embedder ranks on stop words and hash collisions | fixed | yes |
| D-16 | minor | RAG API (/rag/ask) | Answer references not traceable to exact text | fixed | yes |
| D-17 | minor | AG-3 Clinical Retrieval Agent | Keyword/hybrid passages referenced chunk ids that are not stored | fixed | yes |
| D-18 | minor | Validation (AG-5) | Correct "not in the documents" answers flagged for review | fixed | yes |
| D-20 | minor | Evaluation (evaluate_retrieval) | Hybrid retrieval recall reported above 1.0 | fixed | yes |
| D-22 | minor | Extractive fallback answerer / query terms | Offline answers returned a document title or abstained on "lab results" | fixed | yes |

## Details

### D-01 - Medication pattern matches lab values

* **Severity / component:** major / AG-2 extraction (backend/agents/extraction_agent.py)
* **Found by:** evaluation suite (21 medication false positives)
* **Problem:** "Creatinine 1.4 mg/dL" and "Hemoglobin 12.9 g/dL" were extracted as medications with doses.
* **Root cause:** The dose unit "mg"/"g" matched the start of "mg/dL"/"g/dL"; nothing stopped the match at a "/".
* **Resolution:** Dose unit must not be followed by "/" or a letter (negative lookahead).
* **Status:** fixed - verified: yes (`tests/unit/test_agents.py::test_extraction_medications_not_lab_values`)

### D-02 - Two-word drug names missed

* **Severity / component:** minor / AG-2 extraction
* **Found by:** evaluation suite (5 medication false negatives)
* **Problem:** "Ferrous sulfate 200 mg" was not extracted.
* **Root cause:** The name pattern required every word to start with a capital letter.
* **Resolution:** Allow a common salt/form word (sulfate, sodium, hydrochloride, ...) as the second word.
* **Status:** fixed - verified: yes (`tests/unit/test_agents.py::test_extraction_two_word_drug_names`)

### D-03 - Diagnoses and vital signs not extracted

* **Severity / component:** major / AG-2 extraction
* **Found by:** evaluation suite (recall 0 for diagnosis and vital_sign)
* **Problem:** Labelled diagnoses (Diagnosis, Past Medical History) and BP/pulse/SpO2 were never extracted.
* **Root cause:** The baseline extractor only had medication, lab, date and frequency patterns.
* **Resolution:** Section-based diagnosis extraction and vital-sign patterns (BP, pulse/heart rate, SpO2, temperature).
* **Status:** fixed - verified: yes (`tests/unit/test_agents.py::test_extraction_diagnoses_and_vitals`)

### D-04 - Clinical abbreviations break retrieval ("BP" vs "blood pressure")

* **Severity / component:** major / AG-3 Clinical Retrieval Agent, answer scoring
* **Found by:** evaluation suite (6/6 blood-pressure questions wrong since Phase 3)
* **Problem:** "What was the blood pressure?" retrieved "Repeat bloods..." instead of "BP 145/73 mmHg".
* **Root cause:** Neither keyword nor hashing/semantic retrieval links an abbreviation to its expansion.
* **Resolution:** config/abbreviations.yaml; questions are expanded before retrieval and terms are normalised when scoring.
* **Status:** fixed - verified: yes (`tests/unit/test_agents.py::test_query_expansion_abbreviations`, `tests/integration/test_qa_scenarios.py::test_scenario`)

### D-05 - Unanswerable questions answered from partial word overlap

* **Severity / component:** major / Offline extractive answerer (LLM fallback), relevance gate
* **Found by:** evaluation suite ("home address?" answered with "Subject ID ...", not flagged)
* **Problem:** One shared word was enough to quote a sentence; the relevance gate passed it.
* **Root cause:** No minimum share of the question's content terms had to be present in the evidence.
* **Resolution:** Generic question words are ignored; the answerer needs >= 60% term coverage, and the graph flags answers whose cited evidence covers < CNLP_GRAPH_MIN_TERM_COVERAGE of the question terms.
* **Status:** fixed - verified: yes (`tests/unit/test_agents.py::test_extractive_answerer_abstains`, `tests/integration/test_qa_scenarios.py::test_scenario`)

### D-06 - List answers truncated to two items

* **Severity / component:** minor / Offline extractive answerer
* **Found by:** evaluation suite (list questions 33% correct)
* **Problem:** "List all discharge medications" returned only the first two medications.
* **Root cause:** The answerer always returned at most two sentences.
* **Resolution:** List questions return every sentence under the best-matching heading (up to 10).
* **Status:** fixed - verified: yes (`tests/unit/test_agents.py::test_extractive_answerer_lists`)

### D-07 - Missing usage metadata recorded as zero tokens and zero cost

* **Severity / component:** major / OpenRouter client, token/cost tracking
* **Found by:** integration test with a provider reply that has no `usage`
* **Problem:** Calls without usage (or with null values) were logged with 0 tokens, under-reporting cost.
* **Root cause:** The client copied `usage` as-is; the tracker treated missing values as 0.
* **Resolution:** Missing or null counts are estimated (about 4 characters per token) and flagged `estimated=true`; cost basis becomes "estimated_tokens".
* **Status:** fixed - verified: yes (`tests/integration/test_llm_failures.py::test_missing_usage_is_estimated`, `tests/integration/test_llm_failures.py::test_null_usage_values_are_estimated`)

### D-08 - Truncated or filtered LLM answers accepted

* **Severity / component:** major / Answer Generation and Validation Agent
* **Found by:** integration test (finish_reason = length / content_filter)
* **Problem:** An answer cut off at max_tokens or stopped by a content filter was returned as complete.
* **Root cause:** finish_reason was logged but never checked.
* **Resolution:** length/content_filter make the answer invalid -> regenerate once -> quoted answer flagged for review.
* **Status:** fixed - verified: yes (`tests/integration/test_llm_failures.py::test_truncated_answer_is_not_accepted`, `tests/integration/test_llm_failures.py::test_content_filter_is_not_accepted`)

### D-09 - Review-flag precision below target (KPI-10)

* **Severity / component:** major / Validation (AG-5)
* **Found by:** evaluation suite (flag precision 0.18, 7/15 wrong answers flagged)
* **Problem:** Many correct answers were flagged and some wrong ones were not.
* **Root cause:** Relevance used raw word overlap including generic question words; threshold not tuned.
* **Resolution:** Term coverage on content words (D-05), correct abstentions no longer flagged (D-18), references quote the sentence that answers the question (D-21), thresholds calibrated by backend/optimization/tune.py. Flag precision 0.18 -> 1.0 at default settings; with config/optimized.env 18/19 wrong answers are flagged (F1 0.97).
* **Status:** fixed - verified: yes (`tests/integration/test_qa_scenarios.py::test_scenario`, `tests/unit/test_agents.py::test_reference_prefers_sentence_matching_question`)

### D-13 - Evaluation labels incomplete for vital signs; flag precision ignored unanswerable questions

* **Severity / component:** minor / Evaluation (backend/evaluation)
* **Found by:** evaluation review after D-03 (correct pulse/SpO2/temperature extractions counted as false positives)
* **Problem:** Only BP was labelled, and KPI-10 counted flags on answerable questions only.
* **Root cause:** Labels were written for the baseline extractor; flag precision excluded abstention cases.
* **Resolution:** Every vital sign in the documents is labelled; wrong answers include answered unanswerable questions.
* **Status:** fixed - verified: yes (`tests/unit/test_evaluation_dataset.py::test_vital_labels_complete`)

### D-14 - Negation word captured as part of the drug name

* **Severity / component:** major / AG-2 extraction
* **Found by:** unit test (tests/unit/test_agents.py)
* **Problem:** "No Aspirin 75 mg" became the medication "No Aspirin 75 mg" with negated=False.
* **Root cause:** The two-word drug-name pattern accepted any capitalised word, including "No".
* **Resolution:** Negation/instruction words (No, Denies, Stop, Hold, ...) cannot start a drug name.
* **Status:** fixed - verified: yes (`tests/unit/test_agents.py::test_extraction_negation_and_sections`)

### D-15 - Offline hashing embedder ranks on stop words and hash collisions

* **Severity / component:** minor / Hashing embedder (offline fallback)
* **Found by:** unit test (blood-pressure chunk ranked below the document header)
* **Problem:** Words such as "what/was/the" dominated similarity for short chunks.
* **Root cause:** The HashingVectorizer kept English stop words.
* **Resolution:** Stop words removed; embedder renamed hashing-v2 so old and new vectors never share a collection.
* **Status:** fixed - verified: yes (`tests/unit/test_agents.py::test_query_expansion_abbreviations`)

### D-16 - Answer references not traceable to exact text

* **Severity / component:** minor / RAG API (/rag/ask)
* **Found by:** integration test (tests/integration/test_source_references.py)
* **Problem:** References had a quote and page but no character offsets, so they could not be checked against the stored document text.
* **Root cause:** The response schema dropped char_start/char_end that the agent already computed.
* **Resolution:** Reference now includes char_start/char_end; tests verify quote == document text at those offsets.
* **Status:** fixed - verified: yes (`tests/integration/test_source_references.py::test_references_resolve_to_document_text`)

### D-17 - Keyword/hybrid passages referenced chunk ids that are not stored

* **Severity / component:** minor / AG-3 Clinical Retrieval Agent
* **Found by:** integration test (tests/integration/test_source_references.py)
* **Problem:** References from the keyword half of hybrid retrieval used internal ids such as "<doc>-s6-sec".
* **Root cause:** The Phase 1 keyword scorer makes its own sentence/section chunks.
* **Resolution:** Each keyword passage is mapped to the stored chunk that contains it.
* **Status:** fixed - verified: yes (`tests/integration/test_source_references.py::test_references_resolve_to_document_text`)

### D-18 - Correct "not in the documents" answers flagged for review

* **Severity / component:** minor / Validation (AG-5)
* **Found by:** integration test (tests/integration/test_qa_scenarios.py::test_scenario[unanswerable])
* **Problem:** Abstentions scored confidence 0 and so always hit the low-confidence review rule.
* **Root cause:** The confidence threshold was applied to answers that are, by design, not answers.
* **Resolution:** The confidence rule applies to answerable replies only; abstentions are flagged only if CNLP_GRAPH_FLAG_ABSTENTIONS=true.
* **Status:** fixed - verified: yes (`tests/integration/test_qa_scenarios.py::test_scenario`)

### D-19 - Re-chunking erased the document's upload and index metadata

* **Severity / component:** major / Ingestion processor (save_document) / POST /documents/{id}/rechunk
* **Found by:** integration test (tests/integration/test_source_references.py)
* **Problem:** After a re-chunk, references from that document had no file name, and the checksum (duplicate detection) and index details were lost.
* **Root cause:** save_document rewrote documents/<id>.json from the pipeline state only.
* **Resolution:** save_document merges fields already in the record that the state does not carry.
* **Status:** fixed - verified: yes (`tests/integration/test_api_workflows.py::test_rechunk_reindexes_and_stays_answerable`)

### D-20 - Hybrid retrieval recall reported above 1.0

* **Severity / component:** minor / Evaluation (evaluate_retrieval)
* **Found by:** evaluation run after D-17 (hybrid recall@3 = 2.50)
* **Problem:** Retrieval metrics counted one stored chunk several times when several keyword passages fell inside it.
* **Root cause:** Ranked list built from passages, not from unique chunks.
* **Resolution:** Passages are reduced to unique chunk ids (first rank kept) before scoring.
* **Status:** fixed - verified: yes (`tests/unit/test_evaluation_dataset.py::test_retrieval_metrics_count_chunks_once`)

### D-21 - Correct answers flagged because the reference quoted the wrong copy of a fact

* **Severity / component:** major / AG-4 Answer agent (references) / Validation
* **Found by:** tuning analysis of flagged answers (18 correct answers flagged; KPI-10)
* **Problem:** Imaging impressions repeat the findings; the reference quoted the Findings sentence, so the question term "impression" was not covered and the answer was flagged. Qualifiers ("primary diagnosis") and "sample" vs "specimen" caused the same.
* **Root cause:** The supporting sentence was chosen by overlap with the answer only; qualifier words were treated as required terms.
* **Resolution:** Among sentences supporting the answer, the one whose text + heading covers the question wins; primary/main/principal/sample/specimen added to generic question words (config/abbreviations.yaml).
* **Status:** fixed - verified: yes (`tests/unit/test_agents.py::test_reference_prefers_sentence_matching_question`, `tests/integration/test_qa_scenarios.py::test_scenario`)

### D-22 - Offline answers returned a document title or abstained on "lab results"

* **Severity / component:** minor / Extractive fallback answerer / query terms
* **Found by:** final end-to-end tests (demo scenarios on newly generated documents)
* **Problem:** For "Which medications are prescribed?" a prescription answered "Medication Order" (the title line); "What are the lab results?" was answered as not in the documents.
* **Root cause:** The title line covered the question term as well as the real medication line and won the tie; "lab" was treated as a required term although reports say "Test Results".
* **Resolution:** Title-like lines (short, no numbers, no end punctuation) lose ties; lab/laboratory added to generic question words.
* **Status:** fixed - verified: yes (`tests/unit/test_agents.py::test_extractive_prefers_content_over_title`, `tests/e2e/test_pilot_e2e.py::test_03_demo_scenarios_answer_with_sources`)

### D-10 - Body text removed as page header/footer

* **Severity / component:** major / Text cleaning (Phase 3)
* **Found by:** development testing
* **Problem:** Sentences repeated near page edges were deleted as headers.
* **Root cause:** Header detection counted any repeated line.
* **Resolution:** Headers/footers must repeat at the same position from the top/bottom of most pages.
* **Status:** fixed - verified: yes (`tests/test_ingestion.py::test_cleaner_removes_headers_footers_only_at_edges`)

### D-11 - Sentences starting with a section name treated as headings

* **Severity / component:** minor / Section detection (Phase 3)
* **Found by:** development testing
* **Problem:** "Patient presented with..." became a "Patient" section.
* **Root cause:** Heading pattern allowed text after the section name.
* **Resolution:** A heading is the section name followed by ":" or end of line.
* **Status:** fixed - verified: yes (`tests/test_ingestion.py::test_chunk_respects_sections`)

### D-12 - API key read from an inline comment in .env

* **Severity / component:** major / Configuration (Phase 6)
* **Found by:** development testing
* **Problem:** "OPENROUTER_API_KEY=   # comment" set the key to the comment text.
* **Root cause:** dotenv treats an inline comment after an empty value as the value.
* **Resolution:** Comment moved to its own line in .env.example.
* **Status:** fixed - verified: yes (`tests/test_rag.py::test_missing_key`)

## Known limitations

* Synthetic, template-based dataset - scores are an upper bound; validate on real de-identified documents.
* English only; no OCR (scanned pages are detected and flagged, not read).
* The offline hashing embedder is lexical; semantic quality needs a Sentence Transformers model.
* The offline extractive answerer quotes sentences; it does not summarise or reason across documents.
* Questions that do not name a patient cannot be resolved across many similar documents (use doc_ids filters).
* Single-process design - file stores and the embedded ChromaDB are not built for several API processes writing at once.
* No authentication, authorisation or encryption (out of scope by design) - do not expose the API publicly.
* LLM answers depend on OpenRouter availability and provider routing; prices in config/pricing.yaml are estimates.
* Answer validation is lexical (citations, numbers, term coverage); it cannot prove clinical correctness.
