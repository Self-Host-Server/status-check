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

Log in to the editor as `admin` with your `EDITOR_PASSWORD`. Saving only works from the exact address in `EDITOR_URL`. Put the editor behind an HTTPS reverse proxy; do not expose port 8082 to the internet directly.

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
├── tooling/                # Dependencies, linters, tests and formatters, one file each
└── compose.yml
```

## Developing the editor

The tests use a real `gatus` binary, copied out of the image:

```bash
id=$(docker create twinproduction/gatus:latest)
docker cp "$id":/gatus /tmp/gatus && docker rm "$id"
```

Every tool has its own file in `tooling/`, and all of them run through [tox](https://tox.wiki):

```bash
GATUS_BINARY=/tmp/gatus uvx tox -c tooling/tox.toml  # lint, types, tests and format checks
uvx tox -c tooling/tox.toml -e format              # fix formatting
```

## Stopping the Service

```bash
docker compose down
```

To also remove the stored uptime data:

```bash
docker compose down -v
```
