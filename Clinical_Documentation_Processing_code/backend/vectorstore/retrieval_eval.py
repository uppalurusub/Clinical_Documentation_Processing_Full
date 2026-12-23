"""Shared helpers to index the sample dataset into a throw-away ChromaDB folder and score
retrieval against data/dataset/qa_gold.json (used by select_model.py and evaluate.py)."""
from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

from backend.agents.embedding_indexing_agent import EmbeddingIndexingAgent
from backend.core.settings import Settings
from backend.ingestion.train_classifier import DatasetDoc, load_dataset
from .chroma_store import ChromaVectorStore
from .embeddings import EmbeddingProvider


def index_dataset(docs: list[DatasetDoc], embedder: EmbeddingProvider, path: Path,
                  distance: str = "cosine") -> tuple[ChromaVectorStore, float, int]:
    """Embed every chunk of the dataset into ChromaDB at `path`. Returns store, seconds, chunks."""
    store = ChromaVectorStore(path, embedder.fingerprint, embedder.dim, "eval", distance)
    agent = EmbeddingIndexingAgent(embedder, store)
    t0 = time.perf_counter()
    n = 0
    for d in docs:
        d.state.metadata.setdefault("file_name", Path(d.file).name)
        state = agent(d.state)
        if state.errors:
            raise RuntimeError(f"Indexing failed for {d.file}: {state.errors}")
        n += len(state.chunks)
    return store, time.perf_counter() - t0, n


def _rank(hits, target: str, expected: str):
    rel = [i for i, h in enumerate(hits)
           if h.metadata.get("doc_id") == target and expected.lower() in h.text.lower()]
    return rel[0] if rel else None


def gold_retrieval(store: ChromaVectorStore, embedder: EmbeddingProvider, dataset_dir: Path,
                   k: int = 5) -> dict:
    """Score retrieval on qa_gold.json. A relevant chunk comes from the question's document and
    contains the expected answer text.

    in_document_*  the search is filtered to the question's document (like /query with doc_ids).
                   The gold questions are written per document ("What is the HbA1c result?"),
                   so this is the main measure, reported against KPI-04 (Recall@5).
    corpus_*       the search runs over ALL chunks; with 6 near-identical documents per type a
                   generic question cannot know which patient is meant, so this is a lower bound.
    """
    gold = json.loads((Path(dataset_dir) / "qa_gold.json").read_text(encoding="utf-8"))
    stats = {p: {"r1": 0, "rk": 0, "rr": 0.0} for p in ("in_document", "corpus")}
    doc_k, misses = 0, []
    t0 = time.perf_counter()
    for g in gold:
        target, q = Path(g["file"]).stem, embedder.embed_query(g["question"])
        for scope, where in (("in_document", {"doc_id": target}), ("corpus", None)):
            hits = store.search_chunks(q, 10, where)
            first = _rank(hits, target, g["expected_answer"])
            st = stats[scope]
            st["r1"] += first == 0
            st["rk"] += first is not None and first < k
            st["rr"] += 1.0 / (first + 1) if first is not None else 0.0
            if scope == "corpus":
                doc_k += any(h.metadata.get("doc_id") == target for h in hits[:k])
            elif first is None or first >= k:
                misses.append({"question": g["question"], "file": g["file"], "expected": g["expected_answer"],
                               "top_chunk": hits[0].text[:120] if hits else None})
    n = len(gold)
    out = {"questions": n, "k": k, "avg_query_ms": round((time.perf_counter() - t0) * 1000 / (2 * n), 2)}
    for scope, st in stats.items():
        out[f"{scope}_recall_at_1"] = round(st["r1"] / n, 4)
        out[f"{scope}_recall_at_{k}"] = round(st["rk"] / n, 4)
        out[f"{scope}_mrr_at_10"] = round(st["rr"] / n, 4)
    out[f"corpus_document_hit_at_{k}"] = round(doc_k / n, 4)
    out["in_document_misses"] = misses[:20]
    return out


def evaluate_embedder(settings: Settings, embedder: EmbeddingProvider, docs: list[DatasetDoc] | None = None,
                      k: int = 5) -> dict:
    docs = docs if docs is not None else load_dataset(settings)
    # ignore_cleanup_errors: on Windows ChromaDB may still hold its SQLite file open
    with tempfile.TemporaryDirectory(prefix="cnlp_emb_", ignore_cleanup_errors=True) as tmp:
        store, secs, n = index_dataset(docs, embedder, Path(tmp), settings.vector_distance)
        res = gold_retrieval(store, embedder, settings.dataset_dir, k)
        res.update({"chunks_indexed": n, "index_seconds": round(secs, 3),
                    "chunks_per_second": round(n / secs, 1) if secs else None, **embedder.describe()})
        del store
    return res
