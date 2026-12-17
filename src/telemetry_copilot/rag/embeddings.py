"""Text embedders. All produce L2-normalised vectors.

hashing    - 384-d. No download, no ML: hashed bag of words and word pairs. A lexical
             baseline, and what the tests and CI use.
wordllama  - 256-d static word embeddings distilled from an LLM's token embeddings.
             Ships inside the pip package (~19 MB), no PyTorch, runs anywhere.
minilm     - 384-d sentence-transformers/all-MiniLM-L6-v2 (PyTorch, ~90 MB download).
bge-small  - 384-d BAAI/bge-small-en-v1.5 (PyTorch, ~130 MB download). Queries get the
             instruction prefix the model was trained with.

The neural models need `pip install -e ".[rag]"`; minilm and bge-small download from
Hugging Face on first use.
"""

from __future__ import annotations

import hashlib
import math
import re
from pathlib import Path
from typing import Protocol

import numpy as np


class Embedder(Protocol):
    name: str
    dim: int

    def embed_documents(self, texts: list[str]) -> np.ndarray: ...
    def embed_query(self, text: str) -> np.ndarray: ...


_STOP = frozenset(
    "a an and are as at be by can do does for from has have how i if in into is it its "
    "me my not of on or our should so that the their them then there these this to was "
    "we what when where which while who why will with you your".split()
)
_TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def _stem(tok: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if len(tok) > len(suffix) + 3 and tok.endswith(suffix):
            return tok[: -len(suffix)]
    return tok


def tokenize(text: str) -> list[str]:
    return [_stem(t) for t in _TOKEN.findall(text.lower()) if t not in _STOP]


class HashingEmbedder:
    name = "hashing"
    dim = 384

    def _vec(self, text: str) -> np.ndarray:
        toks = tokenize(text)
        feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:], strict=False)]
        counts: dict[str, int] = {}
        for f in feats:
            counts[f] = counts.get(f, 0) + 1
        v = np.zeros(self.dim, dtype=np.float32)
        for f, c in counts.items():
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "big")
            v[h % self.dim] += (1.0 if (h >> 63) & 1 else -1.0) * (1.0 + math.log(c))
        n = np.linalg.norm(v)
        return v / n if n else v

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return np.stack([self._vec(t) for t in texts]) if texts else np.zeros((0, self.dim))

    def embed_query(self, text: str) -> np.ndarray:
        return self._vec(text)


class WordLlamaEmbedder:
    name = "wordllama"
    dim = 256

    def __init__(self) -> None:
        self._model = None

    @property
    def model(self):
        if self._model is None:
            try:
                import wordllama
                from wordllama import WordLlama
            except ImportError as exc:  # pragma: no cover - depends on optional extra
                raise RuntimeError('embedder "wordllama" needs: pip install -e ".[rag]"') from exc
            # The weights and tokenizer ship inside the package, but wordllama 0.4 looks for
            # the tokenizer in "<pkg>/tokenizer/" while the file lives in "<pkg>/tokenizers/"
            # and then tries Hugging Face. Pointing cache_dir at the package folder makes it
            # find both files locally (see AI_USAGE.md).
            pkg = Path(wordllama.__file__).parent
            self._model = WordLlama.load(dim=self.dim, cache_dir=pkg, disable_download=True)
        return self._model

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return np.asarray(self.model.embed(texts, norm=True), dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed_documents([text])[0]


class SentenceTransformerEmbedder:
    dim = 384

    def __init__(self, name: str, model_id: str, query_prefix: str = "") -> None:
        self.name = name
        self.model_id = model_id
        self.query_prefix = query_prefix
        self._model = None

    @property
    def model(self):
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:  # pragma: no cover - depends on optional extra
                raise RuntimeError(
                    f"embedder {self.name!r} needs: pip install -e \".[rag]\""
                ) from exc
            self._model = SentenceTransformer(self.model_id, device="cpu")
        return self._model

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self.model.encode(texts, normalize_embeddings=True, batch_size=32))

    def embed_query(self, text: str) -> np.ndarray:
        return np.asarray(
            self.model.encode([self.query_prefix + text], normalize_embeddings=True)[0]
        )


_FACTORIES = {
    "hashing": HashingEmbedder,
    "wordllama": WordLlamaEmbedder,
    "minilm": lambda: SentenceTransformerEmbedder(
        "minilm", "sentence-transformers/all-MiniLM-L6-v2"),
    "bge-small": lambda: SentenceTransformerEmbedder(
        "bge-small", "BAAI/bge-small-en-v1.5",
        query_prefix="Represent this sentence for searching relevant passages: "),
}
EMBEDDERS = tuple(_FACTORIES)
_cache: dict[str, Embedder] = {}


def get_embedder(name: str) -> Embedder:
    """Return a shared embedder instance (models are slow to load, so load once)."""
    if name not in _FACTORIES:
        raise ValueError(f"unknown embedder {name!r}; choose from {list(_FACTORIES)}")
    if name not in _cache:
        _cache[name] = _FACTORIES[name]()
    return _cache[name]


def to_pgvector(v: np.ndarray) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"
