"""Final end-to-end tests of the pilot deployment. Run in order (one server, persistent storage)."""
import shutil

import yaml

from backend.core.paths import PROJECT_ROOT

API = "/api/v1"
INSUFFICIENT = "do not contain enough information"


def test_01_server_runs_pilot_configuration(pilot):
    info = pilot.get(f"{API}/system/info").json()
    assert info["environment"] == "pilot" and info["version"] == (PROJECT_ROOT / "VERSION").read_text().strip()
    cfg = pilot.get(f"{API}/system/config").json()
    assert cfg["chunk_size"] == 500 and cfg["rag_top_k"] == 3 and cfg["storage_lock"] is True
    assert "openrouter_api_key" not in cfg and cfg["openrouter_api_key_set"] is True
    assert cfg["outputs_dir"].startswith(str(pilot.storage))
    ready = pilot.get("/health/ready").json()
    checks = {c["name"]: c["ok"] for c in ready["checks"]}
    assert ready["status"] == "ready" and checks["llm"] and checks["classifier_model"]
    assert (pilot.storage / "models" / "document_classifier.pkl").exists()


def test_02_ingest_all_document_types(pilot):
    r = pilot.post(f"{API}/documents/load-dataset").json()
    assert r["accepted"] == 8 and r["rejected"] == 0
    types = {d["document_type"] for d in pilot.get(f"{API}/documents").json()["documents"]}
    assert len(types) == 8
    v = pilot.get(f"{API}/system/storage", params={"verify": "true"}).json()["verify"]
    assert v["ok"] and v["documents"] == 8 and v["vectors"] == v["chunks"] > 0


def test_03_demo_scenarios_answer_with_sources(pilot):
    demo = yaml.safe_load((PROJECT_ROOT / "config" / "demo.yaml").read_text(encoding="utf-8"))
    docs = pilot.get(f"{API}/documents").json()["documents"]
    for sc in demo["scenarios"]:
        body = {"question": sc["question"]}
        if sc["document_type"]:
            body["doc_ids"] = [next(d["doc_id"] for d in docs if d["document_type"] == sc["document_type"])]
        a = pilot.post(f"{API}/rag/ask", json=body).json()
        assert a["answer"], sc
        if sc["id"] == "S7":
            assert INSUFFICIENT in a["answer"]
        else:
            cited = [r for r in a["references"] if r["cited"]]
            assert cited and all(r["page_start"] for r in cited), (sc["id"], a["answer"])
            assert a["llm"]["provider"] == "openrouter", a["llm"]


def test_04_gold_answers(pilot):
    docs = {d["file_name"].rsplit(".", 1)[0]: d["doc_id"] for d in pilot.get(f"{API}/documents").json()["documents"]}
    hits = 0
    for g in pilot.gold:
        a = pilot.post(f"{API}/rag/ask", json={"question": g["question"], "doc_ids": [docs[g["file"].split("/")[-1].rsplit(".", 1)[0]]]}).json()
        hits += g["expected_answer"].lower() in a["answer"].lower()
    assert hits / len(pilot.gold) >= 0.9, f"{hits}/{len(pilot.gold)}"


def test_05_demo_page_and_docs(pilot):
    assert "Clinical NLP" in pilot.get("/demo").text
    assert len(pilot.get("/demo/scenarios").json()["scenarios"]) >= 6
    spec = pilot.get("/openapi.json").json()
    assert "/api/v1/rag/ask" in spec["paths"] and "/api/v1/system/info" in spec["paths"]


def test_06_second_server_on_same_storage_is_refused(pilot):
    Server = type(pilot)
    other = Server(pilot.storage, pilot.dataset, pilot.llm_base)
    code = other.start(expect_ok=False, timeout=60)
    other.stop()
    assert code not in (None, 0) and "in use" in other.log.read_text()


def test_07_data_survives_restart(pilot):
    before = pilot.get(f"{API}/system/storage", params={"verify": "true"}).json()["verify"]
    pilot.stop()
    pilot.start()
    after = pilot.get(f"{API}/system/storage", params={"verify": "true"}).json()["verify"]
    assert after["ok"] and (after["documents"], after["chunks"], after["vectors"]) == \
        (before["documents"], before["chunks"], before["vectors"])
    a = pilot.post(f"{API}/rag/ask", json={"question": "What is the impression?",
                                          "document_types": ["imaging_report"]}).json()
    assert [r for r in a["references"] if r["cited"]]


def test_08_backup_and_restore(pilot):
    pilot.stop()
    assert pilot.cli("backend.deploy.storage", "verify").returncode == 0
    b = pilot.cli("backend.deploy.storage", "backup", "--label", "e2e")
    assert b.returncode == 0, b.stderr
    zips = sorted((pilot.storage / "backups").glob("backup_*_e2e.zip"))
    assert zips
    for sub in ("uploads", "outputs", "vector_store"):          # simulate losing the data
        shutil.rmtree(pilot.storage / sub)
    r = pilot.cli("backend.deploy.storage", "restore", str(zips[-1]))
    assert r.returncode == 0, r.stderr
    assert pilot.cli("backend.deploy.storage", "verify").returncode == 0
    pilot.start()
    assert pilot.get(f"{API}/documents").json()["total"] == 8
    assert pilot.get(f"{API}/system/storage", params={"verify": "true"}).json()["verify"]["ok"]


def test_09_monitoring_recorded_the_session(pilot):
    s = pilot.get(f"{API}/monitoring/summary").json()
    assert s["tokens_and_cost"]["calls"] > 0 and s["documents_stored"] == 8
