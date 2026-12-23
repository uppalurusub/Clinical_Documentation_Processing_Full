"""Indexing use cases: index / re-index / delete documents, rebuild, stats and validation.

A small manifest file (vector_store/index_manifest.json) records which documents are indexed,
with which embedding model, and a hash of their chunks, so unchanged documents are skipped.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import random
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from backend.agents.contracts import DocumentState
from backend.agents.embedding_indexing_agent import EmbeddingIndexingAgent
from backend.core.settings import Settings
from backend.implementations.base import DocumentRepository
from backend.vectorstore.chroma_store import ChromaVectorStore
from backend.vectorstore.embeddings import EmbeddingProvider
from .errors import InvalidInputError, NotFoundError
from backend.core.file_store import atomic_write_text

log = logging.getLogger("api.index")


def content_hash(state: DocumentState) -> str:
    h = hashlib.sha1(state.document_type.encode())
    for c in state.chunks:
        h.update(c.chunk_id.encode())
        h.update(c.text.encode())
    return h.hexdigest()


class IndexingService:
    def __init__(self, settings: Settings, repository: DocumentRepository,
                 embedder: EmbeddingProvider, store: ChromaVectorStore):
        self.settings = settings
        self.repo = repository
        self.embedder = embedder
        self.store = store
        self.agent = EmbeddingIndexingAgent(embedder, store)
        self.manifest_path = Path(settings.vector_store_dir) / "index_manifest.json"
        self._lock = threading.Lock()

    # ---------- manifest (a plain JSON file) ----------
    def manifest(self) -> dict:
        if self.manifest_path.exists():
            return json.loads(self.manifest_path.read_text(encoding="utf-8"))
        return {}

    def _save_manifest(self, data: dict) -> None:
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.manifest_path, json.dumps(data, indent=2))

    # ---------- helpers ----------
    def load_state(self, doc_id: str) -> DocumentState:
        state = self.repo.get(doc_id)
        if state is None:
            raise NotFoundError(f"Document '{doc_id}' not found")
        state = copy.deepcopy(state)
        state.chunks = self.repo.get_chunks(doc_id)
        meta = self.repo.get_metadata(doc_id)
        state.metadata.update({k: meta.get(k) for k in ("file_name", "checksum", "uploaded_at")})
        return state

    def is_current(self, doc_id: str, state: DocumentState) -> bool:
        entry = self.manifest().get(doc_id)
        return bool(entry and entry["fingerprint"] == self.embedder.fingerprint
                    and entry["content_hash"] == content_hash(state)
                    and entry["collection"] == self.store.chunks.name)

    # ---------- use cases ----------
    def index_document(self, doc_id: str, force: bool = False) -> dict:
        t0 = time.perf_counter()
        state = self.load_state(doc_id)
        if not state.chunks:
            return {"doc_id": doc_id, "status": "failed", "vectors": 0, "seconds": 0.0,
                    "reason": "Document has no chunks (process it with the ingestion pipeline first)"}
        if not force and self.is_current(doc_id, state):
            return {"doc_id": doc_id, "status": "skipped", "vectors": len(state.chunks), "seconds": 0.0,
                    "reason": "Already indexed with this model and content"}
        with self._lock:
            state = self.agent(state)
            if state.errors:
                return {"doc_id": doc_id, "status": "failed", "vectors": 0,
                        "seconds": round(time.perf_counter() - t0, 3), "reason": "; ".join(state.errors)}
            m = self.manifest()
            m[doc_id] = {"fingerprint": self.embedder.fingerprint, "collection": self.store.chunks.name,
                         "content_hash": content_hash(state), "vectors": len(state.chunks),
                         "indexed_at": state.metadata["index"]["indexed_at"]}
            self._save_manifest(m)
        self.repo.attach_metadata(doc_id, index=state.metadata["index"])
        secs = round(time.perf_counter() - t0, 3)
        log.info("Indexed %s: %d vectors with %s in %.2fs", doc_id, len(state.chunks), self.embedder.model_name, secs)
        over = state.metadata["index"]["chunks_over_model_limit"]
        return {"doc_id": doc_id, "status": "indexed", "vectors": len(state.chunks), "seconds": secs,
                "reason": f"{over} chunk(s) longer than the model limit were truncated" if over else None}

    def delete(self, doc_id: str) -> int:
        with self._lock:
            n = self.store.delete_document(doc_id)
            m = self.manifest()
            m.pop(doc_id, None)
            self._save_manifest(m)
        return n

    def rebuild(self, force: bool = False, reset: bool = False) -> list[dict]:
        if reset:
            with self._lock:
                self.store.reset()
                self._save_manifest({})
        return [self.index_document(d, force=force or reset) for d in self.repo.list_ids()]

    def indexed_documents(self) -> list[dict]:
        return sorted(self.store.list_documents(), key=lambda m: m.get("doc_id", ""))

    def stats(self) -> dict:
        manifest = self.manifest()
        current = {d for d, e in manifest.items() if e["fingerprint"] == self.embedder.fingerprint}
        repo_ids = set(self.repo.list_ids())
        return {
            "embedding": {**self.embedder.describe(), "load_error": getattr(self.embedder, "load_error", None)},
            "store": self.store.stats(),
            "documents_in_repository": len(repo_ids),
            "documents_indexed": len(current & repo_ids),
            "documents_not_indexed": sorted(repo_ids - current),
        }

    # ---------- validation ----------
    @staticmethod
    def _excerpt(text: str) -> Optional[str]:
        """A sentence from the middle of the chunk, used as a natural-language probe query."""
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", text) if len(s.split()) >= 5]
        return sents[len(sents) // 2] if sents else None

    def validate(self, k: int = 5, max_chunks: int = 300, seed: int = 7) -> dict:
        t0 = time.perf_counter()
        if k < 1:
            raise InvalidInputError("k must be >= 1")
        manifest = self.manifest()
        doc_ids = [d for d in self.repo.list_ids() if d in manifest]
        missing = extra = text_bad = meta_bad = expected = stored = 0
        probes: list[tuple[str, str, list[float]]] = []           # (chunk_id, excerpt, stored vector)
        for doc_id in doc_ids:
            chunks = {c.chunk_id: c for c in self.repo.get_chunks(doc_id)}
            got = self.store.get_document_chunks(doc_id, include_embeddings=True)
            expected += len(chunks)
            stored += len(got["ids"])
            ids = set(got["ids"])
            missing += len(set(chunks) - ids)
            extra += len(ids - set(chunks))
            for cid, text, meta, emb in zip(got["ids"], got["documents"], got["metadatas"], got["embeddings"]):
                c = chunks.get(cid)
                if c is None:
                    continue
                text_bad += text != c.text
                meta_bad += not (meta.get("doc_id") == doc_id and meta.get("page_start") == c.page_start
                                 and meta.get("page_end") == c.page_end and meta.get("chunk_index") == c.chunk_index)
                probes.append((cid, self._excerpt(c.text), list(emb)))

        rng = random.Random(seed)
        if len(probes) > max_chunks:
            probes = rng.sample(probes, max_chunks)
        exact_hits = excerpt_hits = excerpt_total = duplicates = 0
        rr = 0.0
        for cid, excerpt, emb in probes:
            # the chunk's own vector must come back first; identical chunks (same text in
            # several documents) tie at the same score, so any tied position counts
            top = self.store.search_chunks(emb, 10)
            tied = [h.id for h in top if top and h.score >= top[0].score - 1e-4]
            exact_hits += cid in tied
            duplicates += len(tied) > 1
            if excerpt:
                excerpt_total += 1
                hits = [h.id for h in self.store.search_chunks(self.embedder.embed_query(excerpt), k)]
                if cid in hits:
                    excerpt_hits += 1
                    rr += 1.0 / (hits.index(cid) + 1)
        report = {
            "validated_at": datetime.now(timezone.utc).isoformat(),
            "embedding_model": self.embedder.model_name, "provider": self.embedder.provider,
            "documents_checked": len(doc_ids),
            "documents_not_indexed": sorted(set(self.repo.list_ids()) - set(manifest)),
            "chunks_expected": expected, "chunks_in_store": stored,
            "missing_chunks": missing, "unexpected_chunks": extra,
            "text_mismatches": text_bad, "metadata_mismatches": meta_bad,
            "probes": len(probes),
            "exact_self_retrieval_at_1": round(exact_hits / len(probes), 4) if probes else None,
            "probes_with_identical_vectors": duplicates,
            "excerpt_probes": excerpt_total,
            f"excerpt_recall_at_{k}": round(excerpt_hits / excerpt_total, 4) if excerpt_total else None,
            "excerpt_mrr": round(rr / excerpt_total, 4) if excerpt_total else None,
            "k": k, "seconds": round(time.perf_counter() - t0, 3),
        }
        report["passed"] = (missing == 0 and extra == 0 and text_bad == 0 and meta_bad == 0
                            and (report["exact_self_retrieval_at_1"] or 0) >= 0.99)
        return report
