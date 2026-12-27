# Web editor for Gatus monitors

## Goal

Add, edit and delete monitors from a browser instead of editing YAML inside the
Proxmox container. Gatus stays: its dashboards, history and config files are kept.

Done means:

1. A monitor added in the browser appears on the right dashboard without shell access.
2. An invalid edit never reaches the running Gatus.
3. The public dashboard shows no sign of the editor.

## Facts this relies on (checked against Gatus v5.38.0)

1. Gatus has no UI or API for changing monitors.
2. It checks its config directory for changes every 30 seconds, then reloads.
3. It exits if the new config is invalid.
4. It merges every `.yml`/`.yaml` file in the directory and its subdirectories. A
   single value, such as `ui.title`, may only be defined once.
5. History is keyed by group and name. Changing either drops that monitor's history.

## Config layout

`apps.yml` moves into a folder that both dashboards share. A shared folder replaces
the current single-file mount, because Gatus can miss changes to those.

```text
public-config/
├── global.yml          # public dashboard settings only
└── endpoints/          # shared: shown on both dashboards
    └── apps.yml
private-config/         # private dashboard settings and monitors
```

| Container       | Mounts                                                                                             |
| --------------- | -------------------------------------------------------------------------------------------------- |
| `gatus-public`  | `./public-config` → `/public-config` (unchanged)                                                   |
| `gatus-private` | `./public-config/endpoints` → `/gatus-config/public`, `./private-config` → `/gatus-config/private` |
| `editor`        | `./public-config`, `./private-config` (read-write), `./backups`                                    |

Data volumes do not change, so existing history is kept.

## Editor service

A FastAPI app with server-rendered HTML in `editor/`, on port `8082`. No database: the
YAML files are the only source of truth.

| File in `editor/src/status_editor/` | Job                                                         |
| ----------------------------------- | ----------------------------------------------------------- |
| `settings.py`                       | Read settings from the environment                          |
| `monitors.py`                       | List, add, edit, delete and move monitors in the YAML files |
| `precheck.py`                       | Ask the Gatus binary whether a staged config is valid       |
| `main.py`                           | Routes, login and form handling                             |
| `templates/`, `static/`             | Pages styled like the dashboard                             |

`ruamel.yaml` does the YAML editing because it keeps comments and unknown settings.

### Pages

1. **List:** every monitor, grouped into Public and Private, with Add, Edit and Delete.
2. **Form:** name, visibility, group, URL, interval and conditions (one per line).
   - New monitors start with `5m` and `[STATUS] == 200`.
   - Visibility fills in the group as `public` or `private`; the group stays editable.
   - When editing, a note warns that changing the name or group resets history.
3. **Delete:** a confirmation page that names the monitor.

After a save, the page says the change goes live within about 30 seconds.

The logo and title come from the existing `ui` settings. Pages work without JavaScript,
apart from filling in the group, and meet WCAG 2.2 AA for labels, focus and contrast.

### Which file a monitor lives in

1. The editor lists `endpoints` from every YAML file in both config directories.
2. An edit stays in the file it came from.
3. A new or moved monitor goes to `public-config/endpoints/apps.yml` or
   `private-config/apps.yml`, created if missing.
4. A move carries the whole entry, including settings the form does not show.

External endpoints and suites are left untouched and are not listed.

### Saving

One lock covers all of these steps, so two saves cannot overlap:

1. Reject the save if the monitor changed since the form was opened.
2. Copy both config directories to a temporary folder and apply the edit there.
3. Pre-check the public and private views, each merged as its Gatus container sees it.
4. If either fails, change nothing and show Gatus's error beside the form.
5. Copy the affected files to a timestamped folder in `backups/`; keep the newest 20.
6. Replace each file atomically. If a write fails, restore the files already replaced.

### Pre-check

The editor image includes the `gatus` binary from the official image. In the temporary
copy only, `storage` points to a SQLite path that cannot be opened. Gatus validates the
whole config first and opens storage second, so:

1. A valid config stops at `unable to open database file`. This is the only pass.
2. An invalid config stops earlier with a specific reason.
3. Any other output, or 10 seconds without an answer, is a failure.

Gatus stops before it sends any checks or alerts.

This replaces the earlier idea of saving first and rolling back if Gatus became
unhealthy. That would have taken over 30 seconds and briefly broken the dashboards.

Limits:

1. The binary matches the Gatus version from when the editor was built. Rebuild it with
   `docker compose build --pull editor` whenever the Gatus images are updated.
2. If a config uses environment variables, `editor` needs the same ones.

## Access

1. HTTP Basic login: user `admin`, password from `EDITOR_PASSWORD` in `.env`.
2. The editor refuses to start if the password is missing or under 12 characters.
3. Every page needs the login except `/healthz`, which returns no monitor data.
4. Changes from another site are rejected by checking the `Origin` header against
   `EDITOR_URL`, the editor's public address.
5. It should sit behind Zoraxy for HTTPS. Authentik in front is optional.
6. The container runs as `EDITOR_UID:EDITOR_GID`, which must own the config folders.

The "Edit" button is a `ui.buttons` entry in both the public and private configs. The
editor has its own login, so the public button only leads to that.

## Tests

`pytest` covers:

1. Add, edit, delete, and a move in each direction.
2. Comments and hidden settings, such as alerts, survive an edit.
3. An invalid condition and a duplicate name are rejected with files unchanged.
4. A failed write restores the original files.
5. A stale form is rejected.
6. No login, a wrong password and a foreign `Origin` are rejected.

Then one run with all three containers: add a monitor in the browser and see it appear on
the correct dashboards.

## Server changes, done by hand once

The README will give exact commands for:

1. Taking a Proxmox snapshot.
2. Moving `apps.yml` into `public-config/endpoints/`.
3. Setting the values in `.env`.
4. Adding the "Edit" button to both configs.
5. Starting the new stack and adding the Zoraxy rule.

The README's outdated `config/` instructions will be corrected at the same time.

## Not included

Editing alerts, page settings, external endpoints or suites; multiple users; restoring
backups from the browser.
