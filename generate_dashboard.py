#!/usr/bin/env python3
"""Generate a static Homer-like LAN dashboard.

No third-party dependencies.

Usage:
  python3 generate_dashboard.py                         # config subnets or 192.168.1.0/24
  python3 generate_dashboard.py 192.168.1.0/24
  python3 generate_dashboard.py 192.168.1.0/24,192.168.2.0/24
  python3 generate_dashboard.py --watch-interval 60
  python3 generate_dashboard.py --ports 22,80,443,3000,8123 --output index.html

Config file (auto-loaded from ./dashboard_config.json if it exists):
  {
    "subnets": ["192.168.1.0/24", "192.168.2.0/24"],
    "groups": [
      {"name": "Infrastructure", "icon": "🖧"},
      {"name": "Smart Home", "icon": "🏠"}
    ],
    "services": [
      {"port": 80, "name": "HTTP", "protocol": "http", "group": "Web", "favicon": true},
      {"port": 443, "name": "HTTPS", "protocol": "https", "group": "Web", "favicon": true},
      {"port": 8123, "name": "Home Assistant", "protocol": "http", "group": "Smart Home"}
    ],
    "manual_services": [
      {"name": "Router", "url": "http://192.168.1.1", "group": "Infrastructure", "icon": "🌐", "tags": ["router"]}
    ],
    "bookmarks": [
      {"group": "Cloud", "items": [{"name": "GitHub", "url": "https://github.com", "icon": ""}]}
    ],
    "hosts": {
      "192.168.1.1": {
        "name": "Router",
        "services": [{"port": 80, "name": "Router UI", "protocol": "http"}]
      },
      "aa:bb:cc:dd:ee:ff": "NAS"
    }
  }
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import ipaddress
import json
import math
import os
import re
import socket
import ssl
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Iterator
from urllib.parse import urlparse

DEFAULT_SUBNET = ipaddress.ip_network("192.168.1.0/24", strict=False)
DEFAULT_CONFIG_PATH = Path("dashboard_config.json")
DEFAULT_LOCAL_CONFIG_PATH = Path("dashboard_config.local.json")
DEFAULT_OVERRIDES_PATH = Path("dashboard_overrides.json")
DEFAULT_PROFILE_CONFIG_DIR = Path("configs")
DEFAULT_PORTS_CATALOG_PATH = Path("ports_catalog.json")
PROFILE_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")

SIMPLE_DASH_LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 280 72" role="img" aria-labelledby="title desc">
  <title id="title">Simple Dash</title>
  <desc id="desc">Simple Dash homelab dashboard logo</desc>
  <rect width="280" height="72" fill="#0d1116"/>
  <path d="M16 12h48v48H16z" fill="#212730" stroke="#757d89"/>
  <path d="M29 43 40 21l11 22" fill="none" stroke="#e86a52" stroke-width="5" stroke-linecap="square" stroke-linejoin="miter"/>
  <path d="M33 36h14" stroke="#d5d8db" stroke-width="5"/>
  <circle cx="40" cy="21" r="4" fill="#72e89d"/>
  <circle cx="29" cy="43" r="4" fill="#6a9fcc"/>
  <circle cx="51" cy="43" r="4" fill="#f7cf68"/>
  <text x="78" y="32" fill="#d5d8db" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="19" font-weight="700" letter-spacing="1.2">SIMPLE</text>
  <text x="78" y="55" fill="#e86a52" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="19" font-weight="700" letter-spacing="1.2">DASH</text>
</svg>
"""

SIMPLE_DASH_FAVICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <rect width="64" height="64" fill="#0d1116"/>
  <rect x="8" y="8" width="48" height="48" fill="#212730" stroke="#757d89" stroke-width="2"/>
  <path d="M20 42 32 18l12 24" fill="none" stroke="#e86a52" stroke-width="6" stroke-linecap="square" stroke-linejoin="miter"/>
  <path d="M24 34h16" stroke="#d5d8db" stroke-width="5"/>
  <circle cx="32" cy="18" r="4" fill="#72e89d"/>
  <circle cx="20" cy="42" r="4" fill="#6a9fcc"/>
  <circle cx="44" cy="42" r="4" fill="#f7cf68"/>
</svg>
"""

GENERIC_SERVICE_NAMES = {"HTTP", "HTTPS", "APP", "DEV", "WEB", "PORT"}

# A probe at or above this latency is flagged for operator attention in the UI.
SLOW_LATENCY_MS = 250

DEFAULT_SERVICE_DEFS = [
    {"port": 22, "name": "SSH", "icon": "⌁", "group": "Infrastructure"},
    {"port": 80, "name": "HTTP", "protocol": "http", "icon": "🌐", "group": "Web", "favicon": True},
    {"port": 443, "name": "HTTPS", "protocol": "https", "icon": "🔒", "group": "Web", "favicon": True},
    {"port": 3000, "name": "Dev", "protocol": "http", "icon": "⚙", "group": "Apps", "favicon": True},
    {"port": 5000, "name": "App", "protocol": "http", "icon": "▣", "group": "Apps", "favicon": True},
    {"port": 8000, "name": "HTTP", "protocol": "http", "icon": "🌐", "group": "Web", "favicon": True},
    {"port": 8080, "name": "HTTP", "protocol": "http", "icon": "🌐", "group": "Web", "favicon": True},
    {"port": 8123, "name": "Home Assistant", "protocol": "http", "icon": "🏠", "group": "Smart Home", "favicon": True},
    {"port": 8443, "name": "HTTPS", "protocol": "https", "icon": "🔒", "group": "Web", "favicon": True},
    {"port": 9000, "name": "App", "protocol": "http", "icon": "▣", "group": "Apps", "favicon": True},
    {"port": 9090, "name": "Metrics", "protocol": "http", "icon": "📈", "group": "Monitoring", "favicon": True},
]

# Fast discovery profile: common homelab/router/NAS/dev/media/database ports.
# These ports are scanned in addition to configured services by default.
COMMON_DISCOVERY_PORTS = sorted({
    20, 21, 22, 23, 25, 53, 67, 68, 69, 80, 110, 111, 123, 135, 137, 138, 139, 143, 161, 162, 389, 443, 445,
    465, 500, 514, 515, 548, 554, 587, 631, 636, 873, 902, 989, 990, 993, 995, 1194, 1433, 1521, 1723, 1883,
    1900, 2049, 2375, 2376, 2379, 2380, 2483, 2484, 3000, 3001, 3306, 3389, 3478, 4000, 4040, 4222, 4369, 4500,
    5000, 5001, 5353, 5432, 5555, 5601, 5672, 5683, 5900, 5938, 5984, 6379, 6443, 6666, 6881, 7000, 7001, 7070,
    8000, 8001, 8006, 8008, 8080, 8081, 8082, 8086, 8090, 8096, 8123, 8124, 8200, 8222, 8333, 8443, 8444, 8883,
    8888, 9000, 9001, 9002, 9042, 9090, 9091, 9100, 9200, 9300, 9443, 9800, 9981, 9999, 10000, 10250, 11211,
    15672, 18888, 25565, 27017, 32400, 32768, 49152, 49153, 49154, 50000, 50001,
})

HTTP_PORTS = {80, 3000, 3001, 4000, 4040, 5000, 5001, 5601, 5984, 7000, 7001, 7070, 8000, 8001, 8006, 8008, 8080, 8081, 8082, 8086, 8090, 8096, 8123, 8124, 8200, 8222, 8888, 9000, 9001, 9002, 9090, 9091, 9100, 9200, 9443, 9800, 9981, 10000, 15672, 32400}
HTTPS_PORTS = {443, 4443, 6443, 8443, 8444, 8883, 9443}

APP_PATTERNS = [
    ("home assistant", "Home Assistant", "🏠"),
    ("grafana", "Grafana", "📊"),
    ("prometheus", "Prometheus", "📈"),
    ("portainer", "Portainer", "🐳"),
    ("proxmox", "Proxmox", "🖥"),
    ("openwrt", "OpenWrt", "📡"),
    ("routeros", "MikroTik RouterOS", "📡"),
    ("mikrotik", "MikroTik", "📡"),
    ("truenas", "TrueNAS", "🗄"),
    ("freenas", "TrueNAS", "🗄"),
    ("jellyfin", "Jellyfin", "🎬"),
    ("plex", "Plex", "🎞"),
    ("synology", "Synology", "🗄"),
    ("qbit", "qBittorrent", "⬇"),
    ("transmission", "Transmission", "⬇"),
    ("pi-hole", "Pi-hole", "🕳"),
    ("pihole", "Pi-hole", "🕳"),
    ("adguard", "AdGuard Home", "🛡"),
    ("nginx", "Nginx", "🟢"),
    ("apache", "Apache", "🪶"),
    ("caddy", "Caddy", "🟣"),
]


@dataclass
class Service:
    port: int
    name: str
    protocol: str = ""
    url: str = ""
    icon: str = "▣"
    group: str = "Discovered"
    tags: tuple[str, ...] = ()
    favicon: bool = False


@dataclass
class ManualService:
    id: str
    name: str
    url: str
    group: str = "Manual"
    icon: str = "★"
    tags: tuple[str, ...] = ()
    favicon: bool = True


@dataclass
class Bookmark:
    name: str
    url: str
    group: str = "Bookmarks"
    icon: str = "↗"
    tags: tuple[str, ...] = ()
    favicon: bool = False


@dataclass
class ProbeResult:
    status: str = "online"
    latency_ms: float | None = None
    http_status: int | None = None
    fingerprint: str = ""
    detected_app: str = ""
    detected_icon: str = ""
    protocol: str = ""
    error: str = ""


@dataclass
class Host:
    ip: str
    hostname: str
    mac: str
    open_ports: tuple[int, ...]
    probes: dict[int, ProbeResult] = field(default_factory=dict)


@dataclass
class DuplicateGroup:
    id: str
    name: str
    hosts: tuple[str, ...]


@dataclass
class DashboardConfig:
    services: dict[int, Service]
    host_names: dict[str, str]
    host_services: dict[str, dict[int, Service]]
    subnet_values: tuple[str, ...]
    manual_services: list[ManualService]
    bookmarks: list[Bookmark]
    groups: dict[str, str]
    duplicate_groups: list[DuplicateGroup]


@dataclass
class DashboardData:
    subnets: list[ipaddress.IPv4Network]
    ports: list[int]
    config: DashboardConfig
    hosts: list[Host]
    manual_status: dict[str, ProbeResult]


def normalize_mac(value: str) -> str:
    return value.strip().lower().replace("-", ":")


def slug(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9_.-]+", "-", value.strip().lower()).strip("-")
    return value or hashlib.sha1(value.encode()).hexdigest()[:10]


def parse_tags(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return tuple(item.strip() for item in value.split(",") if item.strip())
    if isinstance(value, list):
        return tuple(str(item).strip() for item in value if str(item).strip())
    return ()


def parse_port(value: Any, source: str) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError):
        raise SystemExit(f"Bad port in {source}: {value!r}") from None
    if not 1 <= port <= 65535:
        raise SystemExit(f"Bad port in {source}: {port}")
    return port


def guess_service_name(port: int) -> str:
    if port == 80:
        return "HTTP"
    if port == 443:
        return "HTTPS"
    try:
        return socket.getservbyport(port, "tcp").upper()
    except OSError:
        return f"Port {port}"


def default_protocol(port: int) -> str:
    if port in HTTPS_PORTS:
        return "https"
    if port in HTTP_PORTS:
        return "http"
    return ""


def service_from_dict(raw: dict[str, Any], source: str) -> Service:
    port = parse_port(raw.get("port"), source)
    name = str(raw.get("name") or guess_service_name(port)).strip() or guess_service_name(port)
    protocol = str(raw.get("protocol") or default_protocol(port)).strip().lower()
    url = str(raw.get("url") or "").strip()
    if protocol and protocol not in {"http", "https"}:
        raise SystemExit(f"Bad protocol for port {port} in {source}: {protocol!r}. Use http/https or leave it empty")
    if url and not is_safe_external_url(url):
        raise SystemExit(f"Service URL for port {port} in {source} has unsupported scheme: {url[:60]!r}")
    return Service(
        port=port,
        name=name,
        protocol=protocol,
        url=url,
        icon=str(raw.get("icon") or ("🔒" if protocol == "https" else "🌐" if protocol == "http" else "▣")),
        group=str(raw.get("group") or "Discovered").strip() or "Discovered",
        tags=parse_tags(raw.get("tags")),
        favicon=bool(raw.get("favicon", protocol in {"http", "https"} or port in {80, 443})),
    )


def parse_services(raw: Any, source: str) -> dict[int, Service]:
    services: dict[int, Service] = {}
    if raw is None:
        return services

    if isinstance(raw, list):
        for idx, item in enumerate(raw, start=1):
            if isinstance(item, int):
                port = parse_port(item, f"{source}: services[{idx}]")
                service = Service(port=port, name=guess_service_name(port), protocol=default_protocol(port), favicon=port in {80, 443})
            elif isinstance(item, dict):
                service = service_from_dict(item, f"{source}: services[{idx}]")
            else:
                raise SystemExit(f"Bad service entry in {source}: services[{idx}]")
            services[service.port] = service
        return services

    if isinstance(raw, dict):
        for key, value in raw.items():
            port = parse_port(key, source)
            if isinstance(value, dict):
                service = service_from_dict({**value, "port": port}, f"{source}: services.{key}")
            else:
                service = Service(port=port, name=str(value).strip() or guess_service_name(port), protocol=default_protocol(port), favicon=port in {80, 443})
            services[service.port] = service
        return services

    raise SystemExit(f"Bad services section in {source}. Use a list or an object")


def default_services() -> dict[int, Service]:
    return {service.port: service for service in (service_from_dict(item, "defaults") for item in DEFAULT_SERVICE_DEFS)}


def parse_groups(raw: Any) -> dict[str, str]:
    groups: dict[str, str] = {}
    if raw is None:
        return groups
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                groups[item] = "▦"
            elif isinstance(item, dict):
                name = str(item.get("name") or "").strip()
                if name:
                    groups[name] = str(item.get("icon") or "▦")
    elif isinstance(raw, dict):
        for name, icon in raw.items():
            if str(name).strip():
                groups[str(name).strip()] = str(icon or "▦")
    return groups


SAFE_URL_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*://")
BLOCKED_URL_SCHEMES = {"data", "javascript", "vbscript"}


def is_safe_external_url(url: str) -> bool:
    url = url.strip()
    scheme_match = re.match(r"^([a-zA-Z][a-zA-Z0-9+.\-]*):", url)
    if not scheme_match:
        return False
    scheme = scheme_match.group(1).lower()
    if scheme in BLOCKED_URL_SCHEMES:
        return False
    if scheme in {"http", "https"}:
        return url[len(scheme) + 1 :].startswith("//")
    if scheme in {"mailto", "tel"}:
        return True
    return bool(SAFE_URL_SCHEME_RE.match(url))


def manual_from_dict(raw: dict[str, Any], default_group: str, source: str) -> ManualService:
    url = str(raw.get("url") or "").strip()
    if not url:
        raise SystemExit(f"Manual service without url in {source}")
    if not is_safe_external_url(url):
        raise SystemExit(f"Manual service in {source} has unsupported URL scheme: {url[:60]!r}. Use http://, https://, mailto:, tel:, or a custom scheme://...")
    name = str(raw.get("name") or url).strip()
    return ManualService(
        id=str(raw.get("id") or slug(f"{name}-{url}")),
        name=name,
        url=url,
        group=str(raw.get("group") or default_group or "Manual").strip() or "Manual",
        icon=str(raw.get("icon") or "★"),
        tags=parse_tags(raw.get("tags")),
        favicon=bool(raw.get("favicon", True)),
    )


def iter_grouped_items(raw: list, default_group: str) -> Iterator[tuple[dict[str, Any], str, str]]:
    """Yield (entry, group, source_suffix) from a flat or {"group", "items"} list."""
    for idx, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("items"), list):
            group = str(item.get("group") or item.get("name") or default_group)
            for jdx, child in enumerate(item["items"], start=1):
                if isinstance(child, dict):
                    yield child, group, f"[{idx}].items[{jdx}]"
        else:
            yield item, default_group, f"[{idx}]"


def parse_manual_services(raw: Any, source: str) -> list[ManualService]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise SystemExit(f"Bad manual_services section in {source}: use an array")
    result: list[ManualService] = []
    seen: set[tuple[str, str]] = set()
    for item, group, where in iter_grouped_items(raw, "Manual"):
        manual = manual_from_dict(item, group, f"{source}: manual_services{where}")
        key = (manual.name.lower(), manual.url.lower())
        if key in seen:
            continue
        seen.add(key)
        result.append(manual)
    return result


def bookmark_from_dict(raw: dict[str, Any], default_group: str) -> Bookmark:
    url = str(raw.get("url") or "").strip()
    if url and not is_safe_external_url(url):
        raise SystemExit(f"Bookmark has unsupported URL scheme: {url[:60]!r}. Use http://, https://, mailto:, tel:, or a custom scheme://...")
    name = str(raw.get("name") or url).strip()
    return Bookmark(
        name=name,
        url=url,
        group=str(raw.get("group") or default_group or "Bookmarks").strip() or "Bookmarks",
        icon=str(raw.get("icon") or "↗"),
        tags=parse_tags(raw.get("tags")),
        favicon=bool(raw.get("favicon", False)),
    )


def parse_bookmarks(raw: Any) -> list[Bookmark]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise SystemExit("Bad bookmarks section: use an array")
    result: list[Bookmark] = []
    seen: set[tuple[str, str]] = set()
    for item, group, _ in iter_grouped_items(raw, "Bookmarks"):
        if not item.get("url"):
            continue
        bookmark = bookmark_from_dict(item, group)
        key = (bookmark.name.lower(), bookmark.url.lower())
        if key in seen:
            continue
        seen.add(key)
        result.append(bookmark)
    return result


def merge_config_dicts(base: dict[str, Any], override: dict[str, Any], *, preserve_subnets: bool = False) -> dict[str, Any]:
    merged = dict(base)
    append_keys = {"services", "manual_services", "bookmarks", "groups", "duplicates"}
    for key, value in override.items():
        if key in append_keys and isinstance(merged.get(key), list) and isinstance(value, list):
            merged[key] = [*merged[key], *value]
        elif key == "hosts" and isinstance(merged.get(key), dict) and isinstance(value, dict):
            merged[key] = {**merged[key], **value}
        elif preserve_subnets and key == "subnets" and key in merged:
            # Snapshots/overrides never overwrite the primary subnet list.
            continue
        else:
            merged[key] = value
    return merged


def load_json_config(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Bad JSON in {path}: {exc}") from None
    except OSError as exc:
        raise SystemExit(f"Cannot read config {path}: {exc}") from None
    if not isinstance(data, dict):
        raise SystemExit(f"Bad config in {path}: top-level JSON value must be an object")
    return data

def profile_name(args: argparse.Namespace) -> str:
    profile = str(getattr(args, "profile", "") or "").strip()
    if profile and not PROFILE_NAME_RE.fullmatch(profile):
        raise SystemExit("Bad profile name. Use only letters, numbers, dots, dashes, and underscores")
    return profile


def profile_config_path(profile: str) -> Path:
    return DEFAULT_PROFILE_CONFIG_DIR / f"{profile}.json"


def profile_overrides_path(profile: str) -> Path:
    return DEFAULT_PROFILE_CONFIG_DIR.parent / f"dashboard_overrides.{profile}.json"


def resolve_overrides_path(args: argparse.Namespace) -> Path:
    explicit = getattr(args, "overrides", None)
    if explicit is not None:
        return Path(explicit)
    profile = profile_name(args)
    if profile:
        return profile_overrides_path(profile)
    return DEFAULT_OVERRIDES_PATH


def parse_duplicate_groups(raw: Any) -> list[DuplicateGroup]:
    result: list[DuplicateGroup] = []
    if raw is None:
        return result
    if not isinstance(raw, list):
        raise SystemExit("Bad duplicates section: use an array")
    for idx, item in enumerate(raw, start=1):
        if isinstance(item, dict):
            hosts_raw = item.get("hosts", [])
            if isinstance(hosts_raw, str):
                hosts = tuple(host.strip() for host in hosts_raw.split(",") if host.strip())
            elif isinstance(hosts_raw, list):
                hosts = tuple(str(host).strip() for host in hosts_raw if str(host).strip())
            else:
                hosts = ()
            if len(hosts) < 2:
                continue
            name = str(item.get("name") or item.get("id") or f"Duplicate {idx}").strip()
            result.append(DuplicateGroup(id=str(item.get("id") or slug(name)), name=name, hosts=hosts))
    return result


def empty_config() -> DashboardConfig:
    return DashboardConfig(
        services=default_services(),
        host_names={},
        host_services={},
        subnet_values=(),
        manual_services=[],
        bookmarks=[],
        groups={
            "Infrastructure": "🖧",
            "Web": "🌐",
            "Apps": "▣",
            "Smart Home": "🏠",
            "Monitoring": "📈",
            "Discovered": "🔎",
            "Manual": "★",
            "Bookmarks": "↗",
        },
        duplicate_groups=[],
    )


def build_config_from_dict(data: dict[str, Any], source: str) -> DashboardConfig:
    config = empty_config()

    raw_subnets = data.get("subnets")
    if raw_subnets is not None:
        if isinstance(raw_subnets, str):
            config.subnet_values = tuple(item.strip() for item in raw_subnets.split(",") if item.strip())
        elif isinstance(raw_subnets, list):
            config.subnet_values = tuple(str(item).strip() for item in raw_subnets if str(item).strip())
        else:
            raise SystemExit(f"Bad subnets section in {source}: use an array of subnet strings")

    config.groups.update(parse_groups(data.get("groups")))
    config.services.update(parse_services(data.get("services"), source))
    config.manual_services = parse_manual_services(data.get("manual_services"), source)
    config.bookmarks = parse_bookmarks(data.get("bookmarks"))
    config.duplicate_groups = parse_duplicate_groups(data.get("duplicates"))

    raw_hosts = data.get("hosts", {}) or {}
    if not isinstance(raw_hosts, dict):
        raise SystemExit(f"Bad hosts section in {source}: use an object")
    for key, value in raw_hosts.items():
        host_key = normalize_mac(str(key))
        if isinstance(value, dict):
            name = str(value.get("name") or "").strip()
            if name:
                config.host_names[host_key] = name
            per_host_services = parse_services(value.get("services"), f"{source}: hosts.{key}")
            if per_host_services:
                config.host_services[host_key] = per_host_services
                config.services.update({port: config.services.get(port, service) for port, service in per_host_services.items()})
        else:
            name = str(value).strip()
            if name:
                config.host_names[host_key] = name

    for service in config.services.values():
        config.groups.setdefault(service.group, "▦")
    for item in config.manual_services:
        config.groups.setdefault(item.group, "▦")
    for item in config.bookmarks:
        config.groups.setdefault(item.group, "↗")

    return config


def resolve_config_data(args: argparse.Namespace) -> tuple[dict[str, Any], str]:
    """Merge config sources in priority order.

    Default mode uses public ← local ← overrides. Profile mode uses
    configs/<profile>.json ← dashboard_overrides.<profile>.json. With
    --config, the explicit config is the primary source; --profile still
    selects the default overlay path unless --overrides is provided.
    """
    overrides_path = resolve_overrides_path(args)
    profile = profile_name(args)

    if args.config is not None:
        primary = Path(args.config)
        if not primary.exists():
            raise SystemExit(f"Config file not found: {primary}")
        data = load_json_config(primary)
        sources = [str(primary)]
        if primary.resolve() != overrides_path.resolve() and overrides_path.exists():
            data = merge_config_dicts(data, load_json_config(overrides_path), preserve_subnets=True)
            sources.append(str(overrides_path))
        return data, " ← ".join(sources)

    if profile:
        primary = profile_config_path(profile)
        if not primary.exists():
            raise SystemExit(f"Profile config not found: {primary}")
        data = load_json_config(primary)
        sources = [str(primary)]
        if overrides_path.exists():
            data = merge_config_dicts(data, load_json_config(overrides_path), preserve_subnets=True)
            sources.append(str(overrides_path))
        return data, " ← ".join(sources)

    data: dict[str, Any] = {}
    sources: list[str] = []
    if DEFAULT_CONFIG_PATH.exists():
        data = load_json_config(DEFAULT_CONFIG_PATH)
        sources.append(str(DEFAULT_CONFIG_PATH))
    if DEFAULT_LOCAL_CONFIG_PATH.exists():
        local = load_json_config(DEFAULT_LOCAL_CONFIG_PATH)
        data = merge_config_dicts(data, local, preserve_subnets=False)
        sources.append(str(DEFAULT_LOCAL_CONFIG_PATH))
    if overrides_path.exists():
        data = merge_config_dicts(data, load_json_config(overrides_path), preserve_subnets=True)
        sources.append(str(overrides_path))
    return data, " ← ".join(sources) if sources else "<defaults>"


def parse_ports(value: str) -> list[int]:
    ports: list[int] = []
    for item in value.split(","):
        item = item.strip()
        if not item:
            continue
        if "-" in item:
            start_text, end_text = item.split("-", 1)
            start = parse_port(start_text.strip(), "--ports")
            end = parse_port(end_text.strip(), "--ports")
            if end < start:
                raise argparse.ArgumentTypeError(f"bad port range: {item}")
            ports.extend(range(start, end + 1))
        else:
            ports.append(parse_port(item, "--ports"))
    return sorted(set(ports))


def positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a positive integer, got {value!r}") from None
    if parsed <= 0:
        raise argparse.ArgumentTypeError(f"expected a positive integer, got {value!r}")
    return parsed


def positive_float(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a positive number, got {value!r}") from None
    if not math.isfinite(parsed) or parsed <= 0:
        raise argparse.ArgumentTypeError(f"expected a positive number, got {value!r}")
    return parsed


def non_negative_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a non-negative integer, got {value!r}") from None
    if parsed < 0:
        raise argparse.ArgumentTypeError(f"expected a non-negative integer, got {value!r}")
    return parsed


def parse_host_discovery(value: str) -> str:
    modes = tuple(dict.fromkeys(item.strip().lower() for item in value.split(",") if item.strip()))
    if not modes or any(mode not in {"none", "arp", "icmp"} for mode in modes):
        raise argparse.ArgumentTypeError("expected one of: none, arp, icmp, arp,icmp")
    if "none" in modes and len(modes) > 1:
        raise argparse.ArgumentTypeError("host discovery mode 'none' cannot be combined with other modes")
    return ",".join(modes)


def parse_subnet(value: str | None) -> ipaddress.IPv4Network:
    if not value:
        return DEFAULT_SUBNET
    value = value.strip()
    try:
        if value.isdigit():
            third_octet = int(value)
            if not 0 <= third_octet <= 255:
                raise SystemExit("Subnet shorthand must be 0..255")
            return ipaddress.ip_network(f"192.168.{third_octet}.0/24", strict=False)
        if re.fullmatch(r"\d{1,3}\.\d{1,3}\.\d{1,3}", value):
            return ipaddress.ip_network(f"{value}.0/24", strict=False)
        return ipaddress.ip_network(value, strict=False)
    except ValueError as exc:
        raise SystemExit(f"Bad subnet {value!r}: {exc}") from None


def parse_subnet_values(values: Iterable[str] | None) -> list[ipaddress.IPv4Network]:
    subnets: list[ipaddress.IPv4Network] = []
    seen: set[str] = set()
    if not values:
        values = [str(DEFAULT_SUBNET)]
    for value in values:
        for item in str(value).split(","):
            item = item.strip()
            if not item:
                continue
            subnet = parse_subnet(item)
            if subnet.version != 4:
                raise SystemExit("Only IPv4 subnets are supported")
            key = str(subnet)
            if key not in seen:
                seen.add(key)
                subnets.append(subnet)
    return subnets or [DEFAULT_SUBNET]


def resolve_subnets(cli_value: str | None, config: DashboardConfig) -> list[ipaddress.IPv4Network]:
    if cli_value:
        return parse_subnet_values([cli_value])
    return parse_subnet_values(config.subnet_values)


async def bounded_gather(items: list, work_fn, num_workers: int) -> list:
    """Map work_fn over items with at most num_workers active tasks. Order preserved.

    Uses a queue + worker pool so memory stays O(num_workers) live coroutines
    even for very large inputs (e.g. /16 subnets in ICMP discovery).
    """
    if num_workers <= 0:
        raise ValueError("num_workers must be positive")
    if not items:
        return []
    queue: asyncio.Queue[tuple[int, Any]] = asyncio.Queue()
    for idx, item in enumerate(items):
        queue.put_nowait((idx, item))
    results: list = [None] * len(items)

    async def worker() -> None:
        while True:
            try:
                idx, item = queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            results[idx] = await work_fn(item)

    workers = [asyncio.create_task(worker()) for _ in range(min(num_workers, len(items)))]
    try:
        await asyncio.gather(*workers)
    except BaseException:
        for w in workers:
            w.cancel()
        raise
    return results


async def check_port_latency(ip: str, port: int, timeout: float) -> float | None:
    start = time.perf_counter()
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout=timeout)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return (time.perf_counter() - start) * 1000
    except Exception:
        return None


async def check_port_latency_limited(ip: str, port: int, timeout: float, sem: asyncio.Semaphore) -> float | None:
    async with sem:
        return await check_port_latency(ip, port, timeout)


async def icmp_probe(ip: str, timeout: float) -> bool:
    try:
        proc = await asyncio.create_subprocess_exec(
            "ping", "-c", "1", "-n", ip,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            return await asyncio.wait_for(proc.wait(), timeout=timeout) == 0
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return False
    except FileNotFoundError:
        return False


def arp_table_ips(subnets: list[ipaddress.IPv4Network]) -> set[str]:
    import subprocess
    try:
        text = subprocess.check_output(["arp", "-a"], stderr=subprocess.DEVNULL).decode(errors="ignore")
    except Exception:
        return set()
    result: set[str] = set()
    for match in re.finditer(r"\((\d{1,3}(?:\.\d{1,3}){3})\)\s+at\s+([^\s]+)", text):
        ip_text, mac = match.groups()
        if mac.lower() == "(incomplete)":
            continue
        try:
            address = ipaddress.ip_address(ip_text)
        except ValueError:
            continue
        if any(address in subnet for subnet in subnets):
            result.add(ip_text)
    return result


async def discover_host_ips(subnets: list[ipaddress.IPv4Network], args: argparse.Namespace) -> set[str]:
    modes = set(args.host_discovery.split(",")) if args.host_discovery else {"none"}
    discovered: set[str] = set()

    if "arp" in modes:
        discovered |= arp_table_ips(subnets)

    if "icmp" in modes:
        ips = [str(ip) for subnet in subnets for ip in subnet.hosts()]
        results = await bounded_gather(ips, lambda ip: icmp_probe(ip, args.discovery_timeout), args.discovery_concurrency)
        discovered |= {ip for ip, ok in zip(ips, results) if ok}

    return discovered


async def reverse_dns(ip: str, timeout: float) -> str:
    def lookup() -> str:
        try:
            return socket.gethostbyaddr(ip)[0]
        except Exception:
            return ""
    try:
        return await asyncio.wait_for(asyncio.to_thread(lookup), timeout=timeout)
    except asyncio.TimeoutError:
        return ""


async def get_mac(ip: str, timeout: float) -> str:
    commands = (["arp", "-n", ip], ["arp", ip])
    for cmd in commands:
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
            )
            try:
                stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                continue
            match = re.search(r"(?i)\b([0-9a-f]{1,2}(?::[0-9a-f]{1,2}){5})\b", stdout.decode(errors="ignore"))
            if match:
                return normalize_mac(match.group(1))
        except FileNotFoundError:
            return ""
    return ""


def encode_netbios_name(name: str) -> bytes:
    raw = (name.upper()[:15].ljust(15) + "\x00").encode("ascii")
    encoded = bytearray()
    for byte in raw:
        encoded.append(ord("A") + ((byte >> 4) & 0x0F))
        encoded.append(ord("A") + (byte & 0x0F))
    return bytes([32]) + bytes(encoded) + b"\x00"


async def netbios_name(ip: str, timeout: float) -> str:
    def lookup() -> str:
        transaction_id = b"\x12\x34"
        packet = transaction_id + b"\x00\x00" + b"\x00\x01" + b"\x00\x00\x00\x00\x00\x00" + encode_netbios_name("*") + b"\x00\x21\x00\x01"
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(timeout)
        try:
            sock.sendto(packet, (ip, 137))
            data, _ = sock.recvfrom(2048)
        except Exception:
            return ""
        finally:
            sock.close()
        if len(data) < 57 or data[:2] != transaction_id:
            return ""

        def skip_name(offset: int) -> int:
            while offset < len(data) and data[offset] != 0:
                label_len = data[offset]
                if label_len & 0xC0 == 0xC0:
                    return offset + 2
                offset += 1 + label_len
            return offset + 1

        offset = skip_name(12) + 4
        offset = skip_name(offset) + 8
        if offset + 2 > len(data):
            return ""
        rdlength = int.from_bytes(data[offset : offset + 2], "big")
        offset += 2
        if offset + rdlength > len(data) or offset >= len(data):
            return ""
        count = data[offset]
        offset += 1
        for _ in range(count):
            if offset + 18 > len(data):
                break
            raw_name = data[offset : offset + 15].decode("ascii", errors="ignore").strip()
            suffix = data[offset + 15]
            flags = int.from_bytes(data[offset + 16 : offset + 18], "big")
            offset += 18
            if raw_name and suffix == 0x00 and not (flags & 0x8000) and raw_name != "__MSBROWSE__":
                return raw_name
        return ""
    try:
        return await asyncio.wait_for(asyncio.to_thread(lookup), timeout=timeout + 0.1)
    except asyncio.TimeoutError:
        return ""


def resolve_host_name(ip: str, discovered_name: str, mac: str, host_names: dict[str, str]) -> str:
    return host_names.get(ip) or (host_names.get(normalize_mac(mac)) if mac else "") or discovered_name or "Unknown device"


def service_for_host(ip: str, mac: str, port: int, config: DashboardConfig) -> Service:
    if port in config.host_services.get(ip, {}):
        return config.host_services[ip][port]
    if mac and port in config.host_services.get(normalize_mac(mac), {}):
        return config.host_services[normalize_mac(mac)][port]
    return config.services.get(port) or Service(port=port, name=guess_service_name(port), protocol=default_protocol(port), favicon=port in {80, 443})


def clean_fingerprint(value: str, max_len: int = 140) -> str:
    value = html.unescape(value)
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"[\x00-\x1f\x7f]+", " ", value)
    value = re.sub(r"\s+", " ", value).strip(" -\t\r\n")
    return value[:max_len]


def detect_app(text: str) -> tuple[str, str]:
    haystack = text.lower()
    for needle, app, icon in APP_PATTERNS:
        if needle in haystack:
            return app, icon
    return "", ""


def parse_http_response(data: bytes) -> tuple[int | None, str, str, str]:
    text = data.decode("utf-8", errors="ignore")
    status: int | None = None
    if text.startswith("HTTP/"):
        parts = text.split(None, 2)
        if len(parts) >= 2 and parts[1].isdigit():
            status = int(parts[1])

    header_text, _, body = text.partition("\r\n\r\n")
    if not body:
        header_text, _, body = text.partition("\n\n")
    headers: dict[str, str] = {}
    for line in header_text.splitlines()[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip().lower()] = value.strip()

    title = ""
    match = re.search(r"(?is)<title[^>]*>(.*?)</title>", body or text)
    if match:
        title = clean_fingerprint(match.group(1), 90)

    auth = headers.get("www-authenticate", "")
    realm = ""
    realm_match = re.search(r'(?i)realm="?([^",]+)', auth)
    if realm_match:
        realm = clean_fingerprint(realm_match.group(1), 90)

    candidates = [title, realm, clean_fingerprint(headers.get("server", ""), 90), clean_fingerprint(headers.get("x-powered-by", ""), 90)]
    result: list[str] = []
    for item in candidates:
        if item and item.lower() not in {known.lower() for known in result}:
            result.append(item)
    fingerprint = " · ".join(result[:3])
    app, icon = detect_app(" ".join([fingerprint, text[:2000]]))
    return status, fingerprint, app, icon


def status_from_http(status: int | None) -> str:
    if status in {401, 403}:
        return "auth"
    if status and status >= 500:
        return "error"
    return "online"


async def probe_http(ip: str, port: int, protocol: str, timeout: float, path: str = "/") -> ProbeResult:
    ssl_context = None
    server_hostname = None
    if protocol == "https":
        ssl_context = ssl.create_default_context()
        ssl_context.check_hostname = False
        ssl_context.verify_mode = ssl.CERT_NONE
        server_hostname = ip
    start = time.perf_counter()
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(ip, port, ssl=ssl_context, server_hostname=server_hostname), timeout=timeout
        )
        safe_path = path or "/"
        request = (
            f"GET {safe_path} HTTP/1.1\r\n"
            f"Host: {ip}\r\n"
            f"User-Agent: simple-dash/1.0\r\n"
            f"Accept: text/html,*/*;q=0.8\r\n"
            f"Connection: close\r\n\r\n"
        )
        writer.write(request.encode("ascii", errors="ignore"))
        await asyncio.wait_for(writer.drain(), timeout=timeout)
        data = await asyncio.wait_for(reader.read(32768), timeout=timeout)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        http_status, fingerprint, app, icon = parse_http_response(data)
        return ProbeResult(
            status=status_from_http(http_status),
            latency_ms=(time.perf_counter() - start) * 1000,
            http_status=http_status,
            fingerprint=fingerprint,
            detected_app=app,
            detected_icon=icon,
            protocol=protocol,
        )
    except Exception as exc:
        return ProbeResult(status="error", protocol=protocol, error=str(exc)[:80])


async def probe_banner(ip: str, port: int, timeout: float, latency_ms: float | None = None) -> ProbeResult:
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout=timeout)
        data = await asyncio.wait_for(reader.read(512), timeout=timeout)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        fingerprint = clean_fingerprint(data.decode("utf-8", errors="ignore"), 120)
        app, icon = detect_app(fingerprint)
        return ProbeResult(status="online", latency_ms=latency_ms, fingerprint=fingerprint, detected_app=app, detected_icon=icon)
    except Exception:
        return ProbeResult(status="online", latency_ms=latency_ms)


def protocol_for_probe(service: Service) -> str:
    if service.url.startswith("https://"):
        return "https"
    if service.url.startswith("http://"):
        return "http"
    return service.protocol or default_protocol(service.port)


async def probe_service(ip: str, port: int, service: Service, timeout: float, latency_ms: float | None) -> ProbeResult:
    protocol = protocol_for_probe(service)
    if protocol in {"http", "https"}:
        result = await probe_http(ip, port, protocol, timeout)
        if result.status != "error" or result.fingerprint or result.http_status:
            if result.latency_ms is None:
                result.latency_ms = latency_ms
            return result
    banner = await probe_banner(ip, port, timeout, latency_ms)
    if banner.fingerprint:
        return banner
    if not protocol:
        result = await probe_http(ip, port, "http", timeout)
        if result.status != "error" or result.fingerprint or result.http_status:
            return result
        result = await probe_http(ip, port, "https", timeout)
        if result.status != "error" or result.fingerprint or result.http_status:
            return result
    return ProbeResult(status="online", latency_ms=latency_ms, protocol=protocol)


async def probe_manual_service(item: ManualService, timeout: float) -> ProbeResult:
    parsed = urlparse(item.url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return ProbeResult(status="unknown")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    latency = await check_port_latency(parsed.hostname, port, timeout)
    if latency is None:
        return ProbeResult(status="offline", protocol=parsed.scheme)
    result = await probe_http(parsed.hostname, port, parsed.scheme, timeout, path)
    if result.latency_ms is None:
        result.latency_ms = latency
    return result


async def scan_host(ip: ipaddress.IPv4Address, ports: Iterable[int], args: argparse.Namespace, config: DashboardConfig, port_sem: asyncio.Semaphore, discovered_ips: set[str]) -> Host | None:
    ip_text = str(ip)
    latency_results = await asyncio.gather(*(check_port_latency_limited(ip_text, port, args.port_timeout, port_sem) for port in ports))
    open_ports = tuple(port for port, latency in zip(ports, latency_results) if latency is not None)
    if not open_ports and ip_text not in discovered_ips:
        return None

    dns_name, nb_name, mac = await asyncio.gather(
        reverse_dns(ip_text, args.dns_timeout),
        netbios_name(ip_text, args.netbios_timeout),
        get_mac(ip_text, args.arp_timeout),
    )
    hostname = resolve_host_name(ip_text, dns_name or nb_name, mac, config.host_names)

    probe_results = await asyncio.gather(
        *(probe_service(ip_text, port, service_for_host(ip_text, mac, port, config), args.service_timeout, latency) for port, latency in zip(ports, latency_results) if latency is not None)
    )
    probes = {port: probe for port, probe in zip(open_ports, probe_results)}
    return Host(ip=ip_text, hostname=hostname, mac=mac, open_ports=open_ports, probes=probes)


async def scan_hosts(subnets: list[ipaddress.IPv4Network], ports: list[int], args: argparse.Namespace, config: DashboardConfig) -> list[Host]:
    discovered_ips = await discover_host_ips(subnets, args)
    if discovered_ips:
        print(f"Discovered {len(discovered_ips)} host candidate(s) via {args.host_discovery}", flush=True)

    port_sem = asyncio.Semaphore(args.port_concurrency)
    ips: list[ipaddress.IPv4Address] = []
    seen: set[str] = set()
    for subnet in subnets:
        for ip in subnet.hosts():
            ip_text = str(ip)
            if ip_text not in seen:
                seen.add(ip_text)
                ips.append(ip)
    results = await bounded_gather(ips, lambda ip: scan_host(ip, ports, args, config, port_sem, discovered_ips), args.concurrency)
    hosts = [host for host in results if host]
    return sorted(hosts, key=lambda host: ipaddress.ip_address(host.ip))


async def scan_manual_services(items: list[ManualService], args: argparse.Namespace) -> dict[str, ProbeResult]:
    results = await asyncio.gather(*(probe_manual_service(item, args.service_timeout) for item in items))
    return {item.id: result for item, result in zip(items, results)}


def url_from_template(template: str, ip: str, port: int) -> str:
    try:
        return template.format(ip=ip, port=port)
    except Exception:
        return template.replace("{ip}", ip).replace("{port}", str(port))


def service_url(ip: str, service: Service, probe: ProbeResult | None = None) -> str:
    if service.url:
        return url_from_template(service.url, ip, service.port)
    protocol = service.protocol or (probe.protocol if probe and probe.protocol in {"http", "https"} else "")
    if service.port == 80 and protocol in {"", "http"}:
        return f"http://{ip}"
    if service.port == 443 and protocol in {"", "https"}:
        return f"https://{ip}"
    if protocol in {"http", "https"}:
        return f"{protocol}://{ip}:{service.port}"
    return ""


def origin_for_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return ""


def is_generic_name(name: str) -> bool:
    upper = name.upper()
    return upper in GENERIC_SERVICE_NAMES or upper.startswith("PORT ")


def display_name(service_name: str, probe: ProbeResult | None) -> str:
    if probe and probe.detected_app and is_generic_name(service_name):
        return probe.detected_app
    return service_name


def status_label(probe: ProbeResult | None) -> str:
    if not probe:
        return "unknown"
    if probe.status == "auth":
        return "auth"
    if probe.status == "offline":
        return "offline"
    if probe.status == "error":
        return "error"
    return "online"


def needs_attention(probe: ProbeResult | None) -> bool:
    if not probe:
        return False
    if status_label(probe) in {"offline", "error", "auth"}:
        return True
    return probe.latency_ms is not None and probe.latency_ms >= SLOW_LATENCY_MS


def probe_meta(probe: ProbeResult | None) -> str:
    if not probe:
        return ""
    parts: list[str] = []
    if probe.http_status:
        parts.append(f"HTTP {probe.http_status}")
    if probe.latency_ms is not None:
        parts.append(f"{probe.latency_ms:.0f} ms")
    if probe.fingerprint:
        parts.append(probe.fingerprint)
    return " · ".join(parts)


def item_tags(*tag_groups: Iterable[str]) -> str:
    tags: list[str] = []
    for group in tag_groups:
        for tag in group:
            tag = str(tag).strip()
            if tag and tag not in tags:
                tags.append(tag)
    return " ".join(tags)


def icon_html(icon: str, url: str = "", favicon: bool = False, fallback: str = "▣") -> str:
    icon = icon or fallback
    if favicon and url and origin_for_url(url):
        src = html.escape(origin_for_url(url) + "/favicon.ico", quote=True)
        return f'<span class="icon"><img src="{src}" alt="" loading="lazy" onerror="this.style.display=\'none\';this.nextElementSibling.style.display=\'inline\';"><span style="display:none">{html.escape(icon)}</span></span>'
    if icon.startswith("http://") or icon.startswith("https://") or "/" in icon:
        return f'<span class="icon"><img src="{html.escape(icon, quote=True)}" alt="" loading="lazy"></span>'
    return f'<span class="icon">{html.escape(icon)}</span>'


def status_html(probe: ProbeResult | None) -> str:
    status = status_label(probe)
    return f'<span class="status status-{html.escape(status)}">{html.escape(status)}</span>'


def service_card_html(name: str, url: str, icon: str, group: str, tags: Iterable[str], probe: ProbeResult | None, subtitle: str, favicon: bool) -> str:
    meta = probe_meta(probe)
    status = status_label(probe)
    attention = needs_attention(probe)
    all_tags = item_tags(tags, [group, status])
    data_search = " ".join([name, url, group, subtitle, meta, all_tags])
    content = (
        f'{icon_html(icon, url, favicon)}'
        f'<div class="card-body"><strong>{html.escape(name)}</strong><small>{html.escape(subtitle)}</small>'
        f'{f"<em>{html.escape(meta)}</em>" if meta else ""}</div>'
        f'{status_html(probe)}'
    )
    attrs = (
        f'class="result-row svc-card" data-result data-card data-kind="service" '
        f'data-status="{html.escape(status, quote=True)}" data-attention="{str(attention).lower()}" '
        f'data-group="{html.escape(group, quote=True)}" data-tags="{html.escape(all_tags, quote=True)}" '
        f'data-search="{html.escape(data_search, quote=True)}"'
    )
    if url:
        return f'<a {attrs} href="{html.escape(url, quote=True)}" target="_blank" rel="noreferrer">{content}</a>'
    return f'<div {attrs} tabindex="0">{content}</div>'




def group_order(config: DashboardConfig, groups_present: Iterable[str]) -> list[str]:
    ordered = [group for group in config.groups if group in groups_present]
    for group in sorted(set(groups_present)):
        if group not in ordered:
            ordered.append(group)
    return ordered


def discovered_service_card(data: DashboardData, host: Host, port: int) -> str:
    service = service_for_host(host.ip, host.mac, port, data.config)
    probe = host.probes.get(port)
    url = service_url(host.ip, service, probe)
    name = display_name(service.name, probe)
    icon = probe.detected_icon or service.icon
    subtitle = f"{host.hostname} · {host.ip}:{port}" if host.hostname != "Unknown device" else f"{host.ip}:{port}"
    tags = (*service.tags, str(port), host.ip, host.hostname)
    return service_card_html(name, url, icon, service.group, tags, probe, subtitle, service.favicon)


def manual_service_card(item: ManualService, probe: ProbeResult | None) -> str:
    return service_card_html(item.name, item.url, item.icon, item.group, item.tags, probe, origin_for_url(item.url) or item.url, item.favicon)


def url_hostname(url: str) -> str:
    return (urlparse(url).hostname or "").strip().lower()


def collect_cards(data: DashboardData, skip_manual: set[str] | frozenset[str] = frozenset()) -> dict[str, list[str]]:
    cards: dict[str, list[str]] = {}
    for item in data.config.manual_services:
        if item.id in skip_manual:
            continue
        cards.setdefault(item.group, []).append(manual_service_card(item, data.manual_status.get(item.id)))

    for host in data.hosts:
        for port in host.open_ports:
            service = service_for_host(host.ip, host.mac, port, data.config)
            cards.setdefault(service.group, []).append(discovered_service_card(data, host, port))
    return cards


def host_subnet_name(ip: str, subnets: list[ipaddress.IPv4Network]) -> str:
    address = ipaddress.ip_address(ip)
    for subnet in subnets:
        if address in subnet:
            return str(subnet)
    return "Other"


def duplicate_group_for_host(config: DashboardConfig, host: Host) -> DuplicateGroup | None:
    keys = {host.ip.lower()}
    if host.hostname and host.hostname != "Unknown device":
        keys.add(host.hostname.lower())
    if host.mac:
        keys.add(normalize_mac(host.mac))
    for group in config.duplicate_groups:
        group_keys = {normalize_mac(item).lower() for item in group.hosts}
        if keys & group_keys:
            return group
    return None


def duplicate_badge(config: DashboardConfig, host: Host) -> str:
    group = duplicate_group_for_host(config, host)
    if not group:
        return ""
    peers = ", ".join(group.hosts)
    return f'<span class="duplicate" title="Same physical device: {html.escape(peers, quote=True)}">duplicate: {html.escape(group.name)}</span>'


def match_manual_services(data: DashboardData) -> tuple[dict[str, list[ManualService]], list[ManualService]]:
    host_by_name: dict[str, Host] = {}
    for host in data.hosts:
        host_by_name[host.ip.lower()] = host
        if host.hostname and host.hostname != "Unknown device":
            host_by_name[host.hostname.lower()] = host

    manual_by_host: dict[str, list[ManualService]] = {host.ip: [] for host in data.hosts}
    unmatched_manual: list[ManualService] = []
    for item in data.config.manual_services:
        matched = host_by_name.get(url_hostname(item.url))
        if matched:
            manual_by_host.setdefault(matched.ip, []).append(item)
        else:
            unmatched_manual.append(item)
    return manual_by_host, unmatched_manual


def duplicated_manual_ids(data: DashboardData) -> set[str]:
    """Manual services whose URL hits a discovered open port.

    The discovered card already represents them with live probe data, so the
    manual row is suppressed; it reappears as soon as the port stops answering.
    """
    host_by_name: dict[str, Host] = {}
    for host in data.hosts:
        host_by_name[host.ip.lower()] = host
        if host.hostname and host.hostname != "Unknown device":
            host_by_name[host.hostname.lower()] = host
    duplicated: set[str] = set()
    for item in data.config.manual_services:
        parsed = urlparse(item.url)
        host = host_by_name.get((parsed.hostname or "").lower())
        if not host:
            continue
        try:
            port = parsed.port
        except ValueError:
            continue
        port = port or {"http": 80, "https": 443}.get(parsed.scheme.lower())
        if port in host.open_ports:
            duplicated.add(item.id)
    return duplicated


def machine_card(data: DashboardData, host: Host, manual_items: list[ManualService] | None = None) -> str:
    manual_items = manual_items or []
    service_cards = [manual_service_card(item, data.manual_status.get(item.id)) for item in manual_items]
    service_cards.extend(discovered_service_card(data, host, port) for port in host.open_ports)
    title = host.hostname if host.hostname != "Unknown device" else host.ip
    mac = host.mac or "—"
    subnet = host_subnet_name(host.ip, data.subnets)
    service_count = len(service_cards)
    port_text = ", ".join(str(port) for port in host.open_ports) or "—"
    probes = [data.manual_status.get(item.id) for item in manual_items] + [host.probes.get(port) for port in host.open_ports]
    statuses = [status_label(probe) for probe in probes]
    main_status = "online" if any(status in {"online", "auth"} for status in statuses) else (statuses[0] if statuses else "unknown")
    attention_probes = [probe for probe in probes if needs_attention(probe)]
    attention = bool(attention_probes)
    duplicate = duplicate_group_for_host(data.config, host)
    duplicate_text = duplicate.name if duplicate else ""
    search = " ".join([host.ip, host.hostname, mac, subnet, port_text, duplicate_text, *statuses])
    status_tokens = item_tags([main_status, *statuses])
    machine_tags = item_tags([subnet, main_status, duplicate_text], map(str, host.open_ports))
    info = (
        f'<dl class="machine-info">'
        f'<div><dt>Hostname</dt><dd>{html.escape(host.hostname)}</dd></div>'
        f'<div><dt>IP</dt><dd>{html.escape(host.ip)}</dd></div>'
        f'<div><dt>Subnet</dt><dd>{html.escape(subnet)}</dd></div>'
        f'<div><dt>MAC</dt><dd>{html.escape(mac)}</dd></div>'
        f'<div><dt>Ports</dt><dd>{html.escape(port_text)}</dd></div>'
        f'<div><dt>Configure</dt><dd><code>hosts.{html.escape(host.ip)}</code></dd></div>'
        f'</dl>'
    )
    dup = duplicate_badge(data.config, host)
    summary_meta = f'{host.ip} · {subnet} · {service_count} service(s)' + (f' · duplicate: {duplicate_text}' if duplicate_text else '')
    alert_label = "alert" if len(attention_probes) == 1 else "alerts"
    summary_status = (
        f'<span class="status status-attention">{len(attention_probes)} {alert_label}</span>'
        if attention
        else status_html(ProbeResult(status=main_status))
    )
    return (
        f'<details class="result-row machine-card" data-result data-machine data-kind="machine" '
        f'data-status="{html.escape(status_tokens, quote=True)}" data-attention="{str(attention).lower()}" '
        f'data-subnet="{html.escape(subnet, quote=True)}" '
        f'data-tags="{html.escape(machine_tags, quote=True)}" '
        f'data-search="{html.escape(search, quote=True)}">'
        f'<summary><span class="machine-icon"><span class="node-led"></span></span>'
        f'<span class="machine-title"><strong>{html.escape(title)}</strong><small>{html.escape(summary_meta)}</small></span>'
        f'{dup}{summary_status}<span class="row-chevron">⌄</span></summary>'
        f'{info}<div class="machine-grid">{"".join(service_cards)}</div>'
        f'</details>'
    )








def collect_bookmarks(config: DashboardConfig) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for item in config.bookmarks:
        tags = item_tags(item.tags, [item.group])
        data_search = " ".join([item.name, item.url, item.group, *item.tags])
        html_item = (
            f'<a class="result-row bookmark" data-result data-card data-kind="link" data-status="unknown" '
            f'data-attention="false" data-group="{html.escape(item.group, quote=True)}" '
            f'data-tags="{html.escape(tags, quote=True)}" data-search="{html.escape(data_search, quote=True)}" '
            f'href="{html.escape(item.url, quote=True)}" target="_blank" rel="noreferrer">'
            f'{icon_html(item.icon, item.url, item.favicon, "↗")}'
            f'<span class="card-body"><strong>{html.escape(item.name)}</strong>'
            f'<small>{html.escape(item.group)}</small><em>{html.escape(item.url)}</em></span>'
            f'<span class="row-action">↗</span></a>'
        )
        groups.setdefault(item.group, []).append(html_item)
    return groups


def render(data: DashboardData) -> str:
    generated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    subnets_text = ", ".join(str(subnet) for subnet in data.subnets)
    ports_text = ", ".join(map(str, data.ports))
    hidden_manual = duplicated_manual_ids(data)
    visible_manual = [item for item in data.config.manual_services if item.id not in hidden_manual]
    services_total = sum(len(host.open_ports) for host in data.hosts) + len(visible_manual)
    linked_services = len(visible_manual) + sum(
        1
        for host in data.hosts
        for port in host.open_ports
        if service_url(host.ip, service_for_host(host.ip, host.mac, port, data.config), host.probes.get(port))
    )
    probes = [probe for host in data.hosts for probe in host.probes.values()] + [
        probe for item_id, probe in data.manual_status.items() if item_id not in hidden_manual
    ]
    offline_count = sum(status_label(probe) in {"offline", "error"} for probe in probes)
    auth_count = sum(status_label(probe) == "auth" for probe in probes)
    slow_count = sum(probe.latency_ms is not None and probe.latency_ms >= SLOW_LATENCY_MS for probe in probes)
    attention_count = sum(needs_attention(probe) for probe in probes)
    if offline_count:
        pulse_state, pulse_label = "attention", "Attention"
    elif auth_count or slow_count:
        pulse_state, pulse_label = "watch", "Watch"
    else:
        pulse_state, pulse_label = "nominal", "Nominal"

    manual_by_host, _ = match_manual_services(data)
    manual_by_host = {
        ip: [item for item in items if item.id not in hidden_manual]
        for ip, items in manual_by_host.items()
    }
    machine_attention_count = 0
    for host in data.hosts:
        host_probes = list(host.probes.values()) + [
            data.manual_status.get(item.id) for item in manual_by_host.get(host.ip, [])
        ]
        if any(needs_attention(probe) for probe in host_probes):
            machine_attention_count += 1
    attention_result_count = attention_count + machine_attention_count
    machine_results = "".join(machine_card(data, host, manual_by_host.get(host.ip, [])) for host in data.hosts)
    cards_by_group = collect_cards(data, hidden_manual)
    service_results = "".join(
        card
        for group in group_order(data.config, cards_by_group)
        for card in cards_by_group.get(group, [])
    )
    bookmark_groups = collect_bookmarks(data.config)
    bookmark_results = "".join(
        card
        for group in group_order(data.config, bookmark_groups)
        for card in bookmark_groups.get(group, [])
    )
    result_total = len(data.hosts) + services_total + len(data.config.bookmarks)
    results_html = machine_results + service_results + bookmark_results
    if not results_html:
        results_html = '<div class="empty-static">No machines, services, or links found.</div>'

    subnet_rows = []
    for subnet in data.subnets:
        subnet_hosts = [host for host in data.hosts if ipaddress.ip_address(host.ip) in subnet]
        subnet_probes = [probe for host in subnet_hosts for probe in host.probes.values()]
        subnet_attention = sum(needs_attention(probe) for probe in subnet_probes)
        state = "attention" if subnet_attention else "nominal"
        subnet_rows.append(
            f'<button type="button" class="subnet-signal" data-query="subnet:{html.escape(str(subnet), quote=True)}">'
            f'<span class="signal-dot signal-{state}"></span><span><strong>{html.escape(str(subnet))}</strong>'
            f'<small>{len(subnet_hosts)} hosts · {subnet_attention} attention</small></span><span class="signal-arrow">→</span></button>'
        )
    subnets_html = "".join(subnet_rows)
    default_scope = "attention" if attention_result_count else "all"
    meta_details = f"Subnets: {subnets_text}\nGenerated: {generated}\nPorts: {ports_text}"

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Simple Dash — Command Center</title>
  <link rel="icon" href="assets/favicon.svg" type="image/svg+xml">
  <link rel="apple-touch-icon" href="assets/favicon.svg">
  <style>
    :root {{
      color-scheme: dark;
      --ink: #0a0f12;
      --surface: #11191d;
      --surface-raised: #172228;
      --surface-hover: #1c2a31;
      --line: #2a3a42;
      --line-strong: #3c515b;
      --text: #e8f0f2;
      --copy: #b6c5ca;
      --muted: #72868e;
      --signal: #ffb454;
      --signal-soft: #5f4528;
      --ice: #9ad9e6;
      --ok: #79d2aa;
      --warn: #e9c46a;
      --bad: #ff7d7a;
      --display: "Avenir Next Condensed", "Arial Narrow", "Roboto Condensed", sans-serif;
      --body: Inter, ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      --mono: "SFMono-Regular", "SF Mono", "Cascadia Code", Menlo, Consolas, monospace;
    }}
    * {{ box-sizing: border-box; }}
    html {{ background: var(--ink); }}
    body {{ margin: 0; min-height: 100vh; color: var(--text); background: var(--ink); font: 14px/1.5 var(--body); }}
    body::before {{
      content: ""; position: fixed; inset: 0; pointer-events: none; opacity: .55;
      background:
        linear-gradient(90deg, transparent 0, transparent calc(50% - 660px), rgba(154,217,230,.045) calc(50% - 660px), transparent calc(50% - 659px)),
        linear-gradient(90deg, transparent calc(50% + 659px), rgba(154,217,230,.045) calc(50% + 660px), transparent calc(50% + 661px));
    }}
    button, input {{ font: inherit; }}
    button, a {{ -webkit-tap-highlight-color: transparent; }}
    button:focus-visible, a:focus-visible, input:focus-visible, summary:focus-visible {{
      outline: 2px solid var(--signal); outline-offset: 2px;
    }}
    .shell {{ width: min(1320px, 100%); margin: 0 auto; padding: 0 24px 52px; position: relative; }}
    .topbar {{ min-height: 82px; display: flex; align-items: center; justify-content: space-between; gap: 24px; border-bottom: 1px solid var(--line); }}
    .brand {{ display: flex; align-items: center; gap: 12px; min-width: 0; }}
    .brand img {{ width: 38px; height: 38px; border: 1px solid var(--line-strong); background: var(--surface); }}
    .brand-copy strong {{ display: block; font: 700 1.05rem/1 var(--display); letter-spacing: .12em; text-transform: uppercase; }}
    .brand-copy small {{ display: block; margin-top: 5px; color: var(--muted); font: .64rem/1 var(--mono); letter-spacing: .11em; text-transform: uppercase; }}
    .top-meta {{ display: flex; align-items: center; gap: 18px; color: var(--muted); font: .68rem/1.4 var(--mono); }}
    .snapshot {{ display: flex; align-items: center; gap: 8px; }}
    .snapshot::before {{ content: ""; width: 7px; height: 7px; border-radius: 50%; background: var(--ice); box-shadow: 0 0 0 4px rgba(154,217,230,.08); }}
    .data-link {{ color: var(--copy); text-decoration: none; border-bottom: 1px solid var(--line-strong); padding: 4px 0; }}
    .command-deck {{ position: relative; margin-top: 28px; border: 1px solid var(--line-strong); border-top: 3px solid var(--signal); background: var(--surface); overflow: hidden; }}
    .command-deck::after {{
      content: ""; position: absolute; inset: 0 auto 0 -22%; width: 18%; pointer-events: none;
      background: linear-gradient(90deg, transparent, rgba(154,217,230,.08), transparent);
      animation: scan-once 1050ms cubic-bezier(.2,.8,.2,1) 180ms both;
    }}
    @keyframes scan-once {{ to {{ transform: translateX(680%); }} }}
    .command-label {{ padding: 16px 20px 0; color: var(--signal); font: .65rem/1 var(--mono); letter-spacing: .16em; text-transform: uppercase; }}
    .command-line {{ display: grid; grid-template-columns: 28px 1fr auto auto; align-items: center; gap: 12px; min-height: 78px; padding: 0 20px; }}
    .prompt {{ color: var(--signal); font: 700 1.65rem/1 var(--mono); }}
    .command-line input {{ min-width: 0; width: 100%; border: 0; outline: 0; background: transparent; color: var(--text); font: 600 clamp(1rem, 2.2vw, 1.45rem)/1.2 var(--mono); }}
    .command-line input::placeholder {{ color: #5f727a; opacity: 1; }}
    .keycap {{ border: 1px solid var(--line-strong); border-bottom-color: #1a252a; background: var(--surface-raised); color: var(--muted); padding: 6px 8px; font: .65rem/1 var(--mono); }}
    .clear-command {{ border: 0; background: transparent; color: var(--muted); padding: 8px; cursor: pointer; }}
    .command-foot {{ display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 12px 20px; border-top: 1px solid var(--line); background: rgba(0,0,0,.12); }}
    .scope-bar, .quick-queries {{ display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }}
    .scope, .quick-query {{
      min-height: 30px; border: 1px solid var(--line); background: transparent; color: var(--muted); padding: 0 10px;
      font: .65rem/1 var(--mono); letter-spacing: .04em; cursor: pointer;
    }}
    .scope.active {{ border-color: var(--signal-soft); background: rgba(255,180,84,.08); color: var(--signal); }}
    .scope b {{ margin-left: 5px; color: var(--copy); font-weight: 500; }}
    .quick-query:hover {{ color: var(--ice); border-color: var(--line-strong); }}
    .workspace {{ display: grid; grid-template-columns: 264px minmax(0, 1fr); gap: 20px; margin-top: 20px; align-items: start; }}
    .signal-rail {{ display: grid; gap: 14px; position: sticky; top: 16px; }}
    .rail-card {{ border: 1px solid var(--line); background: var(--surface); }}
    .rail-title {{ margin: 0; padding: 12px 14px; border-bottom: 1px solid var(--line); color: var(--muted); font: .62rem/1 var(--mono); letter-spacing: .14em; text-transform: uppercase; }}
    .pulse {{ padding: 16px 14px 14px; }}
    .pulse-state {{ display: flex; align-items: baseline; justify-content: space-between; gap: 12px; }}
    .pulse-state strong {{ font: 800 1.75rem/.95 var(--display); letter-spacing: .06em; text-transform: uppercase; }}
    .pulse-state small {{ color: var(--muted); font: .62rem/1 var(--mono); }}
    .pulse-nominal strong {{ color: var(--ok); }} .pulse-watch strong {{ color: var(--warn); }} .pulse-attention strong {{ color: var(--bad); }}
    .pulse-stats {{ display: grid; grid-template-columns: repeat(3, 1fr); margin-top: 16px; border-top: 1px solid var(--line); }}
    .pulse-stat {{ padding: 12px 6px 0; }}
    .pulse-stat + .pulse-stat {{ border-left: 1px solid var(--line); padding-left: 10px; }}
    .pulse-stat b {{ display: block; font: 700 1rem/1 var(--mono); }}
    .pulse-stat span {{ display: block; margin-top: 5px; color: var(--muted); font: .57rem/1 var(--mono); text-transform: uppercase; }}
    .subnet-list {{ display: grid; }}
    .subnet-signal {{ width: 100%; display: grid; grid-template-columns: 9px 1fr auto; align-items: center; gap: 10px; border: 0; border-bottom: 1px solid var(--line); background: transparent; color: var(--text); padding: 12px 14px; text-align: left; cursor: pointer; }}
    .subnet-signal:last-child {{ border-bottom: 0; }}
    .subnet-signal:hover {{ background: var(--surface-hover); }}
    .subnet-signal strong, .subnet-signal small {{ display: block; font-family: var(--mono); }}
    .subnet-signal strong {{ font-size: .69rem; font-weight: 550; }}
    .subnet-signal small {{ margin-top: 3px; color: var(--muted); font-size: .57rem; }}
    .signal-dot {{ width: 7px; height: 7px; border-radius: 50%; }} .signal-nominal {{ background: var(--ok); }} .signal-attention {{ background: var(--warn); }}
    .signal-arrow {{ color: var(--muted); font: .72rem/1 var(--mono); }}
    .syntax {{ padding: 13px 14px 15px; color: var(--muted); font: .62rem/1.75 var(--mono); }}
    .syntax code {{ color: var(--ice); background: transparent; }}
    .results-panel {{ min-width: 0; border: 1px solid var(--line); background: var(--surface); }}
    .results-head {{ min-height: 49px; display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 0 16px; border-bottom: 1px solid var(--line); }}
    .results-head h1 {{ margin: 0; font: 750 .78rem/1 var(--display); letter-spacing: .13em; text-transform: uppercase; }}
    .result-count {{ color: var(--muted); font: .62rem/1 var(--mono); }}
    .results-list {{ display: grid; }}
    .result-row {{ min-width: 0; border: 0; border-bottom: 1px solid var(--line); background: transparent; color: var(--text); text-decoration: none; }}
    .results-list > .result-row:last-child {{ border-bottom: 0; }}
    .result-row:hover, .result-row.selected, .result-row:focus-within {{ background: var(--surface-hover); }}
    .svc-card, .bookmark {{ min-height: 76px; display: grid; grid-template-columns: 42px minmax(0, 1fr) auto; align-items: center; gap: 14px; padding: 12px 14px; }}
    .bookmark {{ grid-template-columns: 42px minmax(0, 1fr) auto; }}
    .icon, .machine-icon {{ width: 40px; height: 40px; display: grid; place-items: center; border: 1px solid var(--line); background: var(--ink); overflow: hidden; font-size: 1.05rem; }}
    .icon img {{ width: 22px; height: 22px; object-fit: contain; }}
    .card-body, .machine-title {{ min-width: 0; }}
    .card-body strong, .machine-title strong {{ display: block; overflow: hidden; color: var(--text); font: 650 .83rem/1.25 var(--body); text-overflow: ellipsis; white-space: nowrap; }}
    .card-body small, .card-body em, .machine-title small {{ display: block; overflow: hidden; margin-top: 3px; color: var(--muted); font: .62rem/1.35 var(--mono); font-style: normal; text-overflow: ellipsis; white-space: nowrap; }}
    .card-body em {{ color: #8fa1a8; }}
    .status, .duplicate {{ display: inline-flex; align-items: center; justify-content: center; min-height: 24px; border: 1px solid var(--line-strong); padding: 0 7px; font: .56rem/1 var(--mono); letter-spacing: .08em; text-transform: uppercase; }}
    .status-online {{ color: var(--ok); border-color: rgba(121,210,170,.35); }} .status-auth {{ color: var(--warn); border-color: rgba(233,196,106,.35); }}
    .status-offline, .status-error {{ color: var(--bad); border-color: rgba(255,125,122,.4); }} .status-unknown {{ color: var(--muted); }}
    .status-attention {{ color: var(--signal); border-color: rgba(255,180,84,.45); background: rgba(255,180,84,.06); }}
    [data-attention="true"] .node-led {{ background: var(--signal); box-shadow: 0 0 0 5px rgba(255,180,84,.08); }}
    .duplicate {{ color: var(--warn); border-color: rgba(233,196,106,.3); }}
    .row-action, .row-chevron {{ color: var(--muted); font: .9rem/1 var(--mono); }}
    .machine-card summary {{ min-height: 78px; display: grid; grid-template-columns: 42px minmax(0,1fr) auto auto auto; align-items: center; gap: 12px; padding: 12px 14px; list-style: none; cursor: pointer; }}
    .machine-card summary::-webkit-details-marker {{ display: none; }}
    .machine-card[open] {{ background: rgba(255,255,255,.018); }}
    .machine-card[open] summary {{ border-bottom: 1px solid var(--line); }}
    .machine-card[open] .row-chevron {{ transform: rotate(180deg); }}
    .node-led {{ width: 9px; height: 9px; border-radius: 50%; background: var(--ice); box-shadow: 0 0 0 5px rgba(154,217,230,.07); }}
    .machine-info {{ display: grid; grid-template-columns: repeat(3, minmax(0,1fr)); gap: 1px; margin: 0; background: var(--line); border-bottom: 1px solid var(--line); }}
    .machine-info div {{ min-width: 0; background: #10181c; padding: 11px 14px; }}
    .machine-info dt {{ color: var(--muted); font: .55rem/1 var(--mono); letter-spacing: .08em; text-transform: uppercase; }}
    .machine-info dd {{ overflow: hidden; margin: 5px 0 0; color: var(--copy); font: .64rem/1.3 var(--mono); text-overflow: ellipsis; white-space: nowrap; }}
    .machine-info code {{ color: var(--ice); font: inherit; }}
    .machine-grid {{ display: grid; grid-template-columns: repeat(2, minmax(0,1fr)); gap: 1px; padding: 1px; background: var(--line); }}
    .machine-grid .result-row {{ min-height: 68px; background: #10181c; border: 0; }}
    .machine-grid .result-row:hover {{ background: var(--surface-hover); }}
    .results-empty {{ padding: 52px 20px; text-align: center; }}
    .results-empty strong {{ display: block; font: 750 1.3rem/1 var(--display); letter-spacing: .05em; text-transform: uppercase; }}
    .results-empty span {{ display: block; margin-top: 10px; color: var(--muted); font: .68rem/1.5 var(--mono); }}
    .empty-static {{ padding: 42px 20px; color: var(--muted); text-align: center; font-family: var(--mono); }}
    .more-results {{ width: 100%; min-height: 44px; border: 0; border-top: 1px solid var(--line); background: rgba(0,0,0,.12); color: var(--copy); font: .65rem/1 var(--mono); cursor: pointer; }}
    .more-results:hover {{ color: var(--signal); }}
    .hidden {{ display: none !important; }}
    .footnote {{ display: flex; justify-content: space-between; gap: 20px; margin-top: 16px; color: var(--muted); font: .59rem/1.5 var(--mono); }}
    @media (max-width: 920px) {{
      .workspace {{ grid-template-columns: 1fr; }}
      .signal-rail {{ position: static; grid-template-columns: repeat(2, minmax(0,1fr)); }}
      .signal-rail .rail-card:last-child {{ grid-column: 1 / -1; }}
      .command-foot {{ align-items: flex-start; flex-direction: column; }}
    }}
    @media (max-width: 650px) {{
      .shell {{ padding: 0 12px 32px; }}
      .topbar {{ min-height: 68px; }} .top-meta .snapshot {{ display: none; }}
      .command-deck {{ margin-top: 16px; }}
      .command-line {{ min-height: 70px; grid-template-columns: 20px 1fr auto; padding: 0 14px; gap: 8px; }}
      .command-label {{ padding-left: 14px; }} .keycap {{ display: none; }}
      .command-foot {{ padding: 11px 14px; }}
      .quick-queries {{ display: none; }}
      .signal-rail {{ grid-template-columns: 1fr; }}
      .signal-rail .rail-card:last-child {{ grid-column: auto; }}
      .svc-card, .bookmark {{ grid-template-columns: 36px minmax(0,1fr) auto; gap: 10px; padding: 11px; }}
      .icon, .machine-icon {{ width: 36px; height: 36px; }}
      .machine-card summary {{ grid-template-columns: 36px minmax(0,1fr) auto auto; padding: 11px; }}
      .machine-card summary .duplicate {{ display: none; }} .row-chevron {{ display: none; }}
      .machine-info {{ grid-template-columns: repeat(2, minmax(0,1fr)); }}
      .machine-grid {{ grid-template-columns: 1fr; }}
      .footnote {{ flex-direction: column; gap: 4px; }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      .command-deck::after {{ animation: none; display: none; }}
      * {{ scroll-behavior: auto !important; }}
    }}
  </style>
</head>
<body data-default-scope="{default_scope}">
<main class="shell">
  <header class="topbar">
    <div class="brand">
      <img src="assets/favicon.svg" alt="" width="38" height="38">
      <span class="brand-copy"><strong>Simple Dash</strong><small>Operator command center</small></span>
    </div>
    <div class="top-meta">
      <span class="snapshot">Snapshot {html.escape(generated)}</span>
      <a class="data-link" href="data.json" target="_blank" rel="noreferrer">data.json ↗</a>
    </div>
  </header>

  <section class="command-deck" aria-labelledby="command-label">
    <div class="command-label" id="command-label">Operator command</div>
    <label class="command-line">
      <span class="prompt">&gt;</span>
      <input id="command-input" data-filter autocomplete="off" spellcheck="false" aria-label="Command search"
             aria-describedby="command-help" placeholder="Find a host, service, port, subnet…">
      <span class="keycap">⌘ K</span>
      <button class="clear-command" type="button" data-clear aria-label="Clear command">×</button>
    </label>
    <div class="command-foot" id="command-help">
      <div class="scope-bar" aria-label="Result scope">
        <button type="button" class="scope {'active' if default_scope == 'attention' else ''}" data-scope="attention" aria-pressed="{str(default_scope == 'attention').lower()}">Attention <b>{attention_result_count}</b></button>
        <button type="button" class="scope {'active' if default_scope == 'all' else ''}" data-scope="all" aria-pressed="{str(default_scope == 'all').lower()}">All <b>{result_total}</b></button>
        <button type="button" class="scope" data-scope="machine" aria-pressed="false">Machines <b>{len(data.hosts)}</b></button>
        <button type="button" class="scope" data-scope="service" aria-pressed="false">Services <b>{services_total}</b></button>
        <button type="button" class="scope" data-scope="link" aria-pressed="false">Links <b>{len(data.config.bookmarks)}</b></button>
      </div>
      <div class="quick-queries">
        <button type="button" class="quick-query" data-query="status:offline">status:offline</button>
        <button type="button" class="quick-query" data-query="status:auth">status:auth</button>
        <button type="button" class="quick-query" data-query="port:443">port:443</button>
      </div>
    </div>
  </section>

  <div class="workspace">
    <aside class="signal-rail" aria-label="Network pulse">
      <section class="rail-card">
        <h2 class="rail-title">Network pulse</h2>
        <div class="pulse pulse-{pulse_state}">
          <div class="pulse-state"><strong>{pulse_label}</strong><small>{len(probes)} probes</small></div>
          <div class="pulse-stats">
            <div class="pulse-stat"><b>{offline_count}</b><span>fail</span></div>
            <div class="pulse-stat"><b>{auth_count}</b><span>auth</span></div>
            <div class="pulse-stat"><b>{slow_count}</b><span>slow</span></div>
          </div>
        </div>
      </section>
      <section class="rail-card">
        <h2 class="rail-title">Subnet signals</h2>
        <div class="subnet-list">{subnets_html}</div>
      </section>
      <section class="rail-card">
        <h2 class="rail-title">Query language</h2>
        <div class="syntax">
          <div><code>type:</code> machine · service · link</div>
          <div><code>status:</code> online · auth · offline</div>
          <div><code>subnet:</code> 192.168.140.0/24</div>
          <div><code>port:</code> 22 · 443 · 8123</div>
          <div><code>tag:</code> infrastructure · media</div>
        </div>
      </section>
    </aside>

    <section class="results-panel" aria-labelledby="results-title">
      <header class="results-head">
        <h1 id="results-title">Command results</h1>
        <span class="result-count" id="visible-count" role="status" aria-live="polite">0 shown</span>
      </header>
      <div class="results-list" id="results-list">{results_html}</div>
      <div class="results-empty hidden" id="results-empty">
        <strong>No signal</strong><span>Clear the command or widen the result scope.</span>
      </div>
      <button type="button" class="more-results hidden" id="more-results">Load all results</button>
    </section>
  </div>

  <footer class="footnote">
    <span>{len(data.hosts)} machines · {services_total} services · {linked_services} launchable</span>
    <span title="{html.escape(meta_details, quote=True)}">scan: {html.escape(subnets_text)} · {len(data.ports)} ports</span>
  </footer>
</main>
<script>
(() => {{
  const input = document.getElementById('command-input');
  const clearButton = document.querySelector('[data-clear]');
  const results = [...document.querySelectorAll('#results-list > [data-result]')];
  const scopeButtons = [...document.querySelectorAll('[data-scope]')];
  const queryButtons = [...document.querySelectorAll('[data-query]')];
  const counter = document.getElementById('visible-count');
  const empty = document.getElementById('results-empty');
  const more = document.getElementById('more-results');
  const pageSize = 24;
  let scope = document.body.dataset.defaultScope || 'all';
  let expanded = false;
  let activeIndex = -1;

  function setScope(next) {{
    scope = next;
    expanded = false;
    scopeButtons.forEach((button) => {{
      const active = button.dataset.scope === scope;
      button.classList.toggle('active', active);
      button.setAttribute('aria-pressed', String(active));
    }});
  }}

  function queryMatches(result, rawQuery) {{
    const search = (result.dataset.search || '').toLowerCase();
    const tags = (result.dataset.tags || '').toLowerCase().split(/\\s+/);
    const statuses = (result.dataset.status || '').toLowerCase().split(/\\s+/);
    const tokens = rawQuery.toLowerCase().split(/\\s+/).filter(Boolean);
    return tokens.every((token) => {{
      const separator = token.indexOf(':');
      if (separator < 1) return search.includes(token);
      const key = token.slice(0, separator);
      const value = token.slice(separator + 1);
      if (!value) return true;
      if (key === 'type' || key === 'kind') return (result.dataset.kind || '') === value.replace(/s$/, '');
      if (key === 'status') return statuses.includes(value);
      if (key === 'subnet') return (result.dataset.subnet || search).toLowerCase().includes(value);
      if (key === 'tag') return tags.includes(value) || (result.dataset.group || '').toLowerCase().includes(value);
      if (key === 'group') return (result.dataset.group || '').toLowerCase().includes(value);
      if (key === 'port') return tags.includes(value) || search.includes(':' + value) || search.includes(' ' + value + ' ');
      return search.includes(token);
    }});
  }}

  function scopeMatches(result) {{
    if (scope === 'all') return true;
    if (scope === 'attention') return result.dataset.attention === 'true';
    return result.dataset.kind === scope;
  }}

  function applyFilter() {{
    const query = input.value.trim();
    let matched = 0;
    let shown = 0;
    results.forEach((result) => {{
      const matches = scopeMatches(result) && queryMatches(result, query);
      if (matches) matched += 1;
      const capped = scope === 'all' && !query && !expanded && shown >= pageSize;
      const visible = matches && !capped;
      result.classList.toggle('hidden', !visible);
      result.classList.remove('selected');
      if (visible) shown += 1;
    }});
    activeIndex = -1;
    counter.textContent = shown + (matched > shown ? ' / ' + matched : '') + ' shown';
    empty.classList.toggle('hidden', shown !== 0);
    more.classList.toggle('hidden', !(matched > shown));
  }}

  function visibleResults() {{
    return results.filter((result) => !result.classList.contains('hidden'));
  }}

  function setActive(index) {{
    const visible = visibleResults();
    if (!visible.length) return;
    activeIndex = Math.max(0, Math.min(index, visible.length - 1));
    results.forEach((result) => result.classList.remove('selected'));
    const active = visible[activeIndex];
    active.classList.add('selected');
    active.scrollIntoView({{ block: 'nearest' }});
  }}

  input.addEventListener('input', () => {{
    if (input.value.trim() && scope === 'attention') setScope('all');
    expanded = false;
    applyFilter();
  }});
  clearButton.addEventListener('click', () => {{
    input.value = '';
    setScope(document.body.dataset.defaultScope || 'all');
    applyFilter();
    input.focus();
  }});
  scopeButtons.forEach((button) => button.addEventListener('click', () => {{
    setScope(button.dataset.scope || 'all');
    applyFilter();
  }}));
  queryButtons.forEach((button) => button.addEventListener('click', () => {{
    input.value = button.dataset.query || '';
    setScope('all');
    applyFilter();
    input.focus();
  }}));
  more.addEventListener('click', () => {{
    expanded = true;
    applyFilter();
  }});
  results.forEach((result) => {{
    result.addEventListener('mouseenter', () => {{
      const index = visibleResults().indexOf(result);
      if (index >= 0) setActive(index);
    }});
    result.addEventListener('focusin', () => {{
      const index = visibleResults().indexOf(result);
      if (index >= 0) setActive(index);
    }});
  }});
  document.addEventListener('keydown', (event) => {{
    const commandKey = (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k';
    if (commandKey || (event.key === '/' && document.activeElement !== input)) {{
      event.preventDefault();
      input.focus();
      input.select();
      return;
    }}
    if (document.activeElement !== input) return;
    if (event.key === 'ArrowDown') {{
      event.preventDefault();
      setActive(activeIndex + 1);
    }} else if (event.key === 'ArrowUp') {{
      event.preventDefault();
      setActive(activeIndex <= 0 ? 0 : activeIndex - 1);
    }} else if (event.key === 'Enter') {{
      const visible = visibleResults();
      const active = visible[activeIndex >= 0 ? activeIndex : 0];
      const target = active?.matches('a') ? active : active?.querySelector('summary, a, [tabindex]');
      if (target) target.click();
    }} else if (event.key === 'Escape') {{
      input.value = '';
      setScope(document.body.dataset.defaultScope || 'all');
      applyFilter();
    }}
  }});

  setScope(scope);
  applyFilter();
}})();
</script>
</body>
</html>
"""


def probe_to_json(probe: ProbeResult | None, include_latency: bool = True) -> dict[str, Any]:
    if not probe:
        return {"status": "unknown"}
    return {
        "status": probe.status,
        "latency_ms": round(probe.latency_ms, 1) if include_latency and probe.latency_ms is not None else None,
        "http_status": probe.http_status,
        "fingerprint": probe.fingerprint,
        "detected_app": probe.detected_app,
        "protocol": probe.protocol,
        "error": probe.error,
    }


def service_to_json(service: Service) -> dict[str, Any]:
    return {
        "port": service.port,
        "name": service.name,
        "protocol": service.protocol,
        "url": service.url,
        "icon": service.icon,
        "group": service.group,
        "tags": list(service.tags),
        "favicon": service.favicon,
    }


def dashboard_json(data: DashboardData, include_generated: bool = True) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "subnets": [str(subnet) for subnet in data.subnets],
        "ports": data.ports,
        "hosts": [],
        "manual_services": [],
        "bookmarks": [item.__dict__ | {"tags": list(item.tags)} for item in data.config.bookmarks],
        "groups": data.config.groups,
        "duplicates": [{"id": group.id, "name": group.name, "hosts": list(group.hosts)} for group in data.config.duplicate_groups],
        "services": {str(port): service_to_json(service) for port, service in sorted(data.config.services.items())},
    }
    if include_generated:
        payload["generated"] = datetime.now().isoformat(timespec="seconds")
    for host in data.hosts:
        payload["hosts"].append({
            "ip": host.ip,
            "hostname": host.hostname,
            "mac": host.mac,
            "open_ports": list(host.open_ports),
            "services": [
                {
                    "port": port,
                    "definition": service_to_json(service_for_host(host.ip, host.mac, port, data.config)),
                    "probe": probe_to_json(host.probes.get(port), include_latency=include_generated),
                    "url": service_url(host.ip, service_for_host(host.ip, host.mac, port, data.config), host.probes.get(port)),
                }
                for port in host.open_ports
            ],
        })
    for item in data.config.manual_services:
        payload["manual_services"].append({
            "id": item.id,
            "name": item.name,
            "url": item.url,
            "group": item.group,
            "icon": item.icon,
            "tags": list(item.tags),
            "favicon": item.favicon,
            "probe": probe_to_json(data.manual_status.get(item.id), include_latency=include_generated),
        })
    return payload


def dashboard_signature(data: DashboardData) -> str:
    return json.dumps(dashboard_json(data, include_generated=False), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def discovered_overrides_json(data: DashboardData) -> dict[str, Any]:
    hosts: dict[str, Any] = {}
    for host in data.hosts:
        services = []
        for port in host.open_ports:
            base = service_for_host(host.ip, host.mac, port, data.config)
            probe = host.probes.get(port)
            protocol = base.protocol or (probe.protocol if probe and probe.protocol in {"http", "https"} else default_protocol(port))
            services.append({
                "port": port,
                "name": display_name(base.name, probe),
                "protocol": protocol,
                "icon": (probe.detected_icon if probe and probe.detected_icon else base.icon),
                "group": base.group,
                "tags": list(base.tags),
                "favicon": bool(base.favicon or protocol in {"http", "https"}),
            })
        host_entry: dict[str, Any] = {"services": services}
        if host.hostname and host.hostname != "Unknown device":
            host_entry["name"] = host.hostname
        hosts[host.ip] = host_entry

    return {
        "generated_from": "data.json",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "hosts": hosts,
        "duplicates": [{"id": group.id, "name": group.name, "hosts": list(group.hosts)} for group in data.config.duplicate_groups],
    }


def write_snapshot(path: Path, data: DashboardData) -> bool:
    return write_if_changed(path, json.dumps(discovered_overrides_json(data), ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def load_ports_catalog(path: Path) -> dict[int, Service]:
    if not path.exists():
        raise SystemExit(f"Ports catalog not found: {path}")
    data = load_json_config(path)
    raw = data.get("services", data.get("ports"))
    services = parse_services(raw, str(path))
    if not services:
        raise SystemExit(f"Ports catalog has no services: {path}")
    return services


def load_runtime_config(args: argparse.Namespace) -> tuple[DashboardConfig, list[int]]:
    data, source_label = resolve_config_data(args)
    if not data and args.config is None and not profile_name(args):
        config = empty_config()
    else:
        config = build_config_from_dict(data, source_label)
    extra_ports = args.ports or []

    catalog_services: dict[int, Service] = {}
    if args.discover_ports == "common":
        catalog_services = load_ports_catalog(Path(args.ports_catalog))
        for port, service in catalog_services.items():
            config.services.setdefault(port, service)

    ports = sorted(set(config.services) | set(extra_ports) | set(catalog_services))
    for port in extra_ports:
        config.services.setdefault(
            port,
            Service(
                port=port,
                name=guess_service_name(port),
                protocol=default_protocol(port),
                group="Discovered",
                icon="🌐" if default_protocol(port) == "http" else "🔒" if default_protocol(port) == "https" else "▣",
                favicon=default_protocol(port) in {"http", "https"},
            ),
        )
    return config, ports


async def scan_all(subnets: list[ipaddress.IPv4Network], ports: list[int], args: argparse.Namespace, config: DashboardConfig) -> tuple[list[Host], dict[str, ProbeResult]]:
    return await asyncio.gather(scan_hosts(subnets, ports, args, config), scan_manual_services(config.manual_services, args))


def scan_dashboard(args: argparse.Namespace) -> DashboardData:
    config, ports = load_runtime_config(args)
    subnets = resolve_subnets(args.subnet, config)
    subnets_text = ", ".join(str(subnet) for subnet in subnets)
    print(f"Scanning {subnets_text} ports {','.join(map(str, ports))} ...", flush=True)
    hosts, manual_status = asyncio.run(scan_all(subnets, ports, args, config))
    return DashboardData(subnets=subnets, ports=ports, config=config, hosts=hosts, manual_status=manual_status)


def write_if_changed(path: Path, content: str) -> bool:
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.tmp")
    tmp_path.write_text(content, encoding="utf-8")
    tmp_path.replace(path)
    return True


def write_static_assets(output_dir: Path) -> bool:
    assets_dir = output_dir / "assets"
    logo_changed = write_if_changed(assets_dir / "simple-dash-logo.svg", SIMPLE_DASH_LOGO_SVG)
    favicon_changed = write_if_changed(assets_dir / "favicon.svg", SIMPLE_DASH_FAVICON_SVG)
    return logo_changed or favicon_changed


def write_outputs(args: argparse.Namespace, data: DashboardData) -> bool:
    output = Path(args.output)
    assets_changed = write_static_assets(output.parent)
    html_changed = write_if_changed(output, render(data))
    json_path = output.with_name("data.json")
    json_changed = write_if_changed(json_path, json.dumps(dashboard_json(data), ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    snapshot_changed = False
    if args.snapshot_output:
        snapshot_changed = write_snapshot(Path(args.snapshot_output), data)
    return assets_changed or html_changed or json_changed or snapshot_changed


def run_once(args: argparse.Namespace) -> str:
    data = scan_dashboard(args)
    write_outputs(args, data)
    signature = dashboard_signature(data)
    print(f"Wrote {args.output}: {len(data.hosts)} host(s), {sum(len(h.open_ports) for h in data.hosts)} discovered service(s), {len(data.config.manual_services)} manual", flush=True)
    return signature


def run_watch(args: argparse.Namespace) -> None:
    output_path = Path(args.output)
    state_path = output_path.with_suffix(output_path.suffix + ".state.json")
    last_signature = state_path.read_text(encoding="utf-8") if state_path.exists() else ""
    nominal_interval = max(1, int(args.watch_interval))
    backoff_cap = max(nominal_interval * 8, 60)
    interval = nominal_interval
    while True:
        try:
            data = scan_dashboard(args)
            signature = dashboard_signature(data)
            discovered_total = sum(len(host.open_ports) for host in data.hosts)
            if signature != last_signature or not output_path.exists() or not output_path.with_name("data.json").exists():
                changed = write_outputs(args, data)
                state_path.parent.mkdir(parents=True, exist_ok=True)
                state_path.write_text(signature, encoding="utf-8")
                last_signature = signature
                action = "Updated" if changed else "State saved"
                print(f"{action} {output_path}: {len(data.hosts)} host(s), {discovered_total} discovered, {len(data.config.manual_services)} manual", flush=True)
            else:
                print(f"No changes: {len(data.hosts)} host(s), {discovered_total} discovered. Output was not rewritten", flush=True)
            interval = nominal_interval
        except (Exception, SystemExit) as exc:
            # SystemExit included: a config edited into a bad state mid-watch
            # must back off and retry, not kill the watcher.
            interval = min(backoff_cap, max(nominal_interval, interval * 2))
            print(f"Scan failed: {exc}. Retrying in {interval}s", flush=True)
        time.sleep(interval)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a static Homer-like LAN dashboard")
    parser.add_argument("subnet", nargs="?", help="CIDR subnet(s). Examples: 192.168.1.0/24, 192.168.1, 1, or comma-separated list. Defaults to config subnets or 192.168.1.0/24")
    parser.add_argument("--output", "-o", default="index.html", help="HTML file to write")
    parser.add_argument("--config", help="JSON config. Defaults to ./dashboard_config.local.json if it exists, otherwise ./dashboard_config.json")
    parser.add_argument("--profile", default="", help="Named environment profile (letters, numbers, dots, dashes, underscores). Selects configs/<profile>.json and dashboard_overrides.<profile>.json unless overridden")
    parser.add_argument("--overrides", default=None, help="Overlay config path. Defaults to dashboard_overrides.json, or dashboard_overrides.<profile>.json with --profile")
    parser.add_argument("--ports", type=parse_ports, default=None, help="Extra comma-separated ports/ranges to probe in addition to configured services. Example: 1883,32400,9000-9010")
    parser.add_argument("--discover-ports", choices=("none", "common"), default="common", help="Port discovery profile. common loads known homelab ports from --ports-catalog; none scans only config/--ports")
    parser.add_argument("--ports-catalog", default=str(DEFAULT_PORTS_CATALOG_PATH), help="JSON catalog with known homelab ports for --discover-ports common")
    parser.add_argument("--host-discovery", type=parse_host_discovery, default="arp", help="Include hosts without open scanned ports. Modes: none, arp, icmp, arp,icmp; none cannot be combined")
    parser.add_argument("--discovery-concurrency", type=positive_int, default=128, help="Positive parallelism for host discovery probes")
    parser.add_argument("--discovery-timeout", type=positive_float, default=0.6, help="Positive timeout for ICMP host discovery")
    parser.add_argument("--concurrency", type=positive_int, default=64, help="Positive number of hosts scanned in parallel")
    parser.add_argument("--port-concurrency", type=positive_int, default=512, help="Positive global limit for simultaneous TCP connect attempts")
    parser.add_argument("--port-timeout", type=positive_float, default=0.35, help="Positive TCP connect timeout")
    parser.add_argument("--service-timeout", type=positive_float, default=1.2, help="Positive timeout for app fingerprinting: HTTP title/server and TCP banners")
    parser.add_argument("--dns-timeout", type=positive_float, default=0.5, help="Positive reverse DNS timeout")
    parser.add_argument("--netbios-timeout", type=positive_float, default=0.45, help="Positive NetBIOS lookup timeout")
    parser.add_argument("--arp-timeout", type=positive_float, default=0.4, help="Positive ARP lookup timeout")
    parser.add_argument("--watch-interval", type=non_negative_int, default=0, help="Non-negative regeneration interval in seconds. 0 = run once")
    parser.add_argument("--snapshot-output", default="", help="Write editable discovered overrides JSON, e.g. dashboard_overrides.json")
    parser.add_argument("--pid-file", default="", help="Write own PID to this file while running; remove on exit")
    args = parser.parse_args()
    pid_path = Path(args.pid_file) if args.pid_file else None
    if pid_path:
        pid_path.parent.mkdir(parents=True, exist_ok=True)
        pid_path.write_text(str(os.getpid()), encoding="utf-8")
    try:
        if args.watch_interval > 0:
            run_watch(args)
        else:
            run_once(args)
    finally:
        if pid_path:
            try:
                if pid_path.read_text(encoding="utf-8").strip() == str(os.getpid()):
                    pid_path.unlink()
            except FileNotFoundError:
                pass


if __name__ == "__main__":
    main()
