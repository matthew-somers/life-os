---
name: lifeos-enrollment
description: >-
  First-time household enrollment and workspace setup for Family Life OS. Activate when
  system/household.json does not exist yet or when the user asks to set up, onboard, or
  enroll a new household or member profile.
---

# Life OS First-Time Enrollment

1. Read `ENROLLMENT_PROMPT.md` at the repository root and follow its guided setup flow.
2. Create `$LIFE_OS_DATA_DIR/system/household.json` (modeled on `household.example.json`) and initial `shared/` and `<member.dataDir>/` files outside the git repository.
3. For dedicated zero-prompt workspaces, copy `profiles/member.GEMINI.template.md` to gitignored `profiles/<member_id>/GEMINI.md` (and optionally `profiles/member.SOUL.template.md` for Hermes), replacing placeholders.
4. Verify enrollment with `python3 scripts/lifeos_cli.py profiles`.
