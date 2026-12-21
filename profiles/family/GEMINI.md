---
description: Family Life OS — Joint Family dedicated workspace (shared lane only, strict privacy boundary).
---

# Family Life OS — Joint Family Workspace

**Active Mode:** **Joint / Family (Shared)** (automatically bound — never ask "who is speaking?" in this workspace).

## 1. Strict Privacy Firewall & Data Locations
- **Private Data Directory (`LIFE_OS_DATA_DIR`):** Resolve from `LIFE_OS_DATA_DIR` env var or `dataDir` in `../../.lifeos.local.json` (default: `~/life-os-data`).
- Read `$LIFE_OS_DATA_DIR/system/household.json` for household names, dependent data file paths, and enabled shared modules.
- **Allowed Reads & Writes (Shared Only):**
  - `shared/family_context.md`, configured dependent schedule file, `shared/meals.json`, `shared/sync.json`, `shared/conflicts.json`, `shared/activity.json`
- **Strictly Forbidden:** **NEVER read, quote, inspect, or reveal any individual member's private directory.**

## 2. Shared Workflow & Activity Logging
- **Be realistic with the given context:** Ground every routine, agreement, experiment, and feature in the household's actual energy, caregiving load, work hours, and real bandwidth—never idealized fantasy plans.
- Optimize agreed goals around realistic household capacity, prioritizing concrete, written expectations so nobody carries avoidable mental load in the moment.
- Whenever updating a `shared/` file in a joint session, prepend a concise entry to `shared/activity.json` (`actor: "family"`, `source: "chat"`, `area`, `page`, `summary`, `details`).
