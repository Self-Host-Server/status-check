"""Ask the real Gatus binary whether a config is valid, without starting any monitoring."""

import os
import re
import subprocess
from pathlib import Path

from status_editor.yaml_files import config_files, dump, load

# Gatus validates the whole config, then opens storage, then starts monitoring. A storage
# path that cannot be opened stops it right after validation, before any check or alert.
STORAGE = "storage:\n  type: sqlite\n  path: /nonexistent/precheck.db\n"
PASSED = "unable to open database file"


def precheck(config_dir: Path, gatus_binary: str) -> str | None:
    """Return Gatus's error, or None if valid. Modifies config_dir: pass a temporary copy."""
    for path in config_files(config_dir):
        data = load(path)
        if isinstance(data, dict) and "storage" in data:
            del data["storage"]
            path.write_text(dump(data) if data else "")
    (config_dir / "precheck-storage.yml").write_text(STORAGE)

    env = {k: v for k, v in os.environ.items() if k != "EDITOR_PASSWORD"}
    env["GATUS_CONFIG_PATH"] = str(config_dir)
    try:
        result = subprocess.run(
            [gatus_binary],
            env=env,
            capture_output=True,
            text=True,
            timeout=10,
            cwd=config_dir,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return "Gatus did not finish checking the config within 10 seconds."
    panic = re.search(r"^panic: (.+(?:\n.+)*)", result.stdout + result.stderr, re.MULTILINE)
    if panic is None:
        return "Gatus stopped without saying whether the config is valid."
    message = panic[1].removeprefix("error parsing config: ")
    return None if message.startswith(PASSED) else message
