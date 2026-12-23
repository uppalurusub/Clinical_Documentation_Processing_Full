"""Run the test groups with pytest, keep JUnit XML files and write the test-result reports.

    python -m backend.testing.run_tests                  # unit + integration + e2e + regression
    python -m backend.testing.run_tests --groups unit    # one group

Groups are pytest markers set in tests/conftest.py:
    unit         tests/unit         individual agents and helpers
    integration  tests/integration  the API end to end over all clinical document types
    e2e          tests/e2e          a real server started with the pilot configuration
    regression   tests/*.py         component suites carried forward from earlier phases

Writes outputs/test_results/<run_id>/<group>.xml (+ summary.json) and
docs/20_unit_test_results.md, docs/21_integration_test_results.md.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from backend.core.paths import DOCS_DIR, PROJECT_ROOT
from backend.core.settings import get_settings

GROUPS = {
    "unit": "Unit tests of individual agents",
    "integration": "API integration tests",
    "e2e": "Final end-to-end tests (real server, pilot configuration)",
    "regression": "Component regression suites (earlier phases)",
}
# what each test file covers (shown in the reports)
COVERS = {
    "tests/unit/test_agents.py": "AG-1..AG-5 agents, extraction rules, query expansion, extractive answerer",
    "tests/unit/test_evaluation_dataset.py": "evaluation labels and retrieval metric counting",
    "tests/integration/test_api_workflows.py": "upload -> chunks -> search -> answer -> run file -> monitoring",
    "tests/integration/test_document_types.py": "all 8 clinical document types end to end",
    "tests/integration/test_qa_scenarios.py": "question-answering scenarios (lookup, list, abbreviations, unanswerable ...)",
    "tests/integration/test_source_references.py": "references match document text, page and chunk",
    "tests/integration/test_llm_failures.py": "LLM failures, retries, fallback and missing usage metadata",
    "tests/unit/test_deploy.py": "storage layout, atomic writes, lock, backup/restore, configure, package",
    "tests/unit/test_testing_tools.py": "tuner choice rules, percentiles, defect verification",
    "tests/e2e/test_pilot_e2e.py": "real uvicorn server with config/pilot.env: ingest, demo scenarios, gold answers, "
                                   "lock, restart persistence, backup/restore, monitoring",
}


def parse_junit(path: Path) -> dict:
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root)
    cases = []
    for s in suites:
        for tc in s.iter("testcase"):
            outcome = "passed"
            message = ""
            for tag in ("failure", "error", "skipped"):
                el = tc.find(tag)
                if el is not None:
                    outcome = {"failure": "failed", "error": "error", "skipped": "skipped"}[tag]
                    message = (el.get("message") or "")[:300]
            file = tc.get("file") or tc.get("classname", "").replace(".", "/") + ".py"
            cases.append({"file": file, "name": tc.get("name"), "classname": tc.get("classname"),
                          "seconds": float(tc.get("time") or 0), "outcome": outcome, "message": message})
    counts = defaultdict(int)
    for c in cases:
        counts[c["outcome"]] += 1
    return {"total": len(cases), **{k: counts.get(k, 0) for k in ("passed", "failed", "error", "skipped")},
            "seconds": round(sum(c["seconds"] for c in cases), 2), "cases": cases}


def run_group(group: str, out: Path) -> dict:
    xml = out / f"{group}.xml"
    env = {**os.environ, "CNLP_EMBEDDING_PROVIDER": os.environ.get("CNLP_EMBEDDING_PROVIDER", "hashing")}
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-m", group,
           f"--junitxml={xml}", "-o", "junit_family=xunit1"]
    proc = subprocess.run(cmd, cwd=PROJECT_ROOT, env=env, capture_output=True, text=True)
    res = parse_junit(xml) if xml.exists() else {"total": 0, "passed": 0, "failed": 0, "error": 1,
                                                 "skipped": 0, "seconds": 0.0, "cases": []}
    res.update({"group": group, "exit_code": proc.returncode, "command": " ".join(cmd[1:]),
                "tail": proc.stdout.strip().splitlines()[-1:] if proc.stdout else []})
    return res


def _by_file(cases: list[dict]) -> list[dict]:
    files = defaultdict(lambda: {"tests": 0, "passed": 0, "failed": 0, "seconds": 0.0})
    for c in cases:
        f = c["file"].replace("\\", "/")
        f = f[f.index("tests/"):] if "tests/" in f else f
        files[f]["tests"] += 1
        files[f]["passed"] += c["outcome"] == "passed"
        files[f]["failed"] += c["outcome"] in ("failed", "error")
        files[f]["seconds"] += c["seconds"]
    return [{"file": k, **v, "seconds": round(v["seconds"], 2)} for k, v in sorted(files.items())]


def group_report(r: dict, title: str, run_id: str, env: str) -> str:
    status = "PASSED" if r["failed"] == 0 and r["error"] == 0 and r["total"] > 0 else "FAILED"
    md = [f"# {title}", "",
          f"Run `{run_id}` ({datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC). Environment: {env}.", "",
          f"**Result: {status}** - {r['passed']}/{r['total']} passed, {r['failed']} failed, {r['error']} errors, "
          f"{r['skipped']} skipped, {r['seconds']} s.", "",
          f"Command: `python {r['command']}`  |  JUnit XML: `outputs/test_results/{run_id}/{r['group']}.xml`", "",
          "## By file", "", "| file | covers | tests | passed | failed | seconds |", "|---|---|---|---|---|---|"]
    for f in _by_file(r["cases"]):
        md.append(f"| `{f['file']}` | {COVERS.get(f['file'], '')} | {f['tests']} | {f['passed']} | {f['failed']} | {f['seconds']} |")
    bad = [c for c in r["cases"] if c["outcome"] in ("failed", "error")]
    if bad:
        md += ["", "## Failures", ""] + [f"* `{c['classname']}::{c['name']}` - {c['message']}" for c in bad]
    md += ["", "## Test cases", "", "| test | outcome | seconds |", "|---|---|---|"]
    md += [f"| `{c['name']}` | {c['outcome']} | {round(c['seconds'], 3)} |" for c in r["cases"]]
    return "\n".join(md) + "\n"


def run_tests(groups=("unit", "integration", "e2e", "regression"), log=print, write_docs: bool = True) -> dict:
    s = get_settings()
    run_id = f"tests_{datetime.now(timezone.utc):%Y%m%d%H%M%S}_{uuid.uuid4().hex[:6]}"
    out = Path(s.outputs_dir) / "test_results" / run_id
    out.mkdir(parents=True, exist_ok=True)
    env = (f"Python {sys.version.split()[0]}, embedding `{os.environ.get('CNLP_EMBEDDING_PROVIDER', 'hashing')}`, "
           "simulated OpenRouter (tests never call the network)")
    results = {}
    for g in groups:
        log(f"Running {g} tests ...")
        results[g] = run_group(g, out)
        r = results[g]
        log(f"  {g}: {r['passed']}/{r['total']} passed, {r['failed'] + r['error']} failed ({r['seconds']} s)")
    summary = {"run_id": run_id, "at": datetime.now(timezone.utc).isoformat(), "env": env, "log_dir": str(out),
               "groups": {g: {k: v for k, v in r.items() if k != "cases"} for g, r in results.items()},
               "all_passed": all(r["failed"] == 0 and r["error"] == 0 and r["total"] > 0 for r in results.values())}
    (out / "summary.json").write_text(json.dumps({**summary, "cases": {g: r["cases"] for g, r in results.items()}},
                                                 indent=2), encoding="utf-8")
    if write_docs:
        if "unit" in results:
            (DOCS_DIR / "20_unit_test_results.md").write_text(
                group_report(results["unit"], "Unit test results", run_id, env), encoding="utf-8")
        integ = [results[g] for g in ("integration", "e2e", "regression") if g in results]
        if integ:
            text = "\n".join(group_report(r, f"Integration test results - {GROUPS[r['group']]}", run_id, env)
                             for r in integ)
            (DOCS_DIR / "21_integration_test_results.md").write_text(text, encoding="utf-8")
    summary["results"] = results
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description="Run unit/integration/regression tests and write reports")
    ap.add_argument("--groups", nargs="+", default=list(GROUPS), choices=list(GROUPS))
    a = ap.parse_args()
    r = run_tests(a.groups)
    print(f"{'ALL PASSED' if r['all_passed'] else 'FAILURES'} -> {r['log_dir']}")
    return 0 if r["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
