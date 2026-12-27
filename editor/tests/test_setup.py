"""Runs setup.sh in a copy of the repo and checks the config it creates with a real gatus binary."""

import shutil, subprocess
from pathlib import Path

from status_editor.precheck import precheck
from status_editor.settings import get_settings, read_settings
from status_editor.yaml_files import config_files, load

REPO = Path(__file__).parents[2]


def run(root: Path, *answers: str) -> dict[str, str]:
    shutil.copy(REPO / "setup.sh", root)
    shutil.copytree(REPO / "config-example", root / "config-example", dirs_exist_ok=True)
    subprocess.run(["sh", "setup.sh"], cwd=root, input="\n".join(answers) + "\n", text=True, check=True, capture_output=True)
    lines = (root / ".env").read_text().splitlines()
    return {name: value.strip("'") for name, value in (line.split("=", 1) for line in lines)}


def names(folder: Path) -> set[str]:
    return {str(path.relative_to(folder)) for path in config_files(folder)}


def test_password_only(tmp_path):
    env = run(tmp_path, "edit.example.com/", "")
    assert env["EDITOR_URL"] == "https://edit.example.com"
    assert len(env["EDITOR_PASSWORD"]) == 24
    assert "AUTHENTIK_URL" not in env
    assert names(tmp_path / "private-config") == {"apps.yml", "editor-button.yml", "global.yml"}
    assert "editor-button.yml" in names(tmp_path / "public-config")
    assert (tmp_path / ".env").stat().st_mode & 0o777 == 0o600
    assert precheck(tmp_path / "private-config", get_settings()) is None
    assert precheck(tmp_path / "public-config", get_settings()) is None


def test_authentik_then_running_again_changes_nothing(tmp_path):
    first = run(tmp_path, "edit.example.com", "auth.example.com/", "my-status", "private.example.com", "id", "se$cret")
    assert first["AUTHENTIK_SLUG"] == "my-status"
    assert read_settings(first).oidc_issuer == "https://auth.example.com/application/o/my-status/"
    without_slug = {name: value for name, value in first.items() if name != "AUTHENTIK_SLUG"}
    assert read_settings(without_slug).oidc_issuer == "https://auth.example.com/application/o/status/"
    assert first["PRIVATE_URL"] == "https://private.example.com"
    assert first["OIDC_CLIENT_SECRET"] == "se$cret"
    assert "oidc" in load(tmp_path / "private-config/authentik.yml")["security"]
    assert "Login with Authentik" in load(tmp_path / "private-config/login-button.yml")["ui"]["custom-css"]
    assert precheck(tmp_path / "private-config", get_settings()) is None
    assert run(tmp_path, "", "", "", "", "", "") == first


def test_login_button_replaces_only_the_old_example_css(tmp_path):
    answers = ("edit.example.com", "auth.example.com", "", "private.example.com", "id", "secret")
    config = tmp_path / "private-config/global.yml"
    config.parent.mkdir()
    own = 'ui:\n  custom-css: "body { color: red; }"\n'
    config.write_text(own)
    run(tmp_path, *answers)
    assert config.read_text() == own
    assert names(config.parent) == {"authentik.yml", "editor-button.yml", "global.yml"}

    monitors = "endpoints:\n  - name: a\n    url: https://example.com\n    conditions: ['[STATUS] == 200']\n"
    config.write_text('ui:\n  title: Mine\n  custom-css: "#social { display: none; }"\n  header: Mine\n' + monitors)
    run(tmp_path, *answers)
    assert config.read_text() == "ui:\n  title: Mine\n  header: Mine\n" + monitors
    assert "login-button.yml" in names(config.parent)
    assert precheck(config.parent, get_settings()) is None


def test_upgrade_keeps_existing_config(tmp_path):
    (tmp_path / "public-config").mkdir()
    (tmp_path / "private-config").mkdir()
    (tmp_path / "public-config/apps.yml").write_text("endpoints: []\n")
    (tmp_path / "private-config/config.yml").write_text('ui:\n  buttons:\n    - name: "Edit"\n      link: https://a.example.com\n')
    (tmp_path / ".env").write_text("conda_name=status\n")
    assert run(tmp_path, "edit.example.com", "")["conda_name"] == "status"
    assert names(tmp_path / "public-config") == {"editor-button.yml", "endpoints/apps.yml"}
    assert names(tmp_path / "private-config") == {"config.yml"}
