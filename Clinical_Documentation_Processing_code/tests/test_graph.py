"""Clinical RAG graph tests: state, nodes, every conditional route, API wiring.
Run from Clinical_NLP:  python -m pytest -q
"""
import copy
import json
import typing

import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend.api.main import create_app
from backend.core.settings import Settings
from backend.dataset.generate_dataset import generate
from backend.graph import routing
from backend.graph.builder import EDGES, NODE_INFO, build_clinical_rag_graph
from backend.graph.state import ClinicalRAGState, new_ingest_state, new_query_state

API = "/api/v1"


def pdf(lines: list[str]) -> bytes:
    d = pymupdf.open()
    p = d.new_page()
    for i, line in enumerate(lines):
        p.insert_text((56, 80 + i * 14), line)
    return d.tobytes()


# ---------------- state & routing (pure) ----------------
def test_state_is_typed_dict_with_reducers():
    hints = typing.get_type_hints(ClinicalRAGState, include_extras=True)
    for key in ("route", "trace", "errors", "warnings"):
        assert typing.get_origin(hints[key]) is typing.Annotated            # appended, not replaced
    s = new_query_state("q?", top_k=4)
    assert s["mode"] == "query" and s["stage"] == "query" and s["attempts"] == 0 and s["run_id"].startswith("run_")
    i = new_ingest_state("d1", "f.pdf", "f.pdf", question="What?")
    assert i["mode"] == "ingest_and_query" and i["stage"] == "ingest"


def test_routers():
    assert routing.route_start({"mode": "query"}) == "query"
    assert routing.route_start({"mode": "ingest_and_query"}) == "ingest"
    assert routing.route_after_intake({"errors": ["x"]}) == "failed"
    assert routing.route_after_retrieval({"stage": "ingest"}) == "validate"
    assert routing.route_after_retrieval({"stage": "query", "retrieved": [1]}) == "answer"
    assert routing.route_after_retrieval({"stage": "query", "retrieved": [], "attempts": 1, "max_attempts": 2}) == "retry"
    assert routing.route_after_retrieval({"stage": "query", "retrieved": [], "attempts": 2, "max_attempts": 2}) == "give_up"
    assert routing.route_after_validation({"next_action": "start_query"}) == "start_query"


def test_five_nodes_and_edges():
    assert list(NODE_INFO) == ["intake", "extraction", "retrieval", "answer", "validation"]
    assert {e[0] for e in EDGES} - {"START"} == set(NODE_INFO)


# ---------------- API through the graph ----------------
@pytest.fixture(scope="module")
def app_settings(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("graph")
    generate(tmp / "dataset", per_type=1, seed=21)
    return Settings(outputs_dir=tmp / "out", uploads_dir=tmp / "up", vector_store_dir=tmp / "vec",
                    dataset_dir=tmp / "dataset", embedding_provider="hashing", log_level="WARNING",
                    classifier_model_path=tmp / "none.pkl", orchestrator="langgraph")


@pytest.fixture(scope="module")
def client(app_settings):
    with TestClient(create_app(app_settings)) as c:
        r = c.post(f"{API}/documents/load-dataset").json()
        assert r["accepted"] == 8
        yield c


def test_upload_runs_ingest_workflow(client, app_settings):
    docs = client.get(f"{API}/documents").json()["documents"]
    assert all(d["indexed"] for d in docs)
    run = client.get(f"{API}/graph/runs").json()[0]
    assert run["route"] == ["intake[ingest]", "extraction[ingest]", "retrieval[ingest]", "validation[ingest]"]
    assert (app_settings.outputs_dir / "graph_runs" / f"{run['run_id']}.json").exists()


def test_failed_and_needs_review_ingestion(client):
    blank = pymupdf.open()
    blank.new_page()
    r = client.post(f"{API}/graph/ingest", files=[
        ("files", ("blank.pdf", blank.tobytes(), "application/pdf")),
        ("files", ("fox.pdf", pdf(["The quick brown fox jumps over the lazy dog.", "Nothing clinical here."]),
                   "application/pdf"))]).json()
    blank_run, fox_run = r["runs"]
    assert blank_run["status"] == "failed" and blank_run["route"] == ["intake[ingest]", "validation[ingest]"]
    assert fox_run["status"] == "needs_review" and fox_run["ingest_checks"]["classified"] is False


def test_query_workflow(client, app_settings):
    gold = next(g for g in json.loads((app_settings.dataset_dir / "qa_gold.json").read_text())
                if g["document_type"] == "lab_report")              # e.g. "What is the Sodium result?"
    q = client.post(f"{API}/graph/query", json={"question": gold["question"],
                                                "document_types": ["lab_report"]}).json()
    assert q["route"] == ["retrieval[query]", "answer[query]", "validation[query]"]
    assert q["status"] == "completed" and gold["expected_answer"] in q["answer"]
    assert q["citations"][0]["page_start"] == 1
    assert [t["agent"] for t in q["trace"]] == ["AG-3", "AG-4", "AG-5"]


def test_retry_on_weak_answer(client):
    q = client.post(f"{API}/graph/query", json={"question": "zebra xylophone quantum"}).json()
    assert q["attempts"] == 2 and q["retrieval_strategy"] == "hybrid"
    assert q["route"].count("retrieval[query]") == 2
    # a correct "not in the documents" reply is not flagged by default (D-18, CNLP_GRAPH_FLAG_ABSTENTIONS)
    assert "do not contain enough information" in q["answer"] and q["status"] == "completed"


def test_retry_then_give_up_when_nothing_found(client):
    q = client.post(f"{API}/graph/query", json={"question": "What is the HbA1c?", "category_group": "no_such_group"}).json()
    assert q["route"] == ["retrieval[query]", "retrieval[query]", "validation[query]"]
    assert q["review_required"] and q["best_doc_id"] is None


def test_ingest_and_query_single_run(client):
    r = client.post(f"{API}/graph/ingest-and-query",
                    files={"file": ("ct.pdf", pdf(["RADIOLOGY REPORT", "Exam: CT chest", "Findings:",
                                                   "A 14 mm nodule in the left lower lobe.", "Impression:",
                                                   "Left lower lobe 14 mm nodule."]), "application/pdf")},
                    data={"question": "What is the impression?"}).json()
    assert r["mode"] == "ingest_and_query" and r["best_doc_id"] == r["doc_id"]
    assert r["route"][:4] == ["intake[ingest]", "extraction[ingest]", "retrieval[ingest]", "validation[ingest]"]
    assert r["route"][4:7] == ["retrieval[query]", "answer[query]", "validation[query]"]
    assert "14 mm" in r["answer"]


def test_query_endpoint_uses_graph(client):
    q = client.post(f"{API}/query", json={"question": "What is the impression?", "document_types": ["imaging_report"],
                                          "include_trace": True}).json()
    assert q["engine"].startswith("langgraph:") and q["graph_run_id"] and q["graph_route"]
    assert q["results"][0]["citations"][0]["page_start"] == 1


def test_structure_and_runs(client):
    st = client.get(f"{API}/graph/structure").json()
    assert len(st["nodes"]) == 5 and "graph TD" in st["mermaid"]
    run_id = client.get(f"{API}/graph/runs", params={"limit": 1}).json()[0]["run_id"]
    assert client.get(f"{API}/graph/runs/{run_id}").json()["run_id"] == run_id
    assert client.get(f"{API}/graph/runs/nope").status_code == 404


def test_extraction_failure_routes_to_validation(client):
    """Patch AG-2 to fail: intake -> extraction -> validation, status failed."""
    container = client.app.state.container
    deps = copy.copy(container.graph.deps)
    pipe = copy.copy(deps.pipeline)

    class Boom:
        def __call__(self, state):
            state.errors.append("AG-2: simulated failure")
            return state
    pipe.sections_entities = Boom()
    deps.pipeline = pipe
    graph = build_clinical_rag_graph(deps)
    upload = container.settings.dataset_dir / "lab_report" / "lab_report_001.pdf"
    out = graph.invoke(new_ingest_state("lab_fail_x", str(upload), "lab.pdf"))
    assert out["route"] == ["intake[ingest]", "extraction[ingest]", "validation[ingest]"]
    assert out["status"] == "failed"


def test_direct_orchestrator_still_works(tmp_path):
    s = Settings(outputs_dir=tmp_path / "o", uploads_dir=tmp_path / "u", vector_store_dir=tmp_path / "v",
                 embedding_provider="hashing", log_level="WARNING", orchestrator="direct")
    with TestClient(create_app(s)) as c:
        r = c.post(f"{API}/documents/upload", files=[("files", ("lab.pdf", pdf(
            ["LABORATORY REPORT", "Test Results:", "HbA1c 7.9 % (Reference Range 4.0 - 5.6) HIGH"]), "application/pdf"))]).json()
        assert r["results"][0]["graph_run_id"] is None and r["accepted"] == 1
        q = c.post(f"{API}/query", json={"question": "What is the HbA1c?"}).json()
        assert not q["engine"].startswith("langgraph") and "7.9" in q["answer"]
