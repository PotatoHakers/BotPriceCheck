from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bot_token: str | None = None
    database_url: str = (
        "sqlite+aiosqlite:///./tracker.db"
    )
    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    browser_headless: bool = True
    browser_binary: str | None = Field(
        default=None,
        validation_alias=AliasChoices("CHROME_BINARY", "BROWSER_BINARY"),
    )
    browser_page_load_timeout: int = 25
    browser_min_request_interval: float = 5.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
