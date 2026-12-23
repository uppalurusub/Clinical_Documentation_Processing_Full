"""The Phase 8 tooling itself: tuning choice rules, percentiles, defect verification, optimized.env."""
from backend.optimization.load_test import pct
from backend.optimization.tune import ENV, _best, optimized_env
from backend.testing.system_test import _test_outcomes, defect_report


def test_percentiles():
    v = [0.1 * i for i in range(1, 101)]
    assert pct(v, 50) == round(v[50], 4) and pct(v, 99) == round(v[98], 4) and pct([], 95) == 0.0


def test_tuning_prefers_cheaper_config_when_quality_ties():
    rows = [{"quality": 0.880, "avg_prompt_tokens": 380}, {"quality": 0.878, "avg_prompt_tokens": 320},
            {"quality": 0.860, "avg_prompt_tokens": 200}]
    assert _best(rows, "retrieval")["avg_prompt_tokens"] == 320


def test_validation_tuning_never_trades_accuracy_for_flag_f1():
    rows = [{"flag_f1": 0.9, "answer_accuracy": 0.95, "review_rate": 0.1, "quality": 0.8},
            {"flag_f1": 0.7, "answer_accuracy": 0.99, "review_rate": 0.1, "quality": 0.8}]
    assert _best(rows, "validation", base_accuracy=0.99)["flag_f1"] == 0.7


def test_optimized_env_lists_every_setting():
    chosen = {k: 1 for k in ENV}
    text = optimized_env({"run_id": "r", "at": "t", "embedding": "hashing", "mock_llm": True,
                          "chosen": chosen, "defaults": {**chosen, "chunk_size": 800}})
    assert all(f"{e}=" in text for e in ENV.values()) and "changed from 800" in text
    assert "NOT applied automatically" in text


def test_defect_verification_uses_test_outcomes():
    summary = {"cases": {"unit": [
        {"file": "tests/unit/test_agents.py", "name": "test_extraction_medications_not_lab_values", "outcome": "passed"},
        {"file": "tests/unit/test_agents.py", "name": "test_extraction_two_word_drug_names", "outcome": "failed"}]}}
    assert _test_outcomes(summary)["tests/unit/test_agents.py::test_extraction_two_word_drug_names"] == ["failed"]
    _, rows = defect_report(summary)
    by_id = {r["id"]: r for r in rows}
    assert by_id["D-01"]["verified"] == "yes" and by_id["D-02"]["verified"] == "NO"
    assert by_id["D-07"]["verified"] == "not run"


def test_ties_keep_the_value_closest_to_current_settings():
    rows = [{"graph_min_evidence": 0.2, "flag_f1": 0.97, "answer_accuracy": 0.99, "review_rate": 0.1, "quality": 0.8},
            {"graph_min_evidence": 0.3, "flag_f1": 0.97, "answer_accuracy": 0.99, "review_rate": 0.1, "quality": 0.8}]
    assert _best(rows, "validation", 0.99, {"graph_min_evidence": 0.3})["graph_min_evidence"] == 0.3
