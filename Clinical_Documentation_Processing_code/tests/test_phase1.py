"""Phase 1 tests. Run from Clinical_NLP:  python -m pytest -q"""
from pathlib import Path

import pytest

from backend.agents import (ExtractionAgent, IntakeClassificationAgent, Orchestrator)
from backend.agents.contracts import DocumentState
from backend.core import FileStore, SAMPLES_DIR, load_project_config
from backend.planning import build_traceability, evaluate_kpis, generate_all_docs, schedule, validate


@pytest.fixture(scope="module")
def cfg():
    return load_project_config()


# ---------- requirement set ----------
def test_requirement_set_is_valid(cfg):
    report = validate(cfg)
    assert report.passed, report.errors


def test_scope_counts(cfg):
    assert len(cfg.document_types) == 8
    assert len(cfg.agents) == 5
    assert cfg.project["project"]["storage_mode"] == "files_only"


def test_validator_catches_broken_reference(cfg):
    import copy
    bad = copy.deepcopy(cfg)
    bad.functional_requirements[0].agent = "AG-9"
    assert not validate(bad).passed


def test_traceability_covers_every_fr(cfg):
    rows = build_traceability(cfg)
    assert {r["requirement_id"] for r in rows} == {f.id for f in cfg.functional_requirements}


def test_schedule_is_weekly(cfg):
    rows = schedule(cfg)
    assert rows[0]["week"] == 1 and rows[0]["milestone"].startswith("M1")
    assert len(rows) == len(cfg.phases)


# ---------- KPIs ----------
def test_kpi_direction(cfg):
    rows = {r["kpi_id"]: r for r in evaluate_kpis(cfg, {"KPI-02": 0.95, "KPI-07": 0.10})}
    assert rows["KPI-02"]["status"] == "met"          # higher is better
    assert rows["KPI-07"]["status"] == "not met"      # lower is better
    assert rows["KPI-01"]["status"] == "not measured"


# ---------- docs ----------
def test_docs_generated(cfg, tmp_path):
    paths = generate_all_docs(cfg, validate(cfg), out_dir=tmp_path)
    assert len(paths) == 6
    signoff = (tmp_path / "06_milestone_M1_signoff.md").read_text(encoding="utf-8")
    assert "READY FOR APPROVAL" in signoff and "- [x] 05_project_plan.md" in signoff


# ---------- agents ----------
@pytest.mark.parametrize("name,expected", [
    ("discharge_summary_001", "discharge_summary"),
    ("lab_report_001", "lab_report"),
    ("imaging_report_001", "imaging_report"),
])
def test_classification(cfg, name, expected):
    agent = IntakeClassificationAgent(cfg.document_types)
    state = agent(DocumentState(name, str(SAMPLES_DIR / f"{name}.txt")))
    assert state.document_type == expected


def test_negation(cfg):
    text = "Blood cultures were negative for bacterial growth. Metformin 1000 mg twice daily."
    ents = ExtractionAgent(cfg.document_types).extract_entities(text)
    meds = [e for e in ents if e.label == "medication"]
    assert meds and not meds[0].negated


def test_end_to_end(cfg, tmp_path):
    orch = Orchestrator(cfg, FileStore(tmp_path))
    doc = orch.ingest(SAMPLES_DIR / "lab_report_001.txt")
    ans = orch.ask(doc, "What is the HbA1c result?")
    assert "7.4" in ans.answer
    assert ans.citations and ans.citations[0].doc_id == "lab_report_001"
    assert (tmp_path / "answers" / "lab_report_001_01.json").exists()
    assert (tmp_path / "documents" / "lab_report_001.json").exists()
