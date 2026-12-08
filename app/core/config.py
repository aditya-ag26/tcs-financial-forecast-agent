"""Application settings, loaded from environment variables / .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # --- Service -----------------------------------------------------------
    app_name: str = "TCS Financial Forecasting Agent"
    log_level: str = "INFO"

    # --- LLM -----------------------------------------------------------------
    # Any provider supported by langchain's `init_chat_model`
    # (openai, google_genai, anthropic, groq, ...). The matching
    # langchain-<provider> package and API key env var must be present.
    llm_provider: str = "openai"
    llm_model: str = "gpt-4.1-mini"
    llm_temperature: float = 0.1
    llm_timeout_s: int = 120
    llm_max_retries: int = 3
    agent_recursion_limit: int = 30
    agent_max_attempts: int = 2

    # --- Embeddings / RAG ------------------------------------------------------
    embedding_model: str = "BAAI/bge-small-en-v1.5"  # local, via fastembed
    chunk_size: int = 1200
    chunk_overlap: int = 150
    rag_k_per_quarter: int = 4

    # --- Data sources -----------------------------------------------------------
    company_name: str = "Tata Consultancy Services"
    screener_url: str = "https://www.screener.in/company/TCS/consolidated/"
    market_symbol: str = "TCS.NS"
    data_dir: Path = PROJECT_ROOT / "data"
    http_timeout_s: int = 45

    # --- Database ----------------------------------------------------------------
    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306
    mysql_user: str = "tcs_agent"
    mysql_password: str = "tcs_agent_pw"
    mysql_database: str = "tcs_forecast"
    # Full SQLAlchemy URL override (used by tests, e.g. sqlite:///:memory:)
    database_url: str | None = Field(default=None)

    @property
    def sqlalchemy_url(self) -> str:
        if self.database_url:
            return self.database_url
        return (
            f"mysql+pymysql://{self.mysql_user}:{self.mysql_password}"
            f"@{self.mysql_host}:{self.mysql_port}/{self.mysql_database}?charset=utf8mb4"
        )

    # Derived paths
    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def manual_dir(self) -> Path:
        return self.data_dir / "raw" / "manual"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def index_dir(self) -> Path:
        return self.data_dir / "index"

    @property
    def manifest_path(self) -> Path:
        return self.data_dir / "manifest.json"


@lru_cache
def get_settings() -> Settings:
    return Settings()
