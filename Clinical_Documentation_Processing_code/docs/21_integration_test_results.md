# Integration test results - API integration tests

Run `tests_20261216113636_c728e9` (2026-12-16 11:38 UTC). Environment: Python 3.12.10, embedding `hashing`, simulated OpenRouter (tests never call the network).

**Result: PASSED** - 44/44 passed, 0 failed, 0 errors, 0 skipped, 4.18 s.

Command: `python -m pytest -q -p no:cacheprovider -m integration --junitxml=E:\Resumepoints_Projects\EN_RP4_NEW\Clinical_Documentation_Processing\storage\outputs\test_results\tests_20261216113636_c728e9\integration.xml -o junit_family=xunit1`  |  JUnit XML: `outputs/test_results/tests_20261216113636_c728e9/integration.xml`

## By file

| file | covers | tests | passed | failed | seconds |
|---|---|---|---|---|---|
| `tests/integration/test_api_workflows.py` | upload -> chunks -> search -> answer -> run file -> monitoring | 7 | 7 | 0 | 3.48 |
| `tests/integration/test_document_types.py` | all 8 clinical document types end to end | 8 | 8 | 0 | 0.16 |
| `tests/integration/test_llm_failures.py` | LLM failures, retries, fallback and missing usage metadata | 11 | 11 | 0 | 0.21 |
| `tests/integration/test_qa_scenarios.py` | question-answering scenarios (lookup, list, abbreviations, unanswerable ...) | 10 | 10 | 0 | 0.21 |
| `tests/integration/test_source_references.py` | references match document text, page and chunk | 8 | 8 | 0 | 0.13 |

## Test cases

| test | outcome | seconds |
|---|---|---|
| `test_health_and_readiness` | passed | 2.81 |
| `test_upload_to_answer_journey` | passed | 0.195 |
| `test_query_and_graph_query_agree` | passed | 0.028 |
| `test_rechunk_reindexes_and_stays_answerable` | passed | 0.116 |
| `test_error_contract` | passed | 0.012 |
| `test_evaluation_and_monitoring_endpoints` | passed | 0.065 |
| `test_restart_keeps_documents_and_vectors` | passed | 0.249 |
| `test_document_type_end_to_end[clinical_report]` | passed | 0.02 |
| `test_document_type_end_to_end[lab_report]` | passed | 0.019 |
| `test_document_type_end_to_end[discharge_summary]` | passed | 0.026 |
| `test_document_type_end_to_end[prescription]` | passed | 0.018 |
| `test_document_type_end_to_end[medical_history]` | passed | 0.018 |
| `test_document_type_end_to_end[clinical_trial_protocol]` | passed | 0.02 |
| `test_document_type_end_to_end[case_report_form]` | passed | 0.018 |
| `test_document_type_end_to_end[imaging_report]` | passed | 0.018 |
| `test_missing_usage_is_estimated` | passed | 0.027 |
| `test_null_usage_values_are_estimated` | passed | 0.024 |
| `test_actual_cost_is_used_when_returned` | passed | 0.029 |
| `test_truncated_answer_is_not_accepted` | passed | 0.034 |
| `test_content_filter_is_not_accepted` | passed | 0.017 |
| `test_transient_failures_fall_back_and_flag[timeout]` | passed | 0.014 |
| `test_transient_failures_fall_back_and_flag[server_error]` | passed | 0.013 |
| `test_transient_failures_fall_back_and_flag[malformed]` | passed | 0.013 |
| `test_transient_failures_fall_back_and_flag[empty_choices]` | passed | 0.013 |
| `test_rate_limit_recovers_without_fallback` | passed | 0.013 |
| `test_auth_error_not_retried` | passed | 0.012 |
| `test_scenario[lookup]` | passed | 0.013 |
| `test_scenario[numeric]` | passed | 0.013 |
| `test_scenario[abbreviation]` | passed | 0.012 |
| `test_scenario[abbreviation_rev]` | passed | 0.013 |
| `test_scenario[list]` | passed | 0.015 |
| `test_scenario[unanswerable]` | passed | 0.018 |
| `test_scenario[unanswerable_2]` | passed | 0.019 |
| `test_scenario[type_filter]` | passed | 0.081 |
| `test_scenario[corpus_wide]` | passed | 0.014 |
| `test_scenario[protocol]` | passed | 0.013 |
| `test_references_resolve_to_document_text[What is the impression?]` | passed | 0.013 |
| `test_references_resolve_to_document_text[What was the discharge date?]` | passed | 0.013 |
| `test_references_resolve_to_document_text[What are the allergies?]` | passed | 0.027 |
| `test_references_resolve_to_document_text[Which visit is this?]` | passed | 0.013 |
| `test_references_resolve_to_document_text[What phase is the study?]` | passed | 0.013 |
| `test_references_resolve_to_document_text[What was the blood pressure?]` | passed | 0.014 |
| `test_cited_page_matches_label` | passed | 0.015 |
| `test_graph_citations_use_reference_offsets` | passed | 0.023 |

# Integration test results - Final end-to-end tests (real server, pilot configuration)

Run `tests_20261216113636_c728e9` (2026-12-16 11:38 UTC). Environment: Python 3.12.10, embedding `hashing`, simulated OpenRouter (tests never call the network).

**Result: PASSED** - 9/9 passed, 0 failed, 0 errors, 0 skipped, 32.9 s.

Command: `python -m pytest -q -p no:cacheprovider -m e2e --junitxml=E:\Resumepoints_Projects\EN_RP4_NEW\Clinical_Documentation_Processing\storage\outputs\test_results\tests_20261216113636_c728e9\e2e.xml -o junit_family=xunit1`  |  JUnit XML: `outputs/test_results/tests_20261216113636_c728e9/e2e.xml`

## By file

| file | covers | tests | passed | failed | seconds |
|---|---|---|---|---|---|
| `tests/e2e/test_pilot_e2e.py` | real uvicorn server with config/pilot.env: ingest, demo scenarios, gold answers, lock, restart persistence, backup/restore, monitoring | 9 | 9 | 0 | 32.9 |

## Test cases

| test | outcome | seconds |
|---|---|---|
| `test_01_server_runs_pilot_configuration` | passed | 8.131 |
| `test_02_ingest_all_document_types` | passed | 1.405 |
| `test_03_demo_scenarios_answer_with_sources` | passed | 1.593 |
| `test_04_gold_answers` | passed | 2.137 |
| `test_05_demo_page_and_docs` | passed | 0.528 |
| `test_06_second_server_on_same_storage_is_refused` | passed | 2.91 |
| `test_07_data_survives_restart` | passed | 3.571 |
| `test_08_backup_and_restore` | passed | 11.585 |
| `test_09_monitoring_recorded_the_session` | passed | 1.039 |

# Integration test results - Component regression suites (earlier phases)

Run `tests_20261216113636_c728e9` (2026-12-16 11:38 UTC). Environment: Python 3.12.10, embedding `hashing`, simulated OpenRouter (tests never call the network).

**Result: FAILED** - 98/107 passed, 9 failed, 0 errors, 0 skipped, 50.71 s.

Command: `python -m pytest -q -p no:cacheprovider -m regression --junitxml=E:\Resumepoints_Projects\EN_RP4_NEW\Clinical_Documentation_Processing\storage\outputs\test_results\tests_20261216113636_c728e9\regression.xml -o junit_family=xunit1`  |  JUnit XML: `outputs/test_results/tests_20261216113636_c728e9/regression.xml`

## By file

| file | covers | tests | passed | failed | seconds |
|---|---|---|---|---|---|
| `tests/test_api.py` |  | 20 | 16 | 4 | 6.71 |
| `tests/test_evaluation.py` |  | 9 | 9 | 0 | 8.26 |
| `tests/test_graph.py` |  | 13 | 9 | 4 | 6.16 |
| `tests/test_ingestion.py` |  | 18 | 17 | 1 | 8.44 |
| `tests/test_phase1.py` |  | 12 | 12 | 0 | 0.15 |
| `tests/test_rag.py` |  | 18 | 18 | 0 | 2.68 |
| `tests/test_vector_index.py` |  | 17 | 17 | 0 | 18.3 |

## Failures

* `tests.test_api::test_query_answers_with_citation` - langgraph.errors.GraphRecursionError: Recursion limit of 25 reached without hitting a stop condition. You can increase the limit by setting the `recursion_limit` config key.
For troubleshooting, visit: https://docs.langchain.com/oss/python/langgraph/errors/GRAPH_RECURSION_LIMIT
* `tests.test_api::test_query_scoped_by_type` - langgraph.errors.GraphRecursionError: Recursion limit of 25 reached without hitting a stop condition. You can increase the limit by setting the `recursion_limit` config key.
For troubleshooting, visit: https://docs.langchain.com/oss/python/langgraph/errors/GRAPH_RECURSION_LIMIT
* `tests.test_api::test_query_log_saved` - langgraph.errors.GraphRecursionError: Recursion limit of 25 reached without hitting a stop condition. You can increase the limit by setting the `recursion_limit` config key.
For troubleshooting, visit: https://docs.langchain.com/oss/python/langgraph/errors/GRAPH_RECURSION_LIMIT
* `tests.test_api::test_qa_run_and_list` - langgraph.errors.GraphRecursionError: Recursion limit of 25 reached without hitting a stop condition. You can increase the limit by setting the `recursion_limit` config key.
For troubleshooting, visit: https://docs.langchain.com/oss/python/langgraph/errors/GRAPH_RECURSION_LIMIT
* `tests.test_graph::test_query_workflow` - langgraph.errors.GraphRecursionError: Recursion limit of 25 reached without hitting a stop condition. You can increase the limit by setting the `recursion_limit` config key.
For troubleshooting, visit: https://docs.langchain.com/oss/python/langgraph/errors/GRAPH_RECURSION_LIMIT
* `tests.test_graph::test_retry_on_weak_answer` - langgraph.errors.GraphRecursionError: Recursion limit of 25 reached without hitting a stop condition. You can increase the limit by setting the `recursion_limit` config key.
For troubleshooting, visit: https://docs.langchain.com/oss/python/langgraph/errors/GRAPH_RECURSION_LIMIT
* `tests.test_graph::test_ingest_and_query_single_run` - langgraph.errors.GraphRecursionError: Recursion limit of 25 reached without hitting a stop condition. You can increase the limit by setting the `recursion_limit` config key.
For troubleshooting, visit: https://docs.langchain.com/oss/python/langgraph/errors/GRAPH_RECURSION_LIMIT
* `tests.test_graph::test_query_endpoint_uses_graph` - langgraph.errors.GraphRecursionError: Recursion limit of 25 reached without hitting a stop condition. You can increase the limit by setting the `recursion_limit` config key.
For troubleshooting, visit: https://docs.langchain.com/oss/python/langgraph/errors/GRAPH_RECURSION_LIMIT
* `tests.test_ingestion::test_api_pdf_upload_pages_chunks` - langgraph.errors.GraphRecursionError: Recursion limit of 25 reached without hitting a stop condition. You can increase the limit by setting the `recursion_limit` config key.
For troubleshooting, visit: https://docs.langchain.com/oss/python/langgraph/errors/GRAPH_RECURSION_LIMIT

## Test cases

| test | outcome | seconds |
|---|---|---|
| `test_settings_from_env` | passed | 0.032 |
| `test_health` | passed | 3.188 |
| `test_ready` | passed | 0.024 |
| `test_query_before_upload_returns_409` | passed | 0.029 |
| `test_load_samples_classifies` | passed | 0.887 |
| `test_upload_accepts_and_rejects` | passed | 0.256 |
| `test_document_files_written` | passed | 0.002 |
| `test_get_document_detail` | passed | 0.01 |
| `test_filter_and_types` | passed | 0.021 |
| `test_unknown_document_404` | passed | 0.008 |
| `test_query_answers_with_citation` | failed | 0.24 |
| `test_query_scoped_by_type` | failed | 0.222 |
| `test_query_validation` | passed | 0.013 |
| `test_query_log_saved` | failed | 0.233 |
| `test_kpis` | passed | 0.055 |
| `test_score` | passed | 0.025 |
| `test_qa_run_and_list` | failed | 0.224 |
| `test_documents_survive_restart` | passed | 0.716 |
| `test_delete` | passed | 0.176 |
| `test_openapi_lists_all_routes` | passed | 0.351 |
| `test_metric_functions` | passed | 0.001 |
| `test_judge_answer_types` | passed | 0.001 |
| `test_pricing_actual_estimated_free` | passed | 0.041 |
| `test_usage_tracker_and_projection` | passed | 0.061 |
| `test_request_log_and_performance` | passed | 0.021 |
| `test_dataset_build_labels_and_autocheck` | passed | 0.624 |
| `test_review_import_verifies_and_rejects` | passed | 0.054 |
| `test_full_suite_logs_everything` | passed | 5.835 |
| `test_monitoring_endpoints` | passed | 1.624 |
| `test_state_is_typed_dict_with_reducers` | passed | 0.001 |
| `test_routers` | passed | 0.0 |
| `test_five_nodes_and_edges` | passed | 0.001 |
| `test_upload_runs_ingest_workflow` | passed | 3.489 |
| `test_failed_and_needs_review_ingestion` | passed | 0.368 |
| `test_query_workflow` | failed | 0.232 |
| `test_retry_on_weak_answer` | failed | 0.21 |
| `test_retry_then_give_up_when_nothing_found` | passed | 0.033 |
| `test_ingest_and_query_single_run` | failed | 0.497 |
| `test_query_endpoint_uses_graph` | failed | 0.233 |
| `test_structure_and_runs` | passed | 0.049 |
| `test_extraction_failure_routes_to_validation` | passed | 0.071 |
| `test_direct_orchestrator_still_works` | passed | 0.981 |
| `test_validate_pdf` | passed | 0.091 |
| `test_pymupdf_extracts_pages` | passed | 0.037 |
| `test_cleaner_removes_headers_footers_only_at_edges` | passed | 0.04 |
| `test_cleaner_unicode_and_bullets` | passed | 0.003 |
| `test_chunk_size_overlap_and_pages` | passed | 0.001 |
| `test_chunk_words_unit` | passed | 0.001 |
| `test_chunk_respects_sections` | passed | 0.001 |
| `test_invalid_chunk_config` | passed | 0.001 |
| `test_rules_classify_dataset` | passed | 1.249 |
| `test_unknown_for_unrelated_text` | passed | 0.033 |
| `test_ml_train_save_load_hybrid` | passed | 0.323 |
| `test_hybrid_falls_back_to_rules_without_model` | passed | 0.033 |
| `test_pipeline_multipage_document` | passed | 0.088 |
| `test_api_load_dataset_and_filters` | passed | 5.222 |
| `test_api_pdf_upload_pages_chunks` | failed | 0.515 |
| `test_api_rechunk_and_validation` | passed | 0.484 |
| `test_api_classify_and_categories` | passed | 0.022 |
| `test_api_rejects_bad_pdfs_and_dedupes` | passed | 0.295 |
| `test_requirement_set_is_valid` | passed | 0.082 |
| `test_scope_counts` | passed | 0.001 |
| `test_validator_catches_broken_reference` | passed | 0.003 |
| `test_traceability_covers_every_fr` | passed | 0.001 |
| `test_schedule_is_weekly` | passed | 0.001 |
| `test_kpi_direction` | passed | 0.001 |
| `test_docs_generated` | passed | 0.03 |
| `test_classification[discharge_summary_001-discharge_summary]` | passed | 0.006 |
| `test_classification[lab_report_001-lab_report]` | passed | 0.003 |
| `test_classification[imaging_report_001-imaging_report]` | passed | 0.003 |
| `test_negation` | passed | 0.001 |
| `test_end_to_end` | passed | 0.02 |
| `test_request_format_and_success` | passed | 0.002 |
| `test_rate_limit_then_success_honours_retry_after` | passed | 0.003 |
| `test_server_errors_exhaust_retries` | passed | 0.003 |
| `test_auth_error_is_not_retried` | passed | 0.002 |
| `test_bad_bodies_and_timeout` | passed | 0.004 |
| `test_missing_key` | passed | 0.028 |
| `test_prompt_numbering_budget_and_regenerate` | passed | 0.032 |
| `test_validator_catches_hallucinated_values` | passed | 0.002 |
| `test_ask_grounded_answer_with_references` | passed | 1.32 |
| `test_reference_points_to_the_right_page` | passed | 0.045 |
| `test_cache_reuses_identical_prompt` | passed | 0.042 |
| `test_hallucination_regenerated` | passed | 0.04 |
| `test_persistent_hallucination_rejected_and_flagged` | passed | 0.043 |
| `test_not_enough_information_retries_retrieval` | passed | 0.108 |
| `test_llm_auth_error_falls_back` | passed | 0.032 |
| `test_retrieve_config_and_llm_test` | passed | 0.037 |
| `test_query_endpoint_uses_llm_answers` | passed | 0.039 |
| `test_extractive_answer_mode_still_works` | passed | 0.897 |
| `test_hashing_embedder_normalised_and_deterministic` | passed | 0.002 |
| `test_sentence_transformer_local_model` | passed | 10.77 |
| `test_fallback_when_model_missing` | passed | 0.035 |
| `test_clean_metadata` | passed | 0.001 |
| `test_store_upsert_search_filter_delete` | passed | 0.244 |
| `test_models_never_share_a_collection` | passed | 0.237 |
| `test_persistence_across_clients` | passed | 0.323 |
| `test_agent_indexes_and_replaces` | passed | 0.35 |
| `test_agent_with_sentence_transformer` | passed | 0.292 |
| `test_agent_fails_without_chunks` | passed | 0.143 |
| `test_upload_auto_indexes` | passed | 2.773 |
| `test_search_and_filters` | passed | 0.051 |
| `test_validate_and_rebuild` | passed | 1.25 |
| `test_semantic_rag_query_has_pages` | passed | 0.025 |
| `test_rechunk_reindexes` | passed | 0.25 |
| `test_delete_removes_vectors_and_restart_persists` | passed | 0.827 |
| `test_empty_index_returns_409` | passed | 0.728 |
