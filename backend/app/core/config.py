from functools import lru_cache

from pydantic import AnyHttpUrl, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://kortex:kortex@127.0.0.1:5433/kortex"
    jwt_secret: SecretStr = SecretStr("")
    erp_fernet_key: SecretStr = SecretStr("")
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = "gpt-4.1-mini"
    demo_enabled: bool = False
    n8n_webhook_alerts_url: AnyHttpUrl | None = None
    n8n_webhook_alerts_secret: SecretStr = SecretStr("")
    n8n_internal_api_key: SecretStr = SecretStr("")
    kortex_dashboard_url: AnyHttpUrl | None = None

    @field_validator("n8n_webhook_alerts_url", "kortex_dashboard_url", mode="before")
    @classmethod
    def empty_url(cls, value):
        return value or None


@lru_cache
def settings() -> Settings:
    return Settings()
