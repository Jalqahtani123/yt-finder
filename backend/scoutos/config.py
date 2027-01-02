"""Environment configuration. Every value has a safe default; nothing is secret in code."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LLMProviderName = Literal["none", "anthropic", "openai", "gemini", "openrouter", "ollama"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore", env_ignore_empty=True)

    # Server
    host: str = "0.0.0.0"
    port: int = 8088
    public_base_url: str = "http://localhost:8088"
    cookie_secure: bool = False
    log_level: str = "INFO"
    data_dir: Path = Path("./data")
    log_file: Path | None = None  # as well as standard error
    desktop: bool = False  # set by the desktop app, never by hand
    encryption_key: str = ""

    # Master switches
    dry_run: bool = True
    seed_demo_data: bool = False
    outreach_enabled: bool = False
    discord_bot_enabled: bool = False
    vision_scoring_enabled: bool = False
    browser_enabled: bool = True
    scheduler_enabled: bool = True

    # YouTube
    youtube_api_key: str = ""
    yt_search_daily_limit: int = Field(100, ge=1)
    yt_general_daily_limit: int = Field(10_000, ge=1)
    cycle_interval_minutes: int = Field(30, ge=1)

    # AI
    llm_provider: LLMProviderName = "none"
    llm_model: str = ""
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    gemini_api_key: str = ""
    openrouter_api_key: str = ""
    ollama_base_url: str = "http://localhost:11434"
    llm_timeout_seconds: float = 120.0

    # Browser
    browser_executable_path: str = ""
    browser_extra_domains: str = ""
    browser_cache_days: int = 30

    # Plugins and the map
    web_contact: str = Field("", max_length=120, pattern=r"^[\w@.:/+-]*$")
    map_tile_url: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    map_attribution: str = ""

    # Operations
    alert_score_threshold: int = 85
    backup_retention_days: int = 14
    import_max_mb: int = Field(2048, ge=10)  # how large a backup may be once it is unpacked
    update_check: bool = True  # asks GitHub for the newest version, at most twice a day
    update_repository: str = Field("", pattern=r"^([\w.-]+/[\w.-]+)?$")  # normally known from the build

    @field_validator("public_base_url")
    @classmethod
    def _strip_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @property
    def database_path(self) -> Path:
        return self.data_dir / "scoutos.db"

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.database_path}"

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def browser_dir(self) -> Path:
        return self.data_dir / "browser"


@lru_cache
def get_settings() -> Settings:
    """The environment first, then .env beside the program, then .env in the data folder, which an import can fill."""
    settings = Settings()
    own = settings.data_dir / ".env"
    return Settings(_env_file=(own, ".env", "../.env")) if own.is_file() else settings
