"""Pilot readiness: run every check for the controlled pilot and write the readiness report and M9 sign-off.

    python -m backend.deploy.pilot_readiness                # evaluation with the real LLM if a key is set
    python -m backend.deploy.pilot_readiness --mock-llm     # simulated OpenRouter (no cost)
    python -m backend.deploy.pilot_readiness --skip-tests   # reuse the latest test results

Stop the API first (the storage check takes the storage lock). Steps:
  1 configuration        .env / config/pilot.env load and validate; environment = pilot
  2 environment          preflight (python, packages, folders, disk, model, key)
  3 classifier           trained model present in <storage>/models (trained here if missing)
  4 tests                unit, integration, e2e (real server + pilot config), regression
  5 evaluation           full suite with the pilot configuration; KPI targets
  6 storage              documents <-> chunks <-> vectors consistent; backup/restore proven by e2e
  7 defects              all fixed defects verified by tests, no open critical/major
  8 documentation        deployment guide, API docs, technical docs, demo script, presentation, roadmap
  9 package              build dist/clinical_nlp_<version>.zip (last, with the final reports) and verify it
Writes outputs/deploy/readiness_<time>.json, docs/33_pilot_readiness_report.md,
docs/34_milestone_M9_signoff.md and regenerates the documentation and presentation.
"""
from __future__ import annotations

import argparse
import json
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from backend.core.paths import CONFIG_DIR, DOCS_DIR, PROJECT_ROOT

DOC_DELIVERABLES = [
    ("Deployment instructions", "27_deployment_guide.md"),
    ("API documentation", "28_api_documentation.md"),
    ("OpenAPI specification", "openapi.json"),
    ("Technical documentation", "29_technical_documentation.md"),
    ("Demonstration script", "30_demo_script.md"),
    ("Final project presentation", "presentation/Clinical_NLP_Final_Presentation.pptx"),
    ("Presentation (text)", "31_final_presentation.md"),
    ("Future enhancements", "32_future_enhancements.md"),
    ("Evaluation report", "22_evaluation_report.md"),
    ("Defect resolution report", "25_defect_resolution_report.md"),
]


def pilot_settings():
    """The configuration the pilot runs with: config/pilot.env, overridden by .env and the environment."""
    from backend.core.settings import Settings
    files = [CONFIG_DIR / "pilot.env"] + ([PROJECT_ROOT / ".env"] if (PROJECT_ROOT / ".env").exists() else [])
    return Settings(_env_file=tuple(files))


class Report:
    def __init__(self, log):
        self.checks: list[dict] = []
        self.log = log

    def add(self, area: str, name: str, status: str, evidence: str):
        self.checks.append({"area": area, "name": name, "status": status, "evidence": evidence})
        self.log(f"[{status}] {name}: {evidence}")

    @property
    def counts(self) -> dict:
        return {k: sum(c["status"] == k for c in self.checks) for k in ("PASS", "WARN", "FAIL")}

    @property
    def decision(self) -> str:
        c = self.counts
        return "NO-GO" if c["FAIL"] else ("GO with conditions" if c["WARN"] else "GO")


def run(mock_llm: bool | None = None, skip_tests: bool = False, log=print) -> dict:
    from backend.deploy import api_docs, demo, enhancements, package, presentation, storage, tech_docs
    from backend.deploy.preflight import preflight
    from backend.deploy.results import collect

    rep = Report(log)
    run_id = f"readiness_{datetime.now(timezone.utc):%Y%m%d%H%M%S}_{uuid.uuid4().hex[:4]}"

    # 1 configuration
    try:
        s = pilot_settings()
        rep.add("Configuration", "Pilot configuration loads and validates", "PASS",
                f"config/pilot.env{' + .env' if (PROJECT_ROOT / '.env').exists() else ''}: environment={s.environment}, "
                f"chunks {s.chunk_size}/{s.chunk_overlap}, top-k {s.rag_top_k}, model {s.llm_model}")
    except Exception as exc:                                     # noqa: BLE001
        rep.add("Configuration", "Pilot configuration loads and validates", "FAIL", str(exc).splitlines()[0])
        return finish(rep, run_id, None, None, log)
    rep.add("Configuration", "Environment set to pilot", "PASS" if s.environment == "pilot" else "WARN", s.environment)
    rep.add("Configuration", "Storage outside the code folder",
            "PASS" if s.storage_dir and not str(s.storage_dir).startswith(str(PROJECT_ROOT)) else "WARN",
            f"{s.storage_dir} (set with python -m backend.deploy.configure --storage <folder>)")
    use_mock = (not s.openrouter_api_key) if mock_llm is None else mock_llm

    # 2 environment
    pf = preflight(save=False)
    warns = [c["name"] for c in pf["checks"] if c["status"] == "WARN"]
    fails = [c["name"] for c in pf["checks"] if c["status"] == "FAIL"]
    rep.add("Environment", "Preflight", "FAIL" if fails else ("WARN" if warns else "PASS"),
            f"{pf['counts']}" + (f"; FAIL: {', '.join(fails)}" if fails else "")
            + (f"; WARN: {', '.join(warns)}" if warns else ""))
    rep.add("Environment", "Semantic embedding model",
            "PASS" if s.embedding_provider == "sentence_transformers" else "WARN",
            f"{s.embedding_provider}:{s.embedding_model}")
    rep.add("Environment", "OpenRouter key for live answers", "PASS" if s.openrouter_api_key else "WARN",
            "set" if s.openrouter_api_key else "missing - extractive fallback answers")

    # 3 classifier
    if not Path(s.classifier_model_path).exists():
        try:
            from backend.ingestion.train_classifier import train_and_save
            train_and_save(s)
        except Exception as exc:                                 # noqa: BLE001
            log(f"classifier training failed: {exc}")
    rep.add("Application", "Document classifier trained", "PASS" if Path(s.classifier_model_path).exists() else "WARN",
            str(s.classifier_model_path))

    # 4 tests
    tests = None
    if not skip_tests:
        from backend.testing.run_tests import run_tests
        tests = run_tests(groups=("unit", "integration", "e2e", "regression"), log=log)
    else:
        tests = collect(s.outputs_dir)["tests"]
    for g, label in (("unit", "Unit tests"), ("integration", "API integration tests"),
                     ("e2e", "Final end-to-end tests (real server, pilot configuration)"),
                     ("regression", "Regression tests")):
        r = (tests or {}).get("groups", {}).get(g)
        ok = bool(r) and r["failed"] == 0 and r["error"] == 0 and r["total"] > 0
        rep.add("Testing", label, "PASS" if ok else "FAIL", f"{r['passed']}/{r['total']} passed" if r else "not run")

    # 5 evaluation with the pilot configuration
    from backend.evaluation.run import run_suite
    log(f"Evaluation with the pilot configuration ({'simulated' if use_mock else 'real'} LLM) ...")
    ev = run_suite(s, mock_llm=use_mock, write_docs=False)
    kp = ev["kpis"]
    not_met = [k["kpi_id"] for k in kp if k["status"] == "not met"]
    measured = [k for k in kp if k["status"] != "not measured"]
    rep.add("Quality", "KPI targets met (pilot configuration)", "FAIL" if not_met else "PASS",
            f"{len(measured) - len(not_met)}/{len(measured)} measured KPIs met"
            + (f"; not met: {', '.join(not_met)}" if not_met else "") + f" - run {ev['run_id']}")
    unmeasured = [k["kpi_id"] for k in kp if k["status"] == "not measured"]
    if unmeasured:
        rep.add("Quality", "KPIs that need the pilot itself", "WARN", f"{', '.join(unmeasured)} (review time saved)")
    real = not use_mock and s.embedding_provider == "sentence_transformers"
    rep.add("Quality", "Evaluated with production models", "PASS" if real else "WARN",
            f"LLM {'simulated' if use_mock else s.llm_model}, embeddings {ev['embedding'].get('model')}")
    # evaluation report with before/after
    from backend.testing.system_test import BASELINE, defect_report, evaluation_report
    before = json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.exists() else None
    (DOCS_DIR / "22_evaluation_report.md").write_text(evaluation_report(ev, before), encoding="utf-8")

    # 6 storage
    lock = storage.StorageLock(s, owner="pilot_readiness")
    try:
        with lock:
            st = storage.status(s)
            if st["documents"]:
                v = storage.verify(s)
                rep.add("Storage", "Pilot storage consistent", "PASS" if v["ok"] else "FAIL",
                        f"{v['documents']} documents, {v['chunks']} chunks, {v['vectors']} vectors"
                        + (f"; {v['problems'][:3]}" if v["problems"] else ""))
            else:
                rep.add("Storage", "Pilot storage consistent", "PASS", f"empty storage at {s.storage_dir or s.outputs_dir}"
                        " (documents are loaded on pilot day)")
    except storage.StorageLockedError as exc:
        rep.add("Storage", "Pilot storage consistent", "WARN", f"not checked - {exc}")
    cases = ((tests or {}).get("results", {}).get("e2e", {}) or {}).get("cases") \
        or ((tests or {}).get("cases") or {}).get("e2e", [])
    e2e_cases = {c["name"]: c["outcome"] for c in cases}
    drill = {k: e2e_cases.get(k) for k in ("test_07_data_survives_restart", "test_08_backup_and_restore",
                                           "test_06_second_server_on_same_storage_is_refused")}
    drill_ok = all(v == "passed" for v in drill.values()) if e2e_cases else None
    rep.add("Storage", "Restart, lock and backup/restore drill",
            "PASS" if drill_ok else ("WARN" if drill_ok is None else "FAIL"),
            ", ".join(f"{k.split('_', 2)[2]}: {v}" for k, v in drill.items()) if e2e_cases
            else "see e2e results (tests reused)")

    # 7 defects
    summary_file = Path(tests["log_dir"]) / "summary.json" if tests and tests.get("log_dir") else None
    test_summary = json.loads(summary_file.read_text(encoding="utf-8")) if summary_file and summary_file.exists() else None
    text, defects = defect_report(test_summary)
    (DOCS_DIR / "25_defect_resolution_report.md").write_text(text, encoding="utf-8")
    fixed = [d for d in defects if d["status"] == "fixed"]
    unverified = [d["id"] for d in fixed if d["verified"] != "yes"]
    open_major = [d["id"] for d in defects if d["status"] not in ("fixed", "mitigated", "known_limitation")
                  and d.get("severity") in ("critical", "major")]
    rep.add("Quality", "Fixed defects verified by passing tests", "PASS" if not unverified else "WARN",
            f"{len(fixed) - len(unverified)}/{len(fixed)}" + (f"; unverified: {', '.join(unverified)}" if unverified else ""))
    rep.add("Quality", "No open critical or major defects", "PASS" if not open_major else "FAIL",
            ", ".join(open_major) or "none")

    # 8 documentation (regenerate from the code and results)
    log("Regenerating documentation ...")
    api_docs.write_api_docs()
    tech_docs.write_tech_docs()
    enhancements.write()
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="cnlp_demo_"))
    demo_settings = s.model_copy(update={"outputs_dir": tmp / "outputs", "uploads_dir": tmp / "uploads",
                                         "vector_store_dir": tmp / "vectors", "storage_lock": False,
                                         "log_level": "WARNING", **({"openrouter_api_key": ""} if use_mock else {})})
    dr = demo.run_demo(None, settings=demo_settings, log=lambda *a: None)
    demo.save(dr, s.outputs_dir)
    answered = sum(1 for x in dr["scenarios"] if not x.get("error"))
    rep.add("Demonstration", "Demo scenarios rehearsed", "PASS" if answered == len(dr["scenarios"]) else "WARN",
            f"{answered}/{len(dr['scenarios'])} scenarios answered ({dr['llm_provider']}) - docs/30_demo_script.md")

    result = save(rep, run_id, s, ev, use_mock)
    presentation.build(collect(s.outputs_dir, evaluation=ev))      # reads the readiness file just written
    missing = [f for _, f in DOC_DELIVERABLES if not (DOCS_DIR / f).exists() or (DOCS_DIR / f).stat().st_size < 200]
    rep.add("Documentation", "All pilot documents present", "PASS" if not missing else "FAIL",
            f"{len(DOC_DELIVERABLES) - len(missing)}/{len(DOC_DELIVERABLES)}" + (f"; missing {missing}" if missing else ""))
    # 9 package - last, so it contains the final documents and reports
    def build_package() -> dict:
        pk = package.build()
        pk["verify"] = package.verify(Path(pk["package"]))
        return pk
    try:
        pk = build_package()
        rep.add("Packaging", "Pilot package built and verified", "PASS" if pk["verify"]["ok"] else "FAIL",
                f"{Path(pk['package']).relative_to(PROJECT_ROOT).as_posix()} - {pk['files']} files, "
                f"{pk['bytes'] / 1024 / 1024:.1f} MB, manifest ok={pk['verify']['ok']}, no .env/data inside")
    except Exception as exc:                                     # noqa: BLE001
        rep.add("Packaging", "Pilot package built and verified", "FAIL", str(exc)[:200])
    result = save(rep, run_id, s, ev, use_mock)
    presentation.build(collect(s.outputs_dir, evaluation=ev))      # final deck with every check
    result = finish(rep, run_id, s, ev, log, result)
    if rep.checks[-1]["status"] == "PASS":
        build_package()                                            # rebuild with the final reports inside
    return result


def save(rep: Report, run_id: str, s, ev, use_mock: bool) -> dict:
    result = {"run_id": run_id, "at": datetime.now(timezone.utc).isoformat(), "decision": rep.decision,
              "counts": rep.counts, "checks": rep.checks, "mock_llm": use_mock,
              "evaluation_run": ev["run_id"] if ev else None}
    out = Path(s.outputs_dir) / "deploy"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{run_id}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def finish(rep: Report, run_id: str, s, ev, log, result: dict | None = None) -> dict:
    result = result or {"run_id": run_id, "decision": rep.decision, "counts": rep.counts, "checks": rep.checks}
    (DOCS_DIR / "33_pilot_readiness_report.md").write_text(report_md(result, ev), encoding="utf-8")
    (DOCS_DIR / "34_milestone_M9_signoff.md").write_text(signoff_md(result), encoding="utf-8")
    log(f"\nPilot readiness: {rep.decision} {rep.counts} -> docs/33_pilot_readiness_report.md")
    return result


def report_md(r: dict, ev: dict | None) -> str:
    from backend.deploy.results import cost_per_1000_questions, get, measurement_note
    icon = {"PASS": "PASS", "WARN": "WARN", "FAIL": "FAIL"}
    md = ["# Pilot readiness report", "",
          f"Run `{r['run_id']}` ({r.get('at', '')[:16]} UTC) - `python -m backend.deploy.pilot_readiness`.", "",
          f"## Decision: **{r['decision']}**  ({r['counts']['PASS']} pass, {r['counts']['WARN']} warnings, "
          f"{r['counts']['FAIL']} failures)", "",
          "* **GO** - every check passes.",
          "* **GO with conditions** - no failures; each warning is a condition to close before or during the pilot.",
          "* **NO-GO** - at least one failure; fix and re-run.", "",
          "## Checks", "", "| area | check | result | evidence |", "|---|---|---|---|"]
    md += [f"| {c['area']} | {c['name']} | {icon[c['status']]} | {c['evidence'].replace('|', '/')} |" for c in r["checks"]]
    warns = [c for c in r["checks"] if c["status"] == "WARN"]
    if warns:
        md += ["", "## Conditions (warnings to close)", ""]
        fixes = {"Environment set to pilot": "run `python -m backend.deploy.configure --storage <folder>`",
                 "Storage outside the code folder": "`python -m backend.deploy.configure --storage <data folder>`",
                 "Semantic embedding model": "keep `CNLP_EMBEDDING_PROVIDER=sentence_transformers`; "
                                             "`python -m backend.deploy.preflight --load-model` once online",
                 "OpenRouter key for live answers": "add `OPENROUTER_API_KEY` to `.env`; `preflight --online`",
                 "Evaluated with production models": "re-run this check on the pilot machine with the key and model",
                 "KPIs that need the pilot itself": "measure review time with and without the system during the pilot",
                 "Preflight": "see `python -m backend.deploy.preflight` output"}
        md += [f"* **{c['name']}** - {c['evidence']}. Action: {fixes.get(c['name'], 'see evidence')}." for c in warns]
    if ev:
        md += ["", "## KPI results (pilot configuration)", "", f"_{measurement_note(ev)}_", "",
               "| KPI | name | target | measured | status |", "|---|---|---|---|---|"]
        md += [f"| {k['kpi_id']} | {k['name']} | {k['target']} | {k['measured']} | {k['status']} |" for k in ev["kpis"]]
        c = cost_per_1000_questions(ev)
        md += ["", f"Answer accuracy {get(ev, 'answers.accuracy_answerable')}, citation coverage "
                   f"{get(ev, 'answers.citation_coverage')}, review-flag precision {get(ev, 'answers.flag_precision')}, "
                   f"estimated LLM cost per 1,000 questions ${c if c is not None else 'n/a'}. Full report: "
                   "`docs/22_evaluation_report.md`."]
    md += ["", "## Deliverables", "", "| deliverable | where |", "|---|---|",
           "| Pilot-ready application package | `dist/clinical_nlp_<version>.zip` (+ `PACKAGE_MANIFEST.json`) |",
           "| Deployment instructions | `docs/27_deployment_guide.md`, `scripts/` |",
           "| API documentation | `docs/28_api_documentation.md`, `docs/openapi.json`, `/docs` on the server |",
           "| Technical documentation | `docs/29_technical_documentation.md` |",
           "| Final project presentation | `docs/presentation/Clinical_NLP_Final_Presentation.pptx`, `docs/31_final_presentation.md` |",
           "| Pilot readiness report | this file; sign-off: `docs/34_milestone_M9_signoff.md` |",
           "| Demonstration | `/demo` page, `docs/30_demo_script.md`, `python -m backend.deploy.demo` |",
           "| Future enhancements | `docs/32_future_enhancements.md` |", "",
           "## Pilot operating rules", "",
           "* Synthetic or de-identified documents only; trusted machine or network (no security layer).",
           "* One server per storage folder; back up the storage folder daily (`scripts/backup`).",
           "* Every answer shows its sources; answers flagged `needs review` are checked by a clinician.",
           "* Re-run this check after any configuration or model change.", ""]
    return "\n".join(md)


def signoff_md(r: dict) -> str:
    by_area: dict[str, list] = {}
    for c in r["checks"]:
        by_area.setdefault(c["area"], []).append(c)
    md = ["# Milestone M9 - Pilot readiness sign-off", "", f"**Generated:** {date.today().isoformat()}  ",
          f"**Readiness run:** `{r['run_id']}`  ", f"**Automated decision:** **{r['decision']}**", "", "---", "",
          "## Activities", "", "| activity | evidence | result |", "|---|---|---|"]
    st = lambda area: ("FAIL" if any(c["status"] == "FAIL" for c in by_area.get(area, []))  # noqa: E731
                       else "WARN" if any(c["status"] == "WARN" for c in by_area.get(area, [])) else
                       ("PASS" if by_area.get(area) else "n/a"))
    acts = [("1. Finalize application configuration", "`config/pilot.env`, `backend/deploy/configure.py`, `/api/v1/system/config`", st("Configuration")),
            ("2. Prepare deployment packaging", "`backend/deploy/package.py`, `scripts/`, `dist/*.zip` with manifest", st("Packaging")),
            ("3. Configure persistent document and vector storage", "`CNLP_STORAGE_DIR`, atomic writes, storage lock, `backend/deploy/storage.py`", st("Storage")),
            ("4. Prepare environment configuration", "`.env.example`, `backend/deploy/preflight.py`, `scripts/setup`", st("Environment")),
            ("5. Run final end-to-end tests", "`tests/e2e/` against a real server with the pilot configuration", st("Testing")),
            ("6. Prepare API and technical documentation", "`docs/28_api_documentation.md`, `docs/29_technical_documentation.md`", st("Documentation")),
            ("7. Prepare project demonstration", "`/demo`, `config/demo.yaml`, `docs/30_demo_script.md`", st("Demonstration")),
            ("8. Present evaluation and KPI results", "`docs/presentation/*.pptx`, `docs/22_evaluation_report.md`", st("Quality")),
            ("9. Document future enhancements", "`config/roadmap.yaml`, `docs/32_future_enhancements.md`",
             "PASS" if (DOCS_DIR / "32_future_enhancements.md").exists() else "FAIL")]
    md += [f"| {a} | {e} | {res} |" for a, e, res in acts]
    md += ["", "## Automated checks", "", "| check | result | evidence |", "|---|---|---|"]
    md += [f"| {c['name']} | {c['status']} | {c['evidence'].replace('|', '/')} |" for c in r["checks"]]
    md += ["", "## Conditions agreed for the pilot", "",
           "| # | condition | owner | due |", "|---|---|---|---|"]
    md += [f"| {i} | {c['name']}: {c['evidence']} |  |  |" for i, c in
           enumerate([c for c in r["checks"] if c["status"] == "WARN"], 1)] or ["| - | none |  |  |"]
    md += ["", "## Sign-off", "", "By signing, the reviewers confirm the system is ready for a controlled pilot "
           "with synthetic or de-identified documents under the operating rules in "
           "`docs/33_pilot_readiness_report.md`.", "",
           "| role | name | decision (go / go with conditions / no-go) | signature | date |", "|---|---|---|---|---|",
           "| Project sponsor |  |  |  |  |", "| Clinical lead |  |  |  |  |", "| Technical lead |  |  |  |  |",
           "| QA |  |  |  |  |", ""]
    return "\n".join(md)


def main() -> int:
    ap = argparse.ArgumentParser(description="Pilot readiness check and M9 sign-off")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--mock-llm", dest="mock", action="store_true", default=None, help="Simulated OpenRouter")
    g.add_argument("--real-llm", dest="mock", action="store_false", help="Real OpenRouter (needs the key)")
    ap.add_argument("--skip-tests", action="store_true", help="Reuse the latest test results")
    a = ap.parse_args()
    r = run(a.mock, a.skip_tests)
    return 0 if r["decision"] != "NO-GO" else 1


if __name__ == "__main__":
    raise SystemExit(main())
