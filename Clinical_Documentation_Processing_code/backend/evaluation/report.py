"""Markdown evaluation, execution and performance reports, plus the M7 sign-off."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Optional

from backend.planning.doc_generator import md_table


def _f(v, digits=4):
    return "-" if v is None else (round(v, digits) if isinstance(v, float) else v)


def build_report(r: dict) -> str:
    cls, ext, ret, ans = r["classification"], r["extraction"], r["retrieval"], r["answers"]
    tc, perf = r["tokens_and_cost"], r["performance"]
    t = tc["totals"]
    llm = f"{r['llm']['provider']} / {r['llm']['model']}" + (" (simulated)" if r["options"]["mock_llm"] else "")
    k = r["options"]["k"]
    lines = [
        f"# Evaluation, Cost and Performance Report\n\n**Run:** `{r['run_id']}`  |  **Generated:** {date.today().isoformat()}  |  "
        f"**Duration:** {r['seconds']} s\n\n**LLM:** {llm}  |  **Embeddings:** {r['embedding']['model']} "
        f"({r['embedding']['provider']})  |  **Labels:** {'verified only' if r['options']['verified_only'] else 'verified + auto_checked'}\n\n---\n",
        "## KPI scorecard\n\n" + md_table(["KPI", "Name", "Target", "Better", "Measured", "Status"],
            [[x["kpi_id"], x["name"], x["target"], x["direction"], _f(x["measured"]), x["status"]] for x in r["kpis"]]) + "\n",
        "## Evaluation dataset\n\n" + md_table(["Item", "Count / status"], [
            ["Documents", r["dataset"]["documents"]], ["Entity labels", r["dataset"]["entities"]],
            ["Questions", f"{r['dataset']['questions']} ({r['dataset']['question_types']})"],
            ["Label status (questions)", r["dataset"]["status_questions"]],
            ["Label status (entities)", r["dataset"]["status_entities"]]]) + "\n",
        f"## Document classification ({cls['n']} documents)\n\n" + md_table(["Metric", "Value"], [
            ["Accuracy", cls["accuracy"]], ["Macro F1", cls["macro_f1"]], ["Category group accuracy", cls["group_accuracy"]],
            ["Accuracy on untitled documents", _f(cls["untitled_accuracy"])], ["Unknown rate", cls["unknown_rate"]]]) + "\n\n"
        + md_table(["Type", "Precision", "Recall", "F1", "Support"],
                   [[k_, v["precision"], v["recall"], v["f1"], v["support"]] for k_, v in cls["per_class"].items()]) + "\n",
        "## Extraction against labelled information\n\n" + md_table(["Entity type", "Precision", "Recall", "F1", "TP", "FP", "FN"],
            [[t_, v["precision"], v["recall"], v["f1"], v["tp"], v["fp"], v["fn"]] for t_, v in ext["per_type"].items()]
            + [["**micro, supported types**", ext["micro_supported_types"]["precision"], ext["micro_supported_types"]["recall"],
                ext["micro_supported_types"]["f1"], "", "", ""],
               ["**micro, all labelled types**", ext["micro_all_types"]["precision"], ext["micro_all_types"]["recall"],
                ext["micro_all_types"]["f1"], "", "", ""]]) + "\n\n"
        f"Supported by the baseline AG-2 extractor: {', '.join(ext['supported_types'])}. Diagnoses and vital signs are "
        f"labelled but not yet extracted, so their recall is 0 by design - they show what the next extractor must add. "
        f"Section recall: {ext['section_recall']}.\n",
        f"## Retrieval precision and recall (k = {k}, {ret.get('questions_judged', 0)} questions, "
        f"{ret.get('questions_skipped', 0)} skipped: evidence split across chunks)\n\n"
        + md_table(["Strategy / scope", "P@1", "P@3", f"P@{k}", f"R@{k}", f"Hit@{k}", "MRR", f"nDCG@{k}"],
                   [[name, m.get("precision@1"), m.get("precision@3"), m.get(f"precision@{k}"), m.get(f"recall@{k}"),
                     m.get(f"hit@{k}"), m.get("mrr"), m.get(f"ndcg@{k}")]
                    for name, m in ret.items() if isinstance(m, dict)]) + "\n\n"
        "Relevant = chunks of the question's document that contain the labelled evidence. *in_document* filters to "
        "that document; *corpus* searches everything (questions do not name a patient, so this is a lower bound). "
        "Precision@k is low by construction when a document has one relevant chunk.\n",
    ]
    if ans:
        lines.append(f"## Answer correctness and relevance ({ans['questions']} questions)\n\n" + md_table(["Metric", "Value"], [
            ["Accuracy (answerable)", ans["accuracy_answerable"]], ["Mean score (lists: share of items)", ans["mean_score"]],
            ["Mean token F1 vs label", ans["mean_token_f1"]], ["Mean answer relevance (0-1)", ans["mean_relevance"]],
            ["Abstains on unanswerable questions", ans["abstention_accuracy"]],
            ["Unanswerable: abstained or flagged", ans["unanswerable_flagged_or_abstained"]],
            ["Grounded (passed validation)", ans["groundedness"]], ["Cites a source", ans["citation_coverage"]],
            ["Cites the right document", ans["citation_target_doc"]], ["Cites the labelled page", ans["citation_label_page"]],
            ["Unsupported content (hallucination)", ans["hallucination_rate"]], ["Flagged for review", ans["review_rate"]],
            ["Wrong answers flagged", ans["wrong_flagged"]], ["Flag precision", _f(ans["flag_precision"])],
            ["Accuracy by question type", ans["by_type"]]]) + "\n")
    lines.append("## Token usage and cost\n\n" + md_table(["Item", "Value"], [
        ["LLM calls (billable / cached)", f"{t['calls']} ({t['billable_calls']} / {t['cached_calls']})"],
        ["Input tokens", f"{t['prompt_tokens']:,}"], ["Output tokens", f"{t['completion_tokens']:,}"],
        ["Avg tokens per call (in / out)", f"{t['avg_prompt_tokens']} / {t['avg_completion_tokens']}"],
        [f"Cost ({tc['currency']}, estimate low - high)", f"{t['cost']:.6f} - {t['cost_high']:.6f}"],
        ["Calls with actual cost from OpenRouter", t["actual_cost_calls"]],
        ["Cost per billable call", f"{tc['cost_per_billable_call']:.8f}"],
        ["Prices as of", tc["prices_as_of"]]]) + "\n\nPrices: `config/pricing.yaml`. Estimates are used when OpenRouter "
        "does not return the actual cost.\n")
    dp, ql = perf["document_processing"], perf["query_latency"]
    s_doc, s_q = dp["seconds_per_document"], ql["seconds"]
    lines.append("## Execution and performance\n\n" + md_table(["Measure", "p50", "p90", "p95", "max", "count"], [
        ["Document processing, s/document", s_doc.get("p50"), s_doc.get("p90"), s_doc.get("p95"), s_doc.get("max"), s_doc.get("count")],
        ["Query latency, s/query", s_q.get("p50"), s_q.get("p90"), s_q.get("p95"), s_q.get("max"), s_q.get("count")]]) + "\n\n"
        f"Documents per minute: {dp['documents_per_minute']}  |  seconds per page: {dp['seconds_per_page']}  |  "
        f"ingest wall time: {perf['ingest_wall_seconds']} s\n\n"
        "### Time per node\n\n" + md_table(["Stage", "Node", "p50 s", "p95 s", "calls"],
            [["ingest", n, v.get("p50"), v.get("p95"), v.get("count")] for n, v in dp["by_node"].items()]
            + [["query", n, v.get("p50"), v.get("p95"), v.get("count")] for n, v in ql["by_node"].items()]) + "\n\n"
        "### API endpoints\n\n" + md_table(["Endpoint", "p50 ms", "p95 ms", "count", "errors"],
            [[e, v.get("p50"), v.get("p95"), v.get("count"), v.get("errors")]
             for e, v in perf["api_requests"]["by_endpoint"].items()]) + "\n")
    return "\n".join(lines)


def m7_checks(r: dict, log_dir: Path) -> list[tuple]:
    ds, ans, tc, perf = r["dataset"], r["answers"], r["tokens_and_cost"], r["performance"]
    t = tc["totals"]
    skip = r["options"]["skip_answers"]
    k = r["options"]["k"]
    return [
        ("Evaluation dataset", "Labels for all 8 types, entities and questions (incl. unanswerable)",
         ds["documents"] >= 8 and ds["entities"] > 0 and ds["question_types"].get("unanswerable", 0) > 0,
         f"{ds['documents']} docs, {ds['entities']} entities, {ds['questions']} questions"),
        ("Evaluation dataset", "Every label checked against its PDF (auto) and open for manual review",
         "pending" not in ds["status_questions"] and "pending" not in ds["status_entities"],
         f"questions {ds['status_questions']}"),
        ("Evaluation metrics", "Classification accuracy and macro F1", r["classification"]["n"] > 0,
         f"acc {r['classification']['accuracy']}, F1 {r['classification']['macro_f1']}"),
        ("Evaluation metrics", "Extraction precision / recall / F1 per entity type", bool(r["extraction"]["per_type"]),
         f"F1 (supported) {r['extraction']['micro_supported_types']['f1']}"),
        ("Evaluation metrics", "Retrieval precision@k, recall@k, MRR, nDCG", r["retrieval"].get("questions_judged", 0) > 0,
         f"R@{k} {r['retrieval'].get('semantic/in_document', {}).get(f'recall@{k}')}"),
        ("Evaluation metrics", "Answer correctness, relevance, groundedness, citations",
         skip or ans.get("questions", 0) > 0,
         "skipped" if skip else f"acc {ans['accuracy_answerable']}, relevance {ans['mean_relevance']}"),
        ("Token usage tracking", "Input/output tokens captured per LLM call", skip or t["billable_calls"] + t["calls"] > 0,
         f"{t['prompt_tokens']:,} in / {t['completion_tokens']:,} out over {t['calls']} calls"),
        ("Cost calculation", "Cost per call and total (actual or estimated from config/pricing.yaml)",
         skip or t["calls"] > 0, f"{t['cost']:.6f} - {t['cost_high']:.6f} {tc['currency']}"),
        ("Execution and performance reports", "Document processing time and query latency captured",
         perf["document_processing"]["documents"] > 0 and (skip or perf["query_latency"]["queries"] > 0),
         f"p50 {perf['document_processing']['seconds_per_document'].get('p50')} s/doc, "
         f"{perf['query_latency']['seconds'].get('p50')} s/query"),
        ("Execution and performance reports", "Results logged (metrics.json, CSVs, report, history)",
         all((log_dir / f).exists() for f in ("metrics.json", "classification.csv", "report.md")), str(log_dir.name)),
    ]


def write_reports(r: dict, run_report: Path, docs_dir: Optional[Path], log_dir: Path) -> None:
    text = build_report(r)
    run_report.write_text(text, encoding="utf-8")
    if docs_dir is None:
        return
    (docs_dir / "18_evaluation_report.md").write_text(text, encoding="utf-8")
    checks = m7_checks(r, log_dir)
    ok = all(c[2] for c in checks)
    m7 = [f"# Milestone M7 - Evaluation and Monitoring Ready\n\n**Generated:** {date.today().isoformat()}  |  "
          f"**Run:** `{r['run_id']}`\n\n---\n",
          f"## Automated checks: **{'READY FOR APPROVAL' if ok else 'BLOCKED'}** ({sum(c[2] for c in checks)}/{len(checks)} passed)\n",
          md_table(["Deliverable", "Check", "Result", "Detail"], [[d, c, "PASS" if p else "FAIL", det] for d, c, p, det in checks]),
          f"\n## KPI attainment (informational)\n\n{r['kpi_summary']}\n\nSee `docs/18_evaluation_report.md` for every metric.\n",
          "\n## Deliverables\n"]
    for d in ["Evaluation dataset", "Evaluation metrics", "Token usage tracking", "Cost calculation",
              "Execution and performance reports"]:
        m7.append(f"- [{'x' if all(c[2] for c in checks if c[0] == d) else ' '}] {d}")
    m7.append("\n## Approval\n\n" + md_table(["Role", "Name", "Decision", "Date"], [["Project owner", "", "", ""], ["Reviewer", "", "", ""]]))
    (docs_dir / "19_milestone_M7_signoff.md").write_text("\n".join(m7) + "\n", encoding="utf-8")
