# Status Check

A self-hosted status page powered by [Gatus](https://github.com/TwiN/gatus), deployed via Docker Compose. Monitors HTTP, TCP, UDP, and ICMP endpoints and displays their status on a dashboard.

## Prerequisites

- [Docker](https://docs.docker.com/get-docker/) and [Docker Compose](https://docs.docker.com/compose/install/) installed on your server

## Setup

### 1. Clone the repository

```bash
git clone <your-repo-url>
cd status-check
```

### 2. Create your config directory

The `config/` directory is gitignored to keep your personal endpoints private. Copy the example templates to get started:

```bash
cp -r config-example/ config/
```

### 3. Configure your endpoints

The config directory supports multiple YAML files — Gatus merges them all at startup. The example templates give you a starting structure:

#### `config/global.yml` — UI and storage settings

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

| Field | Description |
| --- | --- |
| `ui.title` | Browser tab title |
| `ui.header` | Dashboard heading |
| `ui.logo` | URL to your logo image |
| `ui.link` | Clicking the logo links here |
| `ui.dashboard-subheading` | Subtitle shown on the dashboard |
| `storage.path` | Path inside the container for the SQLite DB (leave as `/data/data.db`) |

#### `config/core.yml` and `config/apps.yml` — Endpoint definitions

Each endpoint block follows this structure:

```yaml
endpoints:
  - name: My Service          # Display name on the dashboard
    group: public             # Groups endpoints into sections
    url: "https://example.com"
    interval: 5m              # How often to check
    conditions:
      - "[STATUS] == 200"     # Assert HTTP status code
```

**Supported URL schemes:**

| Scheme | Example | Use case |
| --- | --- | --- |
| `https://` / `http://` | `https://example.com` | Web services |
| `tcp://` | `tcp://192.168.1.10:8006` | TCP port checks |
| `udp://` | `udp://vpn.example.com:51820` | UDP port checks |
| `icmp://` | `icmp://192.168.1.100` | Ping / ICMP |

**Common conditions:**

| Condition | Description |
| --- | --- |
| `[STATUS] == 200` | HTTP response code equals 200 |
| `[CONNECTED] == true` | TCP/UDP/ICMP connection succeeded |
| `[BODY] == pat(*some text*)` | Response body matches a wildcard pattern |
| `[RESPONSE_TIME] < 1000` | Response time under 1000ms |

### 4. Start the service

```bash
docker compose up -d
```

The dashboard will be available at `http://localhost:8080`.

To follow logs:

```bash
docker compose logs -f
```

### 5. Updating config

Gatus watches the config directory for changes. After editing any YAML file, restart the container to apply:

```bash
docker compose restart gatus
```

## File Structure

```text
status-check/
├── config/               # Your actual config (gitignored)
│   ├── global.yml        # UI settings and storage
│   ├── core.yml          # Core infrastructure endpoints
│   └── apps.yml          # Application endpoints
├── config-example/       # Example templates to copy from
│   ├── global.yml
│   ├── core.yml
│   └── apps.yml
└── docker-compose.yml    # Docker Compose service definition
```

## Adding More Endpoints

You can split your endpoints across as many YAML files as you like inside `config/`. Gatus will load and merge all `.yml` files in the directory. For example, you could have:

- `config/networking.yml` — routers, VPNs, firewalls
- `config/databases.yml` — database hosts
- `config/apps.yml` — web applications

Each file just needs a top-level `endpoints:` key.

## Stopping the Service

```bash
docker compose down
```

To also remove the stored uptime data:

```bash
docker compose down -v
```
