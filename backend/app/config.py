"""Runtime configuration. Everything is environment-driven; see .env.example."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://callintel:callintel@127.0.0.1:15432/callintel"
    redis_url: str = "redis://127.0.0.1:16379/0"

    # Analysis engine: "auto" uses the LLM when LLM_BASE_URL + LLM_MODEL are set,
    # otherwise the deterministic heuristic analyzer.
    analyzer: str = "auto"
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    llm_timeout_s: float = 30.0

    # ASR backend for audio uploads: "none" (audio fails with asr_unavailable)
    # or "whisper" (faster-whisper, see requirements-asr.txt).
    asr_backend: str = "none"
    whisper_model: str = "tiny"

    data_dir: str = "/data"
    max_transcript_chars: int = 24000
    event_page_max: int = 500
    cors_origins: str = "*"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
