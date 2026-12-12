from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "OfferPilot"
    secret_key: str = "dev-secret-change-me"
    access_token_expire_minutes: int = 60 * 24 * 7
    postgres_uri: str = "postgresql+psycopg://postgres:postgres@localhost:5432/offerpilot"
    redis_url: str = "redis://localhost:6379/0"
    chroma_dir: str = str(Path(__file__).resolve().parents[3] / "data" / "chroma")
    raw_dir: str = str(Path(__file__).resolve().parents[3] / "data" / "raw")
    openai_api_key: str = ""
    openai_base_url: str = ""
    llm_model: str = "gpt-4o-mini"
    tool_timeout_sec: int = 20
    circuit_fail_threshold: int = 5
    circuit_window_sec: int = 60
    circuit_open_sec: int = 30
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def llm_enabled(self) -> bool:
        return bool(self.openai_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
