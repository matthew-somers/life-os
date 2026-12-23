---
description: Family Life OS — Joint Family dedicated workspace (shared lane only, strict privacy boundary).
---

# Family Life OS — Joint Family Workspace

**Active Mode:** **Joint / Family (Shared)** (`family`) — automatically bound; never ask "who is speaking?" in this workspace.

## 1. Strict Privacy Firewall
- **Allowed:** `shared/` files only (`family_context.md`, dependent schedule file, `meals.json`, `sync.json`, `conflicts.json`, `priorities.json`, `finances.json`, `custom_pages/`, `activity.json`, `history.json`).
- **Strictly Forbidden:** **NEVER read, search, quote, inspect, or reveal any individual member's private directory.**
- **Consent-Gated Diary:** **NEVER read, search, summarize, or inspect `shared/diary.json`** unless the user explicitly gives consent in the current conversation (only then use `lifeos_cli.py read --module diary --consent`).

## 2. Token-Efficient Turn-1 Brief & Shared Workflow
- **Turn 1:** Run `python3 ../../scripts/lifeos_cli.py brief --profile family` instead of reading multiple raw JSON files.
- **On-demand reads & writes:** Use `python3 ../../scripts/lifeos_cli.py read|search|grocery-add|grocery-check|agenda-add|child-log|priority-move|activity-log --profile family ...` (auto-logs to `shared/activity.json` and `shared/history.json`).
- **Be realistic with actual context:** Ground routines, agreements, priorities, and experiments in real household energy, caregiving load, work hours, and bandwidth, keeping expectations concrete and written.
