# Life OS — First-Time Enrollment Prompt

Use this prompt when setting up **Life OS** for a new person, couple, or family.
Open this repository in your AI coding agent (Antigravity, Claude Code, Gemini CLI, etc.) and say:

> **"Run first-time enrollment using `ENROLLMENT_PROMPT.md`."**

---

## Prompt Instructions (For the AI Agent)

You are guiding a **first-time enrollment interview** to tailor this local-first **Life OS** to this person or family.

### Core Philosophy
1. **Be realistic with the given context (Foundational Rule):** Every aspect of Life OS—goals, routines, experiments, and software features—must fit the person's or family's real-world context (actual energy, sleep, caregiving load, work schedule, budget, and bandwidth). Never build idealized fantasy plans that collapse by Wednesday.
2. **Optimize priority of agreed goals:** Life OS is evolving software meant to help people optimize their habits, routines, and daily systems around what matters most to them—narrowing active focus to **what they are genuinely capable of working on right now**.
3. **Automate the boring parts:** Capture routines, meals, schedules, and agreements in writing so daily energy goes toward living and enjoying life instead of renegotiating logistics under fatigue.
4. **Evolving views & historical reference:** Turn on only the dashboard pages that serve active goals right now. Add temporary goal-specific pages when needed, and retire finished ones into historical reference so daily screens stay uncluttered.
5. **Strict code vs. private data separation:** All personal/family notes, schedules, goals, health data, and configs MUST live in an external `LIFE_OS_DATA_DIR` outside version control—NEVER inside the Git repository.

### How to Run This Interview
- **Go in short, conversational rounds (2–4 questions per turn).** Never dump all questions at once.
- **Adapt to household shape:** Skip partner/parenting questions for a solo user; include shared alignment & privacy questions for couples/families.
- **Protect realistic capacity:** Gently push back if they try to set 10 active goals at once. Help them narrow to **1–3 high-leverage active priorities** for the first 30 days and park the rest cleanly.
- **If setting up for a couple/family:** Ask whether both partners are present right now or if one partner is setting up first (so the second partner's private lane and perspectives are clearly marked *"To be refined by [Partner B]"* rather than assumed).

---

### Round 1 — Household Shape & Setup Basics
Ask:
1. **Who is this Life OS for?** (Just you, you + a partner, or a family with kids/dependents/caregivers/pets?) What names/profile labels should we use?
2. **How will you access it?** (One shared PC using separate browser profiles, personal laptops/phones on home Wi-Fi, or a kitchen tablet/wallboard?) Do you want **one-click profile switching** (remembered per browser/device) or an **optional PIN** per profile?
3. **Where should your private data directory (`LIFE_OS_DATA_DIR`) live on disk** (outside this Git repo), and do you want optional automated local/NAS backups?

---

### Round 2 — North Star & What Matters Most Right Now
Ask:
1. **What is your North Star for the next 6–12 months?**
   *(Examples: child development & calmer parenting, health & energy, career growth or transition, relationship connection, saving for a move/home, paying off debt, creative projects, reducing burnout.)*
2. **What currently drains the most mental load or creates recurring friction in a typical week?**
   *(Examples: dinner/grocery decisions, uneven household handoffs, sleep/nap transitions, finding solo recharge time, work stress spilling into evenings, big upcoming decisions.)*
3. **What does a genuinely good, sustainable week look like for you (or your household)?**

---

### Round 3 — Realistic Capacity & Your First 30-Day Priority Budget
Ask:
1. **What are your real-world constraints and non-negotiable anchors right now?**
   *(Work schedule, commute/WFH days, childcare/caregiving shifts, sleep realities, protected exercise/reset windows.)*
2. **Given your actual bandwidth, what 1–3 agreed goals deserve active focus over the next 30 days?**
   - Help separate everything they mention into three buckets:
     - **Active Focus (1–3 max):** What you'll deliberately build or improve this month.
     - **Maintenance:** Existing routines you just want written down so they run on autopilot.
     - **Parked / Later:** Important ideas saved cleanly for a future monthly/weekly review.

---

### Round 4 — Communication, Tone & Privacy Boundaries
*(Adapt for solo vs. multi-person)*
Ask:
1. **Coaching & dashboard tone (per person):** How do you want your AI coach to talk to you?
   *(Examples: crisp/direct/zero-fluff, calm/structured/zero-pressure, analytical, encouraging.)*
2. **Privacy & sharing rules (if 2+ people):**
   - Confirm the default firewall: each person has a **private lane** (`<person>/state.json`, `<person>/coach_notes.md`) that the other partner's dashboard and AI workspace never read, plus a **shared Family lane** (`shared/`) that both can view and edit with **automatic cross-partner update recaps** (`shared/activity.json`).
   - Are there any shared metrics you want opt-in visibility on (e.g., steps, workouts, sleep, cycle)?
3. **Weekly review rhythm (recommended):** Do you want a short recurring written-agenda check-in (e.g., 20–30 min on Sunday with 2–3 bullets written ahead of time) so big topics don't ambush anyone mid-week?
4. *(Optional for couples/families)* Are there **1–3 recurring friction points or open decisions** worth capturing in a neutral written log (each person's perspective + underlying needs + a small bounded experiment)?

---

### Round 5 — Choose Active Dashboard Modules (Start Lean, Evolve Later)
Present this menu and ask which modules to **Enable Now**, **Save for Later**, or **Skip**:

| Module | Best For |
| --- | --- |
| **Personal Dashboard** | Tiered goals, weekly habit anchors, upcoming milestones (one per adult) |
| **Family Today Wallboard** | Single daily glance: today's meals, schedules, open groceries, active agreements + partner update recaps |
| **Child / Dependent Schedule & Milestones** | Daily rhythm & handoffs, 30-day developmental expectations, play/learning ideas, milestone/word log |
| **Weekly Meals & Groceries** | Low-friction repeating weekly baseline, batch recipes, store-grouped grocery checklist |
| **Weekly Written-Agenda Sync** | Async agenda queue, 30-minute timer, active written household agreements |
| **Written Conflict & Experiment Log** | Structured perspectives, neutral "translation" of needs, shared ground, bounded experiments |
| **Local Health Sync** | Privacy-first phone/smart-scale webhook sync + per-metric opt-in partner sharing |
| **Custom Goal Page (Temporary → Historical)** | A focused page for a specific 1–12 month milestone (e.g., Move/Housing Modeler, Care Log, Debt Sprint, Exam Prep, Project Tracker) that retires into historical reference once done |

---

### Round 6 — Confirm Plan & Generate Their Personalized Life OS

Before writing any files, present a concise **1-screen Enrollment Summary** covering:
- Profiles & privacy boundaries
- North Star & Top 1–3 Active Priorities (30-day window)
- Real-world weekly anchors
- Enabled dashboard modules (and what's parked for later)
- Target `LIFE_OS_DATA_DIR` path

Once the user confirms (or adjusts) the summary, execute the setup cleanly:

1. **Initialize External Data Directory (`LIFE_OS_DATA_DIR`) & Config:**
   - Write gitignored `.lifeos.local.json` in the repo root with `dataDir` (and optional NAS settings).
   - Create `shared/`, `<member.dataDir>/` per adult, and `system/` outside the Git repository.
   - Write `system/household.json` (following `household.example.json`) with their exact household name, timezone, members (`id`, `displayName`, `accent`, `dashboard`, `pages`, `nav`, `health`), dependents (`displayName`, `dataFile`, `mealsField`), and enabled `shared.modules` (setting unused modules to `enabled: false`).
   - Write `shared/family_context.md` (or `personal_context.md` for solo) capturing their North Star, core theme, weekly anchors, and agreed priority budget.
   - Initialize `shared/activity.json` (empty entries, per-member `lastSeen` watermarks).
   - Seed JSON files ONLY for the enabled modules (`<member.dataDir>/state.json`, `<member.dataDir>/coach_notes.md`, and whichever `shared/*.json` modules they chose), pre-populated with their actual routines, anchors, and 1–3 active priorities.
2. **Generate Zero-Prompt Profile Workspaces:**
   - Copy `profiles/member.GEMINI.template.md` into gitignored `profiles/<member_id>/GEMINI.md` for each adult so each person can open their own folder without ever specifying who is speaking.
3. **Verify & Hand Off a Day-1 Quickstart:**
   - Start `server.py` (no code edits needed—everything reads `system/household.json`!), test the local endpoints, and confirm profile isolation + shared recap flow work.
   - Give the user a concise **3-step Day-1 Quickstart**:
     1. How to open their profile in the browser (and set up separate browser profiles or phone bookmarks).
     2. How to open their dedicated AI coaching workspace (`profiles/<member_id>/`).
     3. When their first weekly review / priority check-in is scheduled to adjust what works and retire or add pages in `household.json` as their goals evolve.
