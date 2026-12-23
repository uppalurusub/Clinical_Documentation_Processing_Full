"""Tune chunking, retrieval and validation parameters against the evaluation set.

    python -m backend.optimization.tune --mock-llm            # offline: simulated OpenRouter, no cost
    python -m backend.optimization.tune                        # real Llama 3.3 (costs a few cents per trial)
    python -m backend.optimization.tune --quick --mock-llm     # smaller grids (~3 minutes)
    python -m backend.optimization.tune --stages chunking      # one stage only

Every trial is a full evaluation run (backend.evaluation.run.run_suite) in throw-away folders with a
different set of CNLP_* settings. Three stages, each starting from the best of the one before:

  1. chunking    chunk_size x chunk_overlap
  2. retrieval   rag_top_k x rag_context_char_budget x graph_retrieval (first strategy)
  3. validation  graph_min_evidence x graph_min_term_coverage   (calibrates the review flag)

Stages 1-2 maximise answer quality = mean(answer accuracy, abstention accuracy, list accuracy, MRR);
trials within QUALITY_TIE of the best are treated as equal and the one with the fewest prompt tokens
wins (cost). Stage 3 maximises the F1 of the review flag (precision: flagged answers that were wrong;
recall: wrong answers that were flagged) without lowering answer accuracy.

Writes:
    outputs/optimization/<run_id>/  chunking.csv, retrieval.csv, validation.csv, results.json
    config/optimized.env            the chosen settings (NOT applied automatically - copy into .env)
    docs/23_optimization_report.md
"""
from __future__ import annotations

import argparse
import csv
import itertools
import json
import shutil
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from backend.core.paths import DOCS_DIR, PROJECT_ROOT
from backend.core.settings import Settings, get_settings

QUALITY_TIE = 0.005

GRIDS = {
    "chunking": {"chunk_size": [300, 500, 800, 1200], "chunk_overlap": [0, 60, 120, 200]},
    "retrieval": {"rag_top_k": [3, 4, 6, 8], "rag_context_char_budget": [3000, 6000],
                  "graph_retrieval": ["semantic", "hybrid"]},
    "validation": {"graph_min_evidence": [0.2, 0.3, 0.4, 0.5], "graph_min_term_coverage": [0.4, 0.5, 0.6]},
}
QUICK = {
    "chunking": {"chunk_size": [500, 800, 1200], "chunk_overlap": [60, 120]},
    "retrieval": {"rag_top_k": [4, 6], "rag_context_char_budget": [3000, 6000], "graph_retrieval": ["semantic"]},
    "validation": {"graph_min_evidence": [0.3, 0.4], "graph_min_term_coverage": [0.5, 0.6]},
}
ENV = {k: f"CNLP_{k.upper()}" for g in GRIDS.values() for k in g}


def _trial(settings: Settings, params: dict, mock_llm: bool) -> dict:
    """One full evaluation with these settings; returns a flat row of the numbers that matter."""
    from backend.evaluation.run import run_suite
    tmp = Path(tempfile.mkdtemp(prefix="cnlp_tune_"))
    try:
        s = settings.model_copy(update={**params, "outputs_dir": tmp})
        r = run_suite(s, mock_llm=mock_llm, write_docs=False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    a, ret = r["answers"], r["retrieval"]
    sem = ret.get(f"{params.get('graph_retrieval', settings.graph_retrieval)}/in_document",
                  ret.get("semantic/in_document", {}))
    wrong_flagged, wrong = (int(x) for x in a["wrong_flagged"].split("/"))
    totals = r["tokens_and_cost"]["totals"]
    lists = a["by_type"].get("list")
    quality = [a["accuracy_answerable"], a["abstention_accuracy"], sem.get("mrr", 0.0)]
    if lists is not None:
        quality.append(lists)
    prec, rec = a.get("flag_precision") or 0.0, (wrong_flagged / wrong if wrong else 1.0)
    return {
        **params,
        "quality": round(sum(quality) / len(quality), 4),
        "answer_accuracy": a["accuracy_answerable"], "abstention_accuracy": a["abstention_accuracy"],
        "list_accuracy": lists, "mrr": sem.get("mrr"), "recall@5": sem.get("recall@5"),
        "hit@1": sem.get("hit@1"), "citation_coverage": a["citation_coverage"],
        "hallucination_rate": a["hallucination_rate"], "review_rate": a["review_rate_all"],
        "flag_precision": round(prec, 4), "flag_recall": round(rec, 4),
        "flag_f1": round(2 * prec * rec / (prec + rec), 4) if prec + rec else 0.0,
        "wrong_answers": wrong, "chunks": r["chunking"]["chunks"], "avg_chunk_chars": r["chunking"]["avg_chars"],
        "avg_prompt_tokens": totals["avg_prompt_tokens"], "llm_calls": totals["calls"],
        "cost": totals["cost"], "seconds": r["seconds"],
    }


def _changes(row: dict, defaults: dict | None) -> float:
    """How far a trial is from the current settings (relative change, summed) - ties go to the
    smaller change, which keeps away from untested edges of the grid."""
    if not defaults:
        return 0.0
    d = 0.0
    for k, v in defaults.items():
        if k in row and row[k] != v:
            d += abs(float(row[k]) - float(v)) / (abs(float(v)) or 1.0) if isinstance(v, (int, float)) else 1.0
    return d


def _best(rows: list[dict], stage: str, base_accuracy: float | None = None, defaults: dict | None = None) -> dict:
    if stage == "validation":
        ok = [r for r in rows if base_accuracy is None or r["answer_accuracy"] >= base_accuracy - 1e-9] or rows
        return max(ok, key=lambda r: (r["flag_f1"], -r["review_rate"], r["quality"], -_changes(r, defaults)))
    top = max(r["quality"] for r in rows)
    tied = [r for r in rows if r["quality"] >= top - QUALITY_TIE]
    return min(tied, key=lambda r: (r["avg_prompt_tokens"], -r["quality"], _changes(r, defaults)))


def _write_csv(rows: list[dict], path: Path) -> None:
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def tune(settings: Settings, stages=("chunking", "retrieval", "validation"), mock_llm: bool = True,
         quick: bool = False, log=print, write_docs: bool = True) -> dict:
    grids = QUICK if quick else GRIDS
    run_id = f"tune_{datetime.now(timezone.utc):%Y%m%d%H%M%S}_{uuid.uuid4().hex[:6]}"
    out = Path(settings.outputs_dir) / "optimization" / run_id
    out.mkdir(parents=True, exist_ok=True)
    defaults = {k: getattr(settings, k) for k in ENV}
    chosen = dict(defaults)
    t0 = time.perf_counter()

    log(f"Baseline trial with current settings ({'mock LLM' if mock_llm else 'OpenRouter'}) ...")
    baseline = _trial(settings, {}, mock_llm) | {k: defaults[k] for k in ENV}
    results = {"run_id": run_id, "at": datetime.now(timezone.utc).isoformat(), "mock_llm": mock_llm,
               "embedding": f"{settings.embedding_provider}", "quick": quick,
               "baseline": baseline, "stages": {}}

    for stage in stages:
        grid = grids[stage]
        names = list(grid)
        combos = [dict(zip(names, v)) for v in itertools.product(*grid.values())]
        if stage == "chunking":
            combos = [c for c in combos if c["chunk_overlap"] < c["chunk_size"] // 2]
        rows = []
        for i, combo in enumerate(combos, 1):
            params = {**chosen, **combo}
            row = _trial(settings, params, mock_llm)
            row = {**combo, **{k: v for k, v in row.items() if k not in ENV}}
            rows.append(row)
            log(f"  [{stage} {i}/{len(combos)}] {combo} -> quality {row['quality']} "
                f"acc {row['answer_accuracy']} flagF1 {row['flag_f1']} tokens {row['avg_prompt_tokens']}")
        best = _best(rows, stage, base_accuracy=baseline["answer_accuracy"] if stage == "validation" else None,
                     defaults={k: defaults[k] for k in names})
        chosen.update({k: best[k] for k in names})
        _write_csv(rows, out / f"{stage}.csv")
        results["stages"][stage] = {"grid": grid, "trials": len(rows), "best": best,
                                    "chosen": {k: best[k] for k in names}}

    final = _trial(settings, chosen, mock_llm) | {k: chosen[k] for k in ENV}
    results.update({"chosen": chosen, "defaults": defaults, "final": final,
                    "changed": {k: {"from": defaults[k], "to": chosen[k]} for k in ENV if chosen[k] != defaults[k]},
                    "seconds": round(time.perf_counter() - t0, 1), "log_dir": str(out)})
    (out / "results.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    env_text = optimized_env(results)
    (out / "optimized.env").write_text(env_text, encoding="utf-8")
    (PROJECT_ROOT / "config" / "optimized.env").write_text(env_text, encoding="utf-8")
    if write_docs:
        (DOCS_DIR / "23_optimization_report.md").write_text(report(results), encoding="utf-8")
    return results


def optimized_env(r: dict) -> str:
    lines = ["# Optimized configuration - written by python -m backend.optimization.tune",
             f"# run {r['run_id']} at {r['at']}",
             f"# tuned with: embedding={r['embedding']}, llm={'simulated OpenRouter' if r['mock_llm'] else 'OpenRouter Llama 3.3'}",
             "# NOT applied automatically. To use: copy these lines into .env (or set them in the environment).",
             "# Re-run the tuner with your real embedding model and LLM before relying on these values.", ""]
    for k, env in ENV.items():
        mark = "" if r["chosen"][k] == r["defaults"][k] else f"    # changed from {r['defaults'][k]}"
        lines.append(f"{env}={r['chosen'][k]}{mark}")
    return "\n".join(lines) + "\n"


def _table(rows: list[dict], cols: list[str]) -> list[str]:
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        out.append("| " + " | ".join("" if r.get(c) is None else str(r.get(c)) for c in cols) + " |")
    return out


def report(r: dict) -> str:
    b, f = r["baseline"], r["final"]
    metrics = ["quality", "answer_accuracy", "abstention_accuracy", "list_accuracy", "mrr", "recall@5",
               "flag_precision", "flag_recall", "flag_f1", "review_rate", "avg_prompt_tokens", "chunks", "cost"]
    md = ["# Optimization report", "",
          f"Run `{r['run_id']}` ({r['at']}), {r['seconds']} s. Embedding: `{r['embedding']}`; LLM: "
          f"{'simulated OpenRouter (offline)' if r['mock_llm'] else 'OpenRouter Llama 3.3 70B'}.", "",
          "Each trial is a complete evaluation run (all dataset PDFs ingested through the graph, every "
          "evaluation question asked through `/rag/ask`).", "",
          "## Result: defaults vs optimized", "",
          "| metric | defaults | optimized |", "|---|---|---|"]
    md += [f"| {m} | {b.get(m)} | {f.get(m)} |" for m in metrics]
    md += ["", "## Chosen settings", "", "| setting | default | optimized |", "|---|---|---|"]
    md += [f"| `{ENV[k]}` | {r['defaults'][k]} | **{r['chosen'][k]}** |" for k in ENV]
    md += ["", "Written to `config/optimized.env` (not applied automatically).", ""]
    for stage, st in r["stages"].items():
        rows = list(csv.DictReader(open(Path(r["log_dir"]) / f"{stage}.csv", encoding="utf-8")))
        keys = list(st["grid"])
        cols = keys + (["flag_f1", "flag_precision", "flag_recall", "review_rate", "answer_accuracy"]
                       if stage == "validation" else
                       ["quality", "answer_accuracy", "abstention_accuracy", "list_accuracy", "mrr",
                        "avg_prompt_tokens", "chunks"])
        md += [f"## Stage: {stage} ({st['trials']} trials)", "",
               "Chosen: " + ", ".join(f"`{k}={v}`" for k, v in st["chosen"].items()), ""]
        md += _table(rows, cols) + [""]
    md += ["## How the choice is made", "",
           "* Chunking and retrieval: highest quality = mean(answer accuracy, abstention accuracy, list "
           f"accuracy, MRR). Trials within {QUALITY_TIE} of the best count as equal; the one with the fewest "
           "prompt tokens (lowest cost) wins.",
           "* Validation thresholds: highest F1 of the review flag, without lowering answer accuracy; ties go "
           "to the lower review rate, then to the values closest to the current settings.", "",
           "## Caveats", "",
           "* Tuned on the synthetic evaluation set (8 document types). Real documents can favour other values.",
           "* With the offline hashing embedder and simulated LLM, retrieval and answer numbers are a proxy. "
           "Re-run `python -m backend.optimization.tune` with Sentence Transformers and an OpenRouter key "
           "before adopting the values in production.", ""]
    return "\n".join(md)


def main() -> int:
    ap = argparse.ArgumentParser(description="Tune chunking, retrieval and validation settings")
    ap.add_argument("--mock-llm", action="store_true", help="Simulated OpenRouter (offline, no cost)")
    ap.add_argument("--quick", action="store_true", help="Smaller grids")
    ap.add_argument("--stages", nargs="+", default=["chunking", "retrieval", "validation"],
                    choices=["chunking", "retrieval", "validation"])
    a = ap.parse_args()
    r = tune(get_settings(), a.stages, a.mock_llm, a.quick)
    print(f"\nDone in {r['seconds']} s -> {r['log_dir']}")
    for k, v in r["changed"].items():
        print(f"  {ENV[k]}: {v['from']} -> {v['to']}")
    print(f"quality {r['baseline']['quality']} -> {r['final']['quality']}, "
          f"flag F1 {r['baseline']['flag_f1']} -> {r['final']['flag_f1']}")
    print("Written: config/optimized.env (copy into .env to apply), docs/23_optimization_report.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
