---
name: lifeos-conflicts
description: >-
  Log a new partner conflict or update an existing conflict in Family Life OS
  (shared/conflicts.json, rendered on /conflicts.html) using scripts/lifeos_cli.py.
  Activate whenever the user wants to document a recurring disagreement, add a partner's
  perspective or new observation to an existing conflict, update status/priority/plan/open
  questions, or resolve a logged conflict.
---

# Logging & Updating Partner Conflicts

Use `scripts/lifeos_cli.py` to manage `shared/conflicts.json` atomically so partner activity (`shared/activity.json`) and audit history (`shared/history.json`) stay in sync automatically.

> **Code vs. Data Boundary:** Household conflicts belong in `$LIFE_OS_DATA_DIR/shared/conflicts.json` via the CLI — never hardcode household names or conflict entries into tracked repo files.

---

## 0. Constructive Framing Guardrails (Before Writing)
`shared/conflicts.json` is readable by **both** partners. Apply these rules before every write:
- **Cool down first:** Never write raw anger, sarcasm, blame, or character labels into the shared log. Distill observable behavior, concrete impact, and clear preferences.
- **Charitable & accurate perspectives:** Preserve both partners' voices fairly. Map `Partner A` to `partners[0]` and `Partner B` to `partners[1]` (confirm via `read --module conflicts`).
  - When logging a new conflict from one partner's side only, fill their perspective clearly and set the other partner's perspective to a neutral placeholder (e.g., `"Pending <Partner>'s full perspective."`) rather than guessing or caricaturing them.
  - When one partner relays a newly shared preference or observation from the other partner, integrate it faithfully and neutrally without erasing existing context.
- **Keep derived sections in sync:** When new information meaningfully shifts the underlying need, shared ground, current plan, or answers an open question, update `translation`, `sharedGround`, `currentPlan`, and/or `openQuestions` in the same `conflict-update` call so the card stays coherent.

---

## 1. Inspect Existing Conflicts First
Always read the current conflict log before adding or updating so you match the right `id`, avoid duplicates, verify which partner is Partner A vs. Partner B, and see existing wording:
```bash
python3 scripts/lifeos_cli.py read --profile <id> --module conflicts --all
```
*(From a dedicated member workspace like `profiles/<member>/`, call `python3 ../../scripts/lifeos_cli.py ...`. Omit `--all` if you only need open items; include `--all` when checking whether a similar resolved or active conflict already exists.)*

---

## 2. Update an Existing Conflict (`conflict-update`)
Prefer updating an existing conflict when the new note, preference, status change, or agreement belongs to an already-logged topic.

Match by exact conflict ID (e.g., `cf-3`) or a unique case-insensitive title substring:
```bash
python3 scripts/lifeos_cli.py conflict-update \
  --profile <id> \
  --match "cf-3" \
  --append-partner-b '<New observation or preference to append>' \
  --translation '<Updated neutral underlying-needs synthesis>'
```

**Available flags:**
- **Metadata:** `--title`, `--category`, `--status` (`Active` | `Experimenting` | `Needs Discussion` | `Resolved`), `--priority` (`High` | `Medium` | `Low`)
- **Replace text fields:** `--partner-a`, `--partner-b`, `--translation`, `--shared-ground`, `--current-plan`, `--open-questions`
- **Append to text fields:** `--append-partner-a`, `--append-partner-b`, `--append-translation`, `--append-shared-ground`, `--append-current-plan`, `--append-open-questions`
- **Source tag:** `--source <chat|hermes>` (default `chat`)

Use `--append-*` for small additive facts when the rest of the field should stay untouched; use the replace flags when weaving a new point smoothly into an existing paragraph.

---

## 3. Log a New Conflict (`conflict-add`)
Create a new entry when the topic is distinct from existing cards (or when splitting a broad conflict so each issue can be resolved cleanly):
```bash
python3 scripts/lifeos_cli.py conflict-add \
  --profile <id> \
  --title '<Clear, neutral topic title>' \
  --category '<Category>' \
  --status 'Needs Discussion' \
  --priority 'Medium' \
  --partner-a '<Partner A perspective>' \
  --partner-b '<Partner B perspective>' \
  --translation '<Neutral synthesis of both underlying needs>' \
  --shared-ground '<Shared values or points of agreement>' \
  --current-plan '<Concrete bounded experiment or agreement>' \
  --open-questions '<Specific questions to align on next>'
```
- `--id` is optional; omitting it auto-assigns the next sequential `cf-<n>` ID.
- Reuse an existing category name when one fits (check `read --module conflicts --all`).
- In bash, prefer single quotes `'...'` (or ANSI-C quoting `$'...'`) so apostrophes, quotes, or `$` signs are not expanded by the shell.

---

## 4. Verify & Wrap Up
1. Read back the conflicts module to confirm the updated card reads cleanly and accurately:
   ```bash
   python3 scripts/lifeos_cli.py read --profile <id> --module conflicts --all
   ```
2. Optionally offer to queue the topic onto Weekly Sync (`agenda-add`) if it needs a live conversation.
3. Remind the user to click **Reload Disk** if `/conflicts.html` is already open in their browser.
