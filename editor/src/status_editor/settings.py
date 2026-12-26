from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    editor_password: SecretStr = Field(min_length=12)
    editor_url: str = Field(pattern=r"^https?://[^/]+/?$")
    public_dir: Path = Path("/config/public")
    private_dir: Path = Path("/config/private")
    backup_dir: Path = Path("/backups")
    gatus_binary: str = "/usr/local/bin/gatus"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
