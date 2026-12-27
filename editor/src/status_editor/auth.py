"""Who may use the editor: anyone Authentik lets in, or whoever has the backup password."""

import secrets, time
from functools import lru_cache
from typing import Annotated

from authlib.integrations.starlette_client import OAuth, StarletteOAuth2App
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from status_editor.settings import Settings, get_settings

SESSION_SECONDS = 8 * 60 * 60

basic = HTTPBasic(realm="Status editor", auto_error=False)
Config = Annotated[Settings, Depends(get_settings)]
Login = Annotated[HTTPBasicCredentials | None, Depends(basic)]


def guard(request: Request, settings: Config, login: Login) -> None:
    if request.session.get("until", 0) < time.time():
        if settings.oidc_issuer and login is None:
            if request.method == "GET":
                raise HTTPException(303, headers={"Location": "/login"})
            # A redirect here would throw away what was typed in the form.
            raise HTTPException(401, "Your login expired. Log in again in another tab, then reload this page to resend the form.")
        require_password(settings, login)
    # Browsers send the saved login even when another site submits the form.
    if request.method != "GET" and request.headers.get("origin") != settings.editor_url.rstrip("/"):
        raise HTTPException(403, "Open the editor at the address set in EDITOR_URL to make changes")


def require_password(settings: Config, login: Login) -> None:
    password = settings.editor_password.get_secret_value().encode()
    user_ok = login is not None and secrets.compare_digest(login.username.encode(), b"admin")
    password_ok = login is not None and secrets.compare_digest(login.password.encode(), password)
    if not (user_ok and password_ok):
        raise HTTPException(401, "Wrong login", {"WWW-Authenticate": 'Basic realm="Status editor"'})


@lru_cache
def authentik(settings: Settings) -> StarletteOAuth2App:
    return OAuth().register(
        "authentik",
        client_id=settings.oidc_client_id,
        client_secret=settings.oidc_client_secret.get_secret_value(),
        server_metadata_url=settings.oidc_issuer.rstrip("/") + "/.well-known/openid-configuration",
        client_kwargs={"scope": "openid", "code_challenge_method": "S256", "timeout": 10},
    )
