"""Save changed config files: check with Gatus, back up, then replace atomically."""

import os, shutil, tempfile, time
from datetime import datetime
from pathlib import Path

from status_editor.precheck import precheck
from status_editor.settings import Settings
from status_editor.yaml_files import config_files

BACKUPS_KEPT = 20


def save(settings: Settings, changes: dict[Path, str]) -> str | None:
    """Return None once saved. Otherwise nothing was changed, and the text says why."""
    if error := check(settings, changes):
        return error
    try:
        back_up(settings, changes)
        replace_all(changes)
    except OSError as problem:
        return f"Could not write the config files: {problem}"
    return None


def check(settings: Settings, changes: dict[Path, str]) -> str | None:
    """Return Gatus's error, or None if valid. Checks the config as each of the two Gatus containers would see it."""
    with tempfile.TemporaryDirectory() as tmp:
        views = {
            "public": [(settings.public_dir, "public")],
            "private": [
                (settings.public_dir / "endpoints", "public"),
                (settings.private_dir, "private"),
            ],
        }
        for view, sources in views.items():
            staged = Path(tmp, view)
            for source, name in sources:
                pending = [p for p in changes if p.is_relative_to(source)]
                for path in {*config_files(source), *pending}:
                    target = staged / name / path.relative_to(source)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(changes[path] if path in changes else path.read_text())
            staged.mkdir(exist_ok=True)
            if error := precheck(staged, settings.gatus_binary):
                return f"Gatus rejected this for the {view} dashboard: {error}"
    return None


def back_up(settings: Settings, changes: dict[Path, str]) -> None:
    folder = settings.backup_dir / datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f")
    folder.mkdir(parents=True)
    for path in changes:
        if path.exists():
            is_public = path.is_relative_to(settings.public_dir)
            root = settings.public_dir if is_public else settings.private_dir
            target = folder / ("public" if is_public else "private") / path.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    for old in sorted(p for p in settings.backup_dir.iterdir() if p.is_dir())[:-BACKUPS_KEPT]:
        shutil.rmtree(old)


def replace_all(changes: dict[Path, str]) -> None:
    originals = {path: path.read_text() if path.exists() else None for path in changes}
    done: list[Path] = []
    try:
        for path, text in changes.items():
            write(path, text)
            done.append(path)
    except OSError:
        for path in done:
            original = originals[path]
            if original is None:
                path.unlink()
            else:
                write(path, original)
        raise


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")  # Gatus ignores this extension
    try:
        temporary.write_text(text)
        if path.exists():
            shutil.copymode(path, temporary)
        # Gatus compares whole seconds, so a save in the same second as a reload would be missed.
        later = time.time() + 2
        os.utime(temporary, (later, later))
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
