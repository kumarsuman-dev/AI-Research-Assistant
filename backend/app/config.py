from functools import lru_cache
import json
import os
from pathlib import Path
from typing import Annotated, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _normalize_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://") and "+psycopg" not in url:
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    app_name: str = "AI Research & Task Assistant"
    app_version: str = "1.0.0"
    environment: Literal["development", "staging", "production", "test"] = "development"
    debug: bool = False

    # LLM Configuration
    llm_provider: Literal["gemini", "openai", "auto"] = "auto"
    google_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.2
    llm_timeout_seconds: float = 12.0

    # Agent Execution Limits
    max_retries: int = 2
    max_research_iterations: int = 3
    tool_timeout_seconds: float = 15.0

    # Database
    database_url: str = "sqlite:///./assistant.db"

    # File Storage
    upload_dir: Path = Path("./uploads")

    # CORS
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "https://kumarsuman-ai-research.vercel.app",
    ]
    cors_origin_regex: str | None = r"https://[a-zA-Z0-9-]+\.vercel\.app"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: object) -> list[str]:
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                return [str(item).strip().rstrip("/") for item in parsed if str(item).strip()]
            return [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
        if isinstance(value, (list, tuple, set)):
            return [str(item).strip().rstrip("/") for item in value if str(item).strip()]
        return list(value)  # type: ignore[arg-type]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    settings = Settings()

    # Support Vercel Postgres / Neon env var fallback and writable /tmp paths on Vercel
    postgres_env = os.environ.get("POSTGRES_URL") or os.environ.get("POSTGRES_PRISMA_URL")
    if settings.database_url == "sqlite:///./assistant.db" and postgres_env:
        settings.database_url = postgres_env

    if os.environ.get("VERCEL"):
        if settings.database_url == "sqlite:///./assistant.db":
            settings.database_url = "sqlite:////tmp/assistant.db"
        if settings.upload_dir == Path("./uploads"):
            settings.upload_dir = Path("/tmp/uploads")

    settings.database_url = _normalize_database_url(settings.database_url)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    return settings
