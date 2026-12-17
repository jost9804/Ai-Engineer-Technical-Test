from decimal import Decimal
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"), extra="ignore", env_ignore_empty=True
    )

    database_url: str = "postgresql+psycopg://app:app@localhost:5433/app"
    agent_database_url: str = "postgresql+psycopg://agent_ro:agent_ro@localhost:5433/app"
    agent_db_password: str = "agent_ro"

    llm_provider: str = "anthropic"
    anthropic_api_key: str = ""
    aws_region: str = "us-east-1"
    classifier_model: str = "claude-haiku-5-5"
    drafter_model: str = "claude-sonnet-5-5"
    llm_timeout_seconds: float = 20.0
    # Stop calling the model once today's spend reaches this (USD). Empty means no limit.
    llm_daily_budget_usd: Decimal | None = None
    min_confidence: float = 0.7

    # Optional: Jev (TypeSafe AI) as an extra prompt-injection check. Off when the key is empty.
    typesafe_api_key: str = ""
    jev_model: str = "jev-latest"
    jev_timeout_seconds: float = 2.0

    staff_refund_limit: float = 50.0
    max_refunds_per_year: int = 2

    cors_origins: list[str] = ["http://localhost:5173"]
    rate_limit_default: str = "30/minute"
    rate_limit_run: str = "5/minute"
    # Behind Cloudflare and nginx every request comes from the proxy: rate limit by the
    # client address the proxy reports instead. Only turn on behind a trusted proxy.
    trust_proxy_headers: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
