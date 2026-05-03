from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    telegram_bot_token: str = Field(
        default="put_your_telegram_bot_token_here",
        alias="TELEGRAM_BOT_TOKEN",
    )
    database_url: str = Field(
        default="sqlite+aiosqlite:///./bot.db",
        alias="DATABASE_URL",
    )
    ati_poll_interval_seconds: int = Field(
        default=60,
        alias="ATI_POLL_INTERVAL_SECONDS",
    )
    use_mock_ati_client: bool = Field(
        default=True,
        alias="USE_MOCK_ATI_CLIENT",
    )
    ati_credentials_secret: str | None = Field(
        default=None,
        alias="ATI_CREDENTIALS_SECRET",
    )
    ati_browser_headless: bool = Field(
        default=True,
        alias="ATI_BROWSER_HEADLESS",
    )
    ati_browser_timeout_seconds: int = Field(
        default=60,
        alias="ATI_BROWSER_TIMEOUT_SECONDS",
    )
    ati_browser_state_dir: str = Field(
        default=".ati_browser_state",
        alias="ATI_BROWSER_STATE_DIR",
    )
    ati_loads_url: str = Field(
        default="https://loads.ati.su/",
        alias="ATI_LOADS_URL",
    )
    ati_login_url: str = Field(
        default="https://id.ati.su/login/",
        alias="ATI_LOGIN_URL",
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
