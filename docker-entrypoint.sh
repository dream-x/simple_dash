#!/bin/sh
set -eu

mkdir -p /data /data/configs

if [ ! -f /data/dashboard_config.json ]; then
  cp /app/dashboard_config.json /data/dashboard_config.json
fi

if [ ! -f /data/ports_catalog.json ]; then
  cp /app/ports_catalog.json /data/ports_catalog.json
fi

SCAN_SUBNETS="${SUBNETS:-${SUBNET:-}}"
PROFILE_NAME="${PROFILE:-}"
if [ -n "${CONFIG:-}" ]; then
  CONFIG_PATH="$CONFIG"
elif [ -n "$PROFILE_NAME" ]; then
  CONFIG_PATH="/data/configs/$PROFILE_NAME.json"
else
  CONFIG_PATH="/data/dashboard_config.json"
fi
if [ -n "${OVERRIDES:-}" ]; then
  OVERRIDES_PATH="$OVERRIDES"
elif [ -n "$PROFILE_NAME" ]; then
  OVERRIDES_PATH="/data/dashboard_overrides.$PROFILE_NAME.json"
else
  OVERRIDES_PATH="/data/dashboard_overrides.json"
fi
set --
if [ -n "$PROFILE_NAME" ]; then
  set -- "$@" --profile "$PROFILE_NAME"
fi
set -- "$@" --config "$CONFIG_PATH" --overrides "$OVERRIDES_PATH"
if [ -n "${DISCOVER_PORTS:-}" ]; then
  set -- "$@" --discover-ports "$DISCOVER_PORTS"
fi
if [ -n "${PORTS:-}" ]; then
  set -- "$@" --ports "$PORTS"
fi
if [ -n "${HOST_DISCOVERY:-}" ]; then
  set -- "$@" --host-discovery "$HOST_DISCOVERY"
fi
if [ -n "${CONCURRENCY:-}" ]; then
  set -- "$@" --concurrency "$CONCURRENCY"
fi
if [ -n "${PORT_CONCURRENCY:-}" ]; then
  set -- "$@" --port-concurrency "$PORT_CONCURRENCY"
fi
if [ -n "${PORT_TIMEOUT:-}" ]; then
  set -- "$@" --port-timeout "$PORT_TIMEOUT"
fi
if [ -n "${SERVICE_TIMEOUT:-}" ]; then
  set -- "$@" --service-timeout "$SERVICE_TIMEOUT"
fi
if [ -n "${DNS_TIMEOUT:-}" ]; then
  set -- "$@" --dns-timeout "$DNS_TIMEOUT"
fi
if [ -n "${NETBIOS_TIMEOUT:-}" ]; then
  set -- "$@" --netbios-timeout "$NETBIOS_TIMEOUT"
fi
if [ -n "${ARP_TIMEOUT:-}" ]; then
  set -- "$@" --arp-timeout "$ARP_TIMEOUT"
fi
if [ -n "${DISCOVERY_CONCURRENCY:-}" ]; then
  set -- "$@" --discovery-concurrency "$DISCOVERY_CONCURRENCY"
fi
if [ -n "${DISCOVERY_TIMEOUT:-}" ]; then
  set -- "$@" --discovery-timeout "$DISCOVERY_TIMEOUT"
fi
set -- "$@" \
  --ports-catalog /data/ports_catalog.json \
  --output /data/index.html \
  --watch-interval "$SCAN_INTERVAL"

# Structured environment values stay single arguments. EXTRA_ARGS is intentionally
# word-split so operators can append several advanced CLI flags.
if [ -n "$SCAN_SUBNETS" ]; then
  python /app/generate_dashboard.py "$SCAN_SUBNETS" "$@" ${EXTRA_ARGS:-} &
else
  python /app/generate_dashboard.py "$@" ${EXTRA_ARGS:-} &
fi
scanner_pid=$!

python /app/serve_dashboard.py --port "$PORT" --directory /data &
server_pid=$!

stop() {
  kill "$scanner_pid" "$server_pid" 2>/dev/null || true
  wait "$scanner_pid" "$server_pid" 2>/dev/null || true
}

trap stop INT TERM EXIT
wait "$server_pid"
