"""Every save here is checked by a real gatus binary (see conftest.py)."""

import re, time, pytest
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from pydantic import SecretStr

from status_editor import main, store
from status_editor.main import app
from status_editor.settings import get_settings, read_settings

PASSWORD = "shelby-password"
URL = "http://testserver"
PUBLIC = """\
endpoints:
  - name: Shelby App # keep me
    group: public
    url: "https://app.example.com/"
    interval: 5m
    client:
      timeout: 3s
    conditions:
      - "[STATUS] == 200" # and me
  - name: Other
    group: public
    url: "https://other.example.com/"
    conditions:
      - "[STATUS] == 200"
"""
PRIVATE = """\
endpoints:
  - name: Router
    group: private
    url: "icmp://192.0.2.1"
    conditions:
      - "[CONNECTED] == true"
"""
UI = "ui:\n  title: Shelby\nstorage:\n  type: sqlite\n  path: /data/data.db\n"
NEW = {
    "name": "New",
    "visibility": "public",
    "group": "",
    "url": "https://new.example.com",
    "interval": "5m",
    "conditions": "[STATUS] == 200\r\n[RESPONSE_TIME] < 1000",
}


def link(env, name: str, action: str) -> str:
    response = env.client.get("/")
    assert response.status_code == 200
    match = re.search(rf'href="([^"]+/{action})" aria-label="\w+ {name}"', response.text)
    assert match
    return match[1]


def unchanged(env) -> bool:
    return (env.public.read_text(), env.private.read_text()) == (PUBLIC, PRIVATE)


@pytest.fixture
def env(tmp_path: Path):
    public = tmp_path / "public/endpoints/apps.yml"
    private = tmp_path / "private/apps.yml"
    public.parent.mkdir(parents=True)
    private.parent.mkdir()
    public.write_text(PUBLIC)
    private.write_text(PRIVATE)
    for name in ("public", "private"):
        (tmp_path / name / "global.yml").write_text(UI)
    settings = get_settings()._replace(
        public_dir=tmp_path / "public",
        private_dir=tmp_path / "private",
        backup_dir=tmp_path / "backups",
    )
    app.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(app, headers={"origin": URL}, follow_redirects=False)
    client.auth = ("admin", PASSWORD)
    yield SimpleNamespace(root=tmp_path, public=public, private=private, client=client)
    app.dependency_overrides.clear()


SHELBY = NEW | {
    "name": "Shelby App",
    "group": "public",
    "url": "https://app.example.com/",
    "conditions": "[STATUS] == 200",
}


def test_add_appends_and_backs_up(env):
    assert env.client.post("/add", data=NEW).status_code == 303
    text = env.public.read_text()
    assert text.startswith(PUBLIC) and "name: New\n    group: public" in text
    [backup] = env.root.glob("backups/*/public/endpoints/apps.yml")
    assert backup.read_text() == PUBLIC


def test_edit_changes_one_line_only(env):
    data = SHELBY | {"interval": "1m"}
    assert env.client.post(link(env, "Shelby App", "edit"), data=data).status_code == 303
    assert env.public.read_text() == PUBLIC.replace("interval: 5m", "interval: 1m")


def test_move_both_ways_keeps_hidden_settings(env):
    data = SHELBY | {"visibility": "private", "group": "private"}
    assert env.client.post(link(env, "Shelby App", "edit"), data=data).status_code == 303
    assert "Shelby" not in env.public.read_text()
    assert "timeout: 3s" in env.private.read_text()
    assert env.client.post(link(env, "Shelby App", "edit"), data=SHELBY).status_code == 303
    assert "timeout: 3s" in env.public.read_text()
    assert env.private.read_text() == PRIVATE


def test_delete_last_private_then_add(env):
    assert env.client.post(link(env, "Router", "delete")).status_code == 303
    assert "Router" not in env.private.read_text()
    assert env.client.post("/add", data=NEW | {"visibility": "private"}).status_code == 303
    assert "  - name: New\n    group: private" in env.private.read_text()


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        ({"conditions": "[STATUS] is 200"}, "invalid condition"),
        ({"name": "Other"}, "must be unique"),
        ({"interval": "soon"}, "soon"),
        ({"url": "nonsense"}, "invalid endpoint"),
        ({"name": ""}, "name"),
        ({"conditions": ""}, "condition"),
    ],
)
def test_gatus_rejects_bad_edits(env, bad, reason):
    response = env.client.post("/add", data=NEW | bad)
    assert response.status_code == 422
    assert reason in response.text.split('role="alert">')[1].split("</p>")[0]
    assert unchanged(env)


def test_failed_write_restores_files(env, monkeypatch):
    real = store.write

    def fail_on_private(path: Path, text: str) -> None:
        if path == env.private:
            raise OSError("disk full")
        real(path, text)

    monkeypatch.setattr(store, "write", fail_on_private)
    data = SHELBY | {"visibility": "private"}
    response = env.client.post(link(env, "Shelby App", "edit"), data=data)
    assert response.status_code == 422 and "disk full" in response.text
    assert unchanged(env)


def test_stale_form_is_rejected(env):
    old_form = link(env, "Shelby App", "edit")
    newer = PUBLIC.replace("interval: 5m", "interval: 9m")
    env.public.write_text(newer)
    assert "after you opened it" in env.client.post(old_form, data=SHELBY).text
    assert env.public.read_text() == newer


def test_access(env):
    stranger = TestClient(app)
    assert stranger.get("/healthz").status_code == 200
    assert stranger.get("/").status_code == 401
    assert stranger.get("/", auth=("admin", "wrong")).status_code == 401
    foreign = {"origin": "https://evil.example.com"}
    assert env.client.post("/add", data=NEW, headers=foreign).status_code == 403
    assert unchanged(env)


@pytest.fixture
def visitor(env):
    """Someone not logged in, with Authentik set up but unreachable."""
    oidc = {"oidc_issuer": "http://127.0.0.1:9/", "oidc_client_id": "id", "oidc_client_secret": SecretStr("shelby-secret")}
    settings = app.dependency_overrides[get_settings]()._replace(**oidc)
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app, headers={"origin": URL}, follow_redirects=False)


def answer(monkeypatch, token: dict) -> None:
    """Make Authentik answer a login with this token."""

    async def authorize_access_token(request):
        return token

    monkeypatch.setattr(main, "authentik", lambda settings: SimpleNamespace(authorize_access_token=authorize_access_token))


def test_visitors_are_sent_to_authentik(env, visitor):
    assert visitor.get("/").headers["location"] == "/login"
    refused = visitor.post("/add", data=NEW)
    assert refused.status_code == 401 and "expired" in refused.text
    assert unchanged(env)


def test_password_works_when_authentik_is_down(visitor):
    failed = visitor.get("/login")
    assert failed.status_code == 502 and 'href="/password"' in failed.text
    assert "Basic" in visitor.get("/password").headers["www-authenticate"]
    assert visitor.get("/password", auth=("admin", "wrong")).status_code == 401
    assert visitor.get("/password", auth=("admin", PASSWORD)).headers["location"] == "/"
    assert visitor.get("/", auth=("admin", PASSWORD)).status_code == 200


def test_authentik_login_lasts_eight_hours(visitor, monkeypatch):
    answer(monkeypatch, {"userinfo": {"sub": "shelby"}})
    assert visitor.get("/callback").headers["location"] == "/"
    assert visitor.get("/").status_code == 200
    foreign = {"origin": "https://evil.example.com"}
    assert visitor.post("/add", data=NEW, headers=foreign).status_code == 403
    assert visitor.post("/add", data=NEW).status_code == 303
    later = time.time() + 8 * 60 * 60 + 5
    monkeypatch.setattr(time, "time", lambda: later)
    assert visitor.get("/").headers["location"] == "/login"


def test_unproven_logins_are_refused(visitor, monkeypatch):
    assert visitor.get("/callback?code=x&state=forged").status_code == 403
    assert visitor.get("/callback?error=access_denied").status_code == 403
    answer(monkeypatch, {"access_token": "no ID token"})
    assert visitor.get("/callback").status_code == 403
    assert visitor.get("/").headers["location"] == "/login"


def test_saving_works_with_a_locked_private_dashboard(env):
    lock = 'security:\n  oidc:\n    issuer-url: "${AUTHENTIK_URL}"\n'
    (env.root / "private/global.yml").write_text(UI + lock)
    assert env.client.post("/add", data=NEW).status_code == 303


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        ({"EDITOR_PASSWORD": "short"}, "EDITOR_PASSWORD"),
        ({"EDITOR_URL": ""}, "EDITOR_URL"),
        ({"EDITOR_URL": f"{URL}/path"}, "EDITOR_URL"),
        ({"AUTHENTIK_URL": "https://auth.example.com/"}, "OIDC_CLIENT_ID"),
    ],
)
def test_bad_settings_are_refused(bad, reason):
    good = {"EDITOR_PASSWORD": PASSWORD, "EDITOR_URL": URL}
    assert PASSWORD not in repr(read_settings(good))
    with pytest.raises(ValueError, match=reason):
        read_settings(good | bad)
