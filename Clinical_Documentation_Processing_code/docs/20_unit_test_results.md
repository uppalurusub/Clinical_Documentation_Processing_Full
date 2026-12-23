# Unit test results

Run `tests_20261216113636_c728e9` (2026-12-16 11:38 UTC). Environment: Python 3.12.10, embedding `hashing`, simulated OpenRouter (tests never call the network).

**Result: PASSED** - 34/34 passed, 0 failed, 0 errors, 0 skipped, 2.24 s.

Command: `python -m pytest -q -p no:cacheprovider -m unit --junitxml=E:\Resumepoints_Projects\EN_RP4_NEW\Clinical_Documentation_Processing\storage\outputs\test_results\tests_20261216113636_c728e9\unit.xml -o junit_family=xunit1`  |  JUnit XML: `outputs/test_results/tests_20261216113636_c728e9/unit.xml`

## By file

| file | covers | tests | passed | failed | seconds |
|---|---|---|---|---|---|
| `tests/unit/test_agents.py` | AG-1..AG-5 agents, extraction rules, query expansion, extractive answerer | 18 | 18 | 0 | 1.93 |
| `tests/unit/test_deploy.py` | storage layout, atomic writes, lock, backup/restore, configure, package | 7 | 7 | 0 | 0.3 |
| `tests/unit/test_evaluation_dataset.py` | evaluation labels and retrieval metric counting | 3 | 3 | 0 | 0.0 |
| `tests/unit/test_testing_tools.py` | tuner choice rules, percentiles, defect verification | 6 | 6 | 0 | 0.01 |

## Test cases

| test | outcome | seconds |
|---|---|---|
| `test_intake_classification_agent_keyword_classifier` | passed | 0.002 |
| `test_extraction_medications_not_lab_values` | passed | 0.001 |
| `test_extraction_two_word_drug_names` | passed | 0.0 |
| `test_extraction_diagnoses_and_vitals` | passed | 0.0 |
| `test_extraction_negation_and_sections` | passed | 0.0 |
| `test_text_extraction_chunking_agent` | passed | 0.033 |
| `test_document_classification_agent_sets_type_on_chunks` | passed | 0.028 |
| `test_keyword_retrieval_agent` | passed | 0.001 |
| `test_embedding_indexing_agent_replaces` | passed | 1.713 |
| `test_query_expansion_abbreviations` | passed | 0.143 |
| `test_qa_and_validation_agents` | passed | 0.0 |
| `test_answer_agent_generate_validate_references` | passed | 0.003 |
| `test_answer_agent_falls_back_on_llm_error` | passed | 0.003 |
| `test_extractive_answerer_abstains` | passed | 0.002 |
| `test_extractive_answerer_lists` | passed | 0.001 |
| `test_reference_prefers_sentence_matching_question` | passed | 0.0 |
| `test_qualifier_words_are_not_required_terms` | passed | 0.0 |
| `test_extractive_prefers_content_over_title` | passed | 0.0 |
| `test_storage_dir_derives_all_persistent_folders` | passed | 0.005 |
| `test_atomic_write_replaces_whole_file_and_cleans_up` | passed | 0.013 |
| `test_truncated_last_jsonl_line_is_skipped` | passed | 0.014 |
| `test_storage_lock_blocks_other_live_process_and_ignores_stale` | passed | 0.042 |
| `test_backup_restore_round_trip` | passed | 0.075 |
| `test_configure_keeps_key_validates_and_backs_up` | passed | 0.057 |
| `test_package_excludes_secrets_and_runtime_data` | passed | 0.091 |
| `test_vital_labels_complete` | passed | 0.0 |
| `test_every_type_has_an_unanswerable_question` | passed | 0.001 |
| `test_retrieval_metrics_count_chunks_once` | passed | 0.0 |
| `test_percentiles` | passed | 0.0 |
| `test_tuning_prefers_cheaper_config_when_quality_ties` | passed | 0.0 |
| `test_validation_tuning_never_trades_accuracy_for_flag_f1` | passed | 0.0 |
| `test_optimized_env_lists_every_setting` | passed | 0.0 |
| `test_defect_verification_uses_test_outcomes` | passed | 0.013 |
| `test_ties_keep_the_value_closest_to_current_settings` | passed | 0.0 |
