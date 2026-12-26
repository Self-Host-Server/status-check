import os, subprocess
from pathlib import Path

GATUS = Path(__file__).parents[2] / ".gatus_cache" / "gatus"


def copy_gatus_from_image():
    """The Gatus image has no shell, so copy the binary out of a container that never runs."""
    GATUS.parent.mkdir(exist_ok=True)
    create = ["docker", "create", "docker.io/twinproduction/gatus:latest"]
    container = subprocess.run(create, check=True, stdout=subprocess.PIPE, text=True).stdout.strip()
    try:
        subprocess.run(["docker", "cp", f"{container}:/gatus", str(GATUS)], check=True)
    finally:
        subprocess.run(["docker", "rm", container], check=True, stdout=subprocess.DEVNULL)


if "GATUS_BINARY" not in os.environ:
    if not GATUS.exists():
        copy_gatus_from_image()
    os.environ["GATUS_BINARY"] = str(GATUS)

# Settings are read when the app is imported, so these must exist first.
os.environ.update(EDITOR_PASSWORD="shelby-password", EDITOR_URL="http://testserver")
