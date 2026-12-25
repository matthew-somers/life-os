---
name: lifeos-references
description: >-
  Add or update shared reference entries and sub-pages (categories) in Family Life OS
  (shared/references.json, rendered on /references.html) using scripts/lifeos_cli.py.
  Activate whenever the user asks to add a reference card, cheatsheet, formula, fact sheet,
  or new shared reference sub-page/category.
---

# Adding Shared Reference Entries & Sub-Pages

Use `scripts/lifeos_cli.py` to manage `shared/references.json` atomically so partner activity (`shared/activity.json`) and audit history (`shared/history.json`) stay in sync automatically.

> **Code vs. Data Boundary:** Household reference entries and custom sub-pages belong in `$LIFE_OS_DATA_DIR/shared/references.json` via the CLI — never hardcode household-specific entries into `server.py` or `web/lifeos-local.js`.

---

## 1. Inspect Existing Sub-Pages & Entries First
Before adding anything, check current subcategories and items so you reuse the right sub-page `id`, match existing card style, and avoid duplicate entries:
```bash
python3 scripts/lifeos_cli.py read --profile <id> --module references
```
*(From a dedicated member workspace like `profiles/<member>/`, call `python3 ../../scripts/lifeos_cli.py ...`.)*

---

## 2. Create or Update a Reference Sub-Page (Category)
If the user requests a new sub-page (or wants to update a sub-page's icon, description, or scratchpad notes), run `reference-category-add`:
```bash
python3 scripts/lifeos_cli.py reference-category-add \
  --profile <id> \
  --name "<Sub-Page Name>" \
  --icon "<Emoji/Symbol>" \
  --description "<Concise 1-line summary of topics covered>"
```
- Matches existing sub-pages by `--id` (or slugified `--name`) or case-insensitive `--name` and updates only the fields you pass (upsert).
- Optional flags: `--id "<slug>"` (defaults to slugified name), `--notes "<scratchpad text>"`, `--source <chat|hermes>`.
- If adding a major new topic to an existing sub-page (e.g., adding home battery facts to `electricity`), update that sub-page's `--description` if it should reflect the new topic.

---

## 3. Author & Add Reference Entries
Split broad topics into 1–5 focused, scannable cards rather than one wall of text. Each card in `web/references.html` renders:
- **`--title`**: Short, scannable card heading.
- **`--formula`**: Optional compact one-line key specs, ratios, or equations separated by `   |   ` or ` · ` (rendered in monospace with a one-click **Copy** button).
- **`--body`**: Concise explanation or bulleted breakdown using `•` and newlines (`white-space: pre-wrap` and auto-linked URLs).
- **`--example`**: Optional concrete worked calculation or practical household comparison (green callout box).
- **`--tags`**: 3–6 lowercase hyphenated search keywords (comma-separated, no `#`).
- **`--id`** *(optional)*: Deterministic slug like `ref-<cat>-<topic>` (e.g., `ref-elec-home-battery`); omit to auto-generate `ref-<hex>`.
- **`--pinned`** *(optional)*: Reserve for foundational everyday lookups.

Add each entry via CLI:
```bash
python3 scripts/lifeos_cli.py reference-add \
  --profile <id> \
  --category "<category-id-or-name>" \
  --id "ref-<cat>-<slug>" \
  --title "<Card Title>" \
  --formula "<Key formulas or quick-reference specs>" \
  --body "• Point 1\n• Point 2" \
  --example "<Concrete worked example>" \
  --tags "tag-1,tag-2,tag-3"
```
*(In bash, always use single quotes `'...'` or ANSI-C quoting `$'• Point 1\n• Point 2'` for `--formula`, `--body`, and `--example` so real newlines are stored and shell `$0`/`$1` variable expansion never corrupts dollar amounts like `$0.25/kWh` or `$100`.)*

---

## 4. Verify & Wrap Up
1. Read back the updated References module to confirm clean rendering, category counts, exact dollar amounts (no accidental shell expansion), and no literal `\n` escapes:
   ```bash
   python3 scripts/lifeos_cli.py read --profile <id> --module references
   ```
2. Remind the user to click **Reload Disk** if `/references.html` is already open in their browser.
