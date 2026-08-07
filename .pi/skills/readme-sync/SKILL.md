---
name: readme-sync
description: Keep README.md synchronized with repository changes. Use whenever modifying code, config schemas, Justfile commands, Docker setup, generated UI, CLI options, or user-facing behavior in a repository that has README.md.
---

# README Sync

When this skill applies, update documentation in the same turn as the functional change.

## Checklist

1. The repo ships **two** README files that are translations of each other:
   - `README.md` — English, the default GitHub view;
   - `README.ru.md` — Russian.
   Update **both** in the same change. Keep section structure parallel.
2. If user-facing behavior changed, update the affected sections in both files:
   - quick start;
   - commands;
   - configuration schema;
   - environment variables;
   - Docker usage;
   - UI scopes/features (command center);
   - troubleshooting;
   - project layout.
3. Keep examples aligned with actual files:
   - `Justfile` recipes and variables;
   - `dashboard_config.json` keys;
   - `generate_dashboard.py --help` options;
   - `docker-compose.yml` environment variables.
4. Prefer concise examples that users can copy/paste.
5. Run validation when possible:
   ```bash
   just validate
   ```
6. In the final response, mention what README sections were updated (in which language).

## Project-specific notes

For Simple Dash, document new functionality around:

- command-center scopes (Attention / All / Machines / Services / Links) and structured search tokens (`type:`, `status:`, `subnet:`, `port:`, `tag:`);
- profiles (`PROFILE`, `configs/<name>.json`, `dashboard_overrides.<name>.json`, `out/<name>/` output);
- port discovery modes (`none`, `common`);
- `PORTS` ranges;
- `scan-host`, `snapshot`, `snapshot-host` recipes;
- `dashboard_overrides.json`;
- duplicate groups;
- hostnames and per-host service overrides;
- Docker/watch behavior;
- `.env` / `.env.example` workflow;
- `dashboard_config.local.json` private local config workflow.
