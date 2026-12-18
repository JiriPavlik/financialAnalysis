"""Text embeddings for document search.

Anthropic does not offer an embeddings model, so this module supports:

* fastembed (default): runs locally on CPU, no API key. Downloads the model
  (BAAI/bge-small-en-v1.5, 384 dimensions, ~70 MB) from Hugging Face on first use.
* voyage: Voyage AI's hosted models, which Anthropic recommends for retrieval.
  Needs VOYAGE_API_KEY. voyage-3.5 returns 1024 dimensions. Because document
  text then leaves your infrastructure, it also needs
  ALLOW_EXTERNAL_EMBEDDINGS=true. Text is masked for personal data first either way.
* hash: a deterministic bag-of-words hash. Only for tests and offline demos;
  it matches words, not meaning.

Choose with EMBEDDING_PROVIDER. Changing provider or model changes the vector
size, so re-run `python -m app.ingest --rebuild` afterwards.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
from functools import lru_cache
from typing import Protocol

PROVIDER = os.environ.get("EMBEDDING_PROVIDER", "fastembed").lower()


class Embedder(Protocol):
    name: str
    dim: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class FastEmbedEmbedder:
    def __init__(self, model: str | None = None):
        from fastembed import TextEmbedding

        self.name = model or os.environ.get("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
        self._model = TextEmbedding(self.name)
        self.dim = len(next(iter(self._model.embed(["dimension probe"]))))

    def embed_documents(self, texts):
        return [v.tolist() for v in self._model.passage_embed(texts)]

    def embed_query(self, text):
        return next(iter(self._model.query_embed(text))).tolist()


class VoyageEmbedder:
    DIMS = {"voyage-3.5": 1024, "voyage-3.5-lite": 1024, "voyage-finance-2": 1024, "voyage-3-large": 1024}

    def __init__(self, model: str | None = None):
        import voyageai

        self.name = model or os.environ.get("EMBEDDING_MODEL", "voyage-3.5")
        self._client = voyageai.Client()  # reads VOYAGE_API_KEY
        self.dim = self.DIMS.get(self.name) or len(self.embed_query("dimension probe"))

    def embed_documents(self, texts):
        out: list[list[float]] = []
        for i in range(0, len(texts), 128):
            out += self._client.embed(texts[i : i + 128], model=self.name, input_type="document").embeddings
        return out

    def embed_query(self, text):
        return self._client.embed([text], model=self.name, input_type="query").embeddings[0]


class HashEmbedder:
    """Feature-hashed bag of words. Deterministic and dependency-free."""

    name = "hash-384"
    dim = 384
    _token = re.compile(r"[a-z0-9]+")

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        for tok in self._token.findall(text.lower()):
            tok = tok[:6]  # crude stemming: 'declined' and 'decline' share a bucket
            h = int(hashlib.md5(tok.encode(), usedforsecurity=False).hexdigest(), 16)
            v[h % self.dim] += 1.0 if (h >> 64) & 1 else -1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_documents(self, texts):
        return [self._vec(t) for t in texts]

    def embed_query(self, text):
        return self._vec(text)


@lru_cache(maxsize=1)
def get_embedder() -> Embedder:
    if PROVIDER == "fastembed":
        return FastEmbedEmbedder()
    if PROVIDER == "voyage":
        if os.environ.get("ALLOW_EXTERNAL_EMBEDDINGS", "").lower() != "true":
            raise RuntimeError(
                "EMBEDDING_PROVIDER=voyage sends document text to an outside service. "
                "Set ALLOW_EXTERNAL_EMBEDDINGS=true to confirm that is allowed for your data."
            )
        return VoyageEmbedder()
    if PROVIDER == "hash":
        return HashEmbedder()
    raise ValueError(f"Unknown EMBEDDING_PROVIDER: {PROVIDER}")
