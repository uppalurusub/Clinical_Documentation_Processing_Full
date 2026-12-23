"""Embedding providers.

SentenceTransformerEmbedder  - any Sentence Transformers model: a Hugging Face id (downloaded once
                               into models/embeddings/) or a local model folder.
HashingEmbedder              - offline fallback with no download: hashed word 1-2 grams.
                               Lexical, not semantic - for tests and machines without a model.
build_embedder()             - picks the provider from settings and falls back if loading fails.
"""
from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod
from typing import Optional

import numpy as np

from backend.core.settings import Settings

log = logging.getLogger("vectorstore.embeddings")


class EmbeddingProvider(ABC):
    provider: str = "base"
    model_name: str = ""
    dim: int = 0
    max_tokens: Optional[int] = None
    query_prefix: str = ""
    document_prefix: str = ""

    @property
    def fingerprint(self) -> str:
        """Identifies the vector space: vectors from different fingerprints must not be mixed."""
        return f"{self.provider}:{self.model_name}:{self.dim}"

    @abstractmethod
    def _encode(self, texts: list[str]) -> np.ndarray: ...

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return self._encode([self.document_prefix + t for t in texts]).astype(np.float32).tolist()

    def embed_query(self, text: str) -> list[float]:
        return self._encode([self.query_prefix + text]).astype(np.float32)[0].tolist()

    def count_tokens(self, texts: list[str]) -> Optional[list[int]]:
        return None

    def describe(self) -> dict:
        return {"provider": self.provider, "model": self.model_name, "dim": self.dim,
                "max_tokens": self.max_tokens, "query_prefix": self.query_prefix,
                "document_prefix": self.document_prefix, "fingerprint": self.fingerprint}


class SentenceTransformerEmbedder(EmbeddingProvider):
    provider = "sentence_transformers"

    def __init__(self, model_name: str, device: str = "cpu", batch_size: int = 32, normalize: bool = True,
                 cache_dir: Optional[str] = None, query_prefix: str = "", document_prefix: str = ""):
        from sentence_transformers import SentenceTransformer      # heavy import, only when used
        self.model = SentenceTransformer(model_name, device=device,
                                         cache_folder=str(cache_dir) if cache_dir else None)
        self.model_name = model_name
        self.batch_size = batch_size
        self.normalize = normalize
        self.query_prefix, self.document_prefix = query_prefix, document_prefix
        get_dim = getattr(self.model, "get_embedding_dimension", None) or \
            self.model.get_sentence_embedding_dimension
        self.dim = int(get_dim())
        msl = getattr(self.model, "max_seq_length", None)
        self.max_tokens = int(msl) if msl and msl != float("inf") else None

    def _encode(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self.model.encode(texts, batch_size=self.batch_size, show_progress_bar=False,
                                            normalize_embeddings=self.normalize, convert_to_numpy=True))

    def count_tokens(self, texts: list[str]) -> Optional[list[int]]:
        tok = getattr(self.model, "tokenizer", None)
        try:
            if callable(tok):                                   # Hugging Face tokenizer
                return [len(ids) for ids in tok(texts, add_special_tokens=True)["input_ids"]]
            return [len(e.ids) for e in tok.encode_batch(texts)]  # tokenizers.Tokenizer
        except Exception:
            return None


class HashingEmbedder(EmbeddingProvider):
    provider = "hashing"

    def __init__(self, dim: int = 1024):
        from sklearn.feature_extraction.text import HashingVectorizer
        self.dim = dim
        self.model_name = f"hashing-v2-{dim}"        # v2: stop words removed (new vector space -> new collection)
        self.vec = HashingVectorizer(n_features=dim, ngram_range=(1, 2), alternate_sign=False,
                                     norm=None, lowercase=True, stop_words="english",
                                     token_pattern=r"(?u)\b[a-zA-Z0-9][a-zA-Z0-9.]*\b")

    def _encode(self, texts: list[str]) -> np.ndarray:
        X = self.vec.transform([re.sub(r"\s+", " ", t) for t in texts])
        X.data = 1.0 + np.log(X.data)                              # sublinear term frequency
        dense = X.toarray()
        norms = np.linalg.norm(dense, axis=1, keepdims=True)
        return dense / np.where(norms == 0, 1.0, norms)


def build_embedder(settings: Settings, model: Optional[str] = None, provider: Optional[str] = None,
                   query_prefix: Optional[str] = None, document_prefix: Optional[str] = None) -> EmbeddingProvider:
    provider = provider or settings.embedding_provider
    model = model or settings.embedding_model
    if provider == "hashing" or model == "hashing":
        return HashingEmbedder(settings.hashing_dim)
    try:
        emb = SentenceTransformerEmbedder(
            model, settings.embedding_device, settings.embedding_batch_size, settings.embedding_normalize,
            settings.embedding_cache_dir,
            settings.embedding_query_prefix if query_prefix is None else query_prefix,
            settings.embedding_document_prefix if document_prefix is None else document_prefix)
        log.info("Loaded embedding model %s (dim %d)", model, emb.dim)
        return emb
    except Exception as exc:
        if not settings.embedding_fallback:
            raise
        log.warning("Could not load embedding model '%s' (%s). Falling back to the offline hashing "
                    "embedder - search will be lexical, not semantic.", model, str(exc).splitlines()[0][:200])
        emb = HashingEmbedder(settings.hashing_dim)
        emb.load_error = f"{model}: {str(exc).splitlines()[0][:300]}"
        return emb
