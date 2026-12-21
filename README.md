# Life OS

**A 100% local, evolving software base that helps you set and achieve any goal by creating custom software to assist you—installed, customized, and updated by your AI.**

Most productivity apps force your life into rigid, one-size-fits-all SaaS templates. **Life OS** takes the opposite approach: it is a lightweight, zero-dependency, local-first starting codebase stored in plain JSON and Markdown on your own machine. **Give this repo to your AI** (an AI IDE like Antigravity, Cursor, Windsurf, or VS Code + AI agent, or a local agent harness like Hermes Agent + Ollama) to install it, interview you about what matters, and continuously build custom pages, trackers, calculators, and coaching workflows tailored to whatever goal you are working on.

> **Start in 60 seconds:** Clone this repo, hand it to your AI, and say:
> **"Install Life OS for me and run first-time enrollment using `ENROLLMENT_PROMPT.md` and `SETUP.md`."**

---

## Core Philosophy

1. **Be realistic with the given context (Foundational Rule):** Every goal, routine, coaching suggestion, experiment, and software feature must match your actual energy, sleep, caregiving load, work hours, budget, and bandwidth—never idealized fantasy schedules.
2. **Create custom software to achieve any goal:** Rather than forcing your goals into generic checklists, use your AI to spin up purpose-built local tools (dashboards, planners, trackers, decision modelers, checklists) for whatever goal matters right now—then retire finished tools into historical reference so daily views stay uncluttered.
3. **Optimize priority of agreed goals:** Keep daily focus on **1–3 high-leverage priorities** you are genuinely capable of working on right now, while parking everything else cleanly for future review.
4. **Automate the boring parts & write things down:** Put repeating meals, childcare/household handoffs, weekly sync agendas, and written conflict translations on paper so nobody carries avoidable mental load under fatigue.
5. **100% local, unencrypted-on-disk, Git-clean:** Code lives in Git; all personal/family data lives in an external `LIFE_OS_DATA_DIR` outside version control in readable plain-text JSON and Markdown you fully own.

---

## How the AI-First Lifecycle Works

Life OS is designed to be **living software managed alongside your AI**, from installation through ongoing updates:

- **Install (Hand the Repo to Your AI):** You don't need to configure JSON files or services by hand. Open this repo in your AI IDE (or point your local agent at it) and tell it to install Life OS and walk you through [`ENROLLMENT_PROMPT.md`](ENROLLMENT_PROMPT.md). Your AI sets up your external `LIFE_OS_DATA_DIR`, generates `household.json`, seeds your initial realistic priorities, starts `server.py`, and verifies everything works.
- **Day to Day (Private Coaching + Shared Family Sync):** Use your dedicated per-member workspace (`profiles/<member_id>/` or Hermes profile) as a private coach that reads your `state.json` and `coach_notes.md`, never touches your partner's private lane, edits shared Family files directly, and automatically recaps any shared updates your partner made since your last check-in.
- **Build Custom Software for Any Goal:** Whenever you take on a new goal—a home move, a baby sleep transition, a fitness block, a debt paydown sprint, exam prep, or caring for an aging parent—ask your AI to create a custom dashboard page tailored to that exact goal, and archive it as historical reference once complete.
- **Future Official Updates (AI-Reviewed & Integrated):** Because your local copy evolves into custom software built around your life, **don't blindly overwrite it when official updates are released**. Instead, have your AI fetch the upstream repo, review what changed, summarize what's relevant to your setup, and selectively integrate the improvements while preserving your custom pages and private data (see [`SETUP.md` — Integrating Future Official Updates](SETUP.md#9-integrating-future-official-updates-ai-reviewed-upgrades)).

---

## Sharing AI Usage Across a Household (Single PC or Home Server)

Because all Life OS data lives in one local `LIFE_OS_DATA_DIR` with strict per-member privacy lanes, multiple people can share one computer or home server cleanly without stepping on each other's context:

- **Preferred Long-Term Local Agent Setup — Hermes Agent + Local Models (Ollama / vLLM):** The ideal long-term vision for Life OS is a **100% local, self-hosted agent harness** running on a home PC or mini-PC. With [Hermes Agent](https://github.com/NousResearch/hermes-agent) (Nous Research), you create isolated per-person profiles (`hermes profile create`)—each with its own memory database, `SOUL.md` privacy charter (`profiles/member.SOUL.template.md`), and local model endpoint (Ollama / vLLM, or cloud fallback). Connect Hermes's built-in messaging gateways (**Telegram, Signal, WhatsApp, Discord, or Slack**) so each partner simply texts their own private coach from their phone while receiving automatic recaps of shared Family updates. See **[`SETUP.md` — Hermes Agent Setup](SETUP.md#7-long-term-local-agent-setup-hermes-agent--ollama-preferred-fully-local-approach)** for step-by-step instructions.
- **Remote AI IDE From Phones (e.g., Remote Antigravity on Phones):** Run your AI IDE and `server.py` on one always-on home PC or server, and let both partners connect remotely from their own phones or tablets (over home Wi-Fi or Tailscale). Each partner opens their own `profiles/<member_id>/` workspace for private coaching—or `profiles/family/` for joint updates—while staying isolated from the other partner's private notes and getting automatic recaps of shared Family changes.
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
  - **Written Conflict & Experiment Log** (`conflicts.html`) — Structured perspectives, neutral "translation" of underlying needs, shared ground, and bounded experiments.
  - **Household Financial Health** (`finances.html`) — Generic local-first monthly cash-flow, emergency fund runway, budget buckets, financial checkpoints, and monthly snapshot history.
  - **Custom Temporary Goal Pages** (`goal-page.html`) — Spin up focused pages from templates (14-Day Habit Sprint, Checklist Tracker, Decision Matrix) right from `priorities.html` and archive them to Historical Reference when done.
  - **History, Audit Log & Backup ZIP** (`history.html`) — Chronological, exact date-and-time audit trail for any personal goal (strictly private per member) and any type of child development or shared family change, point-in-time snapshots, Markdown export, and one-click privacy-scoped ZIP backups (`/api/backup`).
  - **Mobile PWA + Global Search (`Ctrl+K` / `⌘K`):** Home-screen web app manifest (`manifest.json`), thumb-friendly mobile bottom nav bar, and instant search across pages, shared records, and your own private goals.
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
└── systemd/                     # Optional Linux/WSL2 always-on user service units
```

All personal and household data lives **outside this repository** in `LIFE_OS_DATA_DIR` (configured via environment variable or gitignored `.lifeos.local.json`).

---

## Roadmap

- **v1:** Clean Git/data separation, zero-dependency local server, personal dashboards, and local health sync.
- **v2:** 100% `household.json` config-driven architecture, shared Family modules, per-user sessions & scoped access, cross-partner update recaps, zero-prompt AI profile workspaces, Hermes Agent local setup guide, and AI-guided first-time enrollment.
- **v3:** Built-in capacity-aware Priority Goals registry (`priorities.html`), one-click dynamic dashboard page pinning & archiving into Historical Reference, and readable exact-date/time History & Audit Log (`history.html`) with point-in-time snapshots.
- **v4 (Current):** Child height/weight growth & health tracking with SVG trends, generic Household Financial Health dashboard (`finances.html`), Interactive Custom Goal-Page Creator (`goal-page.html`), One-Click 7-Day Weekly Sync Prep Digest, Global Local Content Search (`Ctrl+K` / `⌘K`), Mobile PWA manifest + bottom nav bar, and Privacy-Scoped Backup ZIP export (`/api/backup`).
