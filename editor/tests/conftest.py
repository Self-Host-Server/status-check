import os

# Settings are read when the app is imported, so these must exist first.
os.environ.update(EDITOR_PASSWORD="shelby-password", EDITOR_URL="http://testserver")
