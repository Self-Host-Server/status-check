# Status Check

A self-hosted status page powered by [Gatus](https://github.com/TwiN/gatus), deployed via Docker Compose. Monitors HTTP, TCP, UDP, and ICMP endpoints and displays their status on a public and a private dashboard. A small web editor lets you add, edit and delete monitors from the browser.

## Prerequisites

- [Docker](https://docs.docker.com/get-docker/) and [Docker Compose](https://docs.docker.com/compose/install/) installed on your server

## Setup

### 1. Clone the repository

```bash
git clone <your-repo-url>
cd status-check
```

### 2. Create your config directories

`public-config/`, `private-config/` and `.env` are gitignored to keep your endpoints and password private. Copy the examples to get started:

```bash
cp -r config-example/public public-config
cp -r config-example/private private-config
mkdir backups
cp .env.example .env
```

Fill in `.env`. The editor will not start without a password of at least 12 characters. `EDITOR_UID` and `EDITOR_GID` must own the two config directories and `backups/`.

### 3. Configure your endpoints

Gatus merges every YAML file in a directory. Endpoints can be spread over several files, but a single setting such as `ui.title` may only be defined once per dashboard.

#### `global.yml` — UI and storage settings

Each dashboard has its own. The "Edit" button belongs in `private-config/global.yml` only.

```yaml
metrics: true
ui:
  title: My Status Page
  header: My Status Page
  logo: "https://example.com/logo.png"
  link: https://example.com
  dashboard-subheading: Status of different services
  custom-css: "#social { display: none; }"
  buttons:
    - name: "Home"
      link: "https://example.com"
storage:
  type: sqlite
  path: /data/data.db
```

| Field                     | Description                                                            |
| ------------------------- | ---------------------------------------------------------------------- |
| `ui.title`                | Browser tab title                                                      |
| `ui.header`               | Dashboard heading                                                      |
| `ui.logo`                 | URL to your logo image                                                 |
| `ui.link`                 | Clicking the logo links here                                           |
| `ui.dashboard-subheading` | Subtitle shown on the dashboard                                        |
| `storage.path`            | Path inside the container for the SQLite DB (leave as `/data/data.db`) |

#### Endpoint definitions

Use the editor for these, or write them by hand. Files in `public-config/endpoints/` show on both dashboards; files in `private-config/` show on the private one only.

Each endpoint block follows this structure:

```yaml
endpoints:
  - name: My Service # Display name on the dashboard
    group: public # Groups endpoints into sections
    url: "https://example.com"
    interval: 5m # How often to check
    conditions:
      - "[STATUS] == 200" # Assert HTTP status code
```

**Supported URL schemes:**

| Scheme                 | Example                       | Use case        |
| ---------------------- | ----------------------------- | --------------- |
| `https://` / `http://` | `https://example.com`         | Web services    |
| `tcp://`               | `tcp://192.168.1.10:8006`     | TCP port checks |
| `udp://`               | `udp://vpn.example.com:51820` | UDP port checks |
| `icmp://`              | `icmp://192.168.1.100`        | Ping / ICMP     |

**Common conditions:**

| Condition                    | Description                              |
| ---------------------------- | ---------------------------------------- |
| `[STATUS] == 200`            | HTTP response code equals 200            |
| `[CONNECTED] == true`        | TCP/UDP/ICMP connection succeeded        |
| `[BODY] == pat(*some text*)` | Response body matches a wildcard pattern |
| `[RESPONSE_TIME] < 1000`     | Response time under 1000ms               |

### 4. Start the service

```bash
docker compose up -d --build
```

| Service           | Address                 |
| ----------------- | ----------------------- |
| Public dashboard  | `http://localhost:8080` |
| Private dashboard | `http://localhost:8081` |
| Editor            | `http://localhost:8082` |

Log in to the editor as `admin` with your `EDITOR_PASSWORD`, or [set up Authentik](#logging-in-with-authentik). Saving only works from the exact address in `EDITOR_URL`. Put the editor behind an HTTPS reverse proxy; do not expose port 8082 to the internet directly.

Until you set up [Authentik](#logging-in-with-authentik), anyone who can reach port 8081 can see the private dashboard.

To follow logs:

```bash
docker compose logs -f
```

### 5. Changing monitors

Use the editor. It checks every change with Gatus before saving, and copies the old files to `backups/` (the newest 20 are kept). Gatus picks up changes within about 30 seconds; no restart is needed. Renaming a monitor or changing its group clears its history.

Editing the files by hand still works, but Gatus exits if the result is invalid.

### 6. Updating Gatus

The editor contains its own copy of Gatus for checking changes, so update both together:

```bash
docker compose pull gatus-public gatus-private
docker compose build --pull editor
docker compose up -d
```

## Logging in with Authentik

One Authentik login can lock both the editor and the private dashboard. The public dashboard stays open.

1. In Authentik, create an application with the slug `status` and an **OAuth2/OpenID** provider:
   - Client type: confidential
   - Grant type: authorization code
   - Signing key: choose one, such as the self-signed certificate. Gatus rejects logins without it.
   - Redirect URIs (strict, type authorization):
     - `https://status-edit.example.com/callback`
     - `https://status-private.example.com/authorization-code/callback`
2. On the application, bind the users or group you want to allow. Without a binding, everyone with an Authentik account can edit your monitors.
3. Copy the client ID and secret into `.env` with the issuer, `https://auth.example.com/application/o/status/`.
4. Add the `security` section from `config-example/private/global.yml` to `private-config/global.yml`, with your private dashboard's address. Copy its `custom-css` too if you want an orange "Login with Authentik" button instead of "Login with OIDC".
5. Run `docker compose up -d --build`.

Logins last 8 hours, so removing someone in Authentik can take that long to lock them out. Restart both services to do it at once: `docker compose restart editor gatus-private`.

**If Authentik is down:** open `/password` on the editor and log in as `admin` with `EDITOR_PASSWORD`. The private dashboard has no backup login. It keeps running, but if it restarts or its config changes it stops checking monitors until Authentik is back. To run it without Authentik, remove the `security` section.

Even with a login, Gatus leaves its badges, charts and uptime numbers open to anyone who knows a monitor's name and group.

## Upgrading from the version without an editor

Take a snapshot of the container first. Then, in the project directory:

```bash
mkdir -p public-config/endpoints backups
mv public-config/apps.yml public-config/endpoints/
cp .env.example .env
id -u; id -g
```

1. Fill in `.env`, using the two numbers printed above for `EDITOR_UID` and `EDITOR_GID`.
2. Make sure that user owns the files: `chown -R <uid>:<gid> public-config private-config backups`.
3. Add an "Edit" button under `ui.buttons` in the private config, as in `config-example/private/global.yml`.
4. Run `docker compose up -d --build`.
5. Point your reverse proxy at port 8082 for the address in `EDITOR_URL`.

Existing history is kept.

## File Structure

```text
status-check/
├── public-config/          # gitignored
│   ├── global.yml          # Public dashboard settings
│   └── endpoints/          # Monitors shown on both dashboards
├── private-config/         # gitignored: private dashboard settings and monitors
├── backups/                # gitignored: files as they were before each save
├── config-example/         # Example templates to copy from
├── editor/                 # The web editor (FastAPI)
├── tooling/                # Settings for each development tool, one file each
│   └── scripts/            # Our own code checks, run by tox
├── docs/                   # Design notes
├── .github/                # GitHub checks, releases and branch syncing
├── .env.example            # Template for .env
├── environment.yml         # Conda environment for development
├── Makefile                # Shortcuts for the conda environment
└── compose.yml
```

## Developing the editor

You need conda, Docker and [uv](https://docs.astral.sh/uv/getting-started/installation/). With `conda_name` set in `.env`, create the environment and activate it by that name:

```bash
make conda
conda activate status
```

Run these from the repo root with [tox](https://tox.wiki):

```bash
tox                     # lint, types, tests, format and duplicate code checks
tox -e format           # fix formatting
tox -e all              # fix formatting, then run the checks above, our own checks and a secret scan
tox -e no-classes-check # just the class check
```

The settings for each tool are in `tooling/`. Tox finds its file through `TOX_CONFIG_FILE`, which `environment.yml` sets in the conda environment. If your environment is older than that setting, add it once and reactivate:

```bash
make tox-config
```

Our own checks in `tooling/scripts/` reject Python classes and `import` lines that could be combined into one.

Without conda, use `tox -c tooling/tox.toml`. You also need Node.js for `npx`.

The tests use a real `gatus` binary. The first run copies it out of the Docker image into `.gatus_cache/`; delete that folder to pick up a newer Gatus.

## GitHub automation

Every pull request, and every push to `main` or `dev`, runs the tests, lint, duplicate code, secret and workflow security checks.

| When                     | What happens                                                                                             |
| ------------------------ | -------------------------------------------------------------------------------------------------------- |
| A pull request is opened | Its description, labels and assignees are filled in                                                      |
| Push to `main`           | A new version is released if anything changed, and `main` is merged into `dev`                           |
| Push to `dev`            | `dev` is merged into every other branch except `main`                                                    |
| Sundays at 05:00 UTC     | `dev` is merged into `main`                                                                              |
| Weekly                   | Dependabot opens pull requests against `dev` for outdated GitHub Actions and `requirements.txt` packages |

A merge conflict opens an issue instead. The merges need a `GH_PAT` repository secret: a token that can write to this repository's contents and issues.

Release versions follow the commit messages: `feat:` raises the minor version, `!` or `BREAKING CHANGE:` the major version, and anything else the patch version.

## Stopping the Service

```bash
docker compose down
```

To also remove the stored uptime data:

```bash
docker compose down -v
```
