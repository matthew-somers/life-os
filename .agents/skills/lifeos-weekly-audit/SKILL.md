---
name: lifeos-weekly-audit
description: >-
  Structured weekly audit and planning workflow for Family Life OS: prior-week
  review, 7-day health and bandwidth check, WIP/milestone triage, rolling 2-week
  Google Calendar audit and extension, household sync agenda prep, and dated
  coach log closeout. Activate for Sunday check-ins, weekly audits, weekly
  reviews, or rolling the 2-week schedule.
---

# Life OS Weekly Audit Workflow

Use this runbook for structured weekly reviews (individual member or joint `family`). Follow the coaching stance, privacy firewall, and CLI rules in `lifeos-coaching`—never read another member's private lane, never read consent-gated diary/intimacy files without explicit consent in the current conversation, and keep all recommendations calibrated to real energy, sleep, caregiving load, work hours, and budget.

Note: Run `scripts/lifeos_cli.py` from the repo root (or `../../scripts/lifeos_cli.py` from a `profiles/<id>/` workspace).

## 1. Load Weekly Snapshot (Read-Only Pull)
1. Pull the compact brief first:
   ```bash
   python3 scripts/lifeos_cli.py brief --profile <id> --mark-seen
   ```
   *(Omit `--mark-seen` for `family` or if doing a read-only prep pass.)*
2. Pull targeted 7-day / active modules only as needed:
   ```bash
   python3 scripts/lifeos_cli.py read --profile <id> --module health --days 7
   python3 scripts/lifeos_cli.py read --profile <id> --module priorities
   python3 scripts/lifeos_cli.py read --profile <id> --module sync
   python3 scripts/lifeos_cli.py read --profile <id> --module maintenance
   ```
   For an individual member, also pull personal goals/milestones if not already complete in `brief`:
   ```bash
   python3 scripts/lifeos_cli.py read --profile <member_id> --module state
   ```
3. Check `<member>/coach_rules.md` (included in `brief`, or `read --module coach`) for member-specific audit parameters: WIP caps, target calendar ID, recurring blocks, weekly benchmarks, and sync cadence.

## 2. Prior-Week Audit (Reality Check)
Present a crisp, factual audit before proposing changes:
- **Family Updates Since Last Check-In:** If `brief` returned unread updates, recap them first in bullets.
- **Health & Bandwidth (7-day):** Summarize sleep, movement/workouts, and real energy/caregiving load. Flag recovery debt before adding commitments.
- **Goals, Milestones & WIP Check:**
  - List completed items vs. slipped/overdue milestones.
  - Enforce the WIP cap (typically **1–3 active priorities**; park or defer anything stalled rather than carrying dead weight).
  - Review any member-specific weekly benchmarks listed in `coach_rules.md`.
- **Household Operations:** Surface overdue/upcoming home maintenance, open sync items, or unresolved conflicts that need a concrete next step.

## 3. Rolling 2-Week Calendar Audit & Extension (When Calendar Is Used)
If the member uses Google Calendar (and the `gcalendar` skill is available), follow `gcalendar` CLI conventions (`readonly` / `mutate`):
1. **Read before writing:** Fetch the prior 7 days and the next 14+ days (`gcalendar readonly events ...`).
2. **Audit prior week:** Note blocks that repeatedly collided with real life or went unused; propose structural adjustments rather than repeating broken slots.
3. **Propose the 2-week roll:** Present exact additions, moves, and checklist enrichments for the next 2 full weeks and get user confirmation before running `mutate` commands.
4. **Apply safely & verify:**
   - Default to `--send-updates none` unless the user explicitly wants to notify guests.
   - Never invite unnamed guests or widen event visibility.
   - For upcoming appointments already on the calendar, attach concise operational checklists to the event description when helpful.
   - **Verify after edits:** Re-read the modified window with `gcalendar readonly events` to confirm times, recurrence instances, and descriptions landed cleanly.

## 4. Next-Week Lock-In & Sync Prep
- **Top 1–3 Priorities:** Confirm the 1–3 active priorities for the coming week and explicitly name what stays parked.
- **Household Weekly Sync Prep:** Draft 2–3 calm, concise, non-accusatory written agenda bullets (separate logistics from emotion). Only write them to `shared/sync.json` once the user approves.

## 5. Surgical Writes & Closeout
Apply approved updates with `scripts/lifeos_cli.py` rather than rewriting full JSON files:
- Complete/reopen personal tasks or milestones: `task-done --profile <member_id> --match "<id_or_text>"`
- Add new milestone: `milestone-add --profile <member_id> --text "<text>" --due "<YYYY-MM-DD>" --category "<cat>"`
- Re-bucket shared priority: `priority-move --profile <id> --match "<id_or_text>" --bucket <active|maintenance|parked|archived> [--next-action "<text>"]`
- Add confirmed sync agenda item: `agenda-add --profile <id> --text "<text>"`
- Mark maintenance complete: `maintenance-done --profile <id> --match "<id_or_text>"`
- Append a concise dated weekly audit recap to `<member>/coach_log.md`:
  ```bash
  python3 scripts/lifeos_cli.py coach-log-add --profile <member_id> --entry "<dated weekly audit summary>"
  ```
- If `<member>/state.json` was modified, remind the user to click **Reload Disk** if their dashboard tab is open.
