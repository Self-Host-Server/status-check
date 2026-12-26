import secrets
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from ruamel.yaml.error import YAMLError

from status_editor import monitors
from status_editor.monitors import Fields
from status_editor.settings import Settings, get_settings
from status_editor.store import SaveError
from status_editor.yaml_files import config_files, load

get_settings()  # refuse to start without a valid password and address

HERE = Path(__file__).parent
MESSAGES = {"added": "Monitor added.", "saved": "Changes saved.", "deleted": "Monitor deleted."}

templates = Jinja2Templates(HERE / "templates")
basic = HTTPBasic(realm="Status editor")
Config = Annotated[Settings, Depends(get_settings)]


def guard(
    request: Request, settings: Config, login: Annotated[HTTPBasicCredentials, Depends(basic)]
) -> None:
    password = settings.editor_password.get_secret_value().encode()
    user_ok = secrets.compare_digest(login.username.encode(), b"admin")
    password_ok = secrets.compare_digest(login.password.encode(), password)
    if not (user_ok and password_ok):
        raise HTTPException(401, "Wrong login", {"WWW-Authenticate": 'Basic realm="Status editor"'})
    # Browsers send the saved login even when another site submits the form.
    if request.method != "GET" and request.headers.get("origin") != settings.editor_url.rstrip("/"):
        raise HTTPException(403, "Open the editor at the address set in EDITOR_URL to make changes")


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


@app.middleware("http")
async def block_framing(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
    return response


@app.exception_handler(YAMLError)
def unreadable_config(request: Request, error: YAMLError) -> Response:
    context = {"error": f"A config file is not valid YAML. Fix it on the server first. {error}"}
    return templates.TemplateResponse(request, "error.html", context, 500)


def page(
    request: Request, settings: Settings, template: str, status: int = 200, **context: Any
) -> Response:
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


@app.get("/", response_class=HTMLResponse, dependencies=[Guarded])
def index(request: Request, settings: Config, done: str = "") -> Response:
    found = monitors.list_monitors(settings)
    message = MESSAGES.get(done)
    return page(request, settings, "list.html", monitors=found, message=message)


@app.get("/add", response_class=HTMLResponse, dependencies=[Guarded])
def add_form(request: Request, settings: Config) -> Response:
    return page(request, settings, "form.html", fields=Fields(), editing=False)


@app.post("/add", response_class=HTMLResponse, dependencies=[Guarded])
def add(request: Request, settings: Config, fields: Submitted) -> Response:
    try:
        monitors.add(settings, fields)
    except SaveError as error:
        return page(
            request, settings, "form.html", 422, fields=fields, editing=False, error=str(error)
        )
    return back_to_list("added")


@app.get("/monitors/{monitor_id}/edit", response_class=HTMLResponse, dependencies=[Guarded])
def edit_form(request: Request, settings: Config, monitor_id: str) -> Response:
    monitor = monitors.find(settings, monitor_id)
    if monitor is None:
        return RedirectResponse("/", 303)
    return page(request, settings, "form.html", fields=monitor.fields, editing=True)


@app.post("/monitors/{monitor_id}/edit", response_class=HTMLResponse, dependencies=[Guarded])
def edit(request: Request, settings: Config, monitor_id: str, fields: Submitted) -> Response:
    try:
        monitors.change(settings, monitor_id, fields)
    except SaveError as error:
        return page(
            request, settings, "form.html", 422, fields=fields, editing=True, error=str(error)
        )
    return back_to_list("saved")


@app.get("/monitors/{monitor_id}/delete", response_class=HTMLResponse, dependencies=[Guarded])
def delete_form(request: Request, settings: Config, monitor_id: str) -> Response:
    monitor = monitors.find(settings, monitor_id)
    if monitor is None:
        return RedirectResponse("/", 303)
    return page(request, settings, "delete.html", fields=monitor.fields)


@app.post("/monitors/{monitor_id}/delete", response_class=HTMLResponse, dependencies=[Guarded])
def delete(request: Request, settings: Config, monitor_id: str) -> Response:
    try:
        monitors.delete(settings, monitor_id)
    except SaveError as error:
        return page(request, settings, "error.html", 422, error=str(error))
    return back_to_list("deleted")
