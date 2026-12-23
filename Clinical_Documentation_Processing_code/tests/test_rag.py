"""RAG + LLM tests: OpenRouter client (simulated server), prompts, validation, end-to-end API.
Run from Clinical_NLP:  python -m pytest -q      (no network, no API key needed)
"""
import json

import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend.api.main import create_app
from backend.core.settings import Settings
from backend.llm.base import LLMAuthError, LLMBadResponseError, LLMConfigError, LLMUnavailableError
from backend.llm.factory import build_llm
from backend.llm.mock_openrouter import MockOpenRouter
from backend.llm.openrouter import OpenRouterClient
from backend.llm.prompts import PromptBuilder, Source, load_templates
from backend.llm.validation import AnswerValidator

API = "/api/v1"
MODEL = "meta-llama/llama-3.3-70b-instruct"
MSG = [{"role": "user", "content": "hi"}]


def client_for(mock, retries=2, sleeps=None):
    return OpenRouterClient("test-key", MODEL, max_retries=retries, backoff=0.01, app_name="Clinical NLP RAG",
                            defaults={"temperature": 0.1, "max_tokens": 600}, transport=mock.transport(),
                            sleep=(sleeps.append if sleeps is not None else (lambda s: None)))


# ---------------- OpenRouter client ----------------
def test_request_format_and_success():
    mock = MockOpenRouter().queue(text="OK")
    r = client_for(mock).chat(MSG)
    req = mock.requests[0]
    assert req["url"].endswith("/api/v1/chat/completions")
    assert req["headers"]["authorization"] == "Bearer test-key" and req["headers"]["x-title"] == "Clinical NLP RAG"
    assert req["json"]["model"] == MODEL and req["json"]["temperature"] == 0.1 and req["json"]["max_tokens"] == 600
    assert r.text == "OK" and r.provider == "openrouter" and r.attempts == 1 and r.usage


def test_rate_limit_then_success_honours_retry_after():
    sleeps = []
    mock = MockOpenRouter().queue(status=429, headers={"Retry-After": "3"}).queue(text="OK")
    r = client_for(mock, sleeps=sleeps).chat(MSG)
    assert r.attempts == 2 and 3.0 <= sleeps[0] <= 3.75


def test_server_errors_exhaust_retries():
    mock = MockOpenRouter()
    for _ in range(3):
        mock.queue(status=503)
    with pytest.raises(LLMUnavailableError):
        client_for(mock, retries=2).chat(MSG)
    assert len(mock.requests) == 3


def test_auth_error_is_not_retried():
    mock = MockOpenRouter().queue(status=401)
    with pytest.raises(LLMAuthError):
        client_for(mock).chat(MSG)
    assert len(mock.requests) == 1


def test_bad_bodies_and_timeout():
    with pytest.raises(LLMBadResponseError):
        client_for(MockOpenRouter().queue(body={"choices": []}), retries=0).chat(MSG)
    with pytest.raises(LLMBadResponseError):
        client_for(MockOpenRouter().queue(body={"error": {"message": "provider down"}}), retries=0).chat(MSG)
    with pytest.raises(LLMUnavailableError):
        client_for(MockOpenRouter().queue(raise_timeout=True), retries=0).chat(MSG)
    assert client_for(MockOpenRouter().queue(raise_timeout=True).queue(text="OK"), retries=1).chat(MSG).text == "OK"


def test_missing_key():
    with pytest.raises(LLMConfigError):
        OpenRouterClient("", MODEL)
    llm, fallback, note = build_llm(Settings(openrouter_api_key=""))
    assert llm.provider == "extractive" and "OPENROUTER_API_KEY" in note


# ---------------- prompts and validation ----------------
def src(sid, text, doc="d1"):
    return Source(sid, f"{doc}::c0", doc, f"{doc}.pdf", "lab_report", "Test Results", 1, 1, 0, len(text), 0.8, text)


def test_prompt_numbering_budget_and_regenerate():
    pb = PromptBuilder(load_templates(Settings().config_dir), char_budget=600)
    passages = [{"chunk_id": f"d{i}::c0", "doc_id": f"d{i}", "text": f"Sentence {i}. " * 30, "section": "S",
                 "char_start": 0, "char_end": 300, "score": 1 - i / 10} for i in range(5)]
    sources = pb.select_sources(passages, 6)
    assert [s.sid for s in sources] == ["S1", "S2"] and sum(len(s.text) for s in sources) <= 600 and len(sources[1].text) < 360
    msgs = pb.messages("Q?", sources, previous_answer="bad [S9]", problems=["Cited sources that do not exist: S9."])
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user"] and "S9" in msgs[-1]["content"]
    assert "[S1]" in msgs[1]["content"] and "ONLY from the numbered source" in msgs[0]["content"]


def test_validator_catches_hallucinated_values():
    v = AnswerValidator(0.5)
    sources = [src("S1", "HbA1c 7.4 % (Reference Range 4.0 - 5.6) HIGH")]
    assert v.validate("The HbA1c result is 7.4 %, above the reference range [S1].", sources).valid
    bad = v.validate("The HbA1c result is 9.1 % [S1].", sources)
    assert not bad.valid and bad.unsupported_numbers == ["9.1"]
    assert not v.validate("The HbA1c is 7.4 % [S4].", sources).valid
    none = v.validate("The provided documents do not contain enough information to answer this question.", sources)
    assert none.valid and not none.answerable


# ---------------- end to end through the API ----------------
def pdf(pages: list[list[str]]) -> bytes:
    d = pymupdf.open()
    for lines in pages:
        p = d.new_page()
        for i, line in enumerate(lines):
            p.insert_text((56, 80 + i * 14), line)
    return d.tobytes()


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("rag")
    s = Settings(outputs_dir=tmp / "out", uploads_dir=tmp / "up", vector_store_dir=tmp / "vec",
                 embedding_provider="hashing", log_level="WARNING", classifier_model_path=tmp / "none.pkl",
                 openrouter_api_key="test-key", llm_backoff_seconds=0.0, llm_cache=True)
    mock = MockOpenRouter()
    with TestClient(create_app(s)) as c:
        deps = c.app.state.container.graph.deps
        deps.answerer.llm = OpenRouterClient("test-key", MODEL, max_retries=1, backoff=0.0,
                                             transport=mock.transport(), sleep=lambda s: None)
        r = c.post(f"{API}/documents/upload", files=[
            ("files", ("lab.pdf", pdf([["LABORATORY REPORT", "Test Results:",
                                        "HbA1c 7.4 % (Reference Range 4.0 - 5.6) HIGH",
                                        "Creatinine 1.4 mg/dL (Reference Range 0.7 - 1.3) HIGH"]]), "application/pdf")),
            ("files", ("ds.pdf", pdf([["DISCHARGE SUMMARY", "Admission Date: 2026-02-01", "Diagnosis:",
                                       "Community-acquired pneumonia."],
                                      ["Discharge Medications:", "Amoxicillin 500 mg three times daily.",
                                       "Follow-up:", "Clinic review on 2026-02-20."]]), "application/pdf"))]).json()
        ids = {x["file_name"]: x["document"]["doc_id"] for x in r["results"]}
        yield c, mock, ids, s


def test_ask_grounded_answer_with_references(env):
    c, mock, ids, s = env
    a = c.post(f"{API}/rag/ask", json={"question": "What is the HbA1c result?"}).json()
    assert a["status"] == "completed" and "7.4" in a["answer"] and a["llm"]["provider"] == "openrouter"
    ref = a["references"][0]
    assert ref["doc_id"] == ids["lab.pdf"] and ref["file_name"] == "lab.pdf" and ref["page_start"] == 1
    assert "HbA1c" in ref["quote"] and ref["cited"]
    assert a["route"] == ["retrieval[query]", "answer[query]", "validation[query]"]
    assert mock.requests[-1]["json"]["model"] == MODEL
    log_lines = (s.outputs_dir / "llm_calls").glob("*.jsonl")
    assert any("HbA1c" in f.read_text() for f in log_lines)


def test_reference_points_to_the_right_page(env):
    c, mock, ids, _ = env
    a = c.post(f"{API}/rag/ask", json={"question": "What medications was the patient discharged on?",
                                       "doc_ids": [ids["ds.pdf"]]}).json()
    assert "Amoxicillin" in a["answer"] and a["references"][0]["page_start"] == 2


def test_cache_reuses_identical_prompt(env):
    c, mock, _, _ = env
    n = len(mock.requests)
    a = c.post(f"{API}/rag/ask", json={"question": "What is the HbA1c result?"}).json()
    assert a["llm"]["cached"] is True and len(mock.requests) == n


def test_hallucination_regenerated(env):
    c, mock, _, _ = env
    mock.queue(text="The creatinine level is 2.9 mg/dL [S1].")               # wrong value
    mock.queue(text="Creatinine is 1.4 mg/dL, above the reference range [S1].")
    a = c.post(f"{API}/rag/ask", json={"question": "What is the creatinine result?"}).json()
    assert a["route"] == ["retrieval[query]", "answer[query]", "validation[query]", "answer[query]", "validation[query]"]
    assert "1.4" in a["answer"] and a["status"] == "completed" and a["generations"] == 2
    assert "1.4" in mock.requests[-1]["json"]["messages"][-1]["content"] or "2.9" in mock.requests[-1]["json"]["messages"][-1]["content"]


def test_persistent_hallucination_rejected_and_flagged(env):
    c, mock, _, _ = env
    mock.queue(text="Creatinine is 3.3 mg/dL [S1].").queue(text="Creatinine is 3.3 mg/dL [S1].")
    a = c.post(f"{API}/rag/ask", json={"question": "What is the creatinine result value?"}).json()
    assert a["rejected_answer"] == "Creatinine is 3.3 mg/dL [S1]." and "3.3" not in a["answer"]
    assert a["review_required"] and "LLM answer rejected" in a["review_reason"]


def test_not_enough_information_retries_retrieval(env):
    c, mock, _, _ = env
    na = "The provided documents do not contain enough information to answer this question."
    mock.queue(text=na).queue(text=na)
    a = c.post(f"{API}/rag/ask", json={"question": "What is the patient's blood type?"}).json()
    assert a["retrieval_attempts"] == 2 and a["retrieval_strategy"] == "hybrid"
    assert not a["review_required"] and a["status"] == "completed"          # D-18 default
    s = c.app.state.container.settings
    s.graph_flag_abstentions = True                                          # opt-in: flag abstentions
    try:
        mock.queue(text=na).queue(text=na)
        b = c.post(f"{API}/rag/ask", json={"question": "What is the patient's blood type?"}).json()
        assert b["review_required"] and b["status"] == "needs_review"
    finally:
        s.graph_flag_abstentions = False
        mock.script.clear()          # the second ask may be served from the answer cache


def test_llm_auth_error_falls_back(env):
    c, mock, _, _ = env
    mock.queue(status=401)
    a = c.post(f"{API}/rag/ask", json={"question": "When is the clinic review follow-up?"}).json()
    assert a["llm"]["provider"] == "extractive" and a["review_required"]
    assert any("llm_auth_or_credits" in w for w in a["warnings"]) and "2026-02-20" in a["answer"]


def test_retrieve_config_and_llm_test(env):
    c, mock, ids, _ = env
    r = c.post(f"{API}/rag/retrieve", json={"question": "creatinine", "top_k": 2}).json()
    assert r["k"] == 2 and r["query_embedding_dim"] > 0 and r["passages"][0]["doc_id"] == ids["lab.pdf"]
    cfg = c.get(f"{API}/rag/config").json()
    assert cfg["configured_model"] == MODEL and cfg["api_key_configured"] is True and "test-key" not in json.dumps(cfg)
    assert c.post(f"{API}/rag/llm/test").json()["ok"] is True
    mock.queue(status=402)
    bad = c.post(f"{API}/rag/llm/test").json()
    assert bad["ok"] is False and bad["error"]["status"] == 402


def test_query_endpoint_uses_llm_answers(env):
    c, _, ids, _ = env
    q = c.post(f"{API}/query", json={"question": "What is the HbA1c result?"}).json()
    assert q["engine"].startswith("langgraph") and "7.4" in q["answer"] and q["best_doc_id"] == ids["lab.pdf"]


def test_extractive_answer_mode_still_works(tmp_path):
    s = Settings(outputs_dir=tmp_path / "o", uploads_dir=tmp_path / "u", vector_store_dir=tmp_path / "v",
                 embedding_provider="hashing", log_level="WARNING", answer_mode="extractive")
    with TestClient(create_app(s)) as c:
        c.post(f"{API}/documents/upload", files=[("files", ("lab.pdf", pdf([["LABORATORY REPORT", "Test Results:",
                                                     "HbA1c 6.9 % (Reference Range 4.0 - 5.6) HIGH"]]), "application/pdf"))])
        q = c.post(f"{API}/graph/query", json={"question": "What is the HbA1c result?"}).json()
        assert "6.9" in q["answer"] and q["llm"] is None and q["citations"][0]["page_start"] == 1
