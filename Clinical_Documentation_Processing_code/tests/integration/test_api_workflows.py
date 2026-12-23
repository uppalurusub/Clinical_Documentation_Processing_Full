"""API integration: complete user journeys across endpoints and layers."""
from fastapi.testclient import TestClient

from backend.api.main import create_app

API = "/api/v1"


def test_health_and_readiness(env):
    assert env.c.get("/health").json()["status"] == "ok"
    checks = {c["name"]: c["ok"] for c in env.c.get("/health/ready").json()["checks"]}
    assert checks["project_config"] and checks["vector_store"] and checks["parser_pymupdf"]


def test_upload_to_answer_journey(env):
    """documents -> pages -> chunks -> search -> rag answer -> graph run file -> monitoring."""
    did = env.doc("lab_report")
    doc = env.c.get(f"{API}/documents/{did}").json()
    assert doc["indexed"] and doc["document_type"] == "lab_report" and doc["num_chunks"] > 0
    pages = env.c.get(f"{API}/documents/{did}/pages").json()
    chunks = env.c.get(f"{API}/documents/{did}/chunks").json()
    assert pages["num_pages"] >= 1 and chunks["total"] == doc["num_chunks"]
    hits = env.c.post(f"{API}/search", json={"query": "reference range", "doc_ids": [did]}).json()
    assert hits["total"] > 0 and hits["hits"][0]["doc_id"] == did
    gold = next(g for g in env.gold if g["document_type"] == "lab_report")
    a = env.ask(gold["question"], doc_ids=[did])
    assert gold["expected_answer"] in a["answer"] and a["references"][0]["doc_id"] == did
    run = env.c.get(f"{API}/graph/runs/{a['run_id']}").json()
    assert run["route"][0] == "retrieval[query]"
    summary = env.c.get(f"{API}/monitoring/summary").json()
    assert summary["tokens_and_cost"]["calls"] >= 1 and summary["documents_stored"] >= 8


def test_query_and_graph_query_agree(env):
    did = env.doc("imaging_report")
    q1 = env.c.post(f"{API}/query", json={"question": "What is the impression?", "doc_ids": [did]}).json()
    q2 = env.c.post(f"{API}/graph/query", json={"question": "What is the impression?", "doc_ids": [did]}).json()
    assert q1["best_doc_id"] == q2["best_doc_id"] == did and q1["graph_run_id"]


def test_rechunk_reindexes_and_stays_answerable(env):
    did = env.doc("discharge_summary")
    r = env.c.post(f"{API}/documents/{did}/rechunk", json={"chunk_size": 300, "chunk_overlap": 40}).json()
    meta = env.c.app.state.container.repository.get_metadata(did)              # D-19
    assert meta["file_name"] == "discharge_summary_001.pdf" and meta["checksum"]
    n = env.c.post(f"{API}/search", json={"query": "discharge", "doc_ids": [did], "top_k": 100}).json()["total"]
    assert n == r["num_chunks"]
    gold = next(g for g in env.gold if g["document_type"] == "discharge_summary" and "follow" in g["question"])
    assert gold["expected_answer"] in env.ask(gold["question"], doc_ids=[did])["answer"]


def test_error_contract(env):
    assert env.c.get(f"{API}/documents/nope").json()["error"] == "not_found"
    assert env.c.post(f"{API}/rag/ask", json={"question": "x"}).status_code == 422
    assert env.c.post(f"{API}/rag/ask", json={"question": "abc", "doc_ids": ["nope"]}).status_code == 404
    bad = env.c.post(f"{API}/documents/upload", files=[("files", ("a.exe", b"x", "application/octet-stream"))]).json()
    assert bad["rejected"] == 1


def test_evaluation_and_monitoring_endpoints(env):
    assert env.c.get(f"{API}/evaluation/kpis").status_code == 200
    assert "query_latency" in env.c.get(f"{API}/monitoring/performance").json()
    eps = env.c.get(f"{API}/monitoring/requests").json()["by_endpoint"]
    assert "POST /api/v1/rag/ask" in eps


def test_restart_keeps_documents_and_vectors(env):
    before = env.c.get(f"{API}/index/stats").json()["store"]["chunk_count"]
    with TestClient(create_app(env.s)) as c2:
        assert c2.get(f"{API}/index/stats").json()["store"]["chunk_count"] == before
        assert c2.get(f"{API}/documents").json()["total"] >= 8
