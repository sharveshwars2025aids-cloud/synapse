import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    groq_api_key: str | None = None
    tavily_api_key: str | None = None
    brave_search_api_key: str | None = None
    web_search_enabled: bool = False
    web_search_provider: str = "tavily"
    web_search_max_queries_per_run: int = Field(default=3, ge=0, le=10)
    web_search_max_results: int = Field(default=3, ge=1, le=5)
    web_search_timeout_seconds: float = Field(default=10.0, gt=0.0, le=30.0)
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: list(DEFAULT_CORS_ORIGINS)
    )
    primary_model: str = "openai/gpt-oss-120b"
    fallback_model: str = "openai/gpt-oss-20b"
    daily_token_budget: int = 185_000
    max_rounds: int = 3

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: object) -> list[str]:
        if value is None:
            return list(DEFAULT_CORS_ORIGINS)
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return list(DEFAULT_CORS_ORIGINS)
            if raw.startswith("["):
                parsed = json.loads(raw)
                items = [str(item).strip() for item in parsed]
            else:
                items = [part.strip() for part in raw.split(",") if part.strip()]
        elif isinstance(value, (list, tuple, set)):
            items = [str(item).strip() for item in value if str(item).strip()]
        else:
            raise ValueError("CORS_ORIGINS must be a list or comma-separated string.")

        cleaned = [item.rstrip("/") for item in items if item]
        if "*" in cleaned:
            raise ValueError("Wildcard '*' is not allowed in CORS_ORIGINS.")
        return cleaned or list(DEFAULT_CORS_ORIGINS)


@lru_cache
def get_settings() -> Settings:
    return Settings()