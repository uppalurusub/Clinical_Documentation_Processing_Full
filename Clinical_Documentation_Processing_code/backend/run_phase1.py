"""Phase 1 entry point.

Run from the Clinical_NLP folder:
    python -m backend.run_phase1              # validate + docs + artefacts + demo
    python -m backend.run_phase1 --validate   # only check the requirement set
    python -m backend.run_phase1 --docs       # only (re)generate docs/
    python -m backend.run_phase1 --demo       # only run the five-agent skeleton on samples
"""
from __future__ import annotations

import argparse
import logging
import sys

from backend.core import FileStore, SAMPLES_DIR, load_project_config
from backend.core.paths import OUTPUTS_DIR, ensure_dirs
from backend.planning import (build_traceability, evaluate_kpis, generate_all_docs,
                              schedule, validate)

DEMO_QUESTIONS = {
    "discharge_summary_001": ["What medications was the patient discharged on?",
                              "When is the follow-up?"],
    "lab_report_001": ["What is the HbA1c result?", "What is the eGFR?"],
    "imaging_report_001": ["What is the impression?"],
}

log = logging.getLogger("phase1")


def setup_logging() -> None:
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[logging.StreamHandler(sys.stdout),
                  logging.FileHandler(OUTPUTS_DIR / "run.log", encoding="utf-8")])


def step_validate(cfg, store):
    report = validate(cfg)
    store.save_json({"passed": report.passed, "errors": report.errors,
                     "warnings": report.warnings, "stats": report.stats},
                    "phase1", "validation_report.json")
    log.info("Validation %s | %s", "PASSED" if report.passed else "FAILED", report.stats)
    for e in report.errors:
        log.error("  %s", e)
    for w in report.warnings:
        log.warning("  %s", w)
    return report


def step_artefacts(cfg, store):
    store.save_csv(build_traceability(cfg), "phase1", "traceability_matrix.csv")
    store.save_json(schedule(cfg), "phase1", "project_schedule.json")
    store.save_csv(evaluate_kpis(cfg, {}), "phase1", "kpi_scorecard_template.csv")
    log.info("Artefacts written to outputs/phase1/")


def step_docs(cfg, report):
    for p in generate_all_docs(cfg, report):
        log.info("Doc written: docs/%s", p.name)


def step_demo(cfg, store):
    from backend.agents import Orchestrator
    orch = Orchestrator(cfg, store)
    files = sorted(SAMPLES_DIR.glob("*.txt"))
    if not files:
        log.warning("No sample files in %s", SAMPLES_DIR)
        return
    for f in files:
        doc = orch.ingest(f)
        log.info("[%s] type=%s (%.2f) sections=%d entities=%d",
                 doc.doc_id, doc.document_type, doc.type_confidence, len(doc.sections), len(doc.entities))
        for q in DEMO_QUESTIONS.get(doc.doc_id, []):
            ans = orch.ask(doc, q)
            log.info("   Q: %s", q)
            log.info("   A: %s", ans.answer.replace("\n", " / "))
            log.info("      confidence=%.2f review_required=%s (%s)",
                     ans.confidence, ans.review_required, ans.review_reason)
    log.info("Demo outputs in outputs/documents/ and outputs/answers/")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Clinical NLP - Phase 1")
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--docs", action="store_true")
    ap.add_argument("--demo", action="store_true")
    args = ap.parse_args(argv)
    run_all = not (args.validate or args.docs or args.demo)

    ensure_dirs()
    setup_logging()
    cfg = load_project_config()
    store = FileStore()

    report = step_validate(cfg, store)
    if run_all or args.docs:
        step_artefacts(cfg, store)
        step_docs(cfg, report)
    if run_all or args.demo:
        step_demo(cfg, store)

    if report.passed:
        log.info("Milestone M1: requirement set is complete -> see docs/06_milestone_M1_signoff.md")
        return 0
    log.error("Milestone M1 blocked: fix validation errors in config/*.yaml")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
