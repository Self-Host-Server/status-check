"""Run with GATUS_BINARY pointing at a real gatus binary (see the README)."""

import os
import re
from pathlib import Path

import pytest

PASSWORD = "shelby-password"
URL = "http://testserver"
os.environ.update(EDITOR_PASSWORD=PASSWORD, EDITOR_URL=URL)

from fastapi.testclient import TestClient

from status_editor import store
from status_editor.main import app
from status_editor.settings import Settings, get_settings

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


class Env:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.public = root / "public/endpoints/apps.yml"
        self.private = root / "private/apps.yml"
        self.public.parent.mkdir(parents=True)
        self.private.parent.mkdir()
        self.public.write_text(PUBLIC)
        self.private.write_text(PRIVATE)
        for name in ("public", "private"):
            (root / name / "global.yml").write_text(UI)
        self.client = TestClient(app, headers={"origin": URL}, follow_redirects=False)
        self.client.auth = ("admin", PASSWORD)

    def link(self, name: str, action: str) -> str:
        match = re.search(rf'href="([^"]+/{action})" aria-label="\w+ {name}"', self.get("/"))
        assert match
        return match[1]

    def get(self, path: str) -> str:
        response = self.client.get(path)
        assert response.status_code == 200
        return response.text

    def unchanged(self) -> bool:
        return (self.public.read_text(), self.private.read_text()) == (PUBLIC, PRIVATE)


@pytest.fixture
def env(tmp_path: Path):
    settings = Settings(
        public_dir=tmp_path / "public",
        private_dir=tmp_path / "private",
        backup_dir=tmp_path / "backups",
    )
    app.dependency_overrides[get_settings] = lambda: settings
    yield Env(tmp_path)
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
    assert env.client.post(env.link("Shelby App", "edit"), data=data).status_code == 303
    assert env.public.read_text() == PUBLIC.replace("interval: 5m", "interval: 1m")


def test_move_both_ways_keeps_hidden_settings(env):
    data = SHELBY | {"visibility": "private", "group": "private"}
    assert env.client.post(env.link("Shelby App", "edit"), data=data).status_code == 303
    assert "Shelby" not in env.public.read_text()
    assert "timeout: 3s" in env.private.read_text()
    assert env.client.post(env.link("Shelby App", "edit"), data=SHELBY).status_code == 303
    assert "timeout: 3s" in env.public.read_text()
    assert env.private.read_text() == PRIVATE


def test_delete_last_private_then_add(env):
    assert env.client.post(env.link("Router", "delete")).status_code == 303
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
    assert env.unchanged()


def test_failed_write_restores_files(env, monkeypatch):
    real = store.write

    def fail_on_private(path: Path, text: str) -> None:
        if path == env.private:
            raise OSError("disk full")
        real(path, text)

    monkeypatch.setattr(store, "write", fail_on_private)
    data = SHELBY | {"visibility": "private"}
    response = env.client.post(env.link("Shelby App", "edit"), data=data)
    assert response.status_code == 422 and "disk full" in response.text
    assert env.unchanged()


def test_stale_form_is_rejected(env):
    link = env.link("Shelby App", "edit")
    newer = PUBLIC.replace("interval: 5m", "interval: 9m")
    env.public.write_text(newer)
    assert "after you opened it" in env.client.post(link, data=SHELBY).text
    assert env.public.read_text() == newer


def test_access(env):
    stranger = TestClient(app)
    assert stranger.get("/healthz").status_code == 200
    assert stranger.get("/").status_code == 401
    assert stranger.get("/", auth=("admin", "wrong")).status_code == 401
    foreign = {"origin": "https://evil.example.com"}
    assert env.client.post("/add", data=NEW, headers=foreign).status_code == 403
    assert env.unchanged()


def test_short_password_is_refused():
    with pytest.raises(ValueError):
        Settings(editor_password="short")
