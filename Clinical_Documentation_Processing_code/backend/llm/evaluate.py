"""End-to-end RAG evaluation and the Milestone M6 report.

Run from the Clinical_NLP folder:
    python -m backend.llm.evaluate               # real OpenRouter (needs OPENROUTER_API_KEY in .env)
    python -m backend.llm.evaluate --mock        # simulated OpenRouter: checks the plumbing offline
    python -m backend.llm.evaluate --limit 20    # fewer gold questions (saves tokens)

Writes outputs/evaluations/rag_llm.json, docs/16_rag_llm.md and docs/17_milestone_M6_signoff.md.
Uses throw-away folders; your real documents and index are not touched.
"""
from __future__ import annotations

import argparse
import json
import statistics
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

from backend.core.config_loader import load_project_config
from backend.core.file_store import FileStore
from backend.core.paths import DOCS_DIR
from backend.core.settings import get_settings
from backend.planning.doc_generator import md_table
from .mock_openrouter import MockOpenRouter
from .openrouter import OpenRouterClient

API = "/api/v1"


def _kpi(cfg, kid):
    return next(k.target for k in cfg.kpis if k.id == kid)


def main() -> int:
    ap = argparse.ArgumentParser(description="Evaluate end-to-end RAG with the LLM and write the M6 report")
    ap.add_argument("--mock", action="store_true", help="Use the simulated OpenRouter server (offline)")
    ap.add_argument("--limit", type=int, default=0, help="Only the first N gold questions")
    args = ap.parse_args()

    from fastapi.testclient import TestClient
    from backend.api.main import create_app
    settings = get_settings()
    cfg = load_project_config(settings.config_dir)
    tmp = Path(tempfile.mkdtemp(prefix="cnlp_m6_"))
    s = settings.model_copy(update={"outputs_dir": tmp / "outputs", "uploads_dir": tmp / "uploads",
                                    "vector_store_dir": tmp / "vectors", "log_level": "WARNING",
                                    "answer_mode": "llm", "llm_cache": False})
    gold = json.loads((Path(settings.dataset_dir) / "qa_gold.json").read_text(encoding="utf-8"))
    if args.limit:
        gold = gold[: args.limit]
    checks, rows = [], []

    with TestClient(create_app(s)) as c:
        deps = c.app.state.container.graph.deps
        if args.mock:
            deps.answerer.llm = OpenRouterClient("mock-key", s.llm_model, transport=MockOpenRouter().transport())
        llm_desc = deps.answerer.llm.describe()
        llm_test = c.post(f"{API}/rag/llm/test").json()
        up = c.post(f"{API}/documents/load-dataset").json()
        ids = {r["file_name"]: r["document"]["doc_id"] for r in up["results"] if r["document"]}

        # ---- retrieval only: is the answer in the top-K chunks of the right document?
        hits = 0
        for g in gold:
            r = c.post(f"{API}/rag/retrieve", json={"question": g["question"], "top_k": s.rag_top_k,
                                                    "doc_ids": [ids[Path(g["file"]).name]]}).json()
            hits += any(g["expected_answer"].lower() in p["text"].lower() for p in r["passages"])
        retrieval_recall = round(hits / len(gold), 4)
        q_dim = r["query_embedding_dim"]

        # ---- full RAG on every gold question
        for g in gold:
            doc_id = ids[Path(g["file"]).name]
            a = c.post(f"{API}/rag/ask", json={"question": g["question"], "doc_ids": [doc_id]}).json()
            run = c.get(f"{API}/graph/runs/{a['run_id']}").json()
            first_draft_valid = None
            for t in run["trace"]:
                if t["node"] == "validation" and t["stage"] == "query":
                    first_draft_valid = not t["notes"].startswith("invalid")
                    break
            v = a.get("validation") or {}
            llm = a.get("llm") or {}
            rows.append({
                "question": g["question"], "file": g["file"], "expected": g["expected_answer"], "answer": a["answer"],
                "correct": g["expected_answer"].lower() in a["answer"].lower(),
                "cited": any(r["cited"] for r in a["references"]),
                "refs_on_target": all(r["doc_id"] == doc_id for r in a["references"] if r["cited"]),
                "final_valid": bool(v.get("valid")), "unsupported_numbers": v.get("unsupported_numbers", []),
                "first_draft_valid": first_draft_valid, "regenerated": a["generations"] > 1,
                "rejected": a.get("rejected_answer") is not None, "review": a["review_required"],
                "provider": llm.get("provider"), "seconds": a["seconds"],
                "prompt_tokens": (llm.get("usage") or {}).get("prompt_tokens", 0),
                "completion_tokens": (llm.get("usage") or {}).get("completion_tokens", 0),
                "cost": (llm.get("usage") or {}).get("cost", 0) or 0})

        # ---- error handling, always with the simulated server (no tokens spent)
        real = deps.answerer.llm
        mock = MockOpenRouter()
        deps.answerer.llm = OpenRouterClient("mock-key", s.llm_model, max_retries=2, backoff=0.0,
                                             transport=mock.transport(), sleep=lambda x: None)
        lab_q = next(g for g in gold if g["document_type"] == "lab_report")
        lab_id = ids[Path(lab_q["file"]).name]
        mock.queue(status=429, headers={"Retry-After": "0"})
        e1 = c.post(f"{API}/rag/ask", json={"question": lab_q["question"], "doc_ids": [lab_id]}).json()
        mock.queue(status=401)
        e2 = c.post(f"{API}/rag/ask", json={"question": lab_q["question"], "doc_ids": [lab_id]}).json()
        mock.queue(text=f"The result is 999.9 [S1].")
        e3 = c.post(f"{API}/rag/ask", json={"question": lab_q["question"], "doc_ids": [lab_id]}).json()
        mock.queue(text="The result is 999.9 [S9].").queue(text="The result is 999.9 [S9].")
        e4 = c.post(f"{API}/rag/ask", json={"question": lab_q["question"], "doc_ids": [lab_id]}).json()
        deps.answerer.llm = real

    n = len(rows)
    acc = round(sum(r["correct"] for r in rows) / n, 4)
    cite = round(sum(r["cited"] for r in rows) / n, 4)
    drafts = [r for r in rows if r["first_draft_valid"] is not None]
    raw_halluc = round(sum(not r["first_draft_valid"] for r in drafts) / len(drafts), 4) if drafts else 0.0
    final_halluc = round(sum(bool(r["unsupported_numbers"]) or not r["final_valid"] for r in rows) / n, 4)
    med = round(statistics.median(r["seconds"] for r in rows), 3)
    providers = Counter(r["provider"] for r in rows)
    real_llm = llm_desc.get("provider") == "openrouter" and not args.mock
    k05, k06, k07, k08 = (_kpi(cfg, k) for k in ("KPI-05", "KPI-06", "KPI-07", "KPI-08"))

    checks = [
        ("Clinical Retrieval Agent", "Question embedded and top-K chunks returned with references",
         q_dim > 0 and retrieval_recall > 0, f"dim {q_dim}, k={s.rag_top_k}"),
        ("Clinical Retrieval Agent", "Answer text present in the retrieved top-K chunks",
         retrieval_recall >= _kpi(cfg, "KPI-04"), f"recall@{s.rag_top_k} {retrieval_recall}"),
        ("OpenRouter integration", "Llama 3.3 70B Instruct reachable via OpenRouter",
         real_llm and llm_test["ok"],
         f"{llm_test['provider']}/{llm_test['model']}: " + ("ok" if llm_test["ok"] else str(llm_test.get("error")))
         + (" (simulated)" if args.mock else "")),
        ("OpenRouter integration", "429 recovered by retry; 401 falls back and is flagged",
         e1["llm"]["provider"] == "openrouter" and e1["status"] != "failed"
         and e2["llm"]["provider"] == "extractive" and e2["review_required"],
         f"429 -> {e1['llm']['provider']}, 401 -> {e2['llm']['provider']} (review={e2['review_required']})"),
        ("Answer Generation and Validation Agent", "Hallucinated value triggers regeneration",
         e3["generations"] == 2 and "999.9" not in e3["answer"], f"{e3['generations']} generations"),
        ("Answer Generation and Validation Agent", "Answer that stays invalid is rejected and flagged",
         e4.get("rejected_answer") is not None and e4["review_required"] and "999.9" not in e4["answer"],
         "quoted answer returned instead"),
        ("Answer Generation and Validation Agent", "Every answer carries supporting document references",
         cite >= k06, f"citation coverage {cite} (target {k06})"),
        ("End-to-end RAG functionality", f"Gold Q&A accuracy >= KPI-05 {k05}", acc >= k05, f"accuracy {acc}"),
        ("End-to-end RAG functionality", f"Final answers with unsupported content <= KPI-07 {k07}",
         final_halluc <= k07, f"final {final_halluc}, raw LLM drafts {raw_halluc}"),
        ("End-to-end RAG functionality", f"Median latency <= KPI-08 {k08}s", med <= k08, f"{med}s"),
    ]
    results = {"llm": llm_desc, "mock": args.mock, "questions": n, "accuracy": acc, "citation_coverage": cite,
               "retrieval_recall_at_k": retrieval_recall, "raw_draft_invalid_rate": raw_halluc,
               "final_invalid_rate": final_halluc, "regeneration_rate": round(sum(r["regenerated"] for r in rows) / n, 4),
               "rejected_rate": round(sum(r["rejected"] for r in rows) / n, 4),
               "review_rate": round(sum(r["review"] for r in rows) / n, 4), "median_seconds": med,
               "wrong_flagged": f"{sum(r['review'] for r in rows if not r['correct'])}/{sum(not r['correct'] for r in rows)}",
               "providers": dict(providers), "prompt_tokens": sum(r["prompt_tokens"] for r in rows),
               "completion_tokens": sum(r["completion_tokens"] for r in rows),
               "cost_usd": round(sum(r["cost"] for r in rows), 6), "rows": rows,
               "checks": [list(x) for x in checks]}
    FileStore(settings.outputs_dir).save_json(results, "evaluations", "rag_llm.json")

    label = "simulated OpenRouter" if args.mock else f"{llm_desc['provider']} / {llm_desc['model']}"
    misses = [r for r in rows if not r["correct"]][:15]
    doc = [f"# RAG Retrieval and LLM Integration\n\n**Generated:** {date.today().isoformat()}  |  **LLM:** {label}\n\n---\n",
           "## Flow\n\n```text\nquestion -> embed (Sentence Transformers) -> top-K semantic retrieval (ChromaDB)\n"
           "  -> numbered sources [S1..Sn] within CNLP_RAG_CONTEXT_CHAR_BUDGET -> prompt (config/prompts.yaml)\n"
           "  -> Llama 3.3 70B Instruct via OpenRouter -> validation (citations, numbers, sentence support)\n"
           "  -> invalid: regenerate once with feedback -> still invalid: quoted answer + review flag\n"
           "  -> answer + references (doc, file, page, section, supporting sentence)\n```\n",
           "## Results on the gold Q&A\n\n" + md_table(["Metric", "Value", "KPI target"], [
               ["Questions", n, "-"], ["Answer accuracy (KPI-05)", acc, k05],
               ["Citation coverage (KPI-06)", cite, k06],
               ["Final answers with unsupported content (KPI-07)", final_halluc, f"<= {k07}"],
               ["Raw LLM drafts failing validation", raw_halluc, "-"],
               ["Regenerated", results["regeneration_rate"], "-"], ["Rejected -> quoted", results["rejected_rate"], "-"],
               ["Flagged for review", results["review_rate"], "-"],
               ["Wrong answers flagged for review", results["wrong_flagged"], "all"],
               ["Median seconds (KPI-08)", med, f"<= {k08}"],
               [f"Answer in top-{s.rag_top_k} chunks", retrieval_recall, "-"],
               ["Tokens (prompt / completion)", f"{results['prompt_tokens']:,} / {results['completion_tokens']:,}", "-"],
               ["Cost reported by OpenRouter (USD)", results["cost_usd"], "-"],
               ["Answers by provider", ", ".join(f"{k}: {v}" for k, v in providers.items()), "-"]]) + "\n"]
    if misses:
        doc.append("## Misses\n\n" + md_table(["Question", "Expected", "Answer"],
                   [[m["question"], m["expected"], m["answer"][:100].replace("\n", " ")] for m in misses]) + "\n")
    (DOCS_DIR / "16_rag_llm.md").write_text("\n".join(doc), encoding="utf-8")

    ok = all(x[2] for x in checks)
    m6 = [f"# Milestone M6 - End-to-end RAG Workflow Ready\n\n**Generated:** {date.today().isoformat()}  |  **LLM:** {label}\n\n---\n",
          f"## Automated checks: **{'READY FOR APPROVAL' if ok else 'BLOCKED'}** ({sum(x[2] for x in checks)}/{len(checks)} passed)\n",
          md_table(["Deliverable", "Check", "Result", "Detail"], [[d, c_, "PASS" if p else "FAIL", det] for d, c_, p, det in checks]),
          "\n## Deliverables\n"]
    for d in ["Clinical Retrieval Agent", "Answer Generation and Validation Agent", "OpenRouter integration",
              "End-to-end RAG functionality"]:
        m6.append(f"- [{'x' if all(x[2] for x in checks if x[0] == d) else ' '}] {d}")
    m6.append("\n## Approval\n\n" + md_table(["Role", "Name", "Decision", "Date"], [["Project owner", "", "", ""], ["Reviewer", "", "", ""]]))
    (DOCS_DIR / "17_milestone_M6_signoff.md").write_text("\n".join(m6) + "\n", encoding="utf-8")

    for d, c_, p, det in checks:
        print(f"[{'PASS' if p else 'FAIL'}] {d}: {c_}  {det}")
    print("Wrote docs/16_rag_llm.md, docs/17_milestone_M6_signoff.md, outputs/evaluations/rag_llm.json")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
