---
name: simple-dash-operator
description: Operate, configure, publish, and troubleshoot this Simple Dash homelab dashboard. Use when a user asks another agent/team member how to run scans, edit config, use .env, Docker, snapshots, or debug the local dashboard.
---

# Simple Dash Operator

Use this skill for day-to-day interaction with the Simple Dash repository.

## Core rules

1. Speak in Russian unless the user asks otherwise.
2. Before changing user-facing behavior, commands, Docker, config schema, UI, or workflow, also update both `README.md` (English) and `README.ru.md` (Russian) — they are translations of each other.
3. Never commit/generated private runtime files:
   - `.env`
   - `dashboard_config.local.json`
   - `dashboard_overrides.json`
   - `index.html`
   - `data.json`
   - `*.state.json`
4. Use `dashboard_config.local.json` for private local network details. The public `dashboard_config.json` is an example config.
5. Do not add a default full `1-65535` scan workflow. Use `ports_catalog.json` and optional targeted `PORTS` ranges.
6. ICMP/ARP may be used for host discovery, but do not show ping as service status in the UI.

## Main workflow for a new contributor/operator

```bash
cp .env.example .env
cp dashboard_config.json dashboard_config.local.json
just validate
just dev
```

Open:

```text
http://localhost:8080
```

## Reading the dashboard (command center UI)

The page is a single result list with scope buttons: **Attention** (failing/auth/slow probes and their machines; opens first when anything needs review), **All**, **Machines**, **Services**, **Links**. The search line accepts free text plus structured tokens:

```text
type:machine|service|link   status:online|auth|offline|error|unknown
subnet:192.168.1.0/24       port:443        tag:infrastructure
```

Hotkeys: `/` or `Cmd/Ctrl+K` focuses the search, `Esc` clears, `Enter` opens the first visible result. `data.json` in the header is the same inventory as JSON. ICMP/ARP discovery is never shown as service status — statuses come from TCP/HTTP probes only.

## Profiles

One repo can serve several environments. `PROFILE=homelab just dev` reads `configs/homelab.json`, overlays `dashboard_overrides.homelab.json`, and writes to `out/homelab/`. Without `PROFILE`, the default `dashboard_config.json` + `dashboard_config.local.json` + `dashboard_overrides.json` chain applies. Built-in defaults already cover common ports, so configs stay minimal — list only services you add, rename, or regroup. Only canonical config keys are supported (`subnets`, `manual_services`, `duplicates`, `url`, `name`).

Edit `.env` for runtime knobs:

```dotenv
SUBNETS=192.168.1.0/24,192.168.2.0/24
DISCOVER_PORTS=common
HOST_DISCOVERY=arp
PORT_CONCURRENCY=512
HTTP_PORT=8080
```

Edit `dashboard_config.local.json` for persistent local customizations:

- subnets;
- manual services;
- bookmarks;
- groups;
- duplicate device groups;
- host/service overrides.

## Frequent commands

```bash
just dev          # watcher + local web server
just generate     # one-shot index.html + data.json
just serve        # serve already generated files
just validate     # Python/JSON validation
just test         # stdlib unittest suite
just postman-test # Newman smoke tests against a running dashboard
just stop-local   # kill leftover local scanner/server
```

Snapshot workflows:

```bash
just snapshot
just snapshot-host 192.168.1.152
PORTS="8000-9000,32400" just snapshot-host 192.168.1.152
```

Single host debug:

```bash
just scan-host 192.168.1.152
PORTS="22,80,443,8000-9000" just scan-host 192.168.1.152
```

Docker:

```bash
just docker-up
just docker-logs
just docker-down
```

Docker reads the same `.env` variables via `docker-compose.yml` interpolation.

## Troubleshooting

Port busy:

```bash
just stop-local
lsof -nP -iTCP:8080 -sTCP:LISTEN
```

Network scan too noisy/slow:

```bash
PORT_CONCURRENCY=128 CONCURRENCY=32 just generate
```

Need hosts that have no scanned open ports:

```bash
HOST_DISCOVERY=arp,icmp just generate
```

Missing specific service on one host:

```bash
PORTS="8000-9000,32400" just scan-host 192.168.1.152
```

## Validation before handoff

Run at least:

```bash
just validate
just test
```

For GitHub readiness also check ignored/generated files:

```bash
git status --short --ignored
```
