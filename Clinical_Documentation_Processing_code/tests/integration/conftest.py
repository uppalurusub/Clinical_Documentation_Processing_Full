"""Shared integration fixture: a running API (in-process) with one PDF of every document type,
processed through the Clinical RAG graph, and a simulated OpenRouter behind the LLM agent."""
import json

import pytest
from fastapi.testclient import TestClient

from backend.api.main import create_app
from backend.core.settings import Settings
from backend.dataset.generate_dataset import generate
from backend.llm.mock_openrouter import MockOpenRouter
from backend.llm.openrouter import OpenRouterClient

API = "/api/v1"
MODEL = "meta-llama/llama-3.3-70b-instruct"


class Env:
    def __init__(self, client, mock, settings, ids, gold):
        self.c, self.mock, self.s, self.ids, self.gold = client, mock, settings, ids, gold

    def ask(self, question, **kw):
        return self.c.post(f"{API}/rag/ask", json={"question": question, **kw}).json()

    def doc(self, doc_type):
        return self.ids[f"{doc_type}_001"]


@pytest.fixture(scope="package")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("integration")
    generate(tmp / "dataset", per_type=1, seed=31)
    s = Settings(outputs_dir=tmp / "out", uploads_dir=tmp / "up", vector_store_dir=tmp / "vec",
                 dataset_dir=tmp / "dataset", embedding_provider="hashing", log_level="WARNING",
                 classifier_model_path=tmp / "none.pkl", openrouter_api_key="test-key",
                 llm_cache=False, llm_backoff_seconds=0.0)
    mock = MockOpenRouter()
    with TestClient(create_app(s)) as c:
        c.app.state.container.graph.deps.answerer.llm = OpenRouterClient(
            "test-key", MODEL, max_retries=2, backoff=0.0, transport=mock.transport(), sleep=lambda x: None)
        up = c.post(f"{API}/documents/load-dataset").json()
        assert up["accepted"] == 8, up
        ids = {r["file_name"].rsplit(".", 1)[0]: r["document"]["doc_id"] for r in up["results"]}
        gold = json.loads((tmp / "dataset" / "qa_gold.json").read_text())
        yield Env(c, mock, s, ids, gold)


@pytest.fixture(autouse=True)
def clean_mock(env):
    env.mock.script.clear()
    yield
    env.mock.script.clear()
