---
name: lifeos-new-page
description: >-
  End-to-end checklist for adding a new shared or personal page/module to Family Life OS
  (server.py API, web UI, Family Wallboard, offline PWA/IndexedDB adapter, service worker,
  CLI commands, household.json registration, and isolated verification). Activate whenever
  creating a new top-level section or page in Life OS.
---

# Adding a New Page / Module to Family Life OS

Follow this checklist so new pages work identically across the local server, offline PWA mode, global search, Weekly Sync digest, CLI, and multi-member privacy boundaries.

## 0. Non-Negotiable Principles
- **100% Generic Code:** NEVER hardcode household member names, personal notes, or family-specific items in tracked repo files. Populate member lists dynamically from `/api/household` and current user identity from `/api/auth/me` (`me.user`, `me.displayName`, `me.role`).
- **Lean Scope:** Only build what reduces real household mental load; keep views simple and fast on mobile and desktop.
- **Privacy Firewall:**
  - **Shared pages** read/write only `LIFE_OS_DATA_DIR/shared/<mod>.json` via `/api/shared/<mod>`.
  - **Personal pages** read/write only the signed-in member's private lane via `/api/member/<mod>` and are listed in that member's `pages` / `nav` in `household.json`.

---

## 1. Backend (`server.py`)
For a new shared module `<mod>` backed by `shared/<mod>.json` and served at `/<mod>.html`:
1. **File constant:** Add `<MOD>_FILE = DATA_DIR / "shared" / "<mod>.json"` near the other `*_FILE` constants.
2. **Route allowlist:** Add `"/<mod>.html"` to `SHARED_PAGES`.
3. **Default household:** Add `{"id": "<mod>", "label": "<Label>", "href": "/<mod>.html", "enabled": True, "status": "active"}` to `_default_household()["shared"]["modules"]`.
4. **Default data builder:** Add `default_<mod>_data() -> dict` returning a clean empty schema (`version`, `updatedAt`, etc.).
5. **Activity diff:** Add `if area == "<mod>":` in `summarize_shared_change()` so partner activity and `shared/history.json` log meaningful summaries.
6. **Weekly Sync digest (optional):** Surface key counts or suggested bullets in `build_sync_digest()`.
7. **Global search:** Index searchable fields in `run_global_search()` pointing to `"<mod>.html"`.
8. **Sync bundle merge:** Add `"<mod>.json": [("<list_field>", ("id", "title"))]` to `list_rules` in `_merge_json_doc()`.
9. **HTTP endpoints:**
   - `do_GET`: Handle `if path == "/api/shared/<mod>":` with `self._require_access(hh, all_profiles, is_api=True)`.
   - `do_POST`: Add `"/api/shared/<mod>"` to the shared POST tuple and `target_map` (`(<MOD>_FILE, "<mod>", "/<mod>.html")`).

---

## 2. Web UI (`web/`)
1. **Create `web/<mod>.html`:**
   - Copy the standard dark/light CSS variables, header (`syncPill`, `Reload Disk`, `Light / Dark`, `reminder.png`), and `<nav class="tabs" data-lifeos-nav="shared">` from an existing shared page (e.g., `web/meals.html` or `web/maintenance.html`).
   - Load `<script src="lifeos-local.js"></script>` in `<head>` and `<script src="lifeos-session.js"></script>` at the end of `<body>`.
   - Use `/api/auth/me` (fields: `me.user`, `me.displayName`, `me.role`) and `/api/household` (`hh.members`) — never `/api/me` or hardcoded names.
2. **Family Wallboard (`web/family.html`):** If the module has timely/actionable items, add a compact summary card in `web/family.html` fetching `/api/shared/<mod>` with a link to `<mod>.html`.
3. **Personal Dashboards (`web/index.html` & `web/personal.html`):** If items can be assigned to a specific member (`assignee` member `id` or `""` for everyone), optionally surface due-soon items assigned to `me.user` or unassigned in the personal Upcoming Tasks list.
4. **Offline PWA & IndexedDB (`web/lifeos-local.js`):** Update all 6 places:
   - `SHARED_PAGES` Set → add `"/<mod>.html"`
   - `defaultModules()` → add the module entry
   - `runLocalSearch()` → index `shared/<mod>.json`
   - `sharedRoutes` → add `"/api/shared/<mod>"` with `key`, `area`, `page`, and `def`
   - `WHOLE_DOC_PATHS` Set → add `"/api/shared/<mod>"`
   - `prewarmServerCache` `urls` list → add `"/api/shared/<mod>"`
5. **Shared Navigation & Login (`web/lifeos-session.js` & `web/login.html`):**
   - Add `"/<mod>.html"` to `SHARED_PATHS` in `web/lifeos-session.js`.
   - Add `"/<mod>.html"` to `sharedSet` in `web/login.html`.
6. **Service Worker (`web/sw.js`):**
   - Add `"./<mod>.html"` to `APP_SHELL`.
   - Bump `CACHE_NAME` (e.g., `lifeos-shell-v15` → `lifeos-shell-v16`) so existing browsers refresh the shell.
7. **Example config (`household.example.json`):** Add the module entry to `shared.modules`.

---

## 3. CLI (`scripts/lifeos_cli.py`)
1. **`brief`:** Include a compact summary of hot/due items in `cmd_brief()` and `_format_brief_md()` (respecting member assignment filters when `--profile` is an individual member).
2. **`read`:** Add `"<mod>"` to the `--module` choices, `cmd_read()`, and `_format_read_md()`.
3. **Surgical writes:** Add focused subcommands (e.g., `<mod>-add`, `<mod>-done`) that use `srv.atomic_write_json`, `srv.summarize_shared_change`, and `srv.append_activity`.

---

## 4. Verification & Live Rollout
1. **Syntax check:** `python3 -m py_compile server.py scripts/lifeos_cli.py`
2. **Isolated fixture test (never pollute live data during tests):**
   - Run with `LIFE_OS_DATA_DIR=/tmp/lifeos-test-...` (copying `household.example.json` if testing multi-member behavior).
   - Test CLI commands (`read`, write commands, `brief`, `search`).
   - Spin up `srv.ThreadingHTTPServer(("127.0.0.1", 0), srv.DashboardHandler)` in a daemon thread, authenticate via `POST /api/auth/login` with `{"profile": "family", "pin": ""}` using `urllib.request.ProxyHandler({})` + `HTTPCookieProcessor`, and assert `GET /<mod>.html`, `GET/POST /api/shared/<mod>`, and `/api/search`.
3. **Git hygiene:** Check `git status` and `git diff` to verify zero personal data, private paths, or hardcoded names.
4. **Live household activation (outside git, in `$LIFE_OS_DATA_DIR`):**
   - Add the module entry to `$LIFE_OS_DATA_DIR/system/household.json` under `shared.modules` if not already present (existing households won't automatically get `_default_household()` entries).
   - Seed any requested household items via `scripts/lifeos_cli.py` (never by hardcoding them in code).
   - Remind the user to restart `systemctl --user restart life-dashboard.service` (if running) and refresh their browser tab.
