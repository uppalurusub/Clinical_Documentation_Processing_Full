"""Evaluation, token/cost tracking and monitoring tests (offline: hashing embeddings, simulated LLM)."""
import csv
import json

import pytest
from fastapi.testclient import TestClient

from backend.api.main import create_app
from backend.core.settings import Settings
from backend.dataset.generate_dataset import generate
from backend.evaluation import dataset as ds
from backend.evaluation.evaluators import judge_answer
from backend.evaluation.metrics import classification_report, percentiles, prf, ranking_metrics, token_f1
from backend.evaluation.run import history, run_suite
from backend.monitoring.performance import PerformanceMonitor, RequestLog
from backend.monitoring.pricing import Pricing
from backend.monitoring.usage import UsageTracker

MODEL = "meta-llama/llama-3.3-70b-instruct"


# ---------------- metrics ----------------
def test_metric_functions():
    assert prf(8, 2, 0)["precision"] == 0.8 and prf(8, 2, 0)["recall"] == 1.0
    rep = classification_report(["a", "a", "b"], ["a", "b", "b"])
    assert rep["accuracy"] == round(2 / 3, 4) and rep["confusion"]["a"] == {"a": 1, "b": 1}
    m = ranking_metrics([False, True, False, False, True], 2, (1, 3, 5))
    assert m["precision@1"] == 0 and m["recall@5"] == 1.0 and m["mrr"] == 0.5 and m["hit@3"] == 1.0
    assert token_f1("HbA1c 7.4 %", "7.4") > 0 and token_f1("x", "") == 0.0
    p = percentiles([1, 2, 3, 4, 100])
    assert p["p50"] == 3 and p["max"] == 100


def test_judge_answer_types():
    base = {"answerable": True, "items": []}
    assert judge_answer({**base, "type": "numeric", "expected_answer": "7.4"}, "HbA1c 7.4 % [S1]")["correct"]
    assert not judge_answer({**base, "type": "numeric", "expected_answer": "7.4"}, "HbA1c 17.4 %")["correct"]
    lst = judge_answer({**base, "type": "list", "expected_answer": "A", "items": ["Metformin", "Amlodipine"]},
                       "Metformin 500 mg [S1].")
    assert lst["score"] == 0.5 and not lst["correct"]
    una = {"answerable": False, "type": "unanswerable", "expected_answer": ds.INSUFFICIENT, "items": []}
    assert judge_answer(una, "The provided documents do not contain enough information to answer this question.")["correct"]


# ---------------- pricing, usage, performance ----------------
def test_pricing_actual_estimated_free(tmp_path):
    p = Pricing.load(Settings().config_dir)
    est = p.cost("openrouter", MODEL, {"prompt_tokens": 1_000_000, "completion_tokens": 0})
    assert est["basis"] == "estimated" and est["cost"] == p.rates(MODEL)["input_per_million"] and est["cost_high"] >= est["cost"]
    assert p.cost("openrouter", MODEL, {"prompt_tokens": 10, "cost": 0.0042})["cost"] == 0.0042
    assert p.cost("openrouter", MODEL, {"prompt_tokens": 10}, cached=True)["cost"] == 0
    assert p.cost("extractive", "extractive-quote", {"prompt_tokens": 10})["billable"] is False


def test_usage_tracker_and_projection(tmp_path):
    d = tmp_path / "llm_calls"
    d.mkdir()
    lines = [{"at": "2026-12-16T10:00:00+00:00", "run_id": "r1", "provider": "openrouter", "model": MODEL,
              "cached": False, "usage": {"prompt_tokens": 1000, "completion_tokens": 100}, "latency": 1.2},
             {"at": "2026-12-16T10:01:00+00:00", "run_id": "r2", "provider": "openrouter", "model": MODEL,
              "cached": True, "usage": {"prompt_tokens": 1000, "completion_tokens": 100}, "latency": 0},
             {"at": "2026-12-16T10:02:00+00:00", "run_id": "r3", "provider": "extractive", "model": "extractive-quote",
              "cached": False, "usage": {"prompt_tokens": 50, "completion_tokens": 5}, "latency": 0}]
    (d / "2026-12-16.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    u = UsageTracker(tmp_path, Pricing.load(Settings().config_dir))
    s = u.summary(group_by="provider")
    t = s["totals"]
    assert t["calls"] == 3 and t["billable_calls"] == 1 and t["prompt_tokens"] == 1000 and t["tokens_saved_by_cache"] == 1100
    assert set(s["groups"]) == {"openrouter", "extractive"} and t["cost"] > 0
    pr = u.projection(1000)
    assert pr["monthly_cost"] == pytest.approx(t["cost"] * 1000 * 30, rel=1e-3)


def test_request_log_and_performance(tmp_path):
    log = RequestLog(tmp_path)
    log.write("GET", "/api/v1/x", "/api/v1/x", 200, 12.0)
    log.write("GET", "/api/v1/x", "/api/v1/x", 500, 30.0)
    r = PerformanceMonitor(tmp_path).requests()
    assert r["requests"] == 2 and r["error_rate_5xx"] == 0.5 and r["by_endpoint"]["GET /api/v1/x"]["count"] == 2


# ---------------- dataset + review workflow + full suite ----------------
@pytest.fixture(scope="module")
def small(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("evalset")
    generate(tmp / "dataset", per_type=1, seed=9)
    res = ds.build(tmp / "dataset", tmp / "evaluation", per_type=1, seed=9)
    return tmp, res


def test_dataset_build_labels_and_autocheck(small):
    tmp, res = small
    assert res["documents"] == 8 and res["question_types"]["unanswerable"] == 8
    assert set(res["status_questions"]) == {"auto_checked"} and res["entities"] > 0
    data = ds.load(tmp / "evaluation")
    q = next(q for q in data["questions"] if q["answerable"])
    assert q["page"] >= 1 and q["section"]
    assert (tmp / "evaluation" / "review_sheet.csv").exists() and (tmp / "evaluation" / "README.md").exists()


def test_review_import_verifies_and_rejects(small):
    tmp, _ = small
    sheet = tmp / "evaluation" / "review_sheet.csv"
    rows = list(csv.DictReader(open(sheet, encoding="utf-8")))
    qa = [r for r in rows if r["item_id"].startswith("qa:")]
    qa[0].update(status="verified", reviewer="Reviewer A")
    qa[1].update(status="rejected", reviewer="Reviewer A", notes="wrong page")
    with open(sheet, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    res = ds.import_review(tmp / "evaluation")
    assert res["changed"] == {"verified": 1, "rejected": 1}
    data = ds.load(tmp / "evaluation")
    by = {q["qid"]: q for q in data["questions"]}
    v, r = by[qa[0]["item_id"][3:]], by[qa[1]["item_id"][3:]]
    assert v["verified_by"] == "Reviewer A" and ds.usable(v, verified_only=True)
    assert not ds.usable(r) and not ds.usable(by[qa[2]["item_id"][3:]], verified_only=True)


def test_full_suite_logs_everything(small, tmp_path):
    tmp, _ = small
    s = Settings(outputs_dir=tmp_path / "out", dataset_dir=tmp / "dataset", evaluation_dir=tmp / "evaluation",
                 embedding_provider="hashing", classifier_model_path=tmp_path / "none.pkl", log_level="WARNING")
    r = run_suite(s, mock_llm=True, write_docs=False)
    assert r["classification"]["n"] == 8 and r["retrieval"]["questions_judged"] > 0
    assert r["answers"]["questions"] > 0 and r["tokens_and_cost"]["totals"]["prompt_tokens"] > 0
    assert r["performance"]["document_processing"]["documents"] == 8
    assert {k["kpi_id"] for k in r["kpis"]} >= {"KPI-02", "KPI-03", "KPI-04", "KPI-05"}
    log = s.outputs_dir / "evaluations" / "suite" / r["run_id"]
    for f in ("metrics.json", "classification.csv", "extraction.csv", "retrieval.csv", "answers.csv",
              "llm_calls.csv", "report.md"):
        assert (log / f).exists(), f
    assert history(s.outputs_dir)[0]["run_id"] == r["run_id"]


# ---------------- monitoring API ----------------
def test_monitoring_endpoints(tmp_path):
    from backend.llm.mock_openrouter import MockOpenRouter
    from backend.llm.openrouter import OpenRouterClient
    s = Settings(outputs_dir=tmp_path / "o", uploads_dir=tmp_path / "u", vector_store_dir=tmp_path / "v",
                 embedding_provider="hashing", log_level="WARNING")
    with TestClient(create_app(s)) as c:
        c.app.state.container.graph.deps.answerer.llm = OpenRouterClient("k", MODEL, transport=MockOpenRouter().transport())
        c.post("/api/v1/documents/load-samples")
        c.post("/api/v1/rag/ask", json={"question": "What is the HbA1c result?"})
        doc_id = c.get("/api/v1/documents").json()["documents"][0]["doc_id"]
        c.get(f"/api/v1/documents/{doc_id}")
        summ = c.get("/api/v1/monitoring/summary").json()
        assert summ["tokens_and_cost"]["billable_calls"] == 1 and summ["document_processing"]["documents"] == 3
        assert c.get("/api/v1/monitoring/tokens", params={"group_by": "model"}).json()["groups"][MODEL]["calls"] == 1
        assert c.get("/api/v1/monitoring/costs", params={"queries_per_day": 10}).json()["projection"]["monthly_cost"] > 0
        perf = c.get("/api/v1/monitoring/performance").json()
        assert set(perf["query_latency"]["by_node"]) == {"retrieval", "answer", "validation"}
        eps = c.get("/api/v1/monitoring/requests").json()["by_endpoint"]
        assert "GET /api/v1/documents/{doc_id}" in eps and "POST /api/v1/rag/ask" in eps
