# Modern alternative to Makefile.
# Install: brew install just
# Usage: just --list

set shell := ["sh", "-cu"]
set dotenv-load := true

python := env_var_or_default("PYTHON", "python3")
app := env_var_or_default("APP", "simple-dash")
profile := env_var_or_default("PROFILE", "")
config := env_var_or_default("CONFIG", "")
config_for_validate := if config != "" { config } else if profile != "" { "configs/" + profile + ".json" } else { "dashboard_config.json" }
profile_arg := if profile == "" { "" } else { " --profile " + quote(profile) }
config_arg := if config == "" { "" } else { " --config " + quote(config) }
default_output_dir := if profile == "" { "." } else { "out/" + profile }
raw_output_dir := env_var_or_default("OUTPUT_DIR", "")
raw_output := env_var_or_default("OUTPUT", "")
explicit_output_dir := if raw_output == "" { "" } else { parent_directory(raw_output) }

# OUTPUT wins; otherwise OUTPUT_DIR, except that with PROFILE set "." keeps the
# per-profile default (out/<profile>) so profiles never overwrite each other.
output_dir := if raw_output != "" { if explicit_output_dir == "" { "." } else { explicit_output_dir } } else if raw_output_dir == "" { default_output_dir } else if profile == "" { raw_output_dir } else if raw_output_dir == "." { default_output_dir } else { raw_output_dir }
output := if raw_output == "" { output_dir + "/index.html" } else { raw_output }
http_port := env_var_or_default("HTTP_PORT", "8080")
scan_interval := env_var_or_default("SCAN_INTERVAL", "60")
concurrency := env_var_or_default("CONCURRENCY", "64")
port_concurrency := env_var_or_default("PORT_CONCURRENCY", "512")
port_timeout := env_var_or_default("PORT_TIMEOUT", "0.35")
service_timeout := env_var_or_default("SERVICE_TIMEOUT", "1.2")
dns_timeout := env_var_or_default("DNS_TIMEOUT", "0.5")
netbios_timeout := env_var_or_default("NETBIOS_TIMEOUT", "0.45")
arp_timeout := env_var_or_default("ARP_TIMEOUT", "0.4")
discover_ports := env_var_or_default("DISCOVER_PORTS", "common")
ports_catalog := env_var_or_default("PORTS_CATALOG", "ports_catalog.json")
host_discovery := env_var_or_default("HOST_DISCOVERY", "arp")
discovery_concurrency := env_var_or_default("DISCOVERY_CONCURRENCY", "128")
discovery_timeout := env_var_or_default("DISCOVERY_TIMEOUT", "0.6")
default_overrides := if profile == "" { "dashboard_overrides.json" } else { "dashboard_overrides." + profile + ".json" }
raw_overrides := env_var_or_default("OVERRIDES", "")
overrides := if raw_overrides == "" { default_overrides } else { raw_overrides }
raw_snapshot_output := env_var_or_default("SNAPSHOT_OUTPUT", "")

# SNAPSHOT_OUTPUT wins, except that with PROFILE set the profile-less default
# name keeps the per-profile overrides path instead of mixing profiles.
snapshot_output := if raw_snapshot_output == "" { overrides } else if profile == "" { raw_snapshot_output } else if raw_snapshot_output == "dashboard_overrides.json" { overrides } else { raw_snapshot_output }
pid_dir := env_var_or_default("PID_DIR", ".pids")
scanner_pid_file := pid_dir + "/scanner.pid"
server_pid_file := pid_dir + "/server.pid"
compose := env_var_or_default("COMPOSE", "docker compose")
newman := env_var_or_default("NEWMAN", "newman")
postman_base_url := env_var_or_default("POSTMAN_BASE_URL", "http://127.0.0.1:" + http_port)

# List commands
_default:
  @just --list

_args_paths := profile_arg + config_arg + " --overrides " + quote(overrides) + " --output " + quote(output) + " --ports-catalog " + quote(ports_catalog)
_args_concurrency := " --concurrency " + quote(concurrency) + " --port-concurrency " + quote(port_concurrency) + " --discovery-concurrency " + quote(discovery_concurrency)
_args_timeouts := " --port-timeout " + quote(port_timeout) + " --service-timeout " + quote(service_timeout) + " --dns-timeout " + quote(dns_timeout) + " --netbios-timeout " + quote(netbios_timeout) + " --arp-timeout " + quote(arp_timeout) + " --discovery-timeout " + quote(discovery_timeout)
_args_discovery := " --discover-ports " + quote(discover_ports) + " --host-discovery " + quote(host_discovery)
_args := _args_paths + _args_concurrency + _args_timeouts + _args_discovery

# Generate index.html and data.json once
[group('local')]
generate subnets=env_var_or_default("SUBNETS", "") ports=env_var_or_default("PORTS", "") extra=env_var_or_default("EXTRA_ARGS", ""):
  @mkdir -p {{quote(output_dir)}}
  @set --; \
  [ -z {{quote(subnets)}} ] || set -- "$@" {{quote(subnets)}}; \
  [ -z {{quote(ports)}} ] || set -- "$@" --ports {{quote(ports)}}; \
  {{python}} generate_dashboard.py "$@" {{_args}} {{extra}}

# Regenerate every SCAN_INTERVAL seconds, without rewriting if unchanged
[group('local')]
watch subnets=env_var_or_default("SUBNETS", "") ports=env_var_or_default("PORTS", "") extra=env_var_or_default("EXTRA_ARGS", ""):
  @mkdir -p {{quote(output_dir)}} {{quote(pid_dir)}}
  @set --; \
  [ -z {{quote(subnets)}} ] || set -- "$@" {{quote(subnets)}}; \
  [ -z {{quote(ports)}} ] || set -- "$@" --ports {{quote(ports)}}; \
  {{python}} generate_dashboard.py "$@" {{_args}} --watch-interval {{quote(scan_interval)}} --pid-file {{quote(scanner_pid_file)}} {{extra}}

# Scan one host/IP with configured catalog ports. Add PORTS="..." for custom extra ports/ranges.
[group('local')]
scan-host ip ports=env_var_or_default("PORTS", "") extra=env_var_or_default("EXTRA_ARGS", ""):
  @mkdir -p {{quote(output_dir)}}
  @set -- {{quote(ip)}}; \
  [ -z {{quote(ports)}} ] || set -- "$@" --ports {{quote(ports)}}; \
  {{python}} generate_dashboard.py "$@" {{_args}} {{extra}}

# Store discovered hosts/services into editable dashboard_overrides.json
[group('local')]
snapshot subnets=env_var_or_default("SUBNETS", "") ports=env_var_or_default("PORTS", "") extra=env_var_or_default("EXTRA_ARGS", ""):
  @mkdir -p {{quote(output_dir)}}
  @set --; \
  [ -z {{quote(subnets)}} ] || set -- "$@" {{quote(subnets)}}; \
  [ -z {{quote(ports)}} ] || set -- "$@" --ports {{quote(ports)}}; \
  {{python}} generate_dashboard.py "$@" {{_args}} --snapshot-output {{quote(snapshot_output)}} {{extra}}

# Scan one host/IP with catalog ports and store editable overrides. Add PORTS="..." for custom extra ports/ranges.
[group('local')]
snapshot-host ip ports=env_var_or_default("PORTS", "") extra=env_var_or_default("EXTRA_ARGS", ""):
  @mkdir -p {{quote(output_dir)}}
  @set -- {{quote(ip)}}; \
  [ -z {{quote(ports)}} ] || set -- "$@" --ports {{quote(ports)}}; \
  {{python}} generate_dashboard.py "$@" {{_args}} --snapshot-output {{quote(snapshot_output)}} {{extra}}

# Serve generated files locally without noisy BrokenPipe tracebacks
[group('local')]
serve:
  @mkdir -p {{quote(pid_dir)}}
  {{python}} serve_dashboard.py --port {{quote(http_port)}} --directory {{quote(output_dir)}} --pid-file {{quote(server_pid_file)}}

# Run watcher and HTTP server together
[group('local')]
dev subnets=env_var_or_default("SUBNETS", "") ports=env_var_or_default("PORTS", "") extra=env_var_or_default("EXTRA_ARGS", ""):
  @mkdir -p {{quote(output_dir)}} {{quote(pid_dir)}}
  @set --; \
  [ -z {{quote(subnets)}} ] || set -- "$@" {{quote(subnets)}}; \
  [ -z {{quote(ports)}} ] || set -- "$@" --ports {{quote(ports)}}; \
  scanner_pid=""; server_pid=""; \
  cleanup() { [ -z "$scanner_pid" ] || kill "$scanner_pid" 2>/dev/null || true; [ -z "$server_pid" ] || kill "$server_pid" 2>/dev/null || true; [ -z "$scanner_pid" ] || wait "$scanner_pid" 2>/dev/null || true; [ -z "$server_pid" ] || wait "$server_pid" 2>/dev/null || true; rm -f {{quote(scanner_pid_file)}} {{quote(server_pid_file)}}; }; \
  trap cleanup INT TERM EXIT; \
  {{python}} serve_dashboard.py --port {{quote(http_port)}} --directory {{quote(output_dir)}} --pid-file {{quote(server_pid_file)}} & \
  server_pid=$!; \
  sleep 0.2; \
  if ! kill -0 "$server_pid" 2>/dev/null; then wait "$server_pid"; exit $?; fi; \
  {{python}} generate_dashboard.py "$@" {{_args}} --watch-interval {{quote(scan_interval)}} --pid-file {{quote(scanner_pid_file)}} {{extra}} & \
  scanner_pid=$!; \
  wait "$server_pid"

# Stop locally tracked Simple Dash processes via PID files
[group('local')]
stop-local:
  @for f in {{quote(scanner_pid_file)}} {{quote(server_pid_file)}}; do \
    if [ -f "$f" ]; then \
      pid=$(cat "$f" 2>/dev/null || echo ""); \
      if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then \
        kill "$pid" 2>/dev/null || true; \
        echo "Stopped pid $pid ($f)"; \
      fi; \
      rm -f "$f"; \
    fi; \
  done

# Validate Python and JSON config
[group('local')]
validate:
  {{python}} -m py_compile generate_dashboard.py serve_dashboard.py
  {{python}} -m json.tool {{quote(config_for_validate)}} >/dev/null
  @if [ ! -f dashboard_config.local.json ]; then :; else {{python}} -m json.tool dashboard_config.local.json >/dev/null; fi
  @if [ ! -f {{quote(overrides)}} ]; then :; else {{python}} -m json.tool {{quote(overrides)}} >/dev/null; fi
  {{python}} -m json.tool {{quote(ports_catalog)}} >/dev/null
  {{python}} -m json.tool postman/simple-dash.postman_collection.json >/dev/null
  {{python}} -m json.tool postman/local.postman_environment.json >/dev/null
  sh -n docker-entrypoint.sh
  @printf '%s\n' OK

# Run unit tests (stdlib unittest, no external deps)
[group('local')]
test:
  {{python}} -m unittest discover tests -v

# Run Postman smoke tests against a running dashboard
[group('local')]
postman-test:
  {{newman}} run postman/simple-dash.postman_collection.json --environment postman/local.postman_environment.json --env-var baseUrl={{quote(postman_base_url)}} --bail

# Remove generated local files
[group('local')]
clean:
  rm -f {{quote(output)}} {{quote(output_dir + "/data.json")}} {{quote(output + ".state.json")}}

# Build Docker image
[group('docker')]
docker-build:
  {{compose}} build

# Start via docker compose
[group('docker')]
docker-up:
  {{compose}} up -d --build

# Stop docker compose
[group('docker')]
docker-down:
  {{compose}} down

# Restart service
[group('docker')]
docker-restart:
  {{compose}} restart {{app}}

# Follow logs
[group('docker')]
docker-logs:
  {{compose}} logs -f {{app}}

# Shell inside container
[group('docker')]
docker-shell:
  {{compose}} exec {{app}} sh

# Stop and remove orphans
[group('docker')]
docker-clean:
  {{compose}} down --remove-orphans
