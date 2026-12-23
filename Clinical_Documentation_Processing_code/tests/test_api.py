"""API tests. Run from Clinical_NLP:  python -m pytest -q

Each test module gets its own temporary uploads/outputs folders, so real data is untouched.
"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.main import create_app
from backend.core import SAMPLES_DIR
from backend.core.settings import Settings

API = "/api/v1"


@pytest.fixture(scope="module")
def tmp_dirs(tmp_path_factory):
    return tmp_path_factory.mktemp("api")


@pytest.fixture(scope="module")
def client(tmp_dirs):
    s = Settings(outputs_dir=tmp_dirs / "outputs", uploads_dir=tmp_dirs / "uploads",
                 samples_dir=SAMPLES_DIR, log_level="WARNING", max_upload_mb=0.01)
    with TestClient(create_app(s)) as c:
        yield c


@pytest.fixture(scope="module")
def loaded(client):
    r = client.post(f"{API}/documents/load-samples")
    assert r.status_code == 201
    return {x["file_name"]: x["document"]["doc_id"] for x in r.json()["results"]}


# ---------------- settings ----------------
def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("CNLP_TOP_K", "7")
    monkeypatch.setenv("CNLP_ALLOWED_EXTENSIONS", "txt,.PDF")
    monkeypatch.setenv("CNLP_OUTPUTS_DIR", "my_outputs")
    s = Settings()
    assert s.top_k == 7
    assert s.allowed_extensions == [".txt", ".pdf"]
    assert s.outputs_dir.is_absolute() and s.outputs_dir.name == "my_outputs"


# ---------------- health ----------------
def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert "X-Process-Time-ms" in r.headers


def test_ready(client):
    r = client.get("/health/ready")
    assert r.status_code == 200 and r.json()["status"] == "ready"


# ---------------- documents ----------------
def test_query_before_upload_returns_409(client):
    r = client.post(f"{API}/query", json={"question": "What is the HbA1c?"})
    assert r.status_code == 409 and r.json()["error"] == "no_documents"


def test_load_samples_classifies(client, loaded):
    docs = client.get(f"{API}/documents").json()["documents"]
    types = {d["file_name"]: d["document_type"] for d in docs}
    assert types["lab_report_001.txt"] == "lab_report"
    assert types["discharge_summary_001.txt"] == "discharge_summary"


def test_upload_accepts_and_rejects(client):
    files = [("files", ("ct.txt", b"Impression: No acute findings.", "text/plain")),
             ("files", ("virus.exe", b"x", "application/octet-stream")),
             ("files", ("empty.txt", b"", "text/plain")),
             ("files", ("big.txt", b"a" * 20_000, "text/plain"))]   # over 0.01 MB test limit
    r = client.post(f"{API}/documents/upload", files=files)
    body = r.json()
    assert r.status_code == 201
    assert body["accepted"] == 1 and body["rejected"] == 3
    reasons = {x["file_name"]: x["reason"] for x in body["results"]}
    assert "Unsupported" in reasons["virus.exe"] and "empty" in reasons["empty.txt"]
    assert "larger" in reasons["big.txt"]


def test_document_files_written(client, loaded, tmp_dirs):
    doc_id = loaded["lab_report_001.txt"]
    assert (tmp_dirs / "uploads" / f"{doc_id}.txt").exists()
    assert (tmp_dirs / "outputs" / "documents" / f"{doc_id}.json").exists()


def test_get_document_detail(client, loaded):
    doc_id = loaded["lab_report_001.txt"]
    d = client.get(f"{API}/documents/{doc_id}", params={"include_text": True}).json()
    assert d["document_type"] == "lab_report" and d["text"].startswith("LABORATORY REPORT")
    assert any(e["label"] == "lab_value" for e in d["entities"])


def test_filter_and_types(client, loaded):
    r = client.get(f"{API}/documents", params={"document_type": "imaging_report"})
    assert all(d["document_type"] == "imaging_report" for d in r.json()["documents"])
    assert len(client.get(f"{API}/documents/types").json()) == 8


def test_unknown_document_404(client):
    r = client.get(f"{API}/documents/does_not_exist")
    assert r.status_code == 404 and r.json()["error"] == "not_found"


# ---------------- query ----------------
def test_query_answers_with_citation(client, loaded):
    r = client.post(f"{API}/query", json={"question": "What is the HbA1c result?", "include_trace": True})
    j = r.json()
    assert r.status_code == 200
    assert "7.4" in j["answer"] and j["best_doc_id"] == loaded["lab_report_001.txt"]
    top = j["results"][0]
    assert top["citations"] and [s["agent"] for s in top["trace"]] == ["AG-3", "AG-4", "AG-5"]


def test_query_scoped_by_type(client, loaded):
    r = client.post(f"{API}/query", json={"question": "What medications was the patient discharged on?",
                                          "document_types": ["discharge_summary"]})
    j = r.json()
    assert "Metformin" in j["answer"] and j["documents_searched"] == 1


def test_query_validation(client):
    r = client.post(f"{API}/query", json={"question": "  "})
    assert r.status_code == 422 and r.json()["error"] == "validation_error"
    r = client.post(f"{API}/query", json={"question": "abc", "doc_ids": ["nope"]})
    assert r.status_code == 404


def test_query_log_saved(client, loaded, tmp_dirs):
    client.post(f"{API}/query", json={"question": "What is the impression?"})
    assert list((tmp_dirs / "outputs" / "queries").glob("q_*.json"))


# ---------------- evaluation ----------------
def test_kpis(client):
    assert len(client.get(f"{API}/evaluation/kpis").json()) == 10


def test_score(client):
    r = client.post(f"{API}/evaluation/score", json={"metrics": {"KPI-02": 0.95, "KPI-07": 0.2}})
    rows = {x["kpi_id"]: x["status"] for x in r.json()["scorecard"]}
    assert r.status_code == 201 and rows["KPI-02"] == "met" and rows["KPI-07"] == "not met"
    assert client.post(f"{API}/evaluation/score", json={"metrics": {"KPI-99": 1}}).status_code == 422


def test_qa_run_and_list(client, loaded):
    r = client.post(f"{API}/evaluation/qa", json={"run_name": "smoke", "items": [
        {"question": "What is the HbA1c result?", "expected_answer": "7.4"},
        {"question": "What is the eGFR?", "expected_answer": "52"}]})
    run = r.json()
    assert r.status_code == 201 and run["metrics"]["KPI-05"] == 1.0
    runs = client.get(f"{API}/evaluation/runs").json()
    assert run["run_id"] in [x["run_id"] for x in runs["runs"]]
    assert client.get(f"{API}/evaluation/runs/{run['run_id']}").status_code == 200


# ---------------- persistence + delete ----------------
def test_documents_survive_restart(tmp_dirs, loaded):
    s = Settings(outputs_dir=tmp_dirs / "outputs", uploads_dir=tmp_dirs / "uploads", log_level="WARNING")
    with TestClient(create_app(s)) as c2:
        ids = [d["doc_id"] for d in c2.get(f"{API}/documents").json()["documents"]]
    assert loaded["lab_report_001.txt"] in ids


def test_delete(client, loaded, tmp_dirs):
    doc_id = loaded["imaging_report_001.txt"]
    assert client.delete(f"{API}/documents/{doc_id}").json()["deleted"] is True
    assert client.get(f"{API}/documents/{doc_id}").status_code == 404
    assert not (tmp_dirs / "uploads" / f"{doc_id}.txt").exists()


def test_openapi_lists_all_routes(client):
    paths = client.get("/openapi.json").json()["paths"]
    for p in ["/health", "/health/ready", f"{API}/documents/upload", f"{API}/query",
              f"{API}/evaluation/qa", f"{API}/evaluation/kpis"]:
        assert p in paths
