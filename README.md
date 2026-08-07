**English** · [Русский](README.ru.md)

# Simple Dash

> A static, Homer-like dashboard for your homelab: service auto-discovery, manual links, bookmarks, status checks, application fingerprinting, and a one-container Docker run that re-scans every minute.

![Static](https://img.shields.io/badge/static-HTML%20%2B%20JSON-79f2c0)
![No backend](https://img.shields.io/badge/backend-none-7cc7ff)
![Docker](https://img.shields.io/badge/docker-ready-2496ed)
![Python](https://img.shields.io/badge/python-3.12%2B-ffd166)
[![Release](https://img.shields.io/github/v/release/dream-x/simple_dash)](https://github.com/dream-x/simple_dash/releases)

> ⚠️ The dashboard exposes network topology (IPs, MACs, hostnames, banners) **without authentication**. Use it inside the LAN only — do not forward port 8080 through NAT and do not bind it to a public IP.

---

## Features

- port auto-discovery in one or more subnets;
- host discovery via ARP and/or ICMP, so machines without open scanned ports still show up;
- manual services and bookmarks, always rendered and probed;
- statuses `online | auth | offline | error | unknown` without ping (TCP connect + HTTP probe);
- service fingerprinting: HTTP status, `<title>`, `Server`/`X-Powered-By`, TCP banner, reverse DNS, NetBIOS;
- known-app detection: Home Assistant, Grafana, Prometheus, Portainer, Proxmox, OpenWrt, MikroTik, TrueNAS, Jellyfin, Plex, Pi-hole, AdGuard, and more;
- favicons and icons on cards;
- operator-first command center with attention, machine, service, and link scopes plus structured search;
- duplicate groups: tag one physical device that lives on multiple IPs in different VLANs;
- snapshot of discovered hosts into an editable `dashboard_overrides.json`;
- watch mode rewrites files only when something actually changed;
- Docker + healthcheck.

## Command center

The generated dashboard opens on **Attention** when a probe needs review; otherwise it opens on **All**. The left rail summarizes network health and lets you jump to a subnet. Machine rows that need review show an alert count and an amber node indicator; machines expand in place, while service and bookmark rows open their targets directly.

Search accepts free text plus structured tokens:

```text
type:machine | service | link
status:online | auth | offline | error | unknown
subnet:192.168.140.0/24
port:22 | 443 | 8123
tag:infrastructure | media
```

Use the scope buttons to switch result types and the suggested queries for common checks. The unfiltered **All** scope shows the first 24 rows; **Load all results** reveals the rest. Press `/` or `Cmd/Ctrl+K` to focus the command line, `Esc` to clear it, and `Enter` to open the first visible result. The `data.json` link in the header exposes the same generated inventory as JSON.

---

## Quick start

### Prebuilt Docker image (fastest)

Multi-arch images (amd64/arm64) are published to GHCR on every release:

```bash
docker run -d --name simple-dash \
  -p 8080:8080 \
  -e SUBNETS="192.168.1.0/24" \
  -v "$PWD/data:/data" \
  ghcr.io/dream-x/simple_dash:latest
```

Open http://localhost:8080 — the container re-scans `SUBNETS` every 60 seconds. Config lives in `./data/`: `dashboard_config.json` and `ports_catalog.json` are seeded there on first run; edit them and the next scan picks the changes up. Pin a version with `ghcr.io/dream-x/simple_dash:1.0.0`. On Linux, add `--network host` if you want `HOST_DISCOVERY=arp` to see machines without open ports (bridge networking hides the LAN ARP table; the TCP port scan works either way).

### From source

```bash
brew install just
cp .env.example .env
cp dashboard_config.json dashboard_config.local.json
just validate
just dev
```

For named environments, keep private configs in `configs/` and set `PROFILE`:

```bash
mkdir -p configs
cp dashboard_config.json configs/homelab.json
cp dashboard_config.json configs/internal.json
cp dashboard_config.json configs/external.json
PROFILE=homelab just dev
PROFILE=internal just generate
PROFILE=external just generate
```

Open:

```text
http://localhost:8080
```

Source files:

- `.env` — runtime knobs (subnets, UI port, discovery, concurrency, active `PROFILE`);
- `dashboard_config.local.json` — your private local setup for the default no-profile run;
- `configs/<profile>.json` — primary config for a named profile such as `homelab`, `internal`, or `external`;
- `dashboard_config.json` — safe public example, committed to git;
- `dashboard_overrides.json` / `dashboard_overrides.<profile>.json` — discovered-host overlays written by snapshots.

---

## Commands

```bash
just --list
```

| Command | What it does |
|---|---|
| `just dev` | watcher + local HTTP server |
| `just generate` | one-shot scan → active `index.html` + `data.json` output |
| `just watch` | re-scan every `SCAN_INTERVAL` seconds, rewrite only on change |
| `just serve` | serve already-generated files (no noisy BrokenPipe) |
| `just stop-local` | stop locally tracked processes via PID files in `.pids/` |
| `just validate` | compile Python, check `docker-entrypoint.sh`, and validate active config/overlay/catalog/Postman JSON |
| `just test` | run unit tests (stdlib `unittest`, no extra deps) |
| `just postman-test` | run the Postman collection against a running dashboard via Newman |
| `just clean` | remove active `index.html`, `data.json`, `*.state.json` output |
| `just scan-host 192.168.1.10` | scan a single host with catalog ports |
| `just snapshot` | save discovered state into the active overlay |
| `just snapshot-host 192.168.1.10` | snapshot a single host into the active overlay |
| `just docker-up` / `docker-down` / `docker-logs` / `docker-restart` / `docker-shell` | Docker wrappers |

Set `PROFILE` on any Just command to select a named environment. For example, `PROFILE=homelab just dev` reads `configs/homelab.json`, overlays `dashboard_overrides.homelab.json`, and writes local output to `out/homelab/index.html` with `data.json` beside it. Use `PROFILE=internal ...` and `PROFILE=external ...` the same way. Without `PROFILE`, commands keep using `dashboard_config.json` + `dashboard_config.local.json` + `dashboard_overrides.json` and write `index.html`/`data.json` in the project root.

Extra ports/ranges go through `PORTS`:

```bash
PORTS="1883,32400,8000-9000" just scan-host 192.168.1.152
PORTS="8000-9000,32400" just snapshot-host 192.168.1.152
```

---

## `.env`

`Justfile` auto-loads `.env` (`set dotenv-load := true`); `docker-compose.yml` interpolates the same variables.

| Variable | Default | Purpose |
|---|---|---|
| `HTTP_PORT` | `8080` | host port for `just dev`/`serve` and Docker mapping |
| `PORT` | `8080` | container internal port |
| `SUBNETS` | empty | comma-separated subnets; empty = use config |
| `SCAN_INTERVAL` | `60` | watch-mode interval in seconds |
| `DISCOVER_PORTS` | `common` | `none` or `common` (loads `ports_catalog.json`) |
| `PORTS` | empty | extra ports/ranges, e.g. `8000-9000,32400` |
| `HOST_DISCOVERY` | `arp` | `none`, `arp`, `icmp`, `arp,icmp` |
| `CONCURRENCY` / `PORT_CONCURRENCY` / `DISCOVERY_CONCURRENCY` | `64` / `512` / `128` | parallelism |
| `*_TIMEOUT` (`PORT`, `SERVICE`, `DNS`, `NETBIOS`, `ARP`, `DISCOVERY`) | seconds | timeouts |
| `PROFILE` | empty | named environment; e.g. `homelab` maps to `configs/homelab.json`, `dashboard_overrides.homelab.json`, and local `out/homelab/` output |
| `CONFIG` | empty | explicit config path; with `PROFILE`, overrides the default `configs/<profile>.json` primary config |
| `OVERRIDES` | auto | Just overlay path; default is `dashboard_overrides.json` or `dashboard_overrides.<profile>.json` |
| `OUTPUT_DIR` / `OUTPUT` | `.` / `index.html` or `out/<profile>/` / `out/<profile>/index.html` | local output directory/file; an explicit `OUTPUT` also selects its parent directory for `serve` and `clean` |
| `SNAPSHOT_OUTPUT` | same as `OVERRIDES` | where `just snapshot*` writes discovered-host overlay data |
| `EXTRA_ARGS` | empty | extra raw CLI flags for `generate_dashboard.py` |
| `NEWMAN` | `newman` | Newman executable used by `just postman-test` |
| `POSTMAN_BASE_URL` | `http://127.0.0.1:<HTTP_PORT>` | dashboard URL tested by the Postman collection |

Concurrency and timeout values must be positive. `--watch-interval` is non-negative (`0` means one-shot), and `HOST_DISCOVERY` rejects unknown modes or `none` combined with another mode.

---

## Configuration

Without a profile, three sources are merged in a strict order:

```text
dashboard_config.json          public example, committed to git
  ⬇ override
dashboard_config.local.json    private local config, gitignored
  ⬇ overlay (snapshot)
dashboard_overrides.json       snapshot of discovered hosts/services
```

All three are optional. `services`/`manual_services`/`bookmarks`/`groups`/`hosts` are merged (later layers append to earlier ones). `subnets` behave specially:

- `.local.json` **overwrites** `subnets` from the public `.json`;
- `dashboard_overrides.json` **never** overwrites `subnets` (it is a data snapshot, not a config source).

With `PROFILE=homelab` or `--profile homelab`, the named profile replaces the default primary/local pair:

```text
configs/homelab.json           primary profile config
  ⬇ overlay (snapshot)
dashboard_overrides.homelab.json
```

Just defaults local output for that profile to `out/homelab/index.html` and `out/homelab/data.json`. Use the same pattern for `PROFILE=internal` and `PROFILE=external`.

Direct CLI flags:

- `--profile NAME` defaults the primary config to `configs/NAME.json` and the overlay to `dashboard_overrides.NAME.json`; names may contain letters, numbers, dots, dashes, and underscores;
- `--config PATH` supplies an explicit primary config; with `--profile`, the named overlay still applies unless `--overrides` is also set;
- `--overrides PATH` supplies an explicit overlay path.

For direct CLI runs, pass `--output` yourself when you want the same profile output layout as Just:

```bash
python3 generate_dashboard.py --profile homelab --output out/homelab/index.html
python3 generate_dashboard.py --profile internal --output out/internal/index.html
python3 generate_dashboard.py --profile external --config configs/external.json --overrides dashboard_overrides.external.json --output out/external/index.html
```

### Subnets, services, manual links

```json
{
  "subnets": ["192.168.1.0/24", "192.168.2.0/24"],
  "groups": [
    {"name": "Infrastructure", "icon": "🖧"},
    {"name": "Web", "icon": "🌐"},
    {"name": "Smart Home", "icon": "🏠"}
  ],
  "services": [
    {"port": 80, "name": "HTTP", "protocol": "http", "icon": "🌐", "group": "Web", "favicon": true},
    {"port": 8123, "name": "Home Assistant", "protocol": "http", "icon": "🏠", "group": "Smart Home", "favicon": true}
  ],
  "manual_services": [
    {"name": "Router", "url": "http://192.168.1.1", "group": "Infrastructure", "icon": "📡", "favicon": true}
  ],
  "bookmarks": [
    {"group": "Cloud", "items": [
      {"name": "GitHub", "url": "https://github.com"},
      {"name": "Cloudflare", "url": "https://dash.cloudflare.com", "icon": "☁"}
    ]}
  ],
  "hosts": {
    "192.168.1.1": {
      "name": "Router",
      "services": [
        {"port": 80, "name": "Router UI", "protocol": "http", "icon": "📡", "group": "Infrastructure"}
      ]
    },
    "aa:bb:cc:dd:ee:ff": "NAS"
  },
  "duplicates": [
    {"id": "main-router", "name": "Main Router", "hosts": ["192.168.10.1", "192.168.20.1"]}
  ]
}
```

`services` / `manual_services` / `bookmarks` fields:

| Field | Description |
|---|---|
| `port` | TCP port (for `services` only) |
| `name` | display name |
| `url` | custom link; `{ip}` and `{port}` templates supported (`services`); for `manual_services`/`bookmarks` — a regular URL |
| `protocol` | `http`, `https`, or empty |
| `icon` | emoji, URL, or icon path |
| `group` | section/category |
| `tags` | string array, used by filters/search |
| `favicon` | try the service's favicon |

URLs in `services`, `manual_services`, and `bookmarks` are validated: `http://`, `https://`, `mailto:`, `tel:`, and custom `<scheme>://...` links are accepted. Script-capable `javascript:`, `data:`, and `vbscript:` schemes are rejected case-insensitively.

The built-in defaults already cover common ports (22, 80, 443, 3000, 5000, 8000, 8080, 8123, 8443, 9000, 9090), so `services` only needs entries you want to add, rename, or regroup — the shipped `dashboard_config.json` is a minimal example.

Manual services and auto-discovery never duplicate each other: when a `manual_services` URL points at a host and port the scan already found open, only the discovered row is shown (with live probe data). If the port stops answering, the manual row comes back and shows the outage.

`duplicates` mark one physical device with multiple IPs — cards show a `duplicate: <name>` badge.

### Snapshot

```bash
just snapshot                          # all subnets
just snapshot-host 192.168.1.152       # one host
PORTS="8000-9000" just snapshot-host 192.168.1.152
```

Creates/updates the active overlay (`dashboard_overrides.json`, or `dashboard_overrides.<profile>.json` with `PROFILE`) — the list of found hosts and their services. Edit by hand: names, groups, icons, protocol/url, tags, favicon. On the next run it is layered on top of the active config.

### Known-ports catalog

`ports_catalog.json` is the homelab port reference used by `DISCOVER_PORTS=common`. Extend/edit freely; fields match those of `services`.

---

## Result scopes

- **Attention** — probes and machines that need review: failures, auth walls, slow responses; the dashboard opens here whenever something needs a look;
- **All** — machines, services, and links in one list;
- **Machines** — each physical host as an expandable row with hostname, IP, MAC, ports, and services;
- **Services** — every discovered and manual service as a launchable row;
- **Links** — bookmarks from the config.

Search works in every scope: IP, hostname, MAC, port, service, fingerprint, group, duplicate group — plus the structured tokens from the Command center section.

---

## Docker

Prebuilt images live at `ghcr.io/dream-x/simple_dash` (`latest`, plus `1`, `1.0`, `1.0.0`-style semver tags — see the Quick start for a `docker run` one-liner):

```bash
docker pull ghcr.io/dream-x/simple_dash:latest
```

`docker-compose.yml` builds the image locally and reads values from `.env` via `${VAR:-default}`. To run the published image instead, replace `build: .` with `image: ghcr.io/dream-x/simple_dash:latest`.

```bash
just docker-up       # build + up -d
just docker-logs     # follow logs
just docker-down     # stop
just docker-restart  # restart
just docker-shell    # sh inside the container
```

The `./data:/data` volume holds the runtime config. On first launch without `PROFILE`, the container seeds `dashboard_config.json` and `ports_catalog.json` into `/data/`; it uses `/data/dashboard_overrides.json` if present and writes `/data/index.html` plus `/data/data.json`.

Docker also accepts one active `PROFILE` per container. `PROFILE=homelab just docker-up` reads `/data/configs/homelab.json`, overlays `/data/dashboard_overrides.homelab.json`, and writes `/data/index.html` plus `/data/data.json`. Run `PROFILE=internal ...` or `PROFILE=external ...` with separate ports/containers if you need those dashboards at the same time.

`docker-entrypoint.sh` forwards env vars to `generate_dashboard.py` as CLI flags (`PROFILE`, `CONFIG`, `OVERRIDES`, `DISCOVER_PORTS`, `PORTS`, `HOST_DISCOVERY`, concurrency, timeouts, `EXTRA_ARGS`). Structured values stay single arguments, so paths and comma-separated values may contain spaces; only `EXTRA_ARGS` is intentionally word-split into multiple flags.

---

## JSON API

Every run produces `data.json` next to `index.html`:

```text
http://localhost:8080/data.json
```

It contains subnets, ports, discovered hosts, services, statuses, HTTP codes, fingerprints, manual services, bookmarks, groups, and duplicates.

---

## Postman / Newman

Import `postman/simple-dash.postman_collection.json` and `postman/local.postman_environment.json` into Postman, select **Simple Dash local**, and run the collection. Change its `baseUrl` environment variable when the dashboard is not on `http://127.0.0.1:8080`.

For a repeatable CLI run, install Newman once (`npm install -g newman`), start the dashboard in one terminal, and run the collection in another:

```bash
just dev

# Another terminal
just postman-test
POSTMAN_BASE_URL=http://127.0.0.1:8090 just postman-test
```

The collection checks `/`, `/data.json`, and `/assets/simple-dash-logo.svg`: HTTP status/content type, the top-level JSON contract, host record fields, and the absence of executable URL schemes.

---

## Watch mode

```bash
just watch                 # standalone
SCAN_INTERVAL=60 just dev  # together with the server
```

If the result is unchanged, files are not rewritten:

```text
No changes: 10 host(s), 17 discovered. Output was not rewritten
```

On errors (network down, bad config) the interval doubles up to `8× nominal`, then resets on the next successful pass.

---

## Project layout

```text
generate_dashboard.py    main generator
serve_dashboard.py       quiet static server (suppresses BrokenPipe tracebacks)
dashboard_config.json    public config example
configs/                 private named profile configs, e.g. homelab/internal/external
dashboard_overrides*.json discovered-host overlays
out/                     local profile output (`out/<profile>/index.html`)
ports_catalog.json       homelab known-ports catalog
docker-compose.yml       Docker
docker-entrypoint.sh     watcher + serve_dashboard.py inside the container
Dockerfile
Justfile                 task runner, loads .env
.env.example             runtime-variables template
tests/                   unit tests (stdlib unittest)
postman/                Postman collection and local environment
.github/workflows/       CI and Docker image publishing
.pi/skills/              project skills for agents
AGENTS.md                agent instructions
```

Never committed: `.env`, `dashboard_config.local.json`, `configs/*.json`, `dashboard_overrides.json`, `dashboard_overrides.*.json`, `index.html`, `data.json`, `out/`, `*.state.json`, `.pids/`, `__pycache__/`.

---

## Why no ping

Ping is not used as a status indicator in the UI. The dashboard probes real services — TCP connect, HTTP/HTTPS response, HTTP status, TCP banner. ICMP/ARP are used only for host discovery (optional), so machines without open scanned ports still appear.

---

## Troubleshooting

**`just: command not found`** → `brew install just`.

**No devices visible** → check the subnets in your config, that the relevant ports are in `services` or `PORTS`, and that the firewall is not blocking.

**`Address already in use`** → `just stop-local`, or use a different port: `HTTP_PORT=8090 just dev`.

**Scan hangs / runs too long** → reduce parallelism: `PORT_CONCURRENCY=128 CONCURRENCY=32 just generate`. For multiple `/24` networks prefer `DISCOVER_PORTS=common`, and probe targeted ports via `PORTS` on a single IP.

**A host has more ports than were found** → full scan of one IP: `PORTS="1-65535" just scan-host 192.168.1.152`. If you like the result, persist it: `just snapshot-host 192.168.1.152`.

**Docker can't find the config** → no-profile Docker uses `./data/dashboard_config.json`; `PROFILE=homelab` uses `./data/configs/homelab.json` and still writes `./data/index.html`. If the no-profile config is absent, the container seeds the default from the image on the next restart; profile configs are private and should be created under `./data/configs/`.

---

## Releases

Pushing a `v*` tag (e.g. `v0.1.0`) triggers `.github/workflows/docker-image.yml`:

1. unit tests run as a gate;
2. multi-arch image is built and pushed to `ghcr.io/<owner>/<repo>:<tag>` and `:latest`;
3. a GitHub Release is created automatically with auto-generated notes and the image pull command.

```bash
git tag v0.1.0
git push origin v0.1.0
```

Manual `workflow_dispatch` rebuilds the image but skips the GitHub Release step (no tag context).

---

## Contributing

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). In short: standard library only, Python 3.12+, keep both READMEs in sync, and run `just validate` and `just test` before opening a PR.

---

## License

MIT. See `LICENSE`.
