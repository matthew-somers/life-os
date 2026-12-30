# Life OS — Setup & Usage Guide

Life OS runs **100% locally** using Python's standard library (zero external packages, zero cloud accounts, zero telemetry). The core idea is simple: **give this repository to your AI to get it installed**, let it build custom local software to help you set and achieve any goal, and let your AI review and integrate future official updates for you.

---

## 1. Windows One-Click Install (Easiest — No Python or Git Needed)

If you are on Windows and just want to install and open Life OS like a normal desktop app:

1. Download **`LifeOS-Setup-v*.exe`** (or **`LifeOS-Windows-Portable-v*.zip`**) from the repository's **GitHub Releases** page.
2. Run **`LifeOS-Setup.exe`** (if Windows Defender SmartScreen prompts because the open-source installer is unsigned, click **More info → Run anyway**). It installs per-user into `%LOCALAPPDATA%\LifeOS` with no Administrator prompt required.
3. Life OS launches in your system tray and opens **`http://127.0.0.1:8765/`** in your browser for a **30-second First-Time Setup** (Solo or Couple/Household, names, optional child, optional first 30-day priority).
4. **System Tray Controls:** Click the Life OS tray icon anytime to reopen the dashboard, or right-click to **Copy Phone Link** (for opening on your phone over Wi-Fi), **Open Data Folder** (`%USERPROFILE%\life-os-data`), **Open App Folder (for AI IDE)**, toggle **Start with Windows**, **Restart Server**, or **Quit**.
5. **Still 100% AI-Customizable:** Unlike a compiled app, `server.py` and `web/` remain plain editable files inside `%LOCALAPPDATA%\LifeOS`. Open that folder in Antigravity, Cursor, or VS Code anytime to add custom pages, then click **Restart Server** from the tray if `server.py` changed. Re-running a newer `LifeOS-Setup.exe` upgrades the app without touching `%USERPROFILE%\life-os-data`.

---

## 1B. Prerequisites (AI-First / Manual / Linux / macOS)

- **Python 3.10+** (`python3 --version`) — no `pip install` or virtual environment required.
- **Git** (recommended so you can version your custom software cleanly, keep private data outside Git, and let your AI pull/review upstream updates).
- **An AI IDE or local AI agent (recommended):**
  - [Google Antigravity](https://antigravity.google/), [Hermes Agent](https://github.com/NousResearch/hermes-agent) + Ollama (preferred long-term fully-local approach), Cursor, Windsurf, Claude Code, Gemini CLI, or VS Code with an AI agent.

---

## 2. Recommended Fast Path: Give the Repo to Your AI to Install It

You do **not** need to configure files, services, or JSON schemas by hand.

1. Clone or download this repository:
   ```bash
   git clone <repo-url> life-os
   cd life-os
   ```
2. Open the `life-os/` folder in your **AI IDE** (or point your local agent at it).
3. Tell your AI:
   > **"Install Life OS on this machine using `SETUP.md`, walk me through `ENROLLMENT_PROMPT.md`, and start/verify the local server."**

Your AI agent will run a short, conversational interview (2–4 questions per round) grounded in **being realistic with your given context**—your real energy, work schedule, caregiving load, and bandwidth—then automatically handle installation end-to-end:
- Creates your external private data directory (`LIFE_OS_DATA_DIR`) **outside** the Git repository.
- Writes gitignored `.lifeos.local.json` pointing the server to your data directory.
- Generates `$LIFE_OS_DATA_DIR/system/household.json` with your household members, dependents, and enabled modules.
- Seeds initial `state.json`, `coach_notes.md`, and shared family files with your realistic 1–3 active 30-day priorities.
- Generates zero-prompt per-member AI workspaces (`profiles/<member_id>/GEMINI.md` and/or Hermes `SOUL.md` profiles).
- Starts `server.py` (and optionally installs the always-on background service) and verifies your dashboard is reachable.

---

## 3. Manual Setup (Without AI Enrollment)

If you prefer to configure everything manually:

### Step A — Create Your External Private Data Directory
Pick a folder **outside** the `life-os` Git repo (for example `~/life-os-data`):

```bash
mkdir -p ~/life-os-data/shared/assets ~/life-os-data/system ~/life-os-data/partner_a ~/life-os-data/partner_b
```

### Step B — Point Life OS to Your Data Directory
Create `.lifeos.local.json` in the repository root (this file is automatically gitignored):

```json
{
  "dataDir": "/path/to/your/life-os-data"
}
```

*(Alternatively, set the `LIFE_OS_DATA_DIR` environment variable when running `server.py`.)*

### Step C — Create `household.json`
Copy the template into your private data directory and edit it with your names, timezone, dashboards, and enabled modules:

```bash
cp household.example.json ~/life-os-data/system/household.json
```

Key fields in `system/household.json`:
- `householdName` & `timezone` (IANA timezone, e.g. `America/Los_Angeles`, `America/New_York`, `Europe/London`).
- `members[]`: Each adult member gets an `id`, `displayName`, `accent` (`accent`, `purple`, `green`, `yellow`), `dashboard` (`/index.html` for full KPI + schedule view, or `/personal.html` for clean focused view), `dataDir`, `pages` (their allowed private HTML pages), `nav`, and `health` options (`enabled`, `syncWeightToState`, `trackCycle`).
  - *Solo setup:* Keep just 1 object in `members[]` and set `shared.wallboard.enabled` to `false`.
- `dependents[]`: Child or dependent name, `dataFile` (e.g. `shared/child.json`), and `mealsField` (key used for child meal notes in `meals.json`).
- `shared.modules[]`: Set `"enabled": false` (or `"status": "archived"`) on any module you don't need right now—it automatically disappears from navigation.

### Step D — Seed Minimal Member `state.json` Files
Create a starter `state.json` inside each member's folder (e.g. `~/life-os-data/partner_a/state.json`):

```json
{
  "version": 2,
  "theme": "dark",
  "weeklyHabits": [],
  "upcomingTasks": [],
  "goals": []
}
```

### Step E — Start the Local Server
```bash
python3 server.py
```

By default, Life OS listens on `http://0.0.0.0:8765` (override with `DASHBOARD_HOST` and `DASHBOARD_PORT`). Open **`http://127.0.0.1:8765/`** in your browser and select your profile.

---

## 4. Multi-User Setup (Shared PC, Phones & AI Workspaces)

Life OS separates personal lanes cleanly **without encrypting files on disk**, so everything remains easy to read, back up, and edit with an AI IDE.

### On a Shared PC (Zero Re-Login Friction)
- Create one **Browser Profile** per household member (e.g., Chrome Profile "Partner A" and Chrome Profile "Partner B").
- Open `http://127.0.0.1:8765/` once in each browser profile and click your name.
- A signed 1-year `HttpOnly` cookie (`lifeos_session`) remembers your profile automatically—you never have to pick your user again.
- Want light extra privacy? Click the **PIN** button in the header pill to set an optional 4–16 character login PIN for your profile (stored privately in `system/auth_config.json`).

### On Phones or Tablets (Home Wi-Fi / Tailscale)
- Find your host PC's LAN IP (or Tailscale IP) and open `http://<YOUR_PC_IP>:8765/` on each person's phone.
- Select your profile once and tap **Install** (or Chrome's **Install App / Add to Home Screen**) for a full-screen standalone app experience with bundled icons and offline shell caching.
- For a kitchen tablet, sign in as **Family Wallboard** to display only shared Family pages with zero private lanes accessible.

---

## 4B. Android, iOS & Antigravity Mobile Setup (Phone-Only or Paired With Home PC)

The official **Google Antigravity** mobile app (Android 14+ on Google Play, and iOS on the Apple App Store) acts as a mobile mission-control client with two modes: **Remote Agents** (cloud sandbox connected to your GitHub fork) and **Remote Control** (paired to your desktop/CLI over encrypted WebRTC). Because it does not host a Python server directly on the phone OS, choose whichever workflow fits your setup:

### Path 1 — Phone-Only, Zero PC (Fork + GitHub Pages + Offline PWA)
Ideal for sharing this GitHub repo with friends who only have an Android phone or iPhone/iPad and want a local app immediately:

1. **Fork this repository on GitHub** (1 tap on the **Fork** button).
2. **Enable GitHub Pages on your fork:**
   - Open your fork's **Settings → Pages**.
   - Choose **Source: GitHub Actions** (the included `.github/workflows/pages.yml` automatically publishes `./web` to `https://<your-username>.github.io/<repo>/` on every push), **or** choose **Deploy from a branch (`main` / `/ (root)`)** (root `index.html` redirects straight to `./web/index.html`).
3. **Install it on your phone as a local app:**
   - Open your fork's GitHub Pages URL in **Chrome (Android)** or **Safari (iPhone / iPad)**.
   - Complete the **30-second Quick Setup** (Solo or Couple/Household, optional child/dependent, optional first 30-day priority).
   - **Android (Chrome):** Tap **Install** (in the top bar or Chrome's menu → **Install app / Add to Home Screen**).
   - **iPhone / iPad (Safari):** Tap **Share (↑) → Add to Home Screen** (installing to the Home Screen also protects local IndexedDB storage from Safari's 7-day tab eviction).
   - **100% Private On-Device Storage:** Because `web/lifeos-local.js` automatically detects static hosting with no backend, all your goals, meals, finances, and history stay **strictly on your phone in browser IndexedDB** (with `navigator.storage.persist()`)—never sent to GitHub or any cloud database—and work completely offline via `web/sw.js`.
   - Tap the **Local** button in the header pill (or **Backup JSON** on `history.html`) anytime to export or restore a portable JSON backup file (saves cleanly to Files / iCloud Drive on iOS or Downloads on Android).
4. **Customize your app from your phone with Antigravity Mobile:**
   - Open **Google Antigravity** on Android or iOS, select **Remote** in the environment picker, and connect your forked GitHub repository.
   - Ask Antigravity to build new custom pages, adjust trackers, or integrate upstream updates. Each time your changes push to `main`, GitHub Pages auto-redeploys and your installed mobile PWA picks up the updated code on its next online open—while keeping all your on-device IndexedDB data intact!

### Path 2 — Home PC + Antigravity Remote Control + Phone PWA (Best for Couples / Families)
Ideal when two partners want live shared household data + strict per-member private files on disk:

1. Install Life OS on one home PC / Mac / mini-PC (see Sections 2–5) and keep `server.py` running.
2. In **Antigravity Desktop**, go to **Settings → Application** and turn on **Enable Remote Control** (or run `agy --remote-control` in the CLI).
3. Open **Antigravity** on Android or iOS, sign into the same Google account, and pair your home machine. You can now run coaching check-ins, create custom pages, and approve edits right from your phone while `LIFE_OS_DATA_DIR` stays safely on your home computer.
4. On each partner's phone, open `http://<PC-LAN-or-Tailscale-IP>:8765/` in Chrome (Android) or Safari (iOS) and install to the Home Screen.

---

### Cross-Partner Update Recaps
- Both adults can view and edit all shared Family pages directly—no switching to a separate "Family" account needed.
- Every shared edit (in the browser or via AI chat) is logged to `shared/activity.json`.
- Next time the other partner opens their dashboard (or checks in with their AI coach), they automatically see a **Family Updates Since Last Visit** recap until they click **Mark Caught Up**.

### Zero-Prompt AI Coaching Workspaces
So you never have to say *"Hi, I'm Partner A"* in new AI chats:
1. Copy `profiles/member.GEMINI.template.md` to `profiles/<member_id>/GEMINI.md` (gitignored!) and fill in that member's `<DISPLAY_NAME>`, `<MEMBER_ID>`, and `<DATA_DIR>`.
2. Open `profiles/<member_id>/` in your AI IDE for private coaching (which also auto-recaps shared updates from your partner), or open `profiles/family/` for joint sessions.

---

## 5. Running Always-On in the Background

### Linux / WSL2 (`systemd --user`)
The included unit files in `systemd/` use `%h` (no hardcoded usernames):

```bash
mkdir -p ~/.config/systemd/user
cp systemd/life-dashboard.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now life-dashboard.service
systemctl --user status life-dashboard.service
```

- **WSL2 auto-start on Windows login:** Copy `scripts/start-life-dashboard.vbs` into your Windows Startup folder (`Win + R` → `shell:startup`).
- **macOS / Windows native:** Run `python3 server.py` via `launchd` (macOS) or Task Scheduler (Windows) pointing `LIFE_OS_DATA_DIR` (or `.lifeos.local.json`) to your data directory.

---

## 6. Optional Integrations

### Android Health Connect & Smart Scale Sync
1. Open **Shared Health** (`health.html`) while signed into your own profile.
2. Copy your personal webhook URL (`/api/health-sync?token=<YOUR_TOKEN>`).
3. Install open-source **HC Webhook** (`mcnaveen/health-connect-webhook`) on Android and point it at your PC's LAN/Tailscale IP.
4. Use the checkboxes on your card to choose exactly which metrics (Steps, Workouts, Sleep, Weight, Cycle) are shared with your household—unshared metrics stay private to your profile.

### Optional Automated NAS Backup (WSL2 / Windows)
Add your NAS details to gitignored `.lifeos.local.json`:

```json
{
  "dataDir": "/path/to/your/life-os-data",
  "nasHost": "192.168.1.50",
  "nasPort": 445,
  "nasDstWin": "\\\\192.168.1.50\\Backups\\life-os-data",
  "wslDistro": "Ubuntu"
}
```

Then enable the timer:
```bash
cp systemd/life-dashboard-nas-sync.service systemd/life-dashboard-nas-sync.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now life-dashboard-nas-sync.timer
```
If the NAS is offline or unconfigured, `scripts/sync_to_nas.py` exits silently in under 1 second.

### Optional Reminder Photo
Place any square/portrait image at `$LIFE_OS_DATA_DIR/shared/assets/reminder.png` to display a personal/family visual anchor in the dashboard header (kept strictly outside Git).

---

## 7. Long-Term Local Agent Setup: Hermes Agent + Ollama (Preferred Fully-Local Approach)

While cloud AI IDEs (Antigravity, Cursor, Claude Code, etc.) are great for rapid day-1 setup and building rich UI pages, the **preferred long-term architecture** for Life OS is a **100% local, self-hosted agent harness** running on your own PC or home server with open-weight models—so your household's coaching, memory, and daily routines stay completely private, offline-capable, and free of vendor lock-in.

**[Hermes Agent](https://github.com/NousResearch/hermes-agent)** (by Nous Research) fits Life OS especially well because it provides:
- **Model-agnostic local inference:** Connects cleanly to **Ollama**, **LM Studio**, or **vLLM** (and lets you swap models anytime without losing state).
- **Isolated per-member profiles (`hermes profile`):** Each household member gets their own `HERMES_HOME` (`~/.hermes/profiles/<name>/`) with separate memory databases, sessions, and `SOUL.md` identity/firewall charter—preventing cross-partner memory leaks.
- **Native phone messaging gateways:** Talk to your local home-server agent directly from **Telegram, Signal, WhatsApp, Discord, or Slack**, plus built-in cron jobs for weekly sync reminders.

### Step A — Install Ollama & Pull a Local Tool-Calling Model
Install [Ollama](https://ollama.com/) on your host machine/server and pull a capable local model sized to your GPU VRAM or Apple Silicon unified memory (for example, Qwen Coder, DeepSeek, or Gemma):

```bash
ollama pull qwen2.5-coder
```

*(Ensure Ollama's local OpenAI-compatible server is running at `http://127.0.0.1:11434/v1`.)*

### Step B — Install Hermes Agent
On Linux, macOS, or WSL2:

```bash
curl -fsSL https://raw.githubusercontent.com/NousResearch/hermes-agent/main/scripts/install.sh | bash
```

*(Or, if using Ollama's built-in launcher, you can quick-start with `ollama launch hermes`.)*

### Step C — Create Isolated Profiles for Each Member & Family
Create one Hermes profile per adult member plus an optional shared Family profile. Each profile isolates its own `HERMES_HOME` (`~/.hermes/profiles/<name>/`), memory store, and CLI command wrapper:

```bash
hermes profile create lifeos-partner-a --description "Private Life OS coach for Partner A + shared Family lane"
hermes profile create lifeos-partner-b --description "Private Life OS coach for Partner B + shared Family lane"
hermes profile create lifeos-family    --description "Shared Family Life OS assistant (shared lane only)"
```

*(Never point two running Hermes processes at the same `HERMES_HOME` directory simultaneously—always keep one profile per member.)*

### Step D — Point Each Profile to Your Local Model Backend
Run the interactive setup wizard for each profile:

```bash
lifeos-partner-a setup
lifeos-partner-b setup
lifeos-family setup
```

When prompted for the provider:
1. Choose **More providers...** → **Custom endpoint**.
2. Set the API base URL to **`http://127.0.0.1:11434/v1`** (Ollama) or your LM Studio / vLLM local endpoint.
3. Leave the API key blank (for local Ollama) and enter your pulled model name.
4. *(Optional hybrid mode)* You can also configure a frontier cloud model for heavy code-evolution tasks while keeping day-to-day personal coaching on your local model.

### Step E — Configure Each Profile's `SOUL.md` Charter & Privacy Firewall
In Hermes Agent, `$HERMES_HOME/SOUL.md` is injected into Position 1 of the system prompt on every turn.

1. Copy [`profiles/member.SOUL.template.md`](profiles/member.SOUL.template.md) into each adult's profile directory:
   ```bash
   cp profiles/member.SOUL.template.md ~/.hermes/profiles/lifeos-partner-a/SOUL.md
   cp profiles/member.SOUL.template.md ~/.hermes/profiles/lifeos-partner-b/SOUL.md
   ```
2. Replace the placeholders (`<DISPLAY_NAME>`, `<MEMBER_ID>`, `<DATA_DIR>`, `<LIFE_OS_DATA_DIR>`, `<LIFE_OS_REPO>`) in each `SOUL.md` so each profile:
   - Groundedly follows **being realistic with the given context**.
   - Reads/writes ONLY its own `<DATA_DIR>/*` plus `shared/*` (never the other partner's private directory).
   - Auto-recaps unread entries from `shared/activity.json` on check-in and logs its own shared edits with `source: "hermes"`.
3. For `~/.hermes/profiles/lifeos-family/SOUL.md`, mirror [`profiles/family/GEMINI.md`](profiles/family/GEMINI.md) so the shared Family profile reads/writes **only** `shared/*` and never touches either adult's private lane.

Test locally from the terminal:
```bash
lifeos-partner-a chat
```

### Step F — Connect Phone Messaging Gateways (Optional, Recommended)
To text each local profile from your phones (via Telegram, Signal, WhatsApp, Discord, or Slack):

```bash
lifeos-partner-a gateway setup
lifeos-partner-a gateway install   # runs continuously as a background service
```

Repeat for `lifeos-partner-b` (and optionally a joint group chat wired to `lifeos-family`). Each partner now has a private, local, always-on coach on their phone that updates the same `LIFE_OS_DATA_DIR` served by `server.py`—and automatically recaps any Family changes the other partner makes.

### Step G — Teach Hermes Reusable Life OS Skills
As your routines stabilize, you can turn repeatable household workflows (like Sunday Sync prep, Monday grocery rollover, or 30-day child schedule reviews) into Hermes skills right during chat:
> *"Save this weekly sync review workflow as a skill called `weekly-sync`."*

Hermes stores it in that profile's `~/.hermes/profiles/<name>/skills/` directory and loads it progressively only when needed.

---

## 8. Building Custom Software for Any Goal

Life OS is a starting base meant to **assist you in setting and achieving any goal by creating custom local software tailored to you**. Whenever your real context or priorities change, use Hermes or your AI IDE to build, refine, or retire tools:

- **Create custom goal software:** *"Help me realistically plan [goal — e.g., a 60-day sleep transition / move prep / marathon build / debt paydown / exam study], then build a lightweight local page for it, wire it into `server.py` + `household.json`, and store its data in `LIFE_OS_DATA_DIR`."*
- **Retire completed goals into historical reference:** *"We finished our move—archive the Housing page in `household.json` so it moves off the daily nav while keeping our notes and history readable."*
- **Recalibrate to real capacity:** *"This week was exhausting—audit our active goals against our real energy and park anything that isn't top-3."*
- **Keep Git clean:** Never store personal notes, names, or secrets inside the Git repo; keep all household data inside `LIFE_OS_DATA_DIR` and `system/household.json`.

---

## 9. Integrating Future Official Updates (AI-Reviewed Upgrades)

Because your local Life OS is **living, custom software** that diverges intentionally as your AI builds pages for your goals, **do not blindly overwrite your repo** when new official Life OS updates are published.

Instead, keep the official repository configured as an `upstream` remote and let your AI review and integrate updates safely:

```bash
git remote add upstream <OFFICIAL_LIFE_OS_REPO_URL>
```

Whenever you want to pull in new official features or fixes, ask your AI:

> **"Fetch `upstream`, review all new official Life OS commits since our last sync, summarize what would genuinely help our household given our current context, and cleanly integrate the changes we approve without breaking our custom pages or touching our private `LIFE_OS_DATA_DIR` data. Test the server after integrating."**

This gives you the best of both worlds: your Life OS stays deeply customized to your own life and goals, while still absorbing upstream improvements cleanly and safely.
