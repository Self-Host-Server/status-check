import os, re
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from pydantic import SecretStr

Settings = NamedTuple(
    "Settings",
    [
        ("editor_password", SecretStr),
        ("editor_url", str),
        ("public_dir", Path),
        ("private_dir", Path),
        ("backup_dir", Path),
        ("gatus_binary", str),
    ],
)


def read_settings(env: Mapping[str, str]) -> Settings:
    password, url = env.get("EDITOR_PASSWORD", ""), env.get("EDITOR_URL", "")
    if len(password) < 12:
        raise ValueError("EDITOR_PASSWORD must be at least 12 characters")
    if not re.fullmatch(r"https?://[^/]+/?", url):
        raise ValueError("EDITOR_URL must be an address like https://status-edit.example.com")
    return Settings(
        editor_password=SecretStr(password),
        editor_url=url,
        public_dir=Path(env.get("PUBLIC_DIR", "/config/public")),
        private_dir=Path(env.get("PRIVATE_DIR", "/config/private")),
        backup_dir=Path(env.get("BACKUP_DIR", "/backups")),
        gatus_binary=env.get("GATUS_BINARY", "/usr/local/bin/gatus"),
    )


@lru_cache
def get_settings() -> Settings:
    return read_settings(os.environ)
