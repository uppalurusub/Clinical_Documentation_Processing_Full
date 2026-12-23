"""ChromaDB vector store, embedded and persisted to local files (no database server).

Two collections per embedding model (the model is part of the name, so switching models
never mixes vector spaces):
    <prefix>_chunks__<model>     one entry per chunk: embedding + chunk text + metadata
    <prefix>_documents__<model>  one entry per document: embedding of a document card + metadata
Files live in CNLP_VECTOR_STORE_DIR (default outputs/vector_store/).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import chromadb
from chromadb.config import Settings as ChromaSettings

MAX_BATCH = 1000


def _slug(model_fingerprint: str) -> str:
    base = re.sub(r"[^a-zA-Z0-9]+", "-", model_fingerprint.split(":")[1]).strip("-").lower()[:40]
    return f"{base}-{hashlib.sha1(model_fingerprint.encode()).hexdigest()[:8]}"


def clean_metadata(meta: dict[str, Any]) -> dict[str, Any]:
    """Chroma accepts str/int/float/bool only: drop None, join lists, stringify the rest."""
    out = {}
    for k, v in meta.items():
        if v is None:
            continue
        if isinstance(v, (list, tuple)):
            v = ", ".join(map(str, v))
        elif not isinstance(v, (str, int, float, bool)):
            v = str(v)
        out[k] = v
    return out


@dataclass
class SearchHit:
    id: str
    text: str
    metadata: dict
    distance: float
    score: float


class ChromaVectorStore:
    def __init__(self, path: Path, model_fingerprint: str, dim: int, prefix: str = "clinical",
                 distance: str = "cosine"):
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(
            path=str(self.path), settings=ChromaSettings(anonymized_telemetry=False, allow_reset=True))
        self.distance = distance
        self.fingerprint = model_fingerprint
        slug = _slug(model_fingerprint)
        common = dict(embedding_function=None, configuration={"hnsw": {"space": distance}},
                      metadata={"embedding_fingerprint": model_fingerprint, "dim": dim, "distance": distance})
        self.chunks = self.client.get_or_create_collection(f"{prefix}_chunks__{slug}", **common)
        self.documents = self.client.get_or_create_collection(f"{prefix}_documents__{slug}", **common)

    # ---------- scoring ----------
    def score(self, distance: float) -> float:
        """Higher is better. cosine/ip: 1 - distance (= cosine similarity for unit vectors)."""
        return round(1.0 / (1.0 + distance), 6) if self.distance == "l2" else round(1.0 - distance, 6)

    # ---------- writes ----------
    def upsert_chunks(self, ids: list[str], embeddings: list[list[float]], texts: list[str],
                      metadatas: list[dict]) -> None:
        for i in range(0, len(ids), MAX_BATCH):
            self.chunks.upsert(ids=ids[i:i + MAX_BATCH], embeddings=embeddings[i:i + MAX_BATCH],
                               documents=texts[i:i + MAX_BATCH],
                               metadatas=[clean_metadata(m) for m in metadatas[i:i + MAX_BATCH]])

    def upsert_document(self, doc_id: str, embedding: list[float], card_text: str, metadata: dict) -> None:
        self.documents.upsert(ids=[doc_id], embeddings=[embedding], documents=[card_text],
                              metadatas=[clean_metadata(metadata)])

    def delete_document(self, doc_id: str) -> int:
        n = len(self.chunks.get(where={"doc_id": doc_id}, include=[])["ids"])
        self.chunks.delete(where={"doc_id": doc_id})
        self.documents.delete(ids=[doc_id])
        return n

    def reset(self) -> None:
        """Drop and recreate both collections for the current model."""
        for col in (self.chunks, self.documents):
            name, meta = col.name, col.metadata
            self.client.delete_collection(name)
            new = self.client.get_or_create_collection(
                name, embedding_function=None, configuration={"hnsw": {"space": self.distance}}, metadata=meta)
            if col is self.chunks:
                self.chunks = new
            else:
                self.documents = new

    # ---------- reads ----------
    @staticmethod
    def where(doc_ids: Optional[list[str]] = None, document_types: Optional[list[str]] = None,
              category_group: Optional[str] = None, page: Optional[int] = None) -> Optional[dict]:
        conds = []
        if doc_ids:
            conds.append({"doc_id": {"$in": list(doc_ids)}})
        if document_types:
            conds.append({"document_type": {"$in": list(document_types)}})
        if category_group:
            conds.append({"category_group": category_group})
        if page is not None:
            conds += [{"page_start": {"$lte": page}}, {"page_end": {"$gte": page}}]
        if not conds:
            return None
        return conds[0] if len(conds) == 1 else {"$and": conds}

    def _query(self, col, embedding: list[float], k: int, where: Optional[dict]) -> list[SearchHit]:
        n = col.count()
        if n == 0:
            return []
        r = col.query(query_embeddings=[embedding], n_results=min(k, n), where=where,
                      include=["documents", "metadatas", "distances"])
        return [SearchHit(i, t or "", m or {}, d, self.score(d))
                for i, t, m, d in zip(r["ids"][0], r["documents"][0], r["metadatas"][0], r["distances"][0])]

    def search_chunks(self, embedding: list[float], k: int, where: Optional[dict] = None) -> list[SearchHit]:
        return self._query(self.chunks, embedding, k, where)

    def search_documents(self, embedding: list[float], k: int, where: Optional[dict] = None) -> list[SearchHit]:
        return self._query(self.documents, embedding, k, where)

    def get_document_chunks(self, doc_id: str, include_embeddings: bool = False) -> dict:
        inc = ["documents", "metadatas"] + (["embeddings"] if include_embeddings else [])
        return self.chunks.get(where={"doc_id": doc_id}, include=inc)

    def get_document_entry(self, doc_id: str) -> Optional[dict]:
        r = self.documents.get(ids=[doc_id], include=["metadatas", "documents"])
        return {"metadata": r["metadatas"][0], "card": r["documents"][0]} if r["ids"] else None

    def list_documents(self) -> list[dict]:
        r = self.documents.get(include=["metadatas"])
        return [m for m in r["metadatas"]]

    def stats(self) -> dict:
        size = sum(f.stat().st_size for f in self.path.rglob("*") if f.is_file())
        return {
            "path": str(self.path), "size_bytes": size, "distance": self.distance,
            "embedding_fingerprint": self.fingerprint,
            "chunk_collection": self.chunks.name, "chunk_count": self.chunks.count(),
            "document_collection": self.documents.name, "document_count": self.documents.count(),
            "all_collections": sorted(c.name for c in self.client.list_collections()),
        }
