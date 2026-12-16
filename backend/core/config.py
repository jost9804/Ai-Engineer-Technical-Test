from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    database_url: str = "postgresql+psycopg://app:app@localhost:5433/app"
    agent_database_url: str = "postgresql+psycopg://agent_ro:agent_ro@localhost:5433/app"
    agent_db_password: str = "agent_ro"

    llm_provider: str = "anthropic"
    anthropic_api_key: str = ""
    aws_region: str = "us-east-1"

    staff_refund_limit: float = 50.0
    max_refunds_per_year: int = 2


@lru_cache
def get_settings() -> Settings:
    return Settings()
