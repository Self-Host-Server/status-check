"""List, add, change and delete monitors in the Gatus config files."""

import hashlib
from pathlib import Path
from threading import Lock
from typing import Any, NamedTuple

from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import DoubleQuotedScalarString as Quoted

from status_editor.settings import Settings
from status_editor.store import save
from status_editor.yaml_files import config_files, dump, load

# ponytail: in-process lock, so run one uvicorn worker (the default)
_lock = Lock()


STALE = "This monitor was changed or deleted after you opened it. Go back and retry."

# What the form edits
Fields = NamedTuple(
    "Fields",
    [
        ("name", str),
        ("visibility", str),
        ("group", str),
        ("url", str),
        ("interval", str),
        ("conditions", str),
    ],
)
NEW_MONITOR = Fields(name="", visibility="public", group="public", url="", interval="5m", conditions="[STATUS] == 200")

Monitor = NamedTuple(
    "Monitor",
    [
        ("id", str),  # a hash of the entry, so an entry changed elsewhere is no longer found
        ("fields", Fields),
        ("path", Path),
        ("position", int),
    ],
)


def list_monitors(settings: Settings) -> list[Monitor]:
    found = []
    folders = (("public", settings.public_dir), ("private", settings.private_dir))
    for visibility, directory in folders:
        for path in config_files(directory):
            data = load(path)
            entries = data.get("endpoints") if isinstance(data, dict) else None
            for position, entry in enumerate(entries or []):
                digest = hashlib.sha256(f"{path}\n{dump(entry)}".encode()).hexdigest()[:24]
                fields = Fields(
                    name=str(entry.get("name", "")),
                    visibility=visibility,
                    group=str(entry.get("group", "")),
                    url=str(entry.get("url", "")),
                    interval=str(entry.get("interval", "")),
                    conditions="\n".join(str(c) for c in entry.get("conditions") or []),
                )
                found.append(Monitor(digest, fields, path, position))
    return sorted(found, key=lambda m: m.fields.name.lower())


def find(settings: Settings, monitor_id: str) -> Monitor | None:
    return next((m for m in list_monitors(settings) if m.id == monitor_id), None)


def add(settings: Settings, fields: Fields) -> str | None:
    with _lock:
        entry = CommentedMap()
        apply_fields(entry, fields)
        path = home_file(settings, fields.visibility)
        return save(settings, {path: with_entry(path, entry)})


def change(settings: Settings, monitor_id: str, fields: Fields) -> str | None:
    with _lock:
        monitor = find(settings, monitor_id)
        if monitor is None:
            return STALE
        data = load(monitor.path)
        entry = data["endpoints"][monitor.position]
        apply_fields(entry, fields)
        changes = {}
        if fields.visibility != monitor.fields.visibility:
            del data["endpoints"][monitor.position]
            home = home_file(settings, fields.visibility)
            changes[home] = with_entry(home, entry)
        # Written first when moving, so a monitor is never briefly in both files.
        return save(settings, {monitor.path: dump(data), **changes})


def delete(settings: Settings, monitor_id: str) -> str | None:
    with _lock:
        monitor = find(settings, monitor_id)
        if monitor is None:
            return STALE
        data = load(monitor.path)
        del data["endpoints"][monitor.position]
        return save(settings, {monitor.path: dump(data)})


def home_file(settings: Settings, visibility: str) -> Path:
    if visibility == "public":
        return settings.public_dir / "endpoints" / "apps.yml"
    return settings.private_dir / "apps.yml"


def with_entry(path: Path, entry: Any) -> str:
    data = load(path) if path.exists() else None
    if data is None:
        data = CommentedMap()
    if not data.get("endpoints"):
        data["endpoints"] = CommentedSeq()
    data["endpoints"].append(entry)
    return dump(data)


def apply_fields(entry: Any, fields: Fields) -> None:
    """Touch only what differs, so quoting and comments on the rest survive."""
    values = {
        "name": fields.name,
        "group": fields.group,
        "url": Quoted(fields.url),
        "interval": fields.interval,
    }
    for key, value in values.items():
        if not value:
            entry.pop(key, None)
        elif str(entry.get(key, "")) != value:
            entry[key] = value
    wanted = [line.strip() for line in fields.conditions.splitlines() if line.strip()]
    conditions = entry.get("conditions")
    if conditions is None:
        conditions = entry["conditions"] = CommentedSeq()
    del conditions[len(wanted) :]
    for index, condition in enumerate(wanted):
        if index >= len(conditions):
            conditions.append(Quoted(condition))
        elif str(conditions[index]) != condition:
            conditions[index] = Quoted(condition)
