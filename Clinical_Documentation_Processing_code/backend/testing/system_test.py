"""System test: run everything Testing and Optimization needs and write the deliverable reports.

    python -m backend.testing.system_test --mock-llm                 # offline, ~2 minutes
    python -m backend.testing.system_test                            # real OpenRouter for the evaluation
    python -m backend.testing.system_test --mock-llm --tune          # + parameter tuning (~12 min)
    python -m backend.testing.system_test --mock-llm --no-load       # skip the load test

Steps and outputs (all files):
    1. unit / integration / regression tests  -> docs/20_unit_test_results.md, docs/21_integration_test_results.md
    2. evaluation suite vs the pre-fix baseline -> docs/22_evaluation_report.md
    3. parameter tuning (only with --tune)      -> docs/23_optimization_report.md, config/optimized.env
    4. latency / throughput load test           -> docs/24_performance_report.md
    5. defect register + test verification      -> docs/25_defect_resolution_report.md
    6. milestone check                          -> docs/26_milestone_M8_signoff.md
Raw results: outputs/test_results/, outputs/evaluations/, outputs/optimization/, outputs/load_tests/.
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path

import yaml

from backend.core.paths import DOCS_DIR, PROJECT_ROOT
from backend.core.settings import get_settings

BASELINE = PROJECT_ROOT / "data" / "evaluation" / "baseline_metrics.json"


# ------------------------------------------------------------------ evaluation report
def _get(d: dict, path: str):
    for p in path.split("."):
        if not isinstance(d, dict) or p not in d:
            return None
        d = d[p]
    return d


EVAL_ROWS = [
    ("Answer accuracy (answerable)", "answers.accuracy_answerable"),
    ("Lookup questions", "answers.by_type.lookup"),
    ("List questions", "answers.by_type.list"),
    ("Numeric questions", "answers.by_type.numeric"),
    ("Date questions", "answers.by_type.date"),
    ("Unanswerable: correct abstention", "answers.abstention_accuracy"),
    ("Unanswerable: abstained or flagged", "answers.unanswerable_flagged_or_abstained"),
    ("Citation coverage", "answers.citation_coverage"),
    ("Hallucination rate (lower is better)", "answers.hallucination_rate"),
    ("Review rate, all answers (lower is better)", "answers.review_rate_all"),
    ("Wrong answers flagged", "answers.wrong_flagged"),
    ("Review flag precision (KPI-10)", "answers.flag_precision"),
    ("Retrieval MRR (semantic, in document)", "retrieval.semantic/in_document.mrr"),
    ("Retrieval recall@5 (semantic, in document)", "retrieval.semantic/in_document.recall@5"),
    ("Extraction F1 (supported types, micro)", "extraction.micro_supported_types.f1"),
    ("  medication F1", "extraction.per_type.medication.f1"),
    ("  diagnosis F1", "extraction.per_type.diagnosis.f1"),
    ("  vital_sign F1", "extraction.per_type.vital_sign.f1"),
    ("  lab_value F1", "extraction.per_type.lab_value.f1"),
    ("  date F1", "extraction.per_type.date.f1"),
    ("Classification macro F1", "classification.macro_f1"),
    ("Avg prompt tokens per LLM call", "tokens_and_cost.totals.avg_prompt_tokens"),
    ("LLM calls", "tokens_and_cost.totals.calls"),
]


def evaluation_report(now: dict, before: dict | None) -> str:
    from backend.evaluation.report import build_report
    md = ["# Evaluation report (Testing and Optimization)", "",
          f"Run `{now['run_id']}` ({now['at']}). LLM: `{now['llm']['provider']}/{now['llm']['model']}`; "
          f"embedding: `{now['embedding'].get('model')}`.", ""]
    if before:
        md += ["## Before vs after defect fixes", "",
               f"Before = `{before['run_id']}` (the system as delivered before this stage, same offline setup); "
               "after = this run.", "",
               "| metric | before | after |", "|---|---|---|"]
        for label, path in EVAL_ROWS:
            b, a = _get(before, path), _get(now, path)
            md.append(f"| {label} | {'n/a' if b is None else b} | {'n/a' if a is None else a} |")
        md += ["", "Notes:",
               "* Before the fixes, diagnoses and vital signs were not extracted at all (D-03), and only 6 vital "
               "signs were labelled (D-13): the 'after' extraction scores use the completed labels "
               f"({_get(now, 'dataset.entities')} entities).",
               "* 'Wrong answers flagged' now also counts unanswerable questions that were answered (D-13), "
               "so the denominator grew; precision is the share of flagged answers that were really wrong.",
               "* Unanswerable questions are scored strictly: a correct abstention counts; an answer from a "
               "related sentence that is flagged for review counts in 'abstained or flagged' only.", ""]
        bk = {r["kpi_id"]: r for r in before.get("kpis", [])}
        md += ["## KPI scorecard", "", "| KPI | name | target | before | after | status |", "|---|---|---|---|---|---|"]
        for r in now["kpis"]:
            md.append(f"| {r['kpi_id']} | {r['name']} | {r['target']} | {bk.get(r['kpi_id'], {}).get('measured')} | "
                      f"{r['measured']} | {r['status']} |")
        md.append("")
    md += ["## Full evaluation (after)", ""]
    body = build_report(now)
    md.append(re.sub(r"^# .*\n", "", body, count=1))
    return "\n".join(md)


# ------------------------------------------------------------------ defects
def _test_outcomes(test_summary: dict | None) -> dict:
    """'tests/path.py::name' (parameters stripped) -> list of outcomes."""
    out: dict[str, list] = {}
    if not test_summary:
        return out
    for cases in test_summary.get("cases", {}).values():
        for c in cases:
            f = c["file"].replace("\\", "/")
            f = f[f.index("tests/"):] if "tests/" in f else f
            base = c["name"].split("[")[0]
            out.setdefault(f"{f}::{base}", []).append(c["outcome"])
    return out


def defect_report(test_summary: dict | None) -> tuple[str, list[dict]]:
    reg = yaml.safe_load((PROJECT_ROOT / "config" / "defects.yaml").read_text(encoding="utf-8"))
    outcomes = _test_outcomes(test_summary)
    rows = []
    for d in reg["defects"]:
        tests = d.get("verified_by") or []
        res = [outcomes.get(t.split("[")[0]) for t in tests]
        if not tests:
            verified = "n/a"
        elif any(r is None for r in res):
            verified = "not run"
        else:
            verified = "yes" if all(o == "passed" for r in res for o in r) else "NO"
        rows.append({**d, "verified": verified})
    sev = {"critical": 0, "major": 1, "minor": 2}
    count = lambda key, val: sum(1 for r in rows if r.get(key) == val)  # noqa: E731
    md = ["# Defect resolution report", "",
          f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC from `config/defects.yaml`; each fix is "
          "verified by the tests named in `verified_by` (results from the test run of this system test).", "",
          f"**{len(rows)} defects**: {count('status', 'fixed')} fixed, {count('status', 'mitigated')} mitigated, "
          f"{count('status', 'known_limitation')} accepted as known limitations. "
          f"Fixes verified by passing tests: {sum(r['verified'] == 'yes' for r in rows)}/"
          f"{sum(r['verified'] != 'n/a' for r in rows)}.", "",
          "| id | severity | component | title | status | verified |", "|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: (sev.get(r.get("severity"), 9), r["id"])):
        md.append(f"| {r['id']} | {r.get('severity')} | {r.get('component')} | {r['title']} | {r['status']} | {r['verified']} |")
    md += ["", "## Details", ""]
    for r in rows:
        md += [f"### {r['id']} - {r['title']}", "",
               f"* **Severity / component:** {r.get('severity')} / {r.get('component')}",
               f"* **Found by:** {r.get('found_by')}",
               f"* **Problem:** {r.get('description')}",
               f"* **Root cause:** {r.get('root_cause')}",
               f"* **Resolution:** {r.get('fix')}",
               f"* **Status:** {r['status']} - verified: {r['verified']}"
               + (f" ({', '.join('`' + t + '`' for t in r.get('verified_by') or [])})" if r.get("verified_by") else ""),
               ""]
    md += ["## Known limitations", ""] + [f"* {x}" for x in reg.get("known_limitations", [])] + [""]
    return "\n".join(md), rows


# ------------------------------------------------------------------ milestone
def _latest(folder: Path) -> dict | None:
    files = sorted(folder.glob("*/results.json"))
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def milestone(tests: dict | None, ev: dict | None, defects: list[dict], tune: dict | None, load: dict | None) -> str:
    g = (tests or {}).get("groups", {})

    def grp(name):
        r = g.get(name)
        return (r is not None and r["failed"] == 0 and r["error"] == 0 and r["total"] > 0,
                f"{r['passed']}/{r['total']} passed" if r else "not run")

    met = sum(1 for k in (ev or {}).get("kpis", []) if k["status"] == "met")
    measured = sum(1 for k in (ev or {}).get("kpis", []) if k["status"] != "not measured")
    fixed = [d for d in defects if d["status"] == "fixed"]
    unverified = [d["id"] for d in fixed if d["verified"] != "yes"]
    open_major = [d["id"] for d in defects if d["status"] not in ("fixed", "mitigated", "known_limitation")
                  and d.get("severity") in ("critical", "major")]
    load_ok = bool(load) and all(s["errors"] == 0 for s in load["scenarios"])
    checks = [
        ("Unit tests of individual agents pass", *grp("unit")),
        ("API integration tests pass (8 document types, QA scenarios, references, LLM failures)", *grp("integration")),
        ("Regression suites from earlier phases pass", *grp("regression")),
        ("Evaluation run completed", ev is not None, f"run {ev['run_id']}, {met}/{measured} measured KPIs met" if ev else "not run"),
        ("All fixed defects verified by passing tests", bool(fixed) and not unverified,
         f"{len(fixed) - len(unverified)}/{len(fixed)} verified" + (f"; unverified: {', '.join(unverified)}" if unverified else "")),
        ("No open critical/major defects", not open_major, ", ".join(open_major) or "none"),
        ("Known limitations documented", True, "docs/25_defect_resolution_report.md"),
        ("Optimized configuration produced", (PROJECT_ROOT / "config" / "optimized.env").exists(),
         f"config/optimized.env (tuning run {tune['run_id']})" if tune else "config/optimized.env"),
        ("Latency and throughput measured, no errors under load", load_ok,
         f"run {load['run_id']}" if load else "not run"),
    ]
    ok = all(c[1] for c in checks)
    md = [f"# Milestone M8 - System Testing Completed", "",
          f"**Generated:** {date.today().isoformat()}", "", "---", "",
          f"## Automated checks: **{'READY FOR APPROVAL' if ok else 'BLOCKED'}** "
          f"({sum(c[1] for c in checks)}/{len(checks)} passed)", "",
          "| check | result | evidence |", "|---|---|---|"]
    md += [f"| {c[0]} | {'PASS' if c[1] else 'FAIL'} | {c[2]} |" for c in checks]
    md += ["", "## Deliverables", "",
           "| deliverable | file |", "|---|---|",
           "| Unit test results | docs/20_unit_test_results.md (+ JUnit XML in outputs/test_results/) |",
           "| Integration test results | docs/21_integration_test_results.md |",
           "| Evaluation report | docs/22_evaluation_report.md |",
           "| Optimization (tuning) report | docs/23_optimization_report.md |",
           "| Performance report (latency, throughput) | docs/24_performance_report.md |",
           "| Defect resolution report | docs/25_defect_resolution_report.md |",
           "| Optimized configuration | config/optimized.env |", ""]
    if ev:
        md += ["## KPI scorecard", "", "| KPI | name | target | measured | status |", "|---|---|---|---|---|"]
        md += [f"| {k['kpi_id']} | {k['name']} | {k['target']} | {k['measured']} | {k['status']} |" for k in ev["kpis"]]
        md.append("")
    md += ["## Sign-off", "", "| role | name | decision | date |", "|---|---|---|---|",
           "| Project lead |  |  |  |", "| Clinical reviewer |  |  |  |", "| QA |  |  |  |", ""]
    return "\n".join(md)


# ------------------------------------------------------------------ main flow
def system_test(mock_llm: bool = True, tune: bool = False, quick_tune: bool = False, load: bool = True,
                log=print) -> dict:
    from backend.evaluation.run import run_suite
    from backend.optimization.load_test import load_test
    from backend.optimization.tune import tune as run_tune
    from backend.testing.run_tests import run_tests

    s = get_settings()
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    tests = run_tests(log=log)
    log("Evaluation suite ...")
    ev = run_suite(s, mock_llm=mock_llm, write_docs=False)
    before = json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.exists() else None
    (DOCS_DIR / "22_evaluation_report.md").write_text(evaluation_report(ev, before), encoding="utf-8")
    tune_res = None
    if tune or quick_tune:
        log("Parameter tuning ...")
        tune_res = run_tune(s, mock_llm=mock_llm, quick=quick_tune, log=log)
    else:
        tune_res = _latest(Path(s.outputs_dir) / "optimization")
    load_res = None
    if load:
        log("Load test ...")
        load_res = load_test(concurrency=(1, 2, 4, 8), requests=24, real_llm=not mock_llm, log=log)
    else:
        load_res = _latest(Path(s.outputs_dir) / "load_tests")
    text, defects = defect_report(json.loads((Path(tests["log_dir"]) / "summary.json").read_text(encoding="utf-8")))
    (DOCS_DIR / "25_defect_resolution_report.md").write_text(text, encoding="utf-8")
    m8 = milestone(tests, ev, defects, tune_res, load_res)
    (DOCS_DIR / "26_milestone_M8_signoff.md").write_text(m8, encoding="utf-8")
    ready = "READY FOR APPROVAL" in m8
    log(f"Milestone M8: {'READY FOR APPROVAL' if ready else 'BLOCKED'} -> docs/26_milestone_M8_signoff.md")
    return {"tests": tests, "evaluation": ev, "tune": tune_res, "load": load_res, "ready": ready}


def main() -> int:
    ap = argparse.ArgumentParser(description="System test: tests, evaluation, tuning, load test, reports")
    ap.add_argument("--mock-llm", action="store_true", help="Simulated OpenRouter (offline, no cost)")
    ap.add_argument("--tune", action="store_true", help="Run the full parameter tuning (slow)")
    ap.add_argument("--quick-tune", action="store_true", help="Run the small tuning grid")
    ap.add_argument("--no-load", action="store_true", help="Skip the load test")
    a = ap.parse_args()
    r = system_test(a.mock_llm, a.tune, a.quick_tune, not a.no_load)
    return 0 if r["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
