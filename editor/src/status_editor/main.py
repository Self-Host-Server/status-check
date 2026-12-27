import logging, secrets, time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated, Any, Literal

from authlib.integrations.starlette_client import OAuthError
from fastapi import Depends, FastAPI, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from httpx2 import HTTPError
from ruamel.yaml.error import YAMLError
from starlette.middleware.sessions import SessionMiddleware

from status_editor import monitors
from status_editor.auth import SESSION_SECONDS, Config, authentik, guard, require_password
from status_editor.monitors import NEW_MONITOR, Fields
from status_editor.settings import Settings, get_settings
from status_editor.yaml_files import config_files, load

settings_at_start = get_settings()  # refuse to start without a valid password and address

HERE = Path(__file__).parent
MESSAGES = {"added": "Monitor added.", "saved": "Changes saved.", "deleted": "Monitor deleted."}

templates = Jinja2Templates(HERE / "templates")
log = logging.getLogger("uvicorn.error")


def form_fields(
    name: Annotated[str, Form()] = "",
    visibility: Annotated[Literal["public", "private"], Form()] = "public",
    group: Annotated[str, Form()] = "",
    url: Annotated[str, Form()] = "",
    interval: Annotated[str, Form()] = "",
    conditions: Annotated[str, Form()] = "",
) -> Fields:
    group = group.strip() or visibility
    return Fields(name.strip(), visibility, group, url.strip(), interval.strip(), conditions)


Guarded = Depends(guard)
Submitted = Annotated[Fields, Depends(form_fields)]
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
app.add_middleware(
    SessionMiddleware,
    secret_key=secrets.token_urlsafe(),  # new on every start: a restart logs everyone out
    session_cookie="editor_session",
    max_age=SESSION_SECONDS,
    https_only=settings_at_start.editor_url.startswith("https://"),
)


@app.middleware("http")
async def block_framing(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
    return response


@app.exception_handler(YAMLError)
def unreadable_config(request: Request, error: YAMLError) -> Response:
    context = {"error": f"A config file is not valid YAML. Fix it on the server first. {error}"}
    return templates.TemplateResponse(request, "error.html", context, 500)


def page(request: Request, settings: Settings, template: str, status: int = 200, **context: Any) -> Response:
    brand: dict[str, Any] = {}
    for path in config_files(settings.public_dir) + config_files(settings.private_dir):
        data = load(path)
        if isinstance(data, dict) and data.get("ui"):
            brand.update(data["ui"])
    return templates.TemplateResponse(request, template, {"brand": brand, **context}, status)


def back_to_list(done: str) -> Response:
    return RedirectResponse(f"/?done={done}", 303)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/login", response_class=HTMLResponse)
async def login(request: Request, settings: Config) -> Response:
    if not settings.oidc_issuer:
        return RedirectResponse("/", 303)
    try:
        return await authentik(settings).authorize_redirect(request, settings.editor_url.rstrip("/") + "/callback")
    except (HTTPError, ValueError) as error:
        return login_failed(request, 502, "Could not reach Authentik.", error)


@app.get("/callback", response_class=HTMLResponse)
async def callback(request: Request, settings: Config) -> Response:
    if not settings.oidc_issuer:
        return RedirectResponse("/", 303)
    try:
        token = await authentik(settings).authorize_access_token(request)
    except (OAuthError, HTTPError, ValueError) as error:
        return login_failed(request, 403, "Authentik did not log you in.", error)
    if not token.get("userinfo"):  # only set once the signed ID token has been checked
        return login_failed(request, 403, "Authentik did not log you in.", "no ID token")
    request.session.clear()
    request.session["until"] = int(time.time()) + SESSION_SECONDS
    return RedirectResponse("/", 303)


def login_failed(request: Request, status: int, message: str, reason: object) -> Response:
    log.warning("Login failed: %s", reason)
    return templates.TemplateResponse(request, "login_failed.html", {"error": message}, status)


@app.get("/password", dependencies=[Depends(require_password)])
def password() -> Response:
    """The browser asks for the backup password here, then sends it with every page."""
    return RedirectResponse("/", 303)


@app.get("/", response_class=HTMLResponse, dependencies=[Guarded])
def index(request: Request, settings: Config, done: str = "") -> Response:
    found = monitors.list_monitors(settings)
    message = MESSAGES.get(done)
    return page(request, settings, "list.html", monitors=found, message=message)


@app.get("/add", response_class=HTMLResponse, dependencies=[Guarded])
def add_form(request: Request, settings: Config) -> Response:
    return page(request, settings, "form.html", fields=NEW_MONITOR, editing=False)


@app.post("/add", response_class=HTMLResponse, dependencies=[Guarded])
def add(request: Request, settings: Config, fields: Submitted) -> Response:
    if error := monitors.add(settings, fields):
        return page(request, settings, "form.html", 422, fields=fields, editing=False, error=error)
    return back_to_list("added")


@app.get("/monitors/{monitor_id}/edit", response_class=HTMLResponse, dependencies=[Guarded])
def edit_form(request: Request, settings: Config, monitor_id: str) -> Response:
    monitor = monitors.find(settings, monitor_id)
    if monitor is None:
        return RedirectResponse("/", 303)
    return page(request, settings, "form.html", fields=monitor.fields, editing=True)


@app.post("/monitors/{monitor_id}/edit", response_class=HTMLResponse, dependencies=[Guarded])
def edit(request: Request, settings: Config, monitor_id: str, fields: Submitted) -> Response:
    if error := monitors.change(settings, monitor_id, fields):
        return page(request, settings, "form.html", 422, fields=fields, editing=True, error=error)
    return back_to_list("saved")


@app.get("/monitors/{monitor_id}/delete", response_class=HTMLResponse, dependencies=[Guarded])
def delete_form(request: Request, settings: Config, monitor_id: str) -> Response:
    monitor = monitors.find(settings, monitor_id)
    if monitor is None:
        return RedirectResponse("/", 303)
    return page(request, settings, "delete.html", fields=monitor.fields)


@app.post("/monitors/{monitor_id}/delete", response_class=HTMLResponse, dependencies=[Guarded])
def delete(request: Request, settings: Config, monitor_id: str) -> Response:
    if error := monitors.delete(settings, monitor_id):
        return page(request, settings, "error.html", 422, error=error)
    return back_to_list("deleted")
