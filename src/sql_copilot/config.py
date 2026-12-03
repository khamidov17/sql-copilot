from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Owner URL: migrations and seed. RO URL: everything the agent executes.
    database_url: str = "postgresql://postgres:postgres@localhost:5433/sql_copilot"
    database_url_ro: str = "postgresql://copilot_ro:copilot_ro@localhost:5433/sql_copilot"

    llm_provider: str = "anthropic"  # anthropic | openai | google | claude_cli | fake
    llm_model: str = ""
    llm_cache: bool = False
    llm_replay: bool = False  # serve only from evals/cache (no network, no CLI)

    approval_cost: float = 50000.0
    max_repairs: int = 2
    row_limit: int = 500
    cost_cap_usd: float = 1.0

    langsmith_tracing: bool = False

    @property
    def model_name(self) -> str:
        if self.llm_model:
            return self.llm_model
        return {
            "anthropic": "claude-haiku-4-5",
            "openai": "gpt-4o-mini",
            "google": "gemini-2.0-flash",
            "claude_cli": "haiku",
        }.get(self.llm_provider, "fake")


@lru_cache
def get_settings() -> Settings:
    return Settings()
