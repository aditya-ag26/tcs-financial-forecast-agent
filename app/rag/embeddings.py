"""Embedding backends.

Default: FastEmbed (ONNX, runs on CPU, no API key, ~70 MB model downloaded once).
Fallback: a hashing embedder, so the service still works offline or in CI.
It is lexical rather than semantic, and the logs say so when it is used.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re

from langchain_core.embeddings import Embeddings

logger = logging.getLogger(__name__)


class FastEmbedEmbeddings(Embeddings):
    def __init__(self, model_name: str):
        from fastembed import TextEmbedding  # imported lazily: heavy

        self.model_name = model_name
        self._model = TextEmbedding(model_name)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(text))).tolist()


class HashingEmbeddings(Embeddings):
    """Deterministic bag-of-words hashing into a fixed-size, L2-normalised vector."""

    def __init__(self, dim: int = 512):
        self.dim = dim
        self.model_name = f"hashing-{dim}"

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        for tok in re.findall(r"[a-z0-9]+", text.lower()):
            if len(tok) < 3:
                continue
            h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
            v[h % self.dim] += 1.0 if (h >> 8) & 1 else -1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


def build_embeddings(model_name: str) -> Embeddings:
    if model_name.startswith("hashing"):
        return HashingEmbeddings()
    try:
        return FastEmbedEmbeddings(model_name)
    except Exception as exc:
        logger.warning("FastEmbed unavailable (%s). Falling back to lexical hashing embeddings.", exc)
        return HashingEmbeddings()
