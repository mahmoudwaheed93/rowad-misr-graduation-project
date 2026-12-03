from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env file."""

    PROJECT_NAME: str = "Aqar-AI"
    VERSION: str = "1.0.0"
    ENV: str = "dev"
    LOG_LEVEL: str = "INFO"

    ALLOWED_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:8000,http://localhost:8000"

    # Relational Database & Cache
    DATABASE_URL: str = "postgresql+psycopg://aqar@localhost:5432/aqar"
    REDIS_URL: str = "redis://localhost:6379/0"

    # Vector Store & Embeddings
    QDRANT_URL: str | None = None
    QDRANT_LOCAL_PATH: str = "./qdrant_storage"
    QDRANT_COLLECTION: str = "egypt_real_estate"
    EMBEDDING_MODEL: str = "intfloat/multilingual-e5-small"
    EMBEDDING_DIM: int = 384
    EMBEDDING_DEVICE: str = "cpu"
    EMBEDDING_LOCAL_ONLY: bool = False
    RERANK_ENABLED: bool = False
    RERANK_MODEL: str = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"

    # LLM Provider
    LLM_BASE_URL: str = "https://openrouter.ai/api/v1"
    LLM_API_KEY: str = ""
    LLM_MODEL: str = "meta-llama/llama-3.3-70b-instruct"

    # Ingestion & Data Pipeline
    RAW_CSV_PATH: str = "../data/raw/properties.csv"
    PROCESSED_JSON_PATH: str = "../data/processed/property_documents.json"
    DEFAULT_SOURCE: str = "Property Finder"
    MIN_PRICE_EGP: float = 50000.0

    # Security & Rate Limiting
    JWT_SECRET: str = "dev-only-change-me"
    JWT_EXPIRE_MIN: int = 1440
    RATE_LIMIT_CHAT_PER_MIN: int = 30
    RATE_LIMIT_AUTH_PER_MIN: int = 20
    RATE_LIMIT_INTEREST_PER_MIN: int = 10
    CACHE_TTL_SECONDS: int = 300

    # Agent Checkpointer & Observability
    AGENT_MEMORY_DB: str = "./data/agent_memory.db"
    LANGFUSE_PUBLIC_KEY: str = ""
    LANGFUSE_SECRET_KEY: str = ""
    LANGFUSE_HOST: str = "https://cloud.langfuse.com"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def origins(self) -> list[str]:
        """Parse comma-separated ALLOWED_ORIGINS into a clean list of origins."""
        return [origin.strip() for origin in self.ALLOWED_ORIGINS.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application Settings instance."""
    return Settings()


settings = get_settings()
