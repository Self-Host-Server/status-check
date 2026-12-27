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
        ("oidc_issuer", str),  # empty: only the password works
        ("oidc_client_id", str),
        ("oidc_client_secret", SecretStr),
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
    authentik, client_id, client_secret = (env.get(name, "") for name in ("AUTHENTIK_URL", "OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET"))
    if any((authentik, client_id, client_secret)) and not all((authentik, client_id, client_secret)):
        raise ValueError("Set all of AUTHENTIK_URL, OIDC_CLIENT_ID and OIDC_CLIENT_SECRET, or none of them")
    slug = env.get("AUTHENTIK_SLUG") or "status"
    return Settings(
        editor_password=SecretStr(password),
        editor_url=url,
        oidc_issuer=f"{authentik.rstrip('/')}/application/o/{slug}/" if authentik else "",
        oidc_client_id=client_id,
        oidc_client_secret=SecretStr(client_secret),
        public_dir=Path(env.get("PUBLIC_DIR", "/config/public")),
        private_dir=Path(env.get("PRIVATE_DIR", "/config/private")),
        backup_dir=Path(env.get("BACKUP_DIR", "/backups")),
        gatus_binary=env.get("GATUS_BINARY", "/usr/local/bin/gatus"),
    )


@lru_cache
def get_settings() -> Settings:
    return read_settings(os.environ)
