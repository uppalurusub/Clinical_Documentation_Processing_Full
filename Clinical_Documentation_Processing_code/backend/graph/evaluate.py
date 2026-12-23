"""Test the complete ingestion and query paths of the Clinical RAG graph and write the M5 report.

Run from the Clinical_NLP folder:
    python -m backend.graph.evaluate            # results -> docs/15_milestone_M5_signoff.md
    python -m backend.graph.evaluate --design   # only rewrite docs/14_clinical_rag_graph.md

Uses throw-away folders and the configured embedding model; your real data is untouched.
"""
from __future__ import annotations

import argparse
import copy
import json
import statistics
import tempfile
import typing
from collections import Counter
from datetime import date
from pathlib import Path

import pymupdf

from backend.core.config_loader import load_project_config
from backend.core.file_store import FileStore
from backend.core.paths import DOCS_DIR
from backend.core.settings import Settings, get_settings
from backend.planning.doc_generator import md_table
from .builder import EDGES, NODE_INFO, build_clinical_rag_graph, mermaid
from .state import ClinicalRAGState, new_ingest_state

API = "/api/v1"


# ------------------------------------------------------------------ design document
def write_design_doc(compiled, settings: Settings, out: Path = DOCS_DIR) -> Path:
    hints = typing.get_type_hints(ClinicalRAGState, include_extras=True)
    fields = []
    for k, t in hints.items():
        reducer = "append (operator.add)" if typing.get_origin(t) is typing.Annotated else "replace"
        fields.append([f"`{k}`", str(t).replace("typing.", "").replace("backend.agents.contracts.", ""), reducer])
    doc = [f"# Clinical RAG Graph (LangGraph)\n\n**Generated:** {date.today().isoformat()}\n\n---\n",
           "## Diagram\n\n```mermaid\n" + mermaid(compiled).strip() + "\n```\n",
           "## Five processing nodes\n\n" + md_table(["Node", "Agent", "Responsibility"],
                                                      [[f"`{n}`", a, d] for n, (a, d) in NODE_INFO.items()]) + "\n",
           "## Workflows\n\n" + md_table(["Mode", "Path"], [
               ["ingest", "START -> intake -> extraction -> retrieval (index) -> validation -> END"],
               ["query", "START -> retrieval -> answer -> validation -> END (or -> retrieval to retry)"],
               ["ingest_and_query", "ingest path, then validation -> retrieval -> answer -> validation -> END"]]) + "\n",
           "## Conditional routing\n\n" + md_table(["From", "Condition", "To"],
                                                    [[a, c or "(always)", b] for a, c, b in EDGES]) + "\n",
           "Retry policy: attempt 1 uses `CNLP_GRAPH_RETRIEVAL` "
           f"(`{settings.graph_retrieval}`); later attempts use **hybrid** retrieval (semantic + keyword, "
           "reciprocal-rank fusion) with twice the passages. The graph retries when nothing is found or "
           f"when validation flags the answer, up to `CNLP_GRAPH_MAX_ATTEMPTS` ({settings.graph_max_attempts}). "
           f"An answer is flagged when AG-5's grounding check fails or the best evidence score is below "
           f"`CNLP_GRAPH_MIN_EVIDENCE` ({settings.graph_min_evidence}).\n",
           "## Shared state (`backend/graph/state.py`)\n\n" + md_table(["Key", "Type", "Update rule"], fields) + "\n",
           "`document` and `answer_states` are working objects passed between nodes; they are not written "
           "to the run files. Every run is saved as `outputs/graph_runs/<run_id>.json` (route, trace, "
           "checks, answer, citations).\n",
           "## FastAPI connection\n\n" + md_table(["Endpoint", "Graph mode"], [
               ["POST /api/v1/documents/upload, /load-dataset, /load-samples", "ingest (when CNLP_ORCHESTRATOR=langgraph)"],
               ["POST /api/v1/query", "query (when CNLP_ORCHESTRATOR=langgraph)"],
               ["POST /api/v1/graph/ingest", "ingest"], ["POST /api/v1/graph/query", "query"],
               ["POST /api/v1/graph/ingest-and-query", "ingest_and_query"],
               ["GET /api/v1/graph/structure, /runs, /runs/{run_id}", "-"]]) + "\n"]
    path = out / "14_clinical_rag_graph.md"
    path.write_text("\n".join(doc), encoding="utf-8")
    return path


# ------------------------------------------------------------------ helpers
def _pdf(lines: list[str]) -> bytes:
    d = pymupdf.open()
    p = d.new_page()
    for i, line in enumerate(lines):
        p.insert_text((56, 80 + i * 14), line)
    return d.tobytes()


def labelled_edges(route: list[str]) -> list[tuple[str, str, str]]:
    """Turn a staged route ("retrieval[query]", ...) into (source, label, target) edges."""
    steps = [r.split("[") for r in route]
    steps = [(n, s.rstrip("]")) for n, s in steps]
    out = [("START", "ingest" if steps[0][0] == "intake" else "query", steps[0][0])]
    for (a, sa), (b, sb) in zip(steps, steps[1:]):
        if a == "intake":
            label = "ok" if b == "extraction" else "failed"
        elif a == "extraction":
            label = "ok" if b == "retrieval" else "failed"
        elif a == "retrieval":
            label = {"answer": "answer", "retrieval": "retry"}.get(b) or ("validate" if sa == "ingest" else "give_up")
        elif a == "validation":
            label = "regenerate" if b == "answer" else ("start_query" if sa == "ingest" else "retry_retrieval")
        else:
            label = ""
        out.append((a, label, b))
    out.append((steps[-1][0], "end", "END"))
    return out


def graph_gold(client, gold: list[dict], ids: dict[str, str]) -> list[dict]:
    """Every gold question through /graph/query (limited to its document); keeps the evidence score."""
    rows = []
    for g in gold:
        doc_id = ids.get(Path(g["file"]).name)
        if not doc_id:
            continue
        r = client.post(f"{API}/graph/query", json={"question": g["question"], "doc_ids": [doc_id]}).json()
        best = r["answers"][0] if r.get("answers") else None
        rows.append({"question": g["question"], "expected_answer": g["expected_answer"], "answer": r.get("answer", ""),
                     "correct": g["expected_answer"].lower() in (r.get("answer") or "").lower(),
                     "evidence": best["retrieval_score"] if best else 0.0,
                     "grounded": bool(best) and best["review_reason"].startswith(("passed", "weak")),
                     "review_required": r.get("review_required", True), "attempts": r.get("attempts", 0),
                     "seconds": r.get("seconds", 0.0)})
    return rows


def calibration(rows: list[dict], thresholds=(0.0, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4)) -> list[dict]:
    """What CNLP_GRAPH_MIN_EVIDENCE would do: flag rate, flag precision (KPI-10) and the accuracy of
    answers that are NOT flagged (what a reviewer would accept without checking)."""
    out = []
    for t in thresholds:
        flagged = [r for r in rows if r["evidence"] < t or not r["grounded"]]
        passed = [r for r in rows if r not in flagged]
        out.append({"threshold": t, "flag_rate": round(len(flagged) / len(rows), 4),
                    "flag_precision": round(sum(not r["correct"] for r in flagged) / len(flagged), 4) if flagged else None,
                    "wrong_answers_caught": f"{sum(not r['correct'] for r in flagged)}/{sum(not r['correct'] for r in rows)}",
                    "accuracy_unflagged": round(sum(r["correct"] for r in passed) / len(passed), 4) if passed else None})
    return out


def run_gold(client, gold: list[dict], ids: dict[str, str]) -> dict:
    items = [{"question": g["question"], "expected_answer": g["expected_answer"], "doc_id": ids[Path(g["file"]).name]}
             for g in gold if Path(g["file"]).name in ids]
    r = client.post(f"{API}/evaluation/qa", json={"run_name": "m5", "items": items}).json()
    return {"metrics": r["metrics"], "items": r["items"]}


# ------------------------------------------------------------------ main evaluation
def evaluate(settings: Settings) -> tuple[list, dict]:
    from fastapi.testclient import TestClient
    from backend.api.main import create_app
    cfg = load_project_config(settings.config_dir)
    tmp = Path(tempfile.mkdtemp(prefix="cnlp_m5_"))
    base = settings.model_copy(update={"outputs_dir": tmp / "outputs", "uploads_dir": tmp / "uploads",
                                       "vector_store_dir": tmp / "vectors", "log_level": "WARNING",
                                       "orchestrator": "langgraph", "answer_mode": "llm", "llm_cache": False})
    gold = json.loads((Path(settings.dataset_dir) / "qa_gold.json").read_text(encoding="utf-8"))
    checks, results = [], {}

    with TestClient(create_app(base)) as c:
        container = c.app.state.container
        # ---------- ingestion path
        up = c.post(f"{API}/documents/load-dataset").json()
        ids = {r["file_name"]: r["document"]["doc_id"] for r in up["results"] if r["document"]}
        statuses = Counter(c.get(f"{API}/graph/runs/{r['graph_run_id']}").json()["status"]
                           for r in up["results"] if r["graph_run_id"])
        indexed = sum(d["indexed"] for d in c.get(f"{API}/documents").json()["documents"])
        results["ingestion"] = {"documents": up["accepted"], "statuses": dict(statuses), "indexed": indexed}
        checks.append(("Clinical RAG graph", "Ingestion path: every dataset PDF through the graph",
                       up["accepted"] == len(ids) and statuses.get("failed", 0) == 0 and indexed == len(ids),
                       f"{dict(statuses)}, {indexed} indexed"))

        # ---------- routing scenarios
        blank = pymupdf.open()
        blank.new_page()
        c.post(f"{API}/graph/ingest", files=[("files", ("blank.pdf", blank.tobytes(), "application/pdf")),
                                             ("files", ("fox.pdf", _pdf(["The quick brown fox jumps over the dog.",
                                                                         "Nothing clinical."]), "application/pdf"))])
        c.post(f"{API}/graph/query", json={"question": "zebra xylophone quantum"})
        c.post(f"{API}/graph/query", json={"question": "What is the HbA1c?", "category_group": "no_such_group"})
        iq = c.post(f"{API}/graph/ingest-and-query", files={"file": ("ct.pdf", _pdf(
            ["RADIOLOGY REPORT", "Exam: CT chest", "Findings:", "A 14 mm nodule in the left lower lobe.",
             "Impression:", "Left lower lobe 14 mm nodule."]), "application/pdf")},
            data={"question": "What is the impression?"}).json()
        # LLM answer that fails validation -> regenerate edge (simulated OpenRouter, no tokens spent)
        from backend.llm.mock_openrouter import MockOpenRouter
        from backend.llm.openrouter import OpenRouterClient
        real_llm, mock = container.graph.deps.answerer.llm, MockOpenRouter()
        container.graph.deps.answerer.llm = OpenRouterClient("mock", base.llm_model, transport=mock.transport())
        mock.queue(text="The value is 999.9 [S1].")
        c.post(f"{API}/graph/query", json={"question": "What is the impression?", "document_types": ["imaging_report"]})
        container.graph.deps.answerer.llm = real_llm
        deps = copy.copy(container.graph.deps)                 # simulate an AG-2 failure
        deps.pipeline = copy.copy(deps.pipeline)
        deps.pipeline.sections_entities = lambda st: (st.errors.append("AG-2: simulated failure"), st)[1]
        fail_run = build_clinical_rag_graph(deps).invoke(new_ingest_state(
            "simulated_fail", str(next(Path(settings.dataset_dir).glob("lab_report/*.pdf"))), "lab.pdf"))

        # ---------- query path (gold Q&A through the graph)
        rows = graph_gold(c, gold, ids)
        n = len(rows)
        gm = {"KPI-05": round(sum(r["correct"] for r in rows) / n, 4),
              "KPI-06": round(sum(bool(r["evidence"]) for r in rows) / n, 4),
              "KPI-08": round(statistics.median(r["seconds"] for r in rows), 4),
              "review_flag_rate": round(sum(r["review_required"] for r in rows) / n, 4)}
        flagged = [r for r in rows if r["review_required"]]
        gm["KPI-10"] = round(sum(not r["correct"] for r in flagged) / len(flagged), 4) if flagged else None
        runs = [c.get(f"{API}/graph/runs/{r['run_id']}").json() for r in c.get(f"{API}/graph/runs", params={"limit": 500}).json()]
        structure = c.get(f"{API}/graph/structure").json()
        q_api = c.post(f"{API}/query", json={"question": "What is the impression?", "document_types": ["imaging_report"]}).json()

    # ---------- direct engines on the same files, for comparison
    comparisons = {"langgraph": gm}
    for name, upd in (("direct keyword", {"orchestrator": "direct", "rag_engine": "agent_baseline"}),
                      ("direct semantic", {"orchestrator": "direct", "rag_engine": "semantic"})):
        with TestClient(create_app(base.model_copy(update=upd))) as c2:
            comparisons[name] = run_gold(c2, gold, ids)["metrics"]

    # ---------- edge coverage and shared-state checks
    all_routes = [r["route"] for r in runs if r.get("route")] + [fail_run["route"]]
    seen = Counter(e for route in all_routes for e in labelled_edges(route))
    expected = [(a, c_ or "", b) for a, c_, b in EDGES]
    covered = [e for e in expected if seen[e] > 0]
    query_runs = [r for r in runs if r["mode"] == "query"]
    retry_rate = sum(r.get("attempts", 1) > 1 for r in query_runs) / max(len(query_runs), 1)
    state_ok = all(len(r["trace"]) == len(r["route"]) and r.get("status") in ("completed", "needs_review", "failed")
                   for r in runs)
    visited = {t["node"] for r in runs for t in r["trace"]}
    kpi05 = next(k.target for k in cfg.kpis if k.id == "KPI-05")

    checks += [
        ("Clinical RAG graph", "Graph compiles; structure endpoint returns Mermaid diagram",
         len(structure["nodes"]) == 5 and "graph TD" in structure["mermaid"], f"{len(structure['edges'])} edges"),
        ("Five specialized processing nodes", "All five nodes executed, each logs its agent",
         visited == set(NODE_INFO), ", ".join(f"{n} ({a})" for n, (a, _) in NODE_INFO.items())),
        ("Conditional workflow routing", "Every conditional edge exercised",
         len(covered) == len(expected), f"{len(covered)}/{len(expected)} edges"),
        ("Conditional workflow routing", "Failure paths end in validation",
         fail_run["route"] == ["intake[ingest]", "extraction[ingest]", "validation[ingest]"] and fail_run["status"] == "failed",
         " > ".join(fail_run["route"])),
        ("Conditional workflow routing", "Ingest-and-query hands over in one run",
         iq.get("best_doc_id") == iq.get("doc_id") and iq.get("route", [])[:5] == [
             "intake[ingest]", "extraction[ingest]", "retrieval[ingest]", "validation[ingest]", "retrieval[query]"],
         " > ".join(iq.get("route", []))),
        ("Shared state management", "Run files hold route + trace for every step (append reducers)",
         state_ok and len(runs) > 0, f"{len(runs)} run files"),
        ("Shared state management", "FastAPI /documents/upload and /query run through the graph",
         all(r["graph_run_id"] for r in up["results"] if r["document"]) and bool(q_api.get("graph_run_id")),
         f"engine {q_api.get('engine')}"),
        ("Clinical RAG graph", f"Query path: gold Q&A accuracy >= KPI-05 target {kpi05}",
         gm["KPI-05"] >= kpi05, f"accuracy {gm['KPI-05']}, citations {gm['KPI-06']}, review rate {gm['review_flag_rate']}"),
        ("Conditional workflow routing", "Every wrong answer is flagged for review",
         all(r["review_required"] for r in rows if not r["correct"]),
         f"{sum(r['review_required'] for r in rows if not r['correct'])}/{sum(not r['correct'] for r in rows)} wrong answers flagged"),
    ]
    results.update({"edge_coverage": {f"{a} -{c_}-> {b}": seen[(a, c_, b)] for a, c_, b in expected},
                    "comparison": comparisons, "query_retry_rate": round(retry_rate, 4),
                    "runs": len(runs), "graph_gold_misses": [r for r in rows if not r["correct"]][:15],
                    "calibration": calibration(rows), "min_evidence": settings.graph_min_evidence,
                    "embedding_model": container.embedder.model_name})
    return checks, results


def write_signoff(checks: list, results: dict, out: Path = DOCS_DIR) -> Path:
    ok = all(c[2] for c in checks)
    comp = results["comparison"]
    doc = [f"# Milestone M5 - Agent Orchestration Completed\n\n**Generated:** {date.today().isoformat()}  |  "
           f"**Embedding model:** {results['embedding_model']}\n\n---\n",
           f"## Automated checks: **{'READY FOR APPROVAL' if ok else 'BLOCKED'}** ({sum(c[2] for c in checks)}/{len(checks)} passed)\n",
           md_table(["Deliverable", "Check", "Result", "Detail"], [[d, c, "PASS" if p else "FAIL", det] for d, c, p, det in checks]),
           "\n## Query path on gold Q&A (same documents and index)\n\n" + md_table(
               ["Orchestration", "Answer accuracy (KPI-05)", "Citation coverage (KPI-06)", "Median seconds (KPI-08)",
                "Review flag rate", "Flag precision (KPI-10)"],
               [[k, v["KPI-05"], v["KPI-06"], v["KPI-08"], v["review_flag_rate"], v.get("KPI-10", "-")]
                for k, v in comp.items()]) + "\n",
           f"Query runs that needed a retry: {results['query_retry_rate']:.0%}. Direct engines have no review "
           "step beyond AG-5's grounding check, so their review rate is near zero by design.\n",
           f"## Review threshold calibration (CNLP_GRAPH_MIN_EVIDENCE, now {results['min_evidence']})\n\n" + md_table(
               ["Threshold", "Flag rate", "Flag precision (KPI-10)", "Wrong answers caught", "Accuracy of unflagged"],
               [[r["threshold"], r["flag_rate"], r["flag_precision"], r["wrong_answers_caught"], r["accuracy_unflagged"]]
                for r in results["calibration"]]) + "\n",
           "Pick the lowest threshold that still catches the wrong answers you care about: higher values "
           "send more correct answers to reviewers (lower KPI-10 precision). Scores depend on the embedding "
           "model, so re-run this report after changing `CNLP_EMBEDDING_MODEL`.\n",
           "## Edge coverage\n\n" + md_table(["Edge", "Times taken"], [[k, v] for k, v in results["edge_coverage"].items()]) + "\n"]
    if results["graph_gold_misses"]:
        doc.append("## Graph misses (first 15)\n\n" + md_table(["Question", "Expected", "Answer"], [
            [m["question"], m["expected_answer"], m["answer"][:80].replace("\n", " ")] for m in results["graph_gold_misses"]]) + "\n"
            + "\nAll misses above were flagged for review if the check 'Every wrong answer is flagged' passed.\n")
    doc.append("\n## Deliverables\n")
    for d in ["Clinical RAG graph", "Five specialized processing nodes", "Conditional workflow routing", "Shared state management"]:
        doc.append(f"- [{'x' if all(c[2] for c in checks if c[0] == d) else ' '}] {d}")
    doc.append("\n## Approval\n\n" + md_table(["Role", "Name", "Decision", "Date"], [["Project owner", "", "", ""], ["Reviewer", "", "", ""]]))
    path = out / "15_milestone_M5_signoff.md"
    path.write_text("\n".join(doc) + "\n", encoding="utf-8")
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description="Evaluate the Clinical RAG graph and write the M5 report")
    ap.add_argument("--design", action="store_true", help="Only write docs/14_clinical_rag_graph.md")
    args = ap.parse_args()
    settings = get_settings()

    from backend.services.container import ServiceContainer
    tmp = Path(tempfile.mkdtemp(prefix="cnlp_m5_design_"))
    c = ServiceContainer.build(settings.model_copy(update={"outputs_dir": tmp, "uploads_dir": tmp / "u",
                                                           "vector_store_dir": tmp / "v"}))
    print("Wrote", write_design_doc(c.graph.graph, settings).relative_to(DOCS_DIR.parent))
    if args.design:
        return 0
    checks, results = evaluate(settings)
    FileStore(settings.outputs_dir).save_json({"checks": [list(c_) for c_ in checks], **results},
                                              "evaluations", "agent_orchestration.json")
    write_signoff(checks, results)
    for d, c_, p, det in checks:
        print(f"[{'PASS' if p else 'FAIL'}] {d}: {c_}  {det}")
    for k, v in results["comparison"].items():
        print(f"  {k:16s} accuracy {v['KPI-05']}  citations {v['KPI-06']}  review {v['review_flag_rate']}")
    print("Wrote docs/15_milestone_M5_signoff.md, outputs/evaluations/agent_orchestration.json")
    return 0 if all(c_[2] for c_ in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
