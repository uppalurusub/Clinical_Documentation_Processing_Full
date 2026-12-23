"""Run the full evaluation suite and log the results (files only).

    python -m backend.evaluation.run                  # real LLM if OPENROUTER_API_KEY is set
    python -m backend.evaluation.run --mock-llm       # simulated OpenRouter (no key, no cost)
    python -m backend.evaluation.run --limit 40       # fewer questions for the answer stage
    python -m backend.evaluation.run --verified-only  # only labels a person verified

Runs in throw-away folders, through the real pipeline: every dataset PDF is ingested by the Clinical
RAG graph, then classification, extraction, retrieval and answers are scored against
data/evaluation/evaluation_set.json. Results are logged to:
    outputs/evaluations/suite/<run_id>/  metrics.json, classification.csv, extraction.csv,
                                         retrieval.csv, answers.csv, llm_calls.csv, report.md
    outputs/evaluations/history.jsonl    one line per run (trend over time)
    docs/18_evaluation_report.md, docs/19_milestone_M7_signoff.md   (latest run)
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from backend.core.config_loader import load_project_config
from backend.core.paths import DOCS_DIR
from backend.core.settings import Settings, get_settings
from backend.monitoring.performance import PerformanceMonitor
from backend.monitoring.pricing import Pricing
from backend.monitoring.usage import UsageTracker
from backend.planning import evaluate_kpis, kpi_summary
from .dataset import load, summary as dataset_summary
from .evaluators import evaluate_answers, evaluate_classification, evaluate_extraction, evaluate_retrieval
from .report import write_reports

API = "/api/v1"


def _csv(rows: list[dict], path: Path) -> None:
    if not rows:
        return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def run_suite(settings: Settings, verified_only: bool = False, limit: int = 0, skip_answers: bool = False,
              mock_llm: bool = False, k: int = 5, write_docs: bool = True) -> dict:
    from fastapi.testclient import TestClient
    from backend.api.main import create_app

    cfg = load_project_config(settings.config_dir)
    data = load(settings.evaluation_dir)
    run_id = f"eval_{datetime.now(timezone.utc):%Y%m%d%H%M%S}_{uuid.uuid4().hex[:6]}"
    tmp = Path(tempfile.mkdtemp(prefix="cnlp_eval_"))
    s = settings.model_copy(update={"outputs_dir": tmp / "outputs", "uploads_dir": tmp / "uploads",
                                    "vector_store_dir": tmp / "vectors", "log_level": "WARNING",
                                    "llm_cache": False, "orchestrator": "langgraph"})
    t_start = time.perf_counter()
    with TestClient(create_app(s)) as c:
        con = c.app.state.container
        if mock_llm:
            from backend.llm.mock_openrouter import MockOpenRouter
            from backend.llm.openrouter import OpenRouterClient
            con.graph.deps.answerer.llm = OpenRouterClient("mock-key", s.llm_model, transport=MockOpenRouter().transport())
        llm_desc = con.graph.deps.answerer.llm.describe()

        # ---- ingest the whole dataset through the graph (also times document processing)
        t0 = time.perf_counter()
        up = c.post(f"{API}/documents/load-dataset").json()
        ingest_wall = time.perf_counter() - t0
        doc_ids = {Path(r["file_name"]).stem: r["document"]["doc_id"] for r in up["results"] if r.get("document")}
        states = {key: con.repository.get(did) for key, did in doc_ids.items()}

        cls, cls_rows = evaluate_classification(data, states, verified_only)
        ext, ext_rows = evaluate_extraction(data, states, verified_only)
        ret, ret_rows = evaluate_retrieval(data, doc_ids, con.graph.deps.retriever, con.repository.get_chunks,
                                           k=k, verified_only=verified_only)
        ans, ans_rows = ({}, [])
        if not skip_answers:
            ans, ans_rows = evaluate_answers(
                data, doc_ids, lambda q, d: c.post(f"{API}/rag/ask", json={"question": q, "doc_ids": [d]}).json(),
                con.embedder, verified_only, limit)

        pricing = Pricing.load(s.config_dir)
        tracker = UsageTracker(s.outputs_dir, pricing)
        usage = tracker.summary(group_by="model")
        calls = tracker.calls()
        perf_mon = PerformanceMonitor(s.outputs_dir)
        perf = perf_mon.processing()
        perf["api_requests"] = perf_mon.requests()
        perf["ingest_wall_seconds"] = round(ingest_wall, 3)
        emb = con.embedder.describe()
        sizes = [len(ch.text) for did in doc_ids.values() for ch in con.repository.get_chunks(did)]
        chunking = {"chunk_size": s.chunk_size, "chunk_overlap": s.chunk_overlap, "chunk_unit": s.chunk_unit,
                    "chunks": len(sizes), "avg_chars": round(sum(sizes) / len(sizes), 1) if sizes else 0.0}

    # ---- KPI scorecard (targets from config/kpis.yaml)
    sem = ret.get("semantic/in_document", {})
    measured = {"KPI-01": round(up["accepted"] / up["received"], 4) if up["received"] else 0.0,
                "KPI-02": cls["macro_f1"], "KPI-03": ext["micro_supported_types"]["f1"],
                "KPI-04": sem.get(f"recall@{k}", 0.0)}
    if ans:
        measured.update({"KPI-05": ans["accuracy_answerable"], "KPI-06": ans["citation_coverage"],
                         "KPI-07": ans["hallucination_rate"],
                         "KPI-08": perf["document_processing"]["seconds_per_document"].get("p50", 0.0)})
        if ans.get("flag_precision") is not None:
            measured["KPI-10"] = ans["flag_precision"]
    scorecard = evaluate_kpis(cfg, measured)

    result = {
        "run_id": run_id, "at": datetime.now(timezone.utc).isoformat(),
        "seconds": round(time.perf_counter() - t_start, 2),
        "options": {"verified_only": verified_only, "limit": limit, "skip_answers": skip_answers,
                    "mock_llm": mock_llm, "k": k},
        "llm": llm_desc, "embedding": emb, "dataset": dataset_summary(data),
        "ingestion": {"received": up["received"], "accepted": up["accepted"]},
        "chunking": chunking, "classification": cls, "extraction": ext, "retrieval": ret, "answers": ans,
        "tokens_and_cost": usage, "performance": perf,
        "kpis": scorecard, "kpi_summary": kpi_summary(scorecard),
    }

    # ---- log everything
    out = Path(settings.outputs_dir) / "evaluations" / "suite" / run_id
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    _csv(cls_rows, out / "classification.csv")
    _csv(ext_rows, out / "extraction.csv")
    _csv(ret_rows, out / "retrieval.csv")
    _csv(ans_rows, out / "answers.csv")
    _csv(calls, out / "llm_calls.csv")
    history = Path(settings.outputs_dir) / "evaluations" / "history.jsonl"
    with open(history, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"run_id": run_id, "at": result["at"], "llm": f"{llm_desc['provider']}/{llm_desc['model']}",
                             "mock_llm": mock_llm, "embedding": emb["model"], "measured": measured,
                             "kpi_summary": result["kpi_summary"], "tokens": usage["totals"]["total_tokens"],
                             "cost": usage["totals"]["cost"], "seconds": result["seconds"]}) + "\n")
    write_reports(result, out / "report.md", DOCS_DIR if write_docs else None, out)
    shutil.rmtree(tmp, ignore_errors=True)
    result["log_dir"] = str(out)
    return result


def history(outputs_dir: Path, limit: Optional[int] = None) -> list[dict]:
    p = Path(outputs_dir) / "evaluations" / "history.jsonl"
    if not p.exists():
        return []
    rows = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    return list(reversed(rows))[: limit or None]


def main() -> int:
    ap = argparse.ArgumentParser(description="Run the evaluation suite")
    ap.add_argument("--verified-only", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="Max questions for the answer stage (0 = all)")
    ap.add_argument("--skip-answers", action="store_true", help="No LLM calls")
    ap.add_argument("--mock-llm", action="store_true", help="Simulated OpenRouter (offline, no cost)")
    ap.add_argument("--k", type=int, default=5)
    a = ap.parse_args()
    r = run_suite(get_settings(), a.verified_only, a.limit, a.skip_answers, a.mock_llm, a.k)
    print(f"Run {r['run_id']} in {r['seconds']}s -> {r['log_dir']}")
    for row in r["kpis"]:
        print(f"  {row['kpi_id']} {row['name']:<32} target {row['target']:<6} measured {row['measured']!s:<8} {row['status']}")
    print("Reports: docs/18_evaluation_report.md, docs/19_milestone_M7_signoff.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
