"""Embedding, ChromaDB indexing and semantic search tests.
Run from Clinical_NLP:  python -m pytest -q

No model is downloaded: tests use the offline hashing embedder and a tiny Sentence Transformers
model built locally (random static embeddings) to exercise the real Sentence Transformers code path.
"""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.agents.contracts import DocChunk, DocumentState, Page
from backend.agents.embedding_indexing_agent import EmbeddingIndexingAgent
from backend.api.main import create_app
from backend.core.settings import Settings
from backend.dataset.generate_dataset import generate
from backend.vectorstore.chroma_store import ChromaVectorStore, clean_metadata
from backend.vectorstore.embeddings import HashingEmbedder, SentenceTransformerEmbedder, build_embedder

API = "/api/v1"


@pytest.fixture(scope="module")
def tiny_st_model(tmp_path_factory):
    from sentence_transformers import SentenceTransformer
    from sentence_transformers.sentence_transformer.modules import StaticEmbedding
    from tokenizers import Tokenizer, models, normalizers, pre_tokenizers
    words = "patient discharge medication metformin lab hba1c result impression nodule ct chest page".split()
    vocab = {"[UNK]": 0, "[PAD]": 1, **{w: i + 2 for i, w in enumerate(words)}}
    tok = Tokenizer(models.WordLevel(vocab=vocab, unk_token="[UNK]"))
    tok.normalizer, tok.pre_tokenizer = normalizers.Lowercase(), pre_tokenizers.Whitespace()
    path = tmp_path_factory.mktemp("tiny_st")
    SentenceTransformer(modules=[StaticEmbedding(tok, embedding_dim=32)]).save(str(path))
    return path


def make_state(doc_id="doc1", texts=("HbA1c 7.4 % high", "Impression: 9 mm nodule"), doc_type="lab_report"):
    text = "\n\n".join(texts)
    chunks, pos = [], 0
    for i, t in enumerate(texts):
        chunks.append(DocChunk(f"{doc_id}::c{i:04d}", doc_id, i, t, pos, pos + len(t), i + 1, i + 1,
                               f"Section {i}", doc_type, len(t), len(t.split())))
        pos += len(t) + 2
    return DocumentState(doc_id, f"{doc_id}.pdf", raw_text=text, document_type=doc_type,
                         pages=[Page(i + 1, t, c.char_start, c.char_end) for i, (t, c) in enumerate(zip(texts, chunks))],
                         chunks=chunks, classification={"category_group": "diagnostics"},
                         metadata={"file_name": f"{doc_id}.pdf"})


# ---------------- embeddings ----------------
def test_hashing_embedder_normalised_and_deterministic():
    e = HashingEmbedder(256)
    a, b = e.embed_documents(["HbA1c result high", "HbA1c result high"])
    assert len(a) == 256 and a == b and abs(np.linalg.norm(a) - 1) < 1e-6
    assert e.fingerprint == "hashing:hashing-v2-256:256"


def test_sentence_transformer_local_model(tiny_st_model):
    e = build_embedder(Settings(embedding_provider="sentence_transformers", embedding_model=str(tiny_st_model),
                                embedding_fallback=False, embedding_query_prefix="query: "))
    assert isinstance(e, SentenceTransformerEmbedder) and e.dim == 32
    v = e.embed_documents(["patient discharge medication", "ct chest nodule"])
    assert len(v) == 2 and abs(np.linalg.norm(v[0]) - 1) < 1e-5
    assert len(e.embed_query("hba1c")) == 32 and e.count_tokens(["ct chest nodule"]) == [3]


def test_fallback_when_model_missing(tmp_path):
    s = Settings(embedding_provider="sentence_transformers", embedding_model=str(tmp_path / "no_model"))
    e = build_embedder(s)
    assert e.provider == "hashing" and getattr(e, "load_error", "")
    with pytest.raises(Exception):
        build_embedder(s.model_copy(update={"embedding_fallback": False}))


# ---------------- ChromaDB store ----------------
def test_clean_metadata():
    assert clean_metadata({"a": None, "b": [1, 2], "c": 3, "d": {"x": 1}}) == {"b": "1, 2", "c": 3, "d": "{'x': 1}"}


def test_store_upsert_search_filter_delete(tmp_path):
    e = HashingEmbedder(256)
    s = ChromaVectorStore(tmp_path, e.fingerprint, e.dim)
    texts = ["HbA1c 7.4 % high", "Impression: 9 mm nodule", "Metformin 500 mg twice daily"]
    s.upsert_chunks(["a", "b", "c"], e.embed_documents(texts), texts, [
        {"doc_id": "d1", "document_type": "lab_report", "page_start": 1, "page_end": 1},
        {"doc_id": "d2", "document_type": "imaging_report", "page_start": 2, "page_end": 2},
        {"doc_id": "d3", "document_type": "prescription", "page_start": 1, "page_end": 2}])
    top = s.search_chunks(e.embed_query("nodule impression"), 3)
    assert top[0].id == "b" and top[0].score >= top[-1].score
    only = s.search_chunks(e.embed_query("nodule"), 3, s.where(document_types=["lab_report"]))
    assert [h.id for h in only] == ["a"]
    on_p2 = {h.id for h in s.search_chunks(e.embed_query("x"), 3, s.where(page=2))}
    assert on_p2 == {"b", "c"}
    assert s.delete_document("d2") == 1 and s.chunks.count() == 2


def test_models_never_share_a_collection(tmp_path):
    a, b = HashingEmbedder(256), HashingEmbedder(512)
    assert ChromaVectorStore(tmp_path, a.fingerprint, a.dim).chunks.name != \
        ChromaVectorStore(tmp_path, b.fingerprint, b.dim).chunks.name


def test_persistence_across_clients(tmp_path):
    e = HashingEmbedder(128)
    s1 = ChromaVectorStore(tmp_path, e.fingerprint, e.dim)
    s1.upsert_chunks(["x"], e.embed_documents(["persisted text"]), ["persisted text"], [{"doc_id": "d"}])
    del s1
    s2 = ChromaVectorStore(tmp_path, e.fingerprint, e.dim)
    assert s2.chunks.count() == 1 and s2.search_chunks(e.embed_query("persisted"), 1)[0].id == "x"


# ---------------- agent ----------------
def test_agent_indexes_and_replaces(tmp_path):
    e = HashingEmbedder(256)
    store = ChromaVectorStore(tmp_path, e.fingerprint, e.dim)
    agent = EmbeddingIndexingAgent(e, store)
    st = agent(make_state())
    assert not st.errors and st.metadata["index"]["vectors"] == 2
    meta = store.get_document_chunks("doc1")["metadatas"]
    assert {m["page_start"] for m in meta} == {1, 2} and all(m["file_name"] == "doc1.pdf" for m in meta)
    agent(make_state(texts=("only one chunk now",)))                  # re-index with fewer chunks
    assert store.chunks.count() == 1 and store.documents.count() == 1


def test_agent_with_sentence_transformer(tmp_path, tiny_st_model):
    e = SentenceTransformerEmbedder(str(tiny_st_model))
    store = ChromaVectorStore(tmp_path, e.fingerprint, e.dim)
    st = EmbeddingIndexingAgent(e, store)(make_state())
    assert not st.errors and store.chunks.count() == 2 and st.metadata["index"]["provider"] == "sentence_transformers"


def test_agent_fails_without_chunks(tmp_path):
    e = HashingEmbedder(64)
    st = EmbeddingIndexingAgent(e, ChromaVectorStore(tmp_path, e.fingerprint, e.dim))(
        DocumentState("d", "d.pdf", raw_text="x"))
    assert st.errors


# ---------------- API ----------------
@pytest.fixture(scope="module")
def api_settings(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("vec_api")
    generate(tmp / "dataset", per_type=1, seed=5)
    return Settings(outputs_dir=tmp / "out", uploads_dir=tmp / "up", vector_store_dir=tmp / "vectors",
                    dataset_dir=tmp / "dataset", embedding_provider="hashing", log_level="WARNING",
                    classifier_model_path=tmp / "none.pkl", rag_engine="semantic",
                    orchestrator="direct")          # this module tests the direct (non-graph) path


@pytest.fixture(scope="module")
def client(api_settings):
    with TestClient(create_app(api_settings)) as c:
        r = c.post(f"{API}/documents/load-dataset").json()
        assert r["accepted"] == 8
        yield c


def test_upload_auto_indexes(client):
    docs = client.get(f"{API}/documents").json()["documents"]
    assert all(d["indexed"] for d in docs)
    stats = client.get(f"{API}/index/stats").json()
    assert stats["documents_indexed"] == 8 and stats["store"]["document_count"] == 8
    assert stats["store"]["chunk_count"] == sum(d["num_chunks"] for d in docs)


def test_search_and_filters(client):
    r = client.post(f"{API}/search", json={"query": "reference range HbA1c", "top_k": 3}).json()
    assert r["hits"][0]["document_type"] == "lab_report" and r["hits"][0]["page_start"] == 1
    f = client.post(f"{API}/search", json={"query": "reference range", "document_types": ["imaging_report"]}).json()
    assert f["total"] >= 1 and all(h["document_type"] == "imaging_report" for h in f["hits"])
    d = client.post(f"{API}/search", json={"query": "radiology impression", "scope": "documents", "top_k": 2}).json()
    assert d["scope"] == "documents" and d["hits"][0]["doc_id"]


def test_validate_and_rebuild(client):
    v = client.post(f"{API}/index/validate", json={"k": 5}).json()
    assert v["passed"] and v["missing_chunks"] == 0 and v["exact_self_retrieval_at_1"] == 1.0
    rb = client.post(f"{API}/index/rebuild", json={}).json()
    assert rb["skipped"] == 8 and rb["failed"] == 0
    assert client.post(f"{API}/index/rebuild", json={"reset": True}).json()["indexed"] == 8


def test_semantic_rag_query_has_pages(client):
    q = client.post(f"{API}/query", json={"question": "What is the impression?",
                                          "document_types": ["imaging_report"]}).json()
    assert q["engine"] == "semantic" and q["results"][0]["citations"][0]["page_start"] == 1


def test_rechunk_reindexes(client):
    did = client.get(f"{API}/documents", params={"document_type": "clinical_trial_protocol"}).json()["documents"][0]["doc_id"]
    n = client.post(f"{API}/documents/{did}/rechunk", json={"chunk_size": 200, "chunk_overlap": 20}).json()["num_chunks"]
    hits = client.post(f"{API}/search", json={"query": "sample size", "doc_ids": [did], "top_k": 100}).json()
    assert hits["total"] == n


def test_delete_removes_vectors_and_restart_persists(client, api_settings):
    did = client.get(f"{API}/documents", params={"document_type": "prescription"}).json()["documents"][0]["doc_id"]
    before = client.get(f"{API}/index/stats").json()["store"]["chunk_count"]
    client.delete(f"{API}/documents/{did}")
    after = client.get(f"{API}/index/stats").json()["store"]["chunk_count"]
    assert after < before
    with TestClient(create_app(api_settings)) as c2:
        assert c2.get(f"{API}/index/stats").json()["store"]["chunk_count"] == after


def test_empty_index_returns_409(tmp_path):
    s = Settings(outputs_dir=tmp_path / "o", uploads_dir=tmp_path / "u", vector_store_dir=tmp_path / "v",
                 embedding_provider="hashing", log_level="WARNING")
    with TestClient(create_app(s)) as c:
        assert c.post(f"{API}/search", json={"query": "anything"}).status_code == 409
