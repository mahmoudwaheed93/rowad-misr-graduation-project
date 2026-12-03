from __future__ import annotations

from functools import lru_cache
from typing import Any

from langchain_core.embeddings import Embeddings

from app.core.config import settings

try:
    from sentence_transformers import SentenceTransformer
except ImportError:  # pragma: no cover
    SentenceTransformer = None  # type: ignore[assignment]

try:
    from langchain_huggingface import HuggingFaceEmbeddings
except ImportError:  # pragma: no cover
    HuggingFaceEmbeddings = None  # type: ignore[assignment]

EMBEDDING_DIMENSION = settings.EMBEDDING_DIM


class E5Embeddings(Embeddings):
    """LangChain Embeddings wrapper for E5 models using 'passage:' and 'query:' prefixes."""

    def __init__(
        self,
        model_name: str | None = None,
        device: str | None = None,
        local_files_only: bool | None = None,
    ) -> None:
        if SentenceTransformer is None:
            raise ImportError("sentence-transformers is required to load E5Embeddings")

        self.model_name = model_name or settings.EMBEDDING_MODEL
        self.device = device or settings.EMBEDDING_DEVICE
        self.local_files_only = (
            settings.EMBEDDING_LOCAL_ONLY if local_files_only is None else local_files_only
        )

        kwargs: dict[str, Any] = {"device": self.device}
        if self.local_files_only:
            kwargs["local_files_only"] = True
        try:
            self._model = SentenceTransformer(self.model_name, **kwargs)
        except TypeError:
            kwargs.pop("local_files_only", None)
            self._model = SentenceTransformer(self.model_name, **kwargs)

    @staticmethod
    def _to_float_list(vector: Any) -> list[float]:
        raw = vector.tolist() if hasattr(vector, "tolist") else list(vector)
        if raw and isinstance(raw[0], (list, tuple)):
            raw = raw[0]
        return [float(x) for x in raw]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed document passages with E5 'passage: ' prefix and L2 normalization."""
        if not texts:
            return []
        prefixed = [text if text.startswith("passage: ") else f"passage: {text}" for text in texts]
        vectors = self._model.encode(prefixed, normalize_embeddings=True)
        raw = vectors.tolist() if hasattr(vectors, "tolist") else vectors
        return [[float(x) for x in row] for row in raw]

    def embed_query(self, text: str) -> list[float]:
        """Embed a search query with E5 'query: ' prefix and L2 normalization."""
        prefixed = text if text.startswith("query: ") else f"query: {text}"
        vector = self._model.encode(prefixed, normalize_embeddings=True)
        return self._to_float_list(vector)


@lru_cache(maxsize=1)
def get_embedding_model() -> Embeddings:
    """Return the cached dense embedding model configured in settings."""
    if "e5" in settings.EMBEDDING_MODEL.lower():
        return E5Embeddings(
            model_name=settings.EMBEDDING_MODEL,
            device=settings.EMBEDDING_DEVICE,
            local_files_only=settings.EMBEDDING_LOCAL_ONLY,
        )

    if HuggingFaceEmbeddings is None:
        raise ImportError("langchain-huggingface is required for non-E5 embedding models")

    model_kwargs: dict[str, Any] = {"device": settings.EMBEDDING_DEVICE}
    if settings.EMBEDDING_LOCAL_ONLY:
        model_kwargs["local_files_only"] = True

    return HuggingFaceEmbeddings(
        model_name=settings.EMBEDDING_MODEL,
        model_kwargs=model_kwargs,
        encode_kwargs={"normalize_embeddings": True},
    )
