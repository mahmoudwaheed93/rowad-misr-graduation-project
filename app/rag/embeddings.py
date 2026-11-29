import os
from functools import lru_cache
from langchain_huggingface import HuggingFaceEmbeddings
from app.core.config import settings

# Point directly to local HF cache if not already set globally
os.environ.setdefault("HF_HOME", r"D:\LLMCache\hub")

DEFAULT_EMBEDDING_MODEL = settings.EMBEDDING_MODEL or "intfloat/multilingual-e5-small"
EMBEDDING_DIMENSION = 384


@lru_cache(maxsize=2)
def get_embedding_model(
    model_name: str = DEFAULT_EMBEDDING_MODEL,
    device: str = settings.EMBEDDING_DEVICE or "cpu",
) -> HuggingFaceEmbeddings:
    try:
        return HuggingFaceEmbeddings(
            model_name=model_name,
            model_kwargs={
                "device": device,
                "local_files_only": True,
            },
            encode_kwargs={"normalize_embeddings": True},
        )
    except Exception:
        return HuggingFaceEmbeddings(
            model_name=model_name,
            model_kwargs={"device": device},
            encode_kwargs={"normalize_embeddings": True},
        )
