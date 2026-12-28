---
name: lifeos-dev
description: >-
  Software engineering, local server, systemd service, testing, and git-hygiene rules
  for the Family Life OS repository. Activate when modifying server.py, web/*, scripts/*,
  systemd/*, or testing HTTP endpoints and deployments.
---

# Life OS Local Software Engineering

## Architecture & Constraints
- **Server:** `server.py` (stdlib-only Python `ThreadingHTTPServer`, `0.0.0.0:8765`, static root `./web`, config-driven via `$LIFE_OS_DATA_DIR/system/household.json`).
- **CLI:** `scripts/lifeos_cli.py` reuses `server.py` helpers for atomic writes, search, activity diffs, and history audit entries.
- **100% Generic Code:** Keep all HTML/JS/Python views config-driven via `household.json`. NEVER hardcode household member names, personal notes, financials, API keys, webhook tokens, or family photos in tracked files.
- **Lean Principle:** Build the leanest, most sustainable tool that reduces daily mental load right now; retire or archive views once a goal completes or context shifts.

## External Private Data Layout (`LIFE_OS_DATA_DIR`)
Resolved from `LIFE_OS_DATA_DIR` env var or `dataDir` in gitignored `.lifeos.local.json` (default: `~/life-os-data`):
- `shared/` — `family_context.md`, dependent file (e.g. `child.json`), `meals.json`, `sync.json`, `conflicts.json`, `priorities.json`, `finances.json`, `custom_pages/`, `activity.json`, `history.json`, `assets/reminder.png`
- `<member.dataDir>/` — private lane (`state.json`, `coach_rules.md`/`coach_notes.md`/`coach_log.md`, `history.json`, optional `housing.json`, `care_log.json`, `steam_config.json`, `playnite_games.json`)
- `system/` — `household.json`, `health_data.json`, `sync_config.json`, `auth_config.json`, `last_webhook_payload.json`, `nas_sync.log`

## Services & Verification
- Persistent Linux/WSL2 user services (`systemd --user`): `life-dashboard.service` and optional `life-dashboard-nas-sync.timer`.
- Test HTTP endpoints via Python `urllib` with `urllib.request.ProxyHandler({})` in sandboxed shells.
- Test CLI or server changes against a temporary fixture directory (`--data-dir /tmp/...` or `LIFE_OS_DATA_DIR=/tmp/...`) rather than touching live household private data.
- Before committing, verify `git status` and `git diff` contain zero personal data, private paths, or hardcoded names.

## Release Checklist
- Bump `VERSION` and the Service Worker cache version in `web/sw.js` (when web assets change).
- Add a concise bullet for the new release at the top of `## Release History` in `README.md`, moving `(Current Release)` from the previous entry to the new one.
- Commit and tag the release (`vX.Y.Z`) only after verifying `git diff` is free of personal/private data.
