"""Embedding and Indexing Agent (AG-3.1, the indexing half of the AG-3 retrieval stage).

chunks (from AG-1.1) -> Sentence Transformers embeddings -> ChromaDB (persistent files)
  * chunk collection:    embedding + chunk text + doc id, page refs, section, type, ...
  * document collection: embedding of a short document card + document metadata
Re-indexing a document replaces its previous vectors (no stale chunks are left behind).
"""
from __future__ import annotations

from datetime import datetime, timezone

from backend.vectorstore.chroma_store import ChromaVectorStore
from backend.vectorstore.embeddings import EmbeddingProvider
from backend.nlp.clinical_terms import expand_query
from .contracts import BaseAgent, DocumentState

CARD_CHARS = 1000


def document_card(state: DocumentState) -> str:
    """Short text that represents the whole document in the document collection."""
    m = state.metadata
    head = f"{m.get('file_name', state.doc_id)} | {state.document_type} | {state.classification.get('category_group', '')}"
    return f"{head}\n{state.raw_text[:CARD_CHARS]}"


class EmbeddingIndexingAgent(BaseAgent):
    agent_id = "AG-3.1"
    name = "Embedding and Indexing Agent"

    def __init__(self, embedder: EmbeddingProvider, store: ChromaVectorStore):
        self.embedder = embedder
        self.store = store

    def chunk_metadata(self, state: DocumentState, c, indexed_at: str) -> dict:
        m = state.metadata
        return {
            "doc_id": state.doc_id, "chunk_index": c.chunk_index,
            "page_start": c.page_start, "page_end": c.page_end,
            "char_start": c.char_start, "char_end": c.char_end,
            "section": c.section, "document_type": state.document_type,
            "category_group": state.classification.get("category_group"),
            "file_name": m.get("file_name"), "source_checksum": m.get("checksum"),
            "n_chars": c.n_chars, "n_words": c.n_words,
            "embedding_model": self.embedder.model_name, "indexed_at": indexed_at,
        }

    def run(self, state: DocumentState) -> DocumentState:
        if not state.chunks:
            raise ValueError("Document has no chunks to index")
        now = datetime.now(timezone.utc).isoformat()
        texts = [c.text for c in state.chunks]
        # embed with abbreviation expansions ("BP 145/73 (blood pressure)") so questions in either form
        # match; the stored chunk text stays exactly as in the document                     [D-04]
        vectors = self.embedder.embed_documents([expand_query(t) for t in texts])

        self.store.delete_document(state.doc_id)              # replace, never append duplicates
        self.store.upsert_chunks([c.chunk_id for c in state.chunks], vectors, texts,
                                 [self.chunk_metadata(state, c, now) for c in state.chunks])
        m = state.metadata
        self.store.upsert_document(state.doc_id, self.embedder.embed_documents([document_card(state)])[0],
                                   document_card(state), {
            "doc_id": state.doc_id, "file_name": m.get("file_name"), "document_type": state.document_type,
            "category_group": state.classification.get("category_group"),
            "type_confidence": state.type_confidence, "num_pages": len(state.pages),
            "num_chunks": len(state.chunks), "source_checksum": m.get("checksum"),
            "extraction_method": m.get("extraction_method"), "uploaded_at": m.get("uploaded_at"),
            "embedding_model": self.embedder.model_name, "indexed_at": now})

        tokens = self.embedder.count_tokens(texts)
        over = sum(t > self.embedder.max_tokens for t in tokens) if tokens and self.embedder.max_tokens else 0
        state.metadata["index"] = {
            "embedding_model": self.embedder.model_name, "provider": self.embedder.provider,
            "dim": self.embedder.dim, "collection": self.store.chunks.name, "vectors": len(vectors),
            "chunks_over_model_limit": over, "indexed_at": now,
        }
        return state
