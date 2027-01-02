# Life OS

**A 100% local, evolving software base that helps you set and achieve any goal by creating custom software to assist you—installed, customized, and updated by your AI.**

Most productivity apps force your life into rigid, one-size-fits-all SaaS templates. **Life OS** takes the opposite approach: it is a lightweight, zero-dependency, local-first starting codebase stored in plain JSON and Markdown on your own machine. **Give this repo to your AI** (an AI IDE like Antigravity, Cursor, Windsurf, or VS Code + AI agent, or a local agent harness like Hermes Agent + Ollama) to install it, interview you about what matters, and continuously build custom pages, trackers, calculators, and coaching workflows tailored to whatever goal you are working on.

> **Start in 60 seconds (Windows One-Click, PC/AI IDE, or Phone-Only):**
> - **Windows One-Click Installer (Zero Python/Git Required):** Download **`LifeOS-Setup-v*.exe`** from **GitHub Releases**, run it (no admin prompt), and finish the 30-second browser setup. Life OS runs quietly in your system tray, saves all data locally in `%USERPROFILE%\life-os-data`, and keeps `server.py` + `web/` as plain editable files in `%LOCALAPPDATA%\LifeOS` so you can still open it in an AI IDE anytime to customize.
> - **On a PC / Home Server (AI-First):** Clone this repo, hand it to your AI, and say: *"Install Life OS for me and run first-time enrollment using `ENROLLMENT_PROMPT.md` and `SETUP.md`."*
> - **Phone-Only (Android or iPhone + Antigravity Mobile, zero PC):** **Fork this repo** → enable **GitHub Pages** → open `https://<you>.github.io/<repo>/` in Chrome (Android) or Safari (iOS) → run the 30-second on-device setup → tap **Install App** (or Safari **Share ↑ → Add to Home Screen**). Connect your fork in **Antigravity Mobile (Remote Agents)** to customize your app straight from your phone!

---

## Core Philosophy

1. **Be realistic with the given context (Foundational Rule):** Every goal, routine, coaching suggestion, experiment, and software feature must match your actual energy, sleep, caregiving load, work hours, budget, and bandwidth—never idealized fantasy schedules.
2. **Create custom software to achieve any goal:** Rather than forcing your goals into generic checklists, use your AI to spin up purpose-built local tools (dashboards, planners, trackers, decision modelers, checklists) for whatever goal matters right now—then retire finished tools into historical reference so daily views stay uncluttered.
3. **Optimize priority of agreed goals:** Keep daily focus on **1–3 high-leverage priorities** you are genuinely capable of working on right now, while parking everything else cleanly for future review.
4. **Independent issue documentation & tone-translated partner alerts:** Each partner can independently document a concern or friction point in their own private lane, receive a grounded **3rd-party independent analysis** that separates surface heat from underlying needs and realistic options, and—when ready—alert their partner through the shared log translated into that partner's preferred language and communication tone so tough conversations start constructively instead of defensively.
5. **Automate the boring parts & write things down:** Put repeating meals, childcare/household handoffs, weekly sync agendas, and agreed experiments on paper so nobody carries avoidable mental load under fatigue.
6. **100% local, unencrypted-on-disk, Git-clean:** Code lives in Git; all personal/family data lives in an external `LIFE_OS_DATA_DIR` outside version control in readable plain-text JSON and Markdown you fully own.

---

## How the AI-First Lifecycle Works

Life OS is designed to be **living software managed alongside your AI**, from installation through ongoing updates:

- **Install (Hand the Repo to Your AI):** You don't need to configure JSON files or services by hand. Open this repo in your AI IDE (or point your local agent at it) and tell it to install Life OS and walk you through [`ENROLLMENT_PROMPT.md`](ENROLLMENT_PROMPT.md). Your AI sets up your external `LIFE_OS_DATA_DIR`, generates `household.json`, seeds your initial realistic priorities, starts `server.py`, and verifies everything works.
- **Day to Day (Private Coaching, Independent Issue Analysis & Shared Sync):** Use your dedicated per-member workspace (`profiles/<member_id>/` or Hermes profile) as a private coach that reads your `state.json` and `coach_notes.md`, never touches your partner's private lane, edits shared Family files directly, and automatically recaps any shared updates your partner made since your last check-in. When tension comes up, either partner can vent or document an issue independently, get a **3rd-party independent analysis** of perspectives and tradeoffs, and publish a calm, clear update to the shared conflict log phrased in the other partner's preferred tone—automatically alerting them on their next dashboard visit or AI check-in.
- **Build Custom Software for Any Goal:** Whenever you take on a new goal—a home move, a baby sleep transition, a fitness block, a debt paydown sprint, exam prep, or caring for an aging parent—ask your AI to create a custom dashboard page tailored to that exact goal, and archive it as historical reference once complete.
- **Future Official Updates (AI-Reviewed & Integrated):** Because your local copy evolves into custom software built around your life, **don't blindly overwrite it when official updates are released**. Instead, have your AI fetch the upstream repo, review what changed, summarize what's relevant to your setup, and selectively integrate the improvements while preserving your custom pages and private data (see [`SETUP.md` — Integrating Future Official Updates](SETUP.md#9-integrating-future-official-updates-ai-reviewed-upgrades)).

---

## Sharing AI Usage Across a Household (Single PC or Home Server)

Because all Life OS data lives in one local `LIFE_OS_DATA_DIR` with strict per-member privacy lanes, multiple people can share one computer or home server cleanly without stepping on each other's context:

- **Preferred Long-Term Local Agent Setup — Hermes Agent + Local Models (Ollama / vLLM):** The ideal long-term vision for Life OS is a **100% local, self-hosted agent harness** running on a home PC or mini-PC. With [Hermes Agent](https://github.com/NousResearch/hermes-agent) (Nous Research), you create isolated per-person profiles (`hermes profile create`)—each with its own memory database, `SOUL.md` privacy charter (`profiles/member.SOUL.template.md`), and local model endpoint (Ollama / vLLM, or cloud fallback). Connect Hermes's built-in messaging gateways (**Telegram, Signal, WhatsApp, Discord, or Slack**) so each partner simply texts their own private coach from their phone while receiving automatic recaps of shared Family updates. See **[`SETUP.md` — Hermes Agent Setup](SETUP.md#7-long-term-local-agent-setup-hermes-agent--ollama-preferred-fully-local-approach)** for step-by-step instructions.
- **Phone-Only Offline PWA + Antigravity Mobile (Android & iPhone, No PC Required):** Want to share this GitHub repo with a friend who only has a phone? They **fork the repo**, enable **GitHub Pages**, and open their fork's URL in Chrome (Android) or Safari (iOS). Life OS automatically detects that no server is present, stores all personal data **100% locally on the phone in IndexedDB** (with `navigator.storage.persist()`), caches the app offline via its bundled Service Worker (`web/sw.js`) and PWA/Apple icons, and installs to the home screen—with 1-tap JSON backup/restore. They can connect their fork in **Antigravity Mobile (Remote Agents)** on Android or iOS to build custom pages and push updates straight from their phone (auto-redeploying their PWA). See **[`SETUP.md` — Mobile & Antigravity Setup](SETUP.md#4b-android-ios--antigravity-mobile-setup-phone-only-or-paired-with-home-pc)**.
- **Home PC + Antigravity Mobile Remote Control (Best for Couples / Families):** Run `server.py` and Antigravity Desktop on one home PC or mini-PC, enable **Settings → Application → Enable Remote Control** to steer local workspaces from **Antigravity on Android**, and install `http://<PC-IP>:8765/` on each partner's phone as a PWA so both partners share live household data with strict per-member privacy lanes.
- **One Shared Computer (Same or Separate OS Logins):**
  - *Same OS account (lowest friction):* Use separate browser profiles (e.g., Chrome Profile A / B) so each person stays signed into their own dashboard automatically, and open each person's `profiles/<member_id>/` folder (or pinned per-person conversations) in the AI IDE.
  - *Separate OS accounts:* Each person uses their own Windows/macOS/Linux login with their own browser and AI IDE session while pointing `.lifeos.local.json` (or `LIFE_OS_DATA_DIR`) at the same shared data folder.
- **Always-On Home Server / Mini-PC Hub:** Host `server.py` and `LIFE_OS_DATA_DIR` on a mini-PC, old laptop, or always-on WSL2 desktop reachable over LAN or Tailscale. Both partners use the web dashboard from their phones, and connect to their AI workspace via Hermes messaging gateways, remote Antigravity, VS Code Remote-SSH, or local-model coding agents (Zed, OpenCode, Cline/Roo Code, Aider).
- **Mixed-Comfort Option (Consumer Mobile AI Apps):** Not every household member needs to use an AI IDE. The personal dashboard (`personal.html`) includes built-in **Copy Sync Prompt** and **Paste** buttons so a partner can chat privately in any mobile AI app (Gemini, ChatGPT, Claude) and paste milestones back into the local household server in seconds.

---

## What's Included Out of the Box

- **100% Config-Driven via `household.json`:** Works for a solo user, a couple, or a multi-person household with zero hardcoded names or paths.
- **Lightweight Per-Person Accounts (No File Encryption Required):**
  - Sign in once per browser profile or phone (1-click profile picker + optional PIN, remembered via `HttpOnly` cookie).
  - Each adult sees their own private pages + enabled shared Family pages; other members' private pages and APIs are hidden and blocked (`403`).
  - Optional **Family Wallboard** mode for a shared screen/tablet showing only shared household pages.
- **Automatic Cross-Partner Family Update Recaps (`shared/activity.json`):**
  - Any edit to a shared Family page (in the browser or via AI chat) is automatically diffed and logged.
  - Other household members see a concise **"Family Updates Since Last Visit"** recap banner on their dashboard (and at the start of their next AI check-in) until they click **Mark Caught Up**.
- **Modular Web Views (`web/`):**
  - **Personal Dashboards** (`index.html`, `personal.html`) — Tiered goals, weekly habit anchors, upcoming milestones, and custom KPIs.
  - **Family Today Wallboard** (`family.html`) — Today's Active Focus strip, meals, child/dependent daily rhythm, open groceries, upcoming sync agenda, and active written agreements.
  - **Capacity-Aware Priority Goals & Page Manager** (`priorities.html`) — Organize agreed goals into **Active Focus (WIP-capped)**, **Maintenance**, **Parked**, and **Archived**, plus 1-click **Pin / Archive** controls for dashboard pages and `Ctrl+K` / `⌘K` Quick Jump across active and archived pages.
  - **Child / Dependent Schedule & Growth Log** (`child.html`) — Daily rhythm & handoffs, 30-day expectations, play/learning games, word/milestone log, and height/weight/pediatric growth tracking with inline SVG trend charts.
  - **Weekly Meals & Groceries** (`meals.html`) — Repeating weekly baseline, batch recipes, and store-grouped grocery checklist.
  - **Weekly Written-Agenda Sync & Prep Digest** (`sync.html`) — One-click 7-day prep digest, async agenda queue, 30-minute timer, and active written household agreements.
  - **Written Conflict & Experiment Log** (`conflicts.html`) — Independently document issues, get a **3rd-party independent analysis** of underlying needs and shared ground, alert your partner with tone-translated phrasing matched to their communication preference, and track bounded experiments.
  - **Household Financial Health** (`finances.html`) — Generic local-first monthly cash-flow, emergency fund runway, budget buckets, financial checkpoints, and monthly snapshot history.
  - **Custom Temporary Goal Pages** (`goal-page.html`) — Spin up focused pages from templates (14-Day Habit Sprint, Checklist Tracker, Decision Matrix) right from `priorities.html` and archive them to Historical Reference when done.
  - **History, Audit Log & Backup ZIP** (`history.html`) — Chronological, exact date-and-time audit trail for any personal goal (strictly private per member) and any type of child development or shared family change, point-in-time snapshots, Markdown export, and one-click privacy-scoped ZIP backups (`/api/backup`).
  - **Mobile PWA + Offline On-Device Mode + Global Search (`Ctrl+K` / `⌘K`):** Bundled app icons (`icon-192.png`, `icon-512.png`, `icon-maskable-512.png`, `icon.svg`), offline Service Worker (`sw.js`), standalone home-screen install prompt, automatic **IndexedDB on-device storage mode** (`lifeos-local.js`) for zero-PC phone usage, thumb-friendly mobile bottom nav bar, and instant search across pages, shared records, and your own private goals.
  - **Local Health & Smart-Scale Sync** (`health.html`) — Privacy-first Android Health Connect webhook (`/api/health-sync`), CSV/JSON import, and per-metric opt-in partner sharing.
  - **Optional Specialty Pages** — Achievements & Stats (`stats.html`), Housing / Move Modeler (`housing.html`), and Private Care & Anecdote Log (`care-log.html`).

---

## Quick Start (Give This Repo to Your AI)

1. **Clone (or download) this repository** and hand it to your preferred **AI IDE or local AI agent** (Antigravity, Hermes Agent, Cursor, Windsurf, Claude Code, VS Code + AI agent, etc.).
2. **Tell your AI to install and configure it for you:**
   > *"Read `SETUP.md` and `ENROLLMENT_PROMPT.md`, interview me, install Life OS on this machine, and verify the local server is running."*
3. **Open `http://127.0.0.1:8765/`** (or your LAN/Tailscale IP from your phone) and start evolving your custom tools around your goals.

For full step-by-step instructions—including manual setup, shared PC browser profiles, phone access, background services (`systemd`), **Hermes Agent + Ollama local setup**, optional Health Connect / NAS integrations, and **how to have your AI review & integrate future official updates**—see **[`SETUP.md`](SETUP.md)**.

---

## Repository Layout

```text
life-os/
├── README.md                    # Overview & core philosophy
├── SETUP.md                     # Full installation, multi-user & integration guide
├── ENROLLMENT_PROMPT.md         # Guided first-time onboarding interview for your AI IDE
├── GEMINI.md                    # Always-on AI workspace rules & privacy firewall
├── household.example.json       # Example schema for $LIFE_OS_DATA_DIR/system/household.json
├── server.py                    # Zero-dependency Python HTTP server & JSON APIs
├── web/                         # Generic, config-driven HTML/JS dashboard views
├── profiles/                    # AI workspace templates (GEMINI.md + Hermes SOUL.md) + shared Family workspace
├── scripts/                     # Optional local backup (NAS sync) & startup helpers
├── windows/                     # Windows system-tray launcher, .exe wrapper & Inno Setup script
└── systemd/                     # Optional Linux/WSL2 always-on user service units
```

All personal and household data lives **outside this repository** in `LIFE_OS_DATA_DIR` (configured via environment variable or gitignored `.lifeos.local.json`).

---

## Release History

- **v2.15.0 (Current Release):**
  - **Android Home Screen Widgets (Read-Only):** Added server-normalized widget endpoints (`GET /api/widgets/catalog`, `GET /api/widgets/<page_id>`) for **Shopping List** and **Personal Tasks**, plus Bearer profile sign-in, a configurable scrollable home-screen widget (`Life OS Page`), offline caching, and 30-minute background/manual refresh in `android/lifeos-interstitial/`.
  - **Private Romance Sub-Page:** Added the private **Romance** sub-page under personal navigation (`romance.html`, `/api/member/romance`, `lifeos-local.js`, `scripts/lifeos_cli.py`) for partner notes, date ideas, and plans.
- **v2.14.0:**
  - **Windows One-Click Installer & First-Run Setup:** Added zero-config browser Quick Setup for `server.py` (`POST /api/setup` + `--open` flag), a zero-dependency Windows system-tray launcher (`windows/lifeos_tray.pyw` + `LifeOS.exe`), and automated GitHub Releases builds for `LifeOS-Setup-*.exe` and `LifeOS-Windows-Portable-*.zip` (bundled embeddable Python while keeping `server.py` and `web/` editable on disk).
- **v2.13.0:**
  - **Thought Spiral Tracker (Mental Health):** Added the Thought Spiral Tracker to the Mental Health tab (`mental-health.html`, `server.py`, `lifeos-local.js`) for capturing and working through recurring thought loops alongside shared notes and feelings.
- **v2.12.0:**
  - **Mental Health Sub-Page:** Added the **Mental Health** sub-page under **Health** (`mental-health.html`, `server.py`, `lifeos-local.js`, `scripts/lifeos_cli.py`) for shared notes and feelings.
- **v2.11.3:**
  - **Conflicts Skill & CLI Commands:** Added the `lifeos-conflicts` skill and `conflict-add` / `conflict-update` commands to `scripts/lifeos_cli.py`.
- **v2.11.2:**
  - **Unified Per-User Profile Picture:** Unified per-user profile pictures across the reminder image and PWA app icon.
- **v2.11.1:**
  - **Editable Child Care Plans:** Added editable **Food**, **Bath**, **Diaper Changes**, and **Sleep** care plans on **Child Schedule & Plan** (`child.html`).
- **v2.11.0:**
  - **Food Reviews Sub-Page:** Added the **Food Reviews** sub-page under **Meals** for logging and rating dishes and restaurants.
- **v2.10.0:**
  - **Per-User Reminder Pictures & PWA Icons:** Added support for per-user reminder images and custom PWA app icons.
- **v2.9.0:**
  - **Exercises Sub-Page:** Added the **Exercises** sub-page under **Health** (`exercises.html`) with starter routines and a workout log.
- **v2.8.6:**
  - **Last-Viewed Sub-Tab Memory:** Remembered the last-viewed sub-tab per top-level navigation category with safe fallback.
- **v2.8.5:**
  - **Weekly Audit Skill:** Added the `lifeos-weekly-audit` skill for structured Sunday reviews and rolling 2-week calendar planning.
- **v2.8.4:**
  - **Expanded References Starters:** Expanded default **References** starter categories (Home Battery, Home Improvement, Health & First Aid, Biology, Chemistry + Periodic Table).
- **v2.8.3:**
  - **Katch-McArdle BMR & References CLI:** Added Katch-McArdle BMR estimation in **Calories** on **Health & Sync**, plus the `reference-category-add` CLI command and `lifeos-references` skill.
- **v2.8.2:**
  - **Optional Full-Bleed Touch-Grass Button:** Made the full-bleed lawn touch-grass button an optional interstitial setting (default off).
- **v2.8.1:**
  - **Interstitial Touch-Grass Icon:** Replaced the interstitial **Continue** button with a touch-grass icon.
- **v2.8.0:**
  - **Shared References Page:** Added the shared **References** page (`references.html`) with editable subcategories and starter formulas.
- **v2.7.2:**
  - **Custom Theme Colors:** Allowed editing and saving custom colors for **Dark**, **Light**, and **Colorful** themes.
- **v2.7.1:**
  - **Birthday Date Formatting:** Standardized birthday formatting to `MM/DD/YYYY` in **Contacts** and **Family Tree**.
- **v2.7.0:**
  - **Colorful Mode & Theme Picker:** Added the **Colorful Mode** theme toggle and **Dashboard Settings** color picker.
- **v2.6.0:**
  - **Tech Notes Page:** Added the **Tech Notes** shared page under **Home**.
- **v2.5.0:**
  - **Menstruation, Intimacy & Pets Pages:** Added **Menstruation Calendar & Log** (with ovulation estimate and partner edit), consent-gated **Intimacy**, and **Pets** pages.
- **v2.4.3:**
  - **Per-Person AI Prompt Context Editor:** Surfaced and enabled editing core AI prompt context per member on the **Admin** page (`admin.html`).
- **v2.4.2:**
  - **Interstitial Tip Cycling:** Cycled interstitial tips without repeats and prioritized newly synced tips.
- **v2.4.1:**
  - **Interstitial Routing & Timing Fixes:** Fixed interstitial dismiss routing, widened the active window to 7 AM–9 PM, and boosted the breathing effect.
- **v2.4.0:**
  - **Home Storage Inventory & Vehicles Pages:** Added **Home Storage Inventory** and **Vehicles** shared pages.
- **v2.3.2:**
  - **Standardized Header & Overflow Menu:** Standardized the header layout and `...` overflow menu across all pages.
- **v2.3.1:**
  - **Family Tree Pan Scrolling:** Added click-and-drag pan scrolling to **Family Tree**.
- **v2.3.0:**
  - **Shared Family Tree & Contact Photos:** Added the shared **Family Tree** view, contact profile photos, and general UI updates.
- **v2.2.0:**
  - **Shared Shopping List, Dashboard Settings & Milestone Window Tracking:** Added the **Shared Shopping List** page (`shopping.html`, `/api/shared/shopping`, offline PWA support, Family Wallboard summary, and CLI `shopping-add`/`shopping-check`/`shopping-default-add`) with store filters, drag-to-reorder quick-add staples, and a synced **Grocery List** pane at the bottom (`meals.json`); moved dashboard configuration into a dedicated **Dashboard Settings** page (`dashboard-settings.html`); and added target-date and due-status badges for upcoming milestone time windows (`index.html`, `personal.html`, `scripts/lifeos_cli.py`).
- **v2.1.5:**
  - **Per-Page AI Consent Controls, PIN Security & Single-Update Auto-Catch-Up:** Added per-page AI consent protection toggles across pages (`server.py`, `scripts/lifeos_cli.py`, `lifeos-session.js`, `lifeos-local.js`, `diary.html`), salted PIN hashing with login rate limiting (`server.py`, `scripts/lifeos_cli.py`), and automatic **Mark Caught Up** when clicking **Open →** on a single **Family Updates Since Last Visit** item (`lifeos-session.js`).
- **v2.1.4:**
  - **Conflicts Sorting by Last Updated & Priority:** Added a sort selector to `conflicts.html` (defaulting to **Last Updated** descending, with **Priority** option) and upgraded conflict `updatedAt` timestamps to full local ISO timestamps so same-day edits sort in exact order.
- **v2.1.1:**
  - **Home Maintenance Early Completion & Interstitial Polish:** Fixed early completion (**✓ Done Today** / CLI `maintenance-done`) on anchored and preferred-weekday Home Maintenance tasks so `nextDue` always advances past the current due window instead of repeating it, and added a calming background breathing animation to `interstitial.html`.
- **v2.1.0:**
  - **Admin Settings, Household Metadata & New Shared Modules:** Added the **Admin** settings page (`admin.html`, linked from the `...` menu) with optional Admin PIN protection, Household Metadata editor (`householdName`, timezone, members, dependents, wallboard, and shared modules), integrated History & Audit preview, and confirmation-gated Reset Defaults (`ui`, `modules`, `personal`, and browser cache). Also added **House & Home Maintenance** (`house.html`, `maintenance.html`), **Contacts** (`contacts.html`), **Media & Books** (`media.html`), consent-gated **Diary** (`diary.html`), CLI + offline PWA support, and the `lifeos-new-page` development checklist skill.
- **v2.0.0:**
  - **Offline-First Phone PWA, Auto-Sync Outbox & Phone-to-Server Bridge:** Added per-member IndexedDB read-through caching, background pre-warming, optimistic offline writes with an auto-flushing outbox (`lifeos-local.js`), header sync status pill (`lifeos-session.js`), stale-while-revalidate Service Worker (`sw.js`) with fast failover timeouts, early `<head>` loading of `lifeos-local.js` across all pages, privacy-scoped `/api/sync/bundle` + Bearer auth in `server.py` for phone-only → home server syncing, and dynamic PWA icons using `shared/assets/reminder.png` with automatic compass fallback.
- **v1.3.0:**
  - **Interstitial Daily Frequency Controls & Built-in Tip Packs:** Added daily trigger frequency sliders, quick presets (`1x`–`12x`, up to `24x/day`), and live interval previews to both `interstitial.html` and the Android companion app (with instant alarm rescheduling and optional local override), plus toggleable built-in **Generic** (*"Make good decisions"*, *"Stick to your plan"*, etc.) and **Funny** loading-screen tip packs.
- **v1.2.2:**
  - **Signed Android Release APKs & Monotonic Versioning:** Updated `android/lifeos-interstitial/app/build.gradle.kts` and `.github/workflows/build-interstitial-apk.yml` to sign release APKs with a persistent keystore from GitHub Repository Secrets (with clean debug fallback on forks) and compute monotonic SemVer `versionCode` for in-place Android updates.
- **v1.2.1:**
  - **Copy/Paste AI Onboarding & Sync for Mobile Chat Apps:** Added **Copy AI Setup Prompt** and **Paste AI Setup JSON** to Quick Setup (`login.html`) and the **Local** on-device storage modal (`lifeos-local.js`), so phone-only users can let Gemini, ChatGPT, or Claude interview them realistically and paste the resulting JSON straight into IndexedDB.
- **v1.0.1:**
  - **Apple iPhone / iPad (iOS Safari) PWA Polish:** Added opaque `180×180` `apple-touch-icon.png`, `black-translucent` status bar + `viewport-fit=cover` safe-area top padding for notch/Dynamic Island devices, `>= 16px` mobile form inputs to prevent Safari auto-zoom, dismissible iOS Safari **Share (↑) → Add to Home Screen** install hint, and automatic `navigator.storage.persist()` requests in on-device local mode.
- **v1.0.0:**
  - **Local-First, Config-Driven Foundation:** Clean Git/data separation (`LIFE_OS_DATA_DIR`), zero-dependency Python server (`server.py`), 100% `household.json` configuration, and AI-guided first-time enrollment (`ENROLLMENT_PROMPT.md`).
  - **Privacy-Scoped Accounts & AI Workspaces:** Per-member cookie sessions with optional PINs, strict private-lane firewall, cross-partner Family update recaps (`shared/activity.json`), zero-prompt AI profile workspaces (`profiles/`), and Hermes Agent + Ollama local setup guide.
  - **Independent Issue Analysis & Tone-Translated Conflict Log:** Independently document concerns for 3rd-party independent analysis and alert partners with phrasing matched to their preferred tone (`conflicts.html`), plus Weekly Written-Agenda Sync with a 1-click 7-day prep digest (`sync.html`).
  - **Capacity-Aware Priority Goals & Custom Goal Pages:** WIP-capped Active Focus / Maintenance / Parked / Archived registry (`priorities.html`), 1-click page pinning/archiving, and interactive Custom Temporary Goal Pages (`goal-page.html` — Habit Sprint, Checklist Tracker, Decision Matrix).
  - **Family & Health Modules:** Child schedule, milestones, and height/weight growth tracking with SVG trends (`child.html`), Household Financial Health (`finances.html`), Weekly Meals & Groceries (`meals.html`), and local Health Connect sync (`health.html`).
  - **History, Search, Offline Mobile PWA & Backups:** Exact date-and-time History & Audit Log with snapshots and Markdown export (`history.html`), Global Local Search (`Search` / `Ctrl+K`), clean `...` header utilities menu, installable Mobile PWA with bundled icons + Service Worker + automatic on-device IndexedDB offline mode (`lifeos-local.js`) for GitHub Pages / Android phone-only use, token-efficient `scripts/lifeos_cli.py`, and privacy-scoped Backup ZIP / JSON export.
