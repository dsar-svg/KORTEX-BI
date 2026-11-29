from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://kortex:kortex@127.0.0.1:5433/kortex"
    jwt_secret: SecretStr = SecretStr("")
    erp_fernet_key: SecretStr = SecretStr("")
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = "gpt-4.1-mini"
    demo_enabled: bool = False


@lru_cache
def settings() -> Settings:
    return Settings()
