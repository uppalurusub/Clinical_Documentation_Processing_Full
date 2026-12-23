"""LLM failure handling and missing usage metadata, through the whole API (simulated OpenRouter)."""
import json

import pytest

from backend.monitoring.pricing import Pricing
from backend.monitoring.usage import UsageTracker

MODEL = "meta-llama/llama-3.3-70b-instruct"


def body(content, finish="stop", usage=...):
    b = {"id": "gen-x", "model": MODEL, "choices": [{"finish_reason": finish, "message": {"content": content}}]}
    if usage is not ...:
        b["usage"] = usage
    return b


def lab_q(env):
    g = next(g for g in env.gold if g["document_type"] == "lab_report")
    return g["question"], env.doc("lab_report"), g["expected_answer"]


def last_call(env):
    files = sorted((env.s.outputs_dir / "llm_calls").glob("*.jsonl"))
    return json.loads(files[-1].read_text().splitlines()[-1])


def test_missing_usage_is_estimated(env):                                  # D-07
    q, did, exp = lab_q(env)
    env.mock.queue(body=body(f"The result is {exp} [S1]."))                 # no usage at all
    env.ask(q, doc_ids=[did])
    call = next(json.loads(l) for f in sorted((env.s.outputs_dir / "llm_calls").glob("*.jsonl"))
                for l in f.read_text().splitlines() if f"The result is {exp}" in l)
    u = call["usage"]
    assert u["estimated"] and u["prompt_tokens"] > 50 and u["completion_tokens"] > 0
    cost = Pricing.load(env.s.config_dir).cost("openrouter", MODEL, u)
    assert cost["basis"] == "estimated_tokens" and cost["cost"] > 0


def test_null_usage_values_are_estimated(env):                             # D-07
    q, did, exp = lab_q(env)
    env.mock.queue(body=body(f"Value {exp} [S1].", usage={"prompt_tokens": None, "completion_tokens": "7"}))
    env.ask(q, doc_ids=[did])
    u = last_call(env)["usage"]
    assert u["completion_tokens"] == 7 and u["estimated_fields"] == ["prompt_tokens"]


def test_actual_cost_is_used_when_returned(env):
    q, did, exp = lab_q(env)
    env.mock.queue(body=body(f"Value {exp} [S1].", usage={"prompt_tokens": 400, "completion_tokens": 9, "cost": "0.00031"}))
    env.ask(q, doc_ids=[did])
    rows = UsageTracker(env.s.outputs_dir, Pricing.load(env.s.config_dir)).calls()
    assert any(r["basis"] == "actual" and abs(r["cost"] - 0.00031) < 1e-9 for r in rows)


def test_truncated_answer_is_not_accepted(env):                            # D-08
    q, did, exp = lab_q(env)
    env.mock.queue(body=body(f"The result is {exp} [S1]. In addition the", finish="length",
                             usage={"prompt_tokens": 300, "completion_tokens": 600}))
    a = env.ask(q, doc_ids=[did])
    assert a["generations"] == 2 and "In addition the" not in a["answer"]
    run = env.c.get(f"/api/v1/graph/runs/{a['run_id']}").json()
    assert any("regenerate" in t["notes"] for t in run["trace"])


def test_content_filter_is_not_accepted(env):                              # D-08
    q, did, _ = lab_q(env)
    env.mock.queue(body=body("Filtered [S1].", finish="content_filter")).queue(
        body=body("Filtered [S1].", finish="content_filter"))
    a = env.ask(q, doc_ids=[did])
    assert a["review_required"] and a["rejected_answer"] == "Filtered [S1]."


@pytest.mark.parametrize("failure", ["timeout", "server_error", "malformed", "empty_choices"])
def test_transient_failures_fall_back_and_flag(env, failure):
    q, did, exp = lab_q(env)
    for _ in range(3):                                                       # exhaust max_retries=2
        {"timeout": lambda: env.mock.queue(raise_timeout=True),
         "server_error": lambda: env.mock.queue(status=503),
         "malformed": lambda: env.mock.queue(body={"oops": True}),
         "empty_choices": lambda: env.mock.queue(body={"choices": []})}[failure]()
    a = env.ask(q, doc_ids=[did])
    assert a["llm"]["provider"] == "extractive" and a["review_required"] and exp in a["answer"]
    assert any("llm_" in w for w in a["warnings"])


def test_rate_limit_recovers_without_fallback(env):
    q, did, exp = lab_q(env)
    env.mock.queue(status=429, headers={"Retry-After": "0"})
    a = env.ask(q, doc_ids=[did])
    assert a["llm"]["provider"] == "openrouter" and exp in a["answer"]


def test_auth_error_not_retried(env):
    q, did, _ = lab_q(env)
    n = len(env.mock.requests)
    env.mock.queue(status=401)
    a = env.ask(q, doc_ids=[did])
    assert a["llm"]["provider"] == "extractive" and len(env.mock.requests) - n == 1
