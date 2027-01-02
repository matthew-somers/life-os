/* Life OS Local-Device Storage Adapter (IndexedDB)
 * Enables 100% offline, phone-only PWA usage (e.g. GitHub Pages + Android Chrome)
 * without requiring server.py. When a real server.py backend is present, all /api/*
 * calls pass straight through untouched.
 */
(function () {
  if (window.__LIFEOS_LOCAL_LOADED__) return;
  window.__LIFEOS_LOCAL_LOADED__ = true;

  const realFetch = window.fetch.bind(window);
  const DB_NAME = "lifeos_local_v1";
  const STORE_NAME = "kv";
  const LS_FALLBACK_PREFIX = "lifeos_idb_fb::";
  const SESSION_KEY = "lifeos_local_session_user";
  const SEEN_SERVER_KEY = "lifeos_seen_server_origin";
  const MODE_OVERRIDE_KEY = "lifeos_storage_mode";
  const SRV_PREFIX = "__srv__::";
  const SRV_SESSION_KEY = "__srv__::session";
  const SRV_OUTBOX_KEY = "__srv__::outbox";
  const SRV_CACHE_PREFIX = "__srv__::cache::";
  const BRIDGE_CONFIG_KEY = "lifeos_server_bridge_v1";
  const PREWARM_STAMP_KEY = "lifeos_srv_prewarm_ts";
  const BRIDGE_AUTOSYNC_STAMP_KEY = "lifeos_bridge_autosync_ts";

  const SHARED_PAGES = new Set([
    "/family.html",
    "/priorities.html",
    "/child.html",
    "/meals.html",
    "/shopping.html",
    "/food-reviews.html",
    "/house.html",
    "/maintenance.html",
    "/storage.html",
    "/pets.html",
    "/vehicles.html",
    "/tech-notes.html",
    "/contacts.html",
    "/family-tree.html",
    "/media.html",
    "/references.html",
    "/diary.html",
    "/sync.html",
    "/conflicts.html",
    "/finances.html",
    "/health.html",
    "/exercises.html",
    "/mental-health.html",
    "/intimacy.html",
    "/history.html",
    "/goal-page.html",
    "/admin.html",
    "/dashboard-settings.html"
  ]);

  let resolvedMode = "unknown"; // "server" | "local" | "offline-server"
  let modePromise = null;
  let dbPromise = null;
  let currentServerUser = null;
  let cachedOutboxCount = 0;
  let syncBusy = false;
  let syncNeedsAuth = false;
  let lastSyncOkAt = null;
  let lastSyncError = null;
  let reconnectTimer = null;
  let watcherStarted = false;

  function nowIso() {
    return new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
  }

  function nowIsoMs() {
    return new Date().toISOString();
  }

  function todayLocal() {
    const d = new Date();
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  function randHex(len) {
    const arr = new Uint8Array(len);
    if (window.crypto && crypto.getRandomValues) {
      crypto.getRandomValues(arr);
    } else {
      for (let i = 0; i < len; i++) arr[i] = Math.floor(Math.random() * 256);
    }
    return Array.from(arr, b => b.toString(16).padStart(2, "0")).join("");
  }

  function safeSlug(text) {
    const s = String(text || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 48);
    return s || ("goal-" + randHex(3));
  }

  function trunc(text, limit) {
    const s = String(text || "").trim().replace(/\s+/g, " ");
    if (s.length <= limit) return s;
    return s.slice(0, Math.max(0, limit - 1)) + "…";
  }

  function clone(obj) {
    return obj === undefined ? undefined : JSON.parse(JSON.stringify(obj));
  }

  /* ---------------- IndexedDB Key-Value Store ---------------- */
  function openDb() {
    if (dbPromise) return dbPromise;
    dbPromise = new Promise((resolve) => {
      if (!window.indexedDB) {
        resolve(null);
        return;
      }
      try {
        const req = indexedDB.open(DB_NAME, 1);
        req.onupgradeneeded = () => {
          const db = req.result;
          if (!db.objectStoreNames.contains(STORE_NAME)) {
            db.createObjectStore(STORE_NAME);
          }
        };
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => resolve(null);
      } catch {
        resolve(null);
      }
    });
    return dbPromise;
  }

  async function dbGet(key, fallback) {
    const db = await openDb();
    if (!db) {
      try {
        const raw = localStorage.getItem(LS_FALLBACK_PREFIX + key);
        return raw !== null ? JSON.parse(raw) : clone(fallback);
      } catch {
        return clone(fallback);
      }
    }
    return new Promise((resolve) => {
      try {
        const tx = db.transaction(STORE_NAME, "readonly");
        const req = tx.objectStore(STORE_NAME).get(key);
        req.onsuccess = () => resolve(req.result !== undefined ? clone(req.result) : clone(fallback));
        req.onerror = () => resolve(clone(fallback));
      } catch {
        resolve(clone(fallback));
      }
    });
  }

  async function dbHas(key) {
    const val = await dbGet(key, "__MISSING__");
    return val !== "__MISSING__";
  }

  async function dbSet(key, value) {
    const copy = clone(value);
    const db = await openDb();
    if (!db) {
      try {
        localStorage.setItem(LS_FALLBACK_PREFIX + key, JSON.stringify(copy));
      } catch {}
      return;
    }
    return new Promise((resolve, reject) => {
      try {
        const tx = db.transaction(STORE_NAME, "readwrite");
        tx.objectStore(STORE_NAME).put(copy, key);
        tx.oncomplete = () => resolve();
        tx.onerror = () => reject(tx.error);
      } catch (e) {
        reject(e);
      }
    });
  }

  async function dbDelete(key) {
    const db = await openDb();
    if (!db) {
      try { localStorage.removeItem(LS_FALLBACK_PREFIX + key); } catch {}
      return;
    }
    return new Promise((resolve) => {
      try {
        const tx = db.transaction(STORE_NAME, "readwrite");
        tx.objectStore(STORE_NAME).delete(key);
        tx.oncomplete = () => resolve();
        tx.onerror = () => resolve();
      } catch {
        resolve();
      }
    });
  }

  async function dbDeleteByPrefix(prefix) {
    const db = await openDb();
    if (!db) {
      const keys = [];
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (k && k.startsWith(LS_FALLBACK_PREFIX + prefix)) keys.push(k);
      }
      keys.forEach(k => localStorage.removeItem(k));
      return;
    }
    return new Promise((resolve) => {
      try {
        const tx = db.transaction(STORE_NAME, "readwrite");
        const store = tx.objectStore(STORE_NAME);
        const req = store.openCursor();
        req.onsuccess = () => {
          const cur = req.result;
          if (cur) {
            if (String(cur.key).startsWith(prefix)) cur.delete();
            cur.continue();
          }
        };
        tx.oncomplete = () => resolve();
        tx.onerror = () => resolve();
      } catch {
        resolve();
      }
    });
  }

  async function dbGetAllEntries(includeInternal) {
    const db = await openDb();
    if (!db) {
      const out = {};
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (k && k.startsWith(LS_FALLBACK_PREFIX)) {
          const bare = k.slice(LS_FALLBACK_PREFIX.length);
          if (!includeInternal && bare.startsWith(SRV_PREFIX)) continue;
          try {
            out[bare] = JSON.parse(localStorage.getItem(k));
          } catch {}
        }
      }
      return out;
    }
    return new Promise((resolve) => {
      const out = {};
      try {
        const tx = db.transaction(STORE_NAME, "readonly");
        const store = tx.objectStore(STORE_NAME);
        const req = store.openCursor();
        req.onsuccess = () => {
          const cur = req.result;
          if (cur) {
            const k = String(cur.key);
            if (includeInternal || !k.startsWith(SRV_PREFIX)) {
              out[k] = clone(cur.value);
            }
            cur.continue();
          } else {
            resolve(out);
          }
        };
        req.onerror = () => resolve(out);
      } catch {
        resolve(out);
      }
    });
  }

  async function dbClearAll() {
    const db = await openDb();
    if (!db) {
      const keys = [];
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (k && k.startsWith(LS_FALLBACK_PREFIX)) keys.push(k);
      }
      keys.forEach(k => localStorage.removeItem(k));
      localStorage.removeItem(SESSION_KEY);
      return;
    }
    return new Promise((resolve) => {
      try {
        const tx = db.transaction(STORE_NAME, "readwrite");
        tx.objectStore(STORE_NAME).clear();
        tx.oncomplete = () => {
          localStorage.removeItem(SESSION_KEY);
          resolve();
        };
        tx.onerror = () => resolve();
      } catch {
        resolve();
      }
    });
  }

  /* ---------------- Default Data Builders ---------------- */
  function defaultModules(includeChild) {
    return [
      { id: "family", label: "Family", href: "/family.html", enabled: true, status: "active" },
      { id: "priorities", label: "Priorities", href: "/priorities.html", enabled: true, status: "active" },
      { id: "child", label: "Child", href: "/child.html", enabled: Boolean(includeChild), status: includeChild ? "active" : "archived" },
      { id: "meals", label: "Meals", href: "/meals.html", enabled: true, status: "active" },
      { id: "shopping", label: "Shopping List", href: "/shopping.html", enabled: true, status: "active" },
      { id: "food-reviews", label: "Food Reviews", href: "/food-reviews.html", enabled: true, status: "active" },
      { id: "house", label: "Home", href: "/house.html", enabled: true, status: "active" },
      { id: "sync", label: "Partner Sync", href: "/sync.html", enabled: true, status: "active" },
      { id: "conflicts", label: "Conflicts", href: "/conflicts.html", enabled: true, status: "active" },
      { id: "finances", label: "Finance", href: "/finances.html", enabled: true, status: "active" },
      { id: "health", label: "Health", href: "/health.html", enabled: true, status: "active" },
      { id: "contacts", label: "People", href: "/contacts.html", enabled: true, status: "active" },
      { id: "family-tree", label: "Family Tree", href: "/family-tree.html", enabled: true, status: "active" },
      { id: "media", label: "Media", href: "/media.html", enabled: true, status: "active" },
      { id: "references", label: "References", href: "/references.html", enabled: true, status: "active" },
      { id: "diary", label: "Diary", href: "/diary.html", enabled: true, status: "active" }
    ];
  }

  function defaultExercises() {
    const rows = [
      [
        "ex-starter-zone2-run",
        "Easy Zone 2 Run",
        "Running",
        ["Running"],
        30,
        "Easy",
        "Aerobic Base / Cardio",
        "Warm-up (5 min): Brisk walk into easy jog.\nMain Set (20 min): Steady conversational pace (Zone 2 — able to speak in short sentences).\nCool-down (5 min): Easy walk + calf & hamstring stretch.",
        ["running", "zone2", "cardio", "aerobic"],
        true
      ],
      [
        "ex-starter-run-intervals",
        "Running Intervals (1-Min Repeats)",
        "Running",
        ["Running"],
        25,
        "Hard",
        "VO2 Max / Running Speed",
        "Warm-up (5 min): Easy jog + 2 × 20s light strides.\nMain Set (15 min): 8 rounds of 1 min brisk/threshold run + 1 min easy jog or walk recovery.\nCool-down (5 min): Easy walk + hip flexor & calf stretch.",
        ["running", "intervals", "hiit", "cardio"],
        false
      ],
      [
        "ex-starter-cycle-endurance",
        "Zone 2 Endurance Ride",
        "Indoor Cycle",
        ["Indoor Cycle"],
        35,
        "Easy",
        "Aerobic Base / Low-Impact Cardio",
        "Warm-up (5 min): Light resistance, smooth cadence (80–90 RPM).\nMain Set (25 min): Steady moderate resistance at conversational effort (Zone 2, 75–90 RPM).\nCool-down (5 min): Easy spin, drop resistance gradually.",
        ["indoor-cycle", "zone2", "cardio", "low-impact"],
        true
      ],
      [
        "ex-starter-cycle-hiit",
        "20-Min HIIT Spin Intervals",
        "Indoor Cycle",
        ["Indoor Cycle"],
        20,
        "Hard",
        "Conditioning / Legs & Cardio",
        "Warm-up (4 min): Easy spin with 2 short 15s pickups.\nMain Set (12 min): 8 rounds of 30s hard climb/sprint + 60s easy recovery spin.\nCool-down (4 min): Light resistance spin + quad & glute stretch.",
        ["indoor-cycle", "hiit", "intervals", "express"],
        false
      ],
      [
        "ex-starter-upper-db-bar",
        "Upper Body Push & Pull (Dumbbells + Pull-Up Bar)",
        "Strength (Dumbbells)",
        ["Adjustable Dumbbells (up to 50 lbs)", "Pull-Up Bar"],
        30,
        "Moderate",
        "Back, Chest, Shoulders & Arms",
        "Warm-up (3 min): Arm circles, band/scapular pull-ups (2×6), light overhead presses.\n1. Pull-Ups or Chin-Ups: 3 × 5–10 reps (or slow 4s negatives / assisted)\n2. Dumbbell Floor Press or Bench Press: 3 × 8–12 (25–50 lbs each)\n3. One-Arm Dumbbell Row: 3 × 10/side (30–50 lbs)\n4. Dumbbell Overhead Press: 3 × 8–10 (20–35 lbs each)\nFinisher (2 rounds): Hammer Curls (10–12 @ 15–30 lbs) + Lateral Raises (12 @ 10–20 lbs)",
        ["strength", "upper-body", "dumbbells", "pull-up-bar"],
        true
      ],
      [
        "ex-starter-lower-db",
        "Lower Body Dumbbell Strength",
        "Strength (Dumbbells)",
        ["Adjustable Dumbbells (up to 50 lbs)"],
        30,
        "Moderate",
        "Quads, Hamstrings & Glutes",
        "Warm-up (4 min): Bodyweight squats (15), hip hinges (10), alternating lunges (10).\n1. Dumbbell Goblet Squat: 3 × 10–12 (single 35–50 lb DB)\n2. Dumbbell Romanian Deadlift (RDL): 3 × 10 (30–50 lbs each)\n3. Reverse Lunges or Split Squats: 3 × 8–10/leg (15–35 lbs each)\n4. Weighted Glute Bridge or Standing Calf Raises: 3 × 15 (35–50 lbs)\nRest 60–90s between sets.",
        ["strength", "lower-body", "legs", "dumbbells"],
        false
      ],
      [
        "ex-starter-fullbody-express",
        "20-Min Express Full-Body Circuit",
        "Hybrid / Full Body",
        ["Adjustable Dumbbells (up to 50 lbs)", "Pull-Up Bar", "Bodyweight"],
        20,
        "Moderate",
        "Full Body (Busy-Day Routine)",
        "3 rounds, 45–60s rest between exercises (90s between rounds):\n• Dumbbell Goblet Squat: 12 reps (30–50 lbs)\n• Push-Ups or Dumbbell Floor Press: 10–15 reps\n• Pull-Ups or One-Arm DB Row: 6–10 reps\n• Dumbbell Romanian Deadlift: 10 reps (25–45 lbs each)\n• Hanging Knee Raises or Plank: 10 reps / 40s",
        ["full-body", "express", "dumbbells", "pull-up-bar"],
        true
      ],
      [
        "ex-starter-pullup-core",
        "Pull-Up Bar & Core Builder",
        "Pull-Up Bar & Calisthenics",
        ["Pull-Up Bar", "Bodyweight"],
        15,
        "Moderate",
        "Back, Grip & Core",
        "1. Scapular Pull-Ups: 2 × 8 (controlled pause at top)\n2. Pull-Ups or Chin-Ups: 4 sets leaving 1–2 reps in reserve (90s rest)\n3. Dead Hangs: 2 × 30–45s (grip strength & shoulder decompression)\n4. Hanging Knee or Leg Raises: 3 × 8–12\n5. Side Planks or Hollow Body Hold: 2 × 30s/side",
        ["pull-up-bar", "calisthenics", "core", "grip"],
        false
      ],
      [
        "ex-starter-mobility",
        "10-Min Post-Workout Stretch & Mobility",
        "Core & Mobility",
        ["Pull-Up Bar", "Bodyweight"],
        10,
        "Easy",
        "Recovery / Hips, Shoulders & Back",
        "• Easy Dead Hang (pull-up bar): 30s (relax shoulders, breathe slowly)\n• World's Greatest Stretch: 5/side\n• Half-Kneeling Hip Flexor Stretch: 45s/side\n• Seated or Standing Hamstring + Calf Stretch: 45s/side\n• Thoracic Open-Book Rotations: 6/side\n• Child's Pose with 5 slow deep breaths",
        ["mobility", "recovery", "stretching"],
        false
      ]
    ];
    return {
      version: 1,
      updatedAt: null,
      equipment: [
        "Running",
        "Indoor Cycle",
        "Adjustable Dumbbells (up to 50 lbs)",
        "Pull-Up Bar",
        "Bodyweight"
      ],
      notes: "",
      routines: rows.map(([id, title, category, equipment, durationMin, difficulty, targetMuscles, body, tags, pinned]) => ({
        id,
        title,
        category,
        equipment,
        durationMin,
        difficulty,
        targetMuscles,
        body,
        tags,
        pinned,
        doneCount: 0,
        lastDoneAt: null,
        createdAt: null,
        updatedAt: null
      })),
      logs: []
    };
  }

  function defaultReferences() {
    const categories = [
      { id: "electricity", name: "Electricity", icon: "⚡", description: "Ohm's Law, electrical power, household circuits, wiring, EV charging & plugs, and home battery systems.", notes: "" },
      { id: "physics", name: "Physics", icon: "⚛", description: "Forces, kinematics, energy, pressure, heat transfer, and waves.", notes: "" },
      { id: "unit-conversion", name: "Unit Conversion", icon: "⇄", description: "Quick conversions for temperature, length, weight, volume, pressure, and data.", notes: "" },
      { id: "math", name: "Math", icon: "∑", description: "Percentages, compound growth, geometry, trigonometry, algebra, and statistics.", notes: "" },
      { id: "home-improvement", name: "Home Improvement", icon: "🔨", description: "Condo/HOA renovation rules, paint & coverage, wall mounting & anchors, flooring/acoustics, plumbing/caulking, and lighting/DIY specs.", notes: "" },
      { id: "health-first-aid", name: "Health & First Aid", icon: "🩹", description: "Normal vital signs, CPR & choking, bleeding & burns, emergency warning signs, sprains/concussions, and basic home care.", notes: "" },
      { id: "biology", name: "Biology", icon: "🧬", description: "Cell structure, DNA/RNA & genetics, photosynthesis & respiration, cell division, human body systems, and taxonomy.", notes: "" },
      { id: "chemistry", name: "Chemistry", icon: "🧪", description: "Periodic table (1–118), moles & stoichiometry, pH & acids/bases, solutions & dilutions, gas laws, and chemical bonding.", notes: "" }
    ];
    const rows = [
      ["ref-elec-ohms-law", "electricity", "Ohm's Law", "V = I × R   |   I = V / R   |   R = V / I", "Relates voltage (V, volts), current (I, amps), and resistance (R, ohms Ω) in a DC or resistive AC circuit.", "A 12 V power supply connected to a 4 Ω load draws I = 12 / 4 = 3 A of current.", ["voltage", "current", "resistance", "ohms-law"], true],
      ["ref-elec-power", "electricity", "Electrical Power (Watt's Law)", "P = V × I   |   P = I² × R   |   P = V² / R", "Power (P, watts W) is the rate of electrical energy transfer. Use I = P / V to check how many amps an appliance draws on a breaker.", "A 1,500 W space heater on a 120 V outlet draws I = 1500 / 120 = 12.5 A — leaving almost no headroom on a 15 A breaker (12 A continuous max under the 80% rule).", ["watts", "power", "amps", "breaker"], true],
      ["ref-elec-energy-cost", "electricity", "Energy Usage & Electricity Cost (kWh)", "kWh = (Watts × Hours) / 1,000   |   Cost = kWh × Rate ($/kWh)", "Utilities bill by kilowatt-hours (kWh), measuring total energy consumed over time (1 kWh = 3.6 MJ).", "A 200 W home server running 24/7 uses (200 × 24 × 30) / 1000 = 144 kWh/month. At $0.25/kWh, that costs $36.00/month.", ["kwh", "energy", "cost", "utility"], false],
      ["ref-elec-resistors", "electricity", "Resistors in Series vs. Parallel", "Series: R_total = R₁ + R₂ + ...   |   Parallel: 1/R_total = 1/R₁ + 1/R₂ + ...", "In series, current is identical through every component and resistances add directly. In parallel, voltage is identical across branches and total resistance is smaller than the smallest resistor. For two parallel resistors: R_total = (R₁ × R₂) / (R₁ + R₂).", "Two 100 Ω resistors in series = 200 Ω. In parallel = (100 × 100) / (100 + 100) = 50 Ω.", ["resistors", "series", "parallel", "circuits"], false],
      ["ref-elec-household-awg", "electricity", "US Household Circuits & Wire Gauge (AWG)", "15 A → 14 AWG (1,800 W peak / 1,440 W cont.)   |   20 A → 12 AWG (2,400 W peak / 1,920 W cont.)", "Standard US branch circuits are 120 V AC (single-pole) or 240 V AC (double-pole for dryers, ranges, EVs). Continuous loads (>3 hrs) should stay at or below 80% of breaker rating. Smaller AWG = thicker copper: 10 AWG = 30 A, 8 AWG = 40 A, 6 AWG = 50–55 A.", "A 240 V EV charger on a 50 A circuit should run continuously at 80% max = 40 A, delivering 240 × 40 = 9.6 kW.", ["wiring", "awg", "breakers", "household"], false],
      ["ref-elec-battery", "electricity", "Battery Capacity & Runtime (Wh & Ah)", "Wh = V × Ah   |   Runtime (hrs) ≈ (Wh × Efficiency) / Load_Watts", "Amp-hours (Ah) depend on voltage, so convert to watt-hours (Wh) to compare batteries across voltages. Account for ~85% inverter efficiency when powering AC devices.", "A 12.8 V, 100 Ah LiFePO4 battery stores 1,280 Wh. Running a 100 W AC load through an 85% efficient inverter gives (1280 × 0.85) / 100 ≈ 10.9 hours.", ["battery", "watt-hours", "amp-hours", "backup"], false],
      ["ref-elec-ev-levels", "electricity", "EV Charging Levels (Level 1, Level 2, DC Fast)", "L1: 120 V · 12 A → ~1.4 kW (3–5 mi/hr)   |   L2: 240 V · 16–48 A → 3.8–11.5 kW (15–44 mi/hr)   |   DCFC: 400–800 V DC → 50–350 kW", "• Level 1 (120 V AC): Standard wall outlet; fine for plug-in hybrids or ~30–50 mi/day overnight.\n• Level 2 (240 V AC): Home wallboxes & public AC chargers. Speed is capped by the lowest of: breaker 80% rule, EVSE rating, or the car's onboard AC charger (typically 7.2–11.5 kW).\n• DC Fast Charging (Level 3): Feeds DC straight to the battery pack. Fastest between 10–80% state of charge; tapers sharply above 80%.", "Adding 40 kWh (~140 miles): Level 1 (1.4 kW) takes ~29 hrs; Level 2 at 32 A (7.7 kW) takes ~5.5 hrs; a 120 kW average DC fast charger takes ~20 min.", ["ev", "charging", "level-1", "level-2", "dcfc"], false],
      ["ref-elec-ev-plugs", "electricity", "EV Charging Plug & Connector Types", "NACS (J3400): AC + DC (North America)   |   J1772: AC only (L1/L2)   |   CCS1: J1772 + 2 DC pins   |   CHAdeMO: legacy DC", "• NACS / SAE J3400 (Tesla & 2025+ North American standard): Single compact plug handles L1/L2 AC and DC Fast Charging up to 1,000 V / 350+ kW.\n• SAE J1772 (Type 1): Standard North American AC plug (up to 80 A / 19.2 kW). Uses a compact passive adapter with NACS for AC charging.\n• CCS1 (Combined Charging System): J1772 top + two heavy DC pins below for fast charging.\n• CHAdeMO: Older DC fast-charge plug (legacy Nissan Leaf); largely phased out in North America.\n• Type 2 / CCS2: European standard (supports 3-phase AC).", "A small J1772-to-NACS adapter works at home or hotel Level 2 chargers, but DC Fast Charging a CCS1 car at a NACS Supercharger requires a dedicated high-current NACS-to-CCS1 DC adapter.", ["ev", "plugs", "nacs", "j1772", "ccs1", "connectors"], false],
      ["ref-elec-nema-outlets", "electricity", "Garage & EV NEMA Wall Outlet Types", "5-15 (120V/15A → 12A) · 5-20 (120V/20A → 16A) · 6-20 (240V/20A → 16A) · 14-30 (240V/30A → 24A) · 14-50 (240V/50A → 40A)", "• NEMA 5-15: Standard 3-prong household outlet (1.4 kW continuous).\n• NEMA 5-20: T-slot 120 V outlet (1.9 kW continuous).\n• NEMA 6-20: 240 V / 20 A outlet (3.8 kW, ~12–15 mi/hr — uses 12 AWG wire).\n• NEMA 14-30 (4-prong) / 10-30 (older 3-prong): Electric dryer outlet (5.8 kW, ~20–22 mi/hr).\n• NEMA 14-50 (4-prong) / 6-50 (3-prong): Range / RV / EV outlet (9.6 kW, ~30–36 mi/hr). Use heavy-duty EV-rated receptacles (e.g., Hubbell/Bryant) instead of cheap builder-grade outlets — or hardwire a wallbox (required for 48 A on a 60 A breaker → 11.5 kW).", "Hardwiring a 48 A wallbox on a 60 A breaker (6 AWG copper) eliminates plug-heat failure points and delivers 240 × 48 = 11.5 kW vs. 9.6 kW max on a NEMA 14-50 outlet.", ["ev", "nema", "14-50", "outlets", "hardwire", "wiring"], false],
      ["ref-elec-ev-math", "electricity", "EV Charging Time, Range & Cost per Mile", "Charge Hrs ≈ (kWh_added / Charger_kW) ÷ 0.90   |   EV $/mi = ($/kWh) / (mi/kWh)   |   Gas $/mi = ($/gal) / MPG", "Account for wall-to-battery losses (~88–92% efficient on Level 2; ~80–85% on Level 1). Typical EV efficiency: sedans ~3.5–4.2 mi/kWh, crossovers/SUVs ~2.8–3.5 mi/kWh, trucks ~2.0–2.5 mi/kWh. Cold weather and 70+ mph speeds cut efficiency 15–30%. Energy needed = Battery_kWh × (Target_% − Current_%).", "Charging a 75 kWh EV from 20% to 80% adds 45 kWh. On a 40 A (9.6 kW) L2 charger at 90% efficiency: 45 / (9.6 × 0.90) ≈ 5.2 hrs (~50 kWh drawn from wall). At $0.20/kWh and 3.5 mi/kWh, driving costs $0.057/mi vs. $0.15/mi for a 30 MPG car at $4.50/gal.", ["ev", "range", "efficiency", "cost-per-mile", "charging-time"], false],
      ["ref-elec-ev-battery-pack", "electricity", "EV Battery Chemistry, 400 V vs. 800 V & Regen", "400 V pack (most EVs) vs. 800 V pack (half the amps for same kW)   |   Daily target: 80% (NMC) or 100% weekly (LFP)", "• NMC / NCA packs (most long-range trims): Best kept between 20–80% daily; charge to 90–100% right before road trips.\n• LFP packs (many standard-range trims): Handle 100% well and benefit from charging to 100% weekly for BMS calibration.\n• 800 V packs deliver the same power at half the current (P = V × I), keeping cables cooler for faster 10–80% DCFC (~18–22 min).\n• Regenerative braking recovers ~60–70% of braking energy; limited when cold or near 100% full.", "Delivering 240 kW DC fast charge requires 600 A on a 400 V pack, but only 300 A on an 800 V pack — allowing thinner cables and longer peak charging speeds.", ["ev", "battery", "lfp", "nmc", "800v", "regen"], false],
      ["ref-phys-newton", "physics", "Newton's Second Law & Weight", "F = m × a   |   Weight: W = m × g   (g ≈ 9.81 m/s²)", "Net force (F, newtons N) equals mass (m, kg) times acceleration (a, m/s²). Gravity near Earth's surface accelerates objects at g ≈ 9.81 m/s² (32.17 ft/s²).", "Lifting a 10 kg box requires overcoming its weight of W = 10 × 9.81 = 98.1 N (~22 lbf).", ["newton", "force", "gravity", "mechanics"], true],
      ["ref-phys-kinematics", "physics", "Kinematics (Constant Acceleration)", "v = v₀ + a·t   |   d = v₀·t + ½·a·t²   |   v² = v₀² + 2·a·d", "Straight-line motion with constant acceleration (v₀ = initial velocity, v = final velocity, a = acceleration, t = time, d = displacement). For constant speed: v = d / t.", "A ball dropped from rest (v₀ = 0) falls for 2 s: distance d = ½ × 9.81 × 2² = 19.6 m, reaching speed v = 9.81 × 2 = 19.6 m/s.", ["motion", "velocity", "acceleration", "kinematics"], true],
      ["ref-phys-energy", "physics", "Kinetic Energy, Potential Energy & Work", "KE = ½·m·v²   |   PE = m·g·h   |   Work: W = F·d·cos(θ)   |   Power: P = W / t", "Energy is measured in joules (J). Doubling speed quadruples kinetic energy (why braking distance grows with the square of speed). Mechanical power is work per second in watts (1 W = 1 J/s).", "A 1,500 kg car at 30 m/s (~67 mph) has KE = 0.5 × 1500 × 900 = 675 kJ — 4× the kinetic energy of going 15 m/s (~34 mph).", ["energy", "kinetic", "potential", "work"], false],
      ["ref-phys-pressure", "physics", "Density & Fluid Pressure", "ρ = m / V   |   P = F / A   |   Hydrostatic: P = ρ·g·h", "Density (ρ) is mass per unit volume (fresh water ≈ 1,000 kg/m³ = 1 g/cm³ = 8.34 lb/gal). Pressure (P, pascals Pa or psi) is force divided by area.", "Water pressure at 10 m depth increases by 1000 × 9.81 × 10 = 98,100 Pa ≈ 0.97 atm (~14.2 psi) above atmospheric pressure.", ["density", "pressure", "fluids", "water"], false],
      ["ref-phys-heat", "physics", "Heat Transfer & Specific Heat", "Q = m × c × ΔT", "Thermal energy (Q, joules) needed to raise mass m by temperature change ΔT. Water has a high specific heat capacity: c ≈ 4,186 J/(kg·°C). In imperial units, 1 BTU raises 1 lb of water by 1 °F.", "Heating 1 L (1 kg) of water from 20 °C to 100 °C (ΔT = 80 °C) takes Q = 1 × 4186 × 80 = 334,880 J. A 1,500 W kettle takes 334,880 / 1500 ≈ 223 s (~3 min 43 s) ideally.", ["heat", "thermodynamics", "temperature", "water"], false],
      ["ref-phys-waves", "physics", "Waves, Frequency & Speed of Sound / Light", "v = f × λ   |   Period: T = 1 / f", "Wave speed (v) equals frequency (f, Hz) times wavelength (λ, m). Speed of light in vacuum c ≈ 3.00 × 10⁸ m/s; speed of sound in dry air at 20 °C ≈ 343 m/s (~1,125 ft/s, or ~1 mile every 4.7 seconds).", "If you see lightning and hear thunder 10 seconds later, the strike was roughly 10 × 343 = 3,430 m (~2.1 miles) away.", ["waves", "frequency", "sound", "light"], false],
      ["ref-unit-temp", "unit-conversion", "Temperature (°F, °C, K)", "°C = (°F − 32) × 5/9   |   °F = (°C × 9/5) + 32   |   K = °C + 273.15", "Benchmarks: Freezing = 0 °C / 32 °F · Room = 20–22 °C / 68–72 °F · Body = 37 °C / 98.6 °F · Boiling = 100 °C / 212 °F. Mental shortcut: °F ≈ (°C × 2) + 30.", "Oven at 180 °C → (180 × 9/5) + 32 = 356 °F (~350 °F). Fever at 101.3 °F → (101.3 − 32) × 5/9 = 38.5 °C.", ["temperature", "celsius", "fahrenheit", "kelvin"], true],
      ["ref-unit-length", "unit-conversion", "Length & Distance (Metric ↔ Imperial)", "1 in = 2.54 cm   |   1 ft = 0.3048 m   |   1 m = 3.2808 ft   |   1 mi = 1.6093 km   |   1 km = 0.6214 mi", "Exact definitions: 1 inch = 25.4 mm exactly, 1 yard = 3 ft = 0.9144 m, 1 mile = 5,280 ft.", "A 5K run is 5 × 0.6214 = 3.11 miles. A 10 mm socket is 10 / 25.4 ≈ 0.394 in (closest fractional is 3/8\" = 9.5 mm, slightly too small).", ["length", "distance", "metric", "imperial"], true],
      ["ref-unit-weight", "unit-conversion", "Mass & Weight", "1 kg = 2.2046 lb   |   1 lb = 16 oz = 453.59 g   |   1 oz = 28.35 g", "Metric steps scale by 1,000: 1,000 mg = 1 g, 1,000 g = 1 kg, 1,000 kg = 1 metric ton (tonne).", "A 50 lb luggage limit equals 50 / 2.2046 ≈ 22.7 kg. A recipe asking for 250 g of flour is 250 / 28.35 ≈ 8.8 oz.", ["weight", "mass", "kg", "pounds", "grams"], false],
      ["ref-unit-volume", "unit-conversion", "Volume & Kitchen Measures", "1 tsp = 5 mL   |   1 tbsp = 3 tsp = 15 mL   |   1 cup = 16 tbsp = 8 fl oz ≈ 237 mL   |   1 US gal = 4 qt = 3.785 L", "1 L = 1,000 mL ≈ 33.81 fl oz ≈ 4.23 US cups. Fluid ounces (fl oz) measure volume; ounces (oz) measure weight (only equal for water).", "Converting 1.5 cups of broth to metric: 1.5 × 237 ≈ 355 mL.", ["volume", "cooking", "kitchen", "liters", "cups"], false],
      ["ref-unit-speed-pressure", "unit-conversion", "Speed, Area & Pressure", "1 m/s = 3.6 km/h = 2.237 mph   |   1 acre = 43,560 sq ft ≈ 4,047 m²   |   1 atm = 101.3 kPa = 14.696 psi = 1.013 bar", "Handy for weather, tires, real estate, and travel. 1 sq m = 10.764 sq ft; 1 bar ≈ 14.504 psi.", "Tire spec says 2.4 bar → 2.4 × 14.504 ≈ 35 psi. A 0.25 acre lot is 0.25 × 43,560 = 10,890 sq ft.", ["speed", "area", "pressure", "psi", "acres"], false],
      ["ref-unit-si-data", "unit-conversion", "SI Metric Prefixes & Digital Storage", "kilo (10³) · mega (10⁶) · giga (10⁹) · tera (10¹²)   |   milli (10⁻³) · micro (10⁻⁶) · nano (10⁻⁹)", "Network speeds are in bits/sec (Mbps) while file sizes are in bytes (MB): 1 Byte = 8 bits (100 Mbps ≈ 12.5 MB/s max). Binary storage uses powers of 1,024 (1 GiB = 1,024 MiB ≈ 1.074 GB).", "Downloading a 5 GB (40,000 Mb) file on a 200 Mbps connection takes at least 40,000 / 200 = 200 seconds (~3 min 20 s).", ["prefixes", "metric", "bytes", "bits", "bandwidth"], false],
      ["ref-math-percent", "math", "Percentages, Discounts & Reverse Tax", "% Change = ((New − Old) / Old) × 100   |   After x% off: Price × (1 − x/100)   |   Before x% tax: Total / (1 + x/100)", "Percent changes are asymmetric: −20% then +20% gives 0.80 × 1.20 = 0.96 (−4%). Always divide by the original value when computing percent change.", "An item costs $86.40 including 8% sales tax. Pre-tax price = 86.40 / 1.08 = $80.00.", ["percent", "discount", "tax", "change"], true],
      ["ref-math-compound", "math", "Compound Interest & Rule of 72", "A = P × (1 + r/n)^(n·t)   |   Doubling Time ≈ 72 / (% annual rate)", "P = principal, r = annual rate (decimal), n = compounding periods per year, t = years. The Rule of 72 gives a fast mental estimate of how many years it takes to double money.", "$10,000 invested at 7% compounded annually for 10 years: 10000 × (1.07)^10 ≈ $19,672. Rule of 72 check: 72 / 7 ≈ 10.3 years to double.", ["compound-interest", "rule-of-72", "finance", "exponential"], true],
      ["ref-math-geometry", "math", "Geometry: Areas & Volumes", "Circle: A = πr², C = 2πr   |   Triangle: A = ½bh   |   Cylinder: V = πr²h   |   Sphere: V = (4/3)πr³", "π ≈ 3.14159. Box volume V = l × w × h. Scaling all lengths by factor k scales area by k² and volume by k³.", "A 16\" pizza (r = 8\") has area π × 64 ≈ 201 in², while two 10\" pizzas (r = 5\") total only 2 × π × 25 ≈ 157 in² — the single 16\" has 28% more pizza.", ["geometry", "area", "volume", "circle"], false],
      ["ref-math-pythagorean", "math", "Pythagorean Theorem & Right-Triangle Trig", "a² + b² = c²   |   sin θ = Opp/Hyp   |   cos θ = Adj/Hyp   |   tan θ = Opp/Adj", "Applies to any right triangle (c is the hypotenuse opposite the 90° angle). Classic integer right triangles for squaring corners: 3-4-5 and 5-12-13.", "To verify a deck or frame corner is square, mark 3 ft along one side and 4 ft along the other; the diagonal between marks must be exactly 5 ft.", ["pythagorean", "trigonometry", "triangles", "carpentry"], false],
      ["ref-math-algebra", "math", "Linear Slope & Quadratic Formula", "y = m·x + b,  m = (y₂ − y₁)/(x₂ − x₁)   |   ax² + bx + c = 0 ⇒ x = (−b ± √(b² − 4ac)) / (2a)", "In the quadratic formula, the discriminant D = b² − 4ac gives the number of real solutions: D > 0 (two), D = 0 (one), D < 0 (none).", "Solve x² − 5x + 6 = 0 (a=1, b=−5, c=6): x = (5 ± √(25 − 24)) / 2 = (5 ± 1)/2, giving x = 3 or x = 2.", ["algebra", "quadratic", "slope", "linear"], false],
      ["ref-math-stats", "math", "Statistics: Mean, Median, Std Dev & Combinations", "Mean = (Σx)/n   |   Sample Variance s² = Σ(x − x̄)²/(n − 1)   |   nCr = n! / (r!(n − r)!)", "Use median (middle value) when data has outliers like home prices; use mean for symmetric sets. In a normal distribution, ~68% / 95% / 99.7% of values fall within 1 / 2 / 3 standard deviations.", "Choosing 3 toppings from 8 options (order doesn't matter): 8C3 = (8 × 7 × 6) / (3 × 2 × 1) = 56 combinations.", ["statistics", "mean", "median", "probability"], false],
      ["ref-elec-home-battery-sizing", "electricity", "Home Battery Sizing: kWh (Capacity) vs. kW (Output)", "Usable kWh = Energy Stored (10–15 kWh/unit)   |   Continuous kW = Running Loads (5–11.5 kW)   |   LRA = Startup Surge", "• Capacity (kWh) sets how long the battery lasts; Power (kW) sets how many appliances can run simultaneously.\n• Typical residential units: ~13.5 kWh usable (e.g., Powerwall 3: 13.5 kWh / 11.5 kW cont.; FranklinWH aPower 2: 15 kWh / 10 kW cont.; Enphase IQ 5P: 5 kWh / 3.84 kW cont. modular).\n• Typical US home usage: ~25–35 kWh/day whole-home; essential backup loads (fridge, Wi-Fi, lights, outlets, gas furnace blower) draw ~0.5–1.5 kW (~12–25 kWh/day).\n• Startup surge (LRA): Central AC compressors and well pumps briefly pull 3–5× running amps — check the battery LRA rating or install a soft-start kit.", "A 13.5 kWh battery running 1.0 kW of essential loads (fridge + Wi-Fi + lights) at ~90% efficiency lasts ~12 hrs without solar recharge; running a 3.5 kW central AC drains it in ~3.5 hrs.", ["home-battery", "ess", "kwh", "kw", "backup", "sizing"], false],
      ["ref-elec-home-battery-chemistry", "electricity", "Home Battery Chemistry, Efficiency & Lifespan", "Round-Trip Eff.: ~89–92% (AC) / ~95–97% (DC)   |   LFP: 4,000–6,000+ cycles (10–15+ yrs)   |   DoD: 90–100%", "• LiFePO4 (LFP): Modern residential standard — thermally stable (very low thermal-runaway risk), 90–100% usable Depth of Discharge (DoD), and 4,000–6,000+ full cycles.\n• NMC (older home packs): Higher energy density per lb, shorter cycle life (~3,000–4,000 cycles), higher thermal sensitivity.\n• Round-Trip Efficiency (RTE): Charging 10 kWh from the grid and discharging it back yields ~8.9–9.2 kWh usable due to AC↔DC conversion losses (~10% loss).\n• Temperature & warranty: Most LFP packs cannot charge below 32 °F (0 °C) without built-in heaters; standard warranties cover 10–15 years at ≥70–80% retained capacity.", "At 90% round-trip efficiency, TOU arbitrage only breaks even when Peak Rate > Off-Peak Rate ÷ 0.90 (e.g., with $0.20/kWh off-peak, peak must exceed $0.222/kWh before accounting for battery wear).", ["home-battery", "lfp", "efficiency", "lifespan", "tou", "arbitrage"], false],
      ["ref-elec-home-battery-coupling", "electricity", "AC-Coupled vs. DC-Coupled & Whole-Home vs. Partial Backup", "DC-Coupled: Solar DC → Battery DC → AC (1 conversion)   |   AC-Coupled: Solar DC → AC → DC → AC (retrofits)", "• DC-Coupled (hybrid inverter): Solar charges the battery directly in DC (~95–97% solar-to-battery efficiency), captures clipped excess solar, and is ideal for new solar + storage installs.\n• AC-Coupled: Compatible with any existing solar inverter (including microinverters) with ~89–92% round-trip efficiency.\n• Whole-Home Backup: Uses an automatic transfer switch (MID / gateway) at the main service; backs up the entire panel (often paired with smart load shedding for EV/HVAC/dryer).\n• Partial / Critical-Loads Backup: Feeds a dedicated subpanel (fridge, Wi-Fi, lights, key circuits) — lower install cost and prevents heavy 240 V loads from rapidly draining the pack.", "Standard grid-tied solar shuts off during a blackout for anti-islanding safety; adding a battery + transfer gateway isolates the home in <20 ms so solar can keep recharging the battery off-grid.", ["home-battery", "ac-coupled", "dc-coupled", "backup", "solar", "transfer-switch"], false],
      ["ref-elec-home-battery-economics", "electricity", "Home Battery Operating Modes, Reserve & Payback Math", "Annual TOU Savings ≈ Daily_kWh × (Peak_$/kWh − OffPeak_$/kWh ÷ RTE) × 365   |   Reserve: 20–30% daily / 80–100% storm", "• Self-Consumption (NEM 3.0 / low export rates): Stores excess daytime solar instead of exporting for pennies, then powers evening loads after sunset.\n• Time-of-Use (TOU) Arbitrage: Charges from solar or off-peak power and discharges during expensive peak windows (e.g., 4–9 PM).\n• Backup Reserve: Keep 20–30% reserved for surprise outages, or 80–100% (Storm Watch) ahead of severe weather.\n• Installed Cost Rule of Thumb: Roughly $800–$1,300/kWh installed before incentives (~$11k–$16k for one 13.5 kWh unit; stacked expansion units cost less per kWh). Check local utility rebates, VPP programs, and current incentives.", "Shifting 10 kWh/day from $0.55/kWh peak to $0.25/kWh off-peak (90% RTE): net spread = $0.55 − ($0.25 / 0.90) = $0.272/kWh → ~$2.72/day (~$993/yr).", ["home-battery", "tou", "nem3", "backup-reserve", "cost", "payback"], false],
      ["ref-health-vitals", "health-first-aid", "Normal Adult & Child Vital Signs", "Temp: 97.8–99.1 °F (36.5–37.3 °C)   |   Adult HR: 60–100 bpm   |   BP: <120/80 mmHg   |   SpO₂: 95–100%", "• Fever threshold: ≥100.4 °F (38.0 °C). Seek urgent care for infants <3 mo with any fever ≥100.4 °F, or adults with ≥103 °F, stiff neck, or confusion.\n• Resting Heart Rate: Adults 60–100 bpm; toddlers (1–3 yr) 90–140 bpm; infants 100–160 bpm.\n• Respiratory Rate: Adults 12–20 breaths/min; toddlers 24–40/min; infants 30–60/min.\n• Blood Pressure (Adult): Normal <120/<80 · Elevated 120–129/<80 · Stage 1: 130–139 or 80–89 · Crisis: ≥180/≥120.", "Adult SpO₂ dropping below 92% at rest, or resting respiratory rate >24/min with shortness of breath, warrants prompt medical evaluation.", ["vitals", "fever", "blood-pressure", "heart-rate", "oxygen"], true],
      ["ref-health-cpr-choking", "health-first-aid", "CPR, AED & Choking (Heimlich / Infant)", "CPR Rate: 100–120/min   |   Depth: 2–2.4 in (adult), ~1.5 in (infant)   |   Ratio: 30 compressions : 2 breaths", "• Unresponsive & not breathing normally: Call 911, get an AED, start hard & fast center-of-chest compressions immediately (hands-only CPR is effective for adults).\n• Choking (Adult / Child >1 yr, unable to cough or speak): Alternate 5 firm back blows between shoulder blades and 5 abdominal thrusts (inward & upward above navel) until object clears.\n• Choking (Infant <1 yr): Support head/jaw face-down along forearm; give 5 back slaps, then turn face-up and give 5 two-finger chest thrusts. Never do abdominal thrusts on an infant.\n• If choking person becomes unresponsive: Lower to ground, call 911, begin CPR; look in mouth before breaths and remove object only if clearly visible.", "The tempo of \"Stayin' Alive\" (~103 bpm) matches the 100–120/min CPR compression pace. Allow full chest recoil between every compression.", ["cpr", "choking", "heimlich", "aed", "emergency", "first-aid"], true],
      ["ref-health-bleeding-burns", "health-first-aid", "Bleeding Control, Cuts & Burns", "Burns: Cool running water 10–20 min (NO ice/butter)   |   Bleeding: Direct firm pressure + elevation", "• Minor cuts: Wash with mild soap and clean water, apply a thin layer of petroleum jelly or antibiotic ointment, cover with sterile bandage.\n• Severe bleeding: Apply firm, continuous direct pressure with clean cloth/gauze; do not remove soaked gauze (add more on top). For life-threatening limb bleeding that won't stop, apply a tourniquet 2–3 in above the wound and note the time.\n• Burns (1st / minor 2nd degree): Hold under cool (not ice-cold) running water 10–20 min; loosely cover with sterile non-stick gauze; do NOT pop blisters.\n• Seek ER care for burns >3 in, burns on face/hands/feet/groin/major joints, electrical or chemical burns, or deep/gaping wounds.", "Kitchen scald on forearm: immediately run cool tap water over it for 15 minutes, remove tight rings/watches before swelling starts, and cover loosely with clean non-stick dressing.", ["bleeding", "burns", "cuts", "wound-care", "first-aid"], false],
      ["ref-health-stroke-heart-allergy", "health-first-aid", "Emergency Warning Signs: Stroke, Heart Attack & Anaphylaxis", "Stroke (BE FAST): Balance · Eyes · Face · Arms · Speech · Time (Call 911)   |   US Poison Control: 1-800-222-1222", "• Stroke (BE FAST): Sudden loss of Balance, blurred/double vision (Eyes), Face drooping, Arm weakness, Slurred Speech → Time to call 911 immediately (note time symptoms started).\n• Heart Attack: Chest pressure/squeezing, pain radiating to jaw/neck/back/arm, shortness of breath, cold sweat, nausea. Call 911; if not allergic and advised, chew one 325 mg regular aspirin.\n• Anaphylaxis (severe allergic reaction): Hives/swelling + breathing trouble, wheezing, throat tightness, or dizziness → Inject epinephrine (EpiPen) into outer mid-thigh immediately, then call 911 (second dose after 5–15 min if needed).\n• Poison Control (US): 1-800-222-1222 (24/7 free, confidential; do not induce vomiting unless instructed).", "If someone develops lip swelling and wheezing after eating nuts, use epinephrine first — antihistamines (Benadryl) are too slow to stop anaphylaxis.", ["stroke", "heart-attack", "anaphylaxis", "epipen", "poison-control", "emergency"], false],
      ["ref-health-sprains-head", "health-first-aid", "Sprains, Fractures & Head Injuries (Concussion)", "Soft-Tissue Injury: Rest · Ice (15–20 min) · Compression · Elevation   |   Suspected Spine/Neck: Do NOT move", "• Sprains & strains: Rest the joint, apply wrapped ice 15–20 min every 2–3 hrs for first 48 hrs, light elastic wrap (not tight enough to cause numbness), elevate above heart.\n• Suspected fracture: Immobilize in the position found; do not attempt to realign bone. Seek urgent care/ER if visibly deformed, unable to bear weight, or numb/pale below injury.\n• Concussion red flags (ER immediately): Loss of consciousness, worsening severe headache, repeated vomiting, unequal pupils, slurred speech, confusion, seizure, or unusual drowsiness.", "After a rolled ankle, if the person cannot take 4 steps or has sharp tenderness directly over the ankle bone, get an X-ray to rule out a fracture.", ["sprain", "fracture", "concussion", "rice", "first-aid"], false],
      ["ref-health-hydration-otc", "health-first-aid", "Hydration, Fever Relief & Basic OTC Reference", "ORS (1 L water): 6 level tsp sugar + ½ level tsp salt   |   Acetaminophen adult max: 3,000–4,000 mg/day", "• Rehydration: Small, frequent sips of electrolyte solution (Pedialyte/ORS) after vomiting or diarrhea; watch for dry mouth, no tears, or <3 wet diapers/day in toddlers.\n• Acetaminophen (Tylenol): Pain/fever reducer (gentle on stomach); never exceed daily max and check combination cold meds to avoid double-dosing.\n• Ibuprofen (Advil/Motrin): NSAID for pain, fever, and inflammation; take with food; avoid in infants <6 mo, severe dehydration, or kidney/ulcer issues.\n• Pediatric dosing: Always dose children by current weight (kg/lb), not age, using the included oral syringe.", "For a 30 lb (13.6 kg) child, check the weight row on the bottle rather than guessing by age, and verify liquid concentration (e.g., 160 mg / 5 mL).", ["otc", "fever", "hydration", "acetaminophen", "ibuprofen", "health"], false],
      ["ref-bio-cells", "biology", "Cell Types & Key Organelles", "Prokaryotes (no nucleus: bacteria, archaea)   |   Eukaryotes (nucleus + membrane organelles: animals, plants, fungi)", "• Nucleus: Stores DNA and regulates gene expression.\n• Mitochondria: Generates ATP via cellular respiration.\n• Ribosomes: Synthesize proteins from mRNA instructions.\n• Endoplasmic Reticulum (ER) & Golgi: Fold, modify, package, and ship proteins and lipids.\n• Plant-only extras: Rigid cellulose cell wall, chloroplasts (photosynthesis), and large central vacuole.", "Human red blood cells eject their nucleus during maturation to pack more hemoglobin, while muscle cells hold thousands of mitochondria to sustain high ATP demand.", ["cells", "organelles", "eukaryote", "prokaryote", "biology"], true],
      ["ref-bio-central-dogma", "biology", "Central Dogma: DNA → RNA → Protein", "DNA pairs: A–T, C–G   |   RNA pairs: A–U, C–G   |   3 bases (1 codon) = 1 amino acid", "• Replication (DNA → DNA): Copies the genome before cell division.\n• Transcription (DNA → mRNA): RNA polymerase copies a gene into messenger RNA in the nucleus.\n• Translation (mRNA → Protein): Ribosomes read 3-base codons; tRNA brings matching amino acids (20 standard amino acids) to assemble a protein.\n• Start codon: AUG (Methionine) · Stop codons: UAA, UAG, UGA.", "DNA template 3'-TAC-GGA-5' transcribes to mRNA 5'-AUG-CCU-3', which translates to Methionine (Start) – Proline.", ["dna", "rna", "protein", "genetics", "central-dogma", "codons"], true],
      ["ref-bio-metabolism", "biology", "Photosynthesis vs. Cellular Respiration", "Photosynthesis: 6 CO₂ + 6 H₂O + light → C₆H₁₂O₆ + 6 O₂   |   Respiration: C₆H₁₂O₆ + 6 O₂ → 6 CO₂ + 6 H₂O + ~30–32 ATP", "• Photosynthesis (chloroplasts): Converts light energy into chemical energy (glucose) and releases O₂.\n• Aerobic Respiration (cytoplasm + mitochondria): Breaks down glucose in 3 stages — Glycolysis (2 ATP), Citric Acid/Krebs Cycle (2 ATP), and Oxidative Phosphorylation (~26–28 ATP).\n• Anaerobic Fermentation: Without O₂, yields only 2 ATP/glucose (lactic acid in muscles; ethanol + CO₂ in yeast).", "Aerobic respiration yields ~15× more ATP per glucose than anaerobic fermentation, explaining why all-out sprinting builds fatigue in seconds while steady jogging lasts hours.", ["photosynthesis", "respiration", "atp", "metabolism", "glucose"], false],
      ["ref-bio-cell-division", "biology", "Mitosis vs. Meiosis & Mendelian Genetics", "Mitosis: 1 diploid (2n) → 2 identical diploid (2n)   |   Meiosis: 1 diploid (2n) → 4 unique haploid (n)", "• Mitosis (PMAT — Prophase, Metaphase, Anaphase, Telophase): Growth and tissue repair; produces identical somatic cells (46 chromosomes in humans).\n• Meiosis: Produces gametes (sperm/egg, 23 chromosomes each); crossing-over and independent assortment generate genetic diversity.\n• Mendelian inheritance: Dominant allele (A) masks recessive (a) in heterozygotes (Aa); Aa × Aa produces 1 AA : 2 Aa : 1 aa genotype (3:1 phenotype ratio).", "Two carrier parents (Aa × Aa) for a recessive trait have a 25% chance of an affected child (aa), 50% chance of a carrier (Aa), and 25% chance of unaffected non-carrier (AA).", ["mitosis", "meiosis", "genetics", "punnett", "chromosomes"], false],
      ["ref-bio-body-systems", "biology", "Major Human Body Systems & Homeostasis", "Homeostasis = dynamic internal balance (temp ~98.6 °F, blood pH 7.35–7.45, fasting glucose ~70–99 mg/dL)", "• Cardiovascular & Respiratory: Heart/vessels transport O₂, nutrients, hormones, and CO₂; lungs exchange gases across alveoli.\n• Nervous & Endocrine: Fast electrical/synaptic signaling (brain, spinal cord, nerves) vs. slower blood-borne hormones (thyroid, pancreas, adrenals).\n• Digestive & Urinary: Breaks down food and absorbs nutrients (GI tract, liver, pancreas); kidneys filter blood and balance water/electrolytes.\n• Immune & Musculoskeletal: Innate + adaptive defense (white blood cells, antibodies); bones, joints, and muscles provide structure and movement.", "Negative feedback loop: rising blood glucose triggers pancreatic beta cells to release insulin, signaling cells to absorb glucose until blood sugar returns to baseline.", ["anatomy", "physiology", "homeostasis", "body-systems", "biology"], false],
      ["ref-bio-taxonomy", "biology", "Taxonomy & Biological Classification", "Domain → Kingdom → Phylum → Class → Order → Family → Genus → Species", "• Mnemonic: \"Dear King Philip Came Over For Good Soup.\"\n• Three Domains of Life: Bacteria, Archaea (both prokaryotic), and Eukarya (protists, fungi, plants, animals).\n• Binomial nomenclature: Genus capitalized + species lowercase (e.g., Homo sapiens, Canis lupus familiaris).\n• Viruses: Acellular (DNA/RNA inside a protein capsid); require a host cell to replicate.", "Humans: Eukarya → Animalia → Chordata → Mammalia → Primates → Hominidae → Homo → Homo sapiens.", ["taxonomy", "classification", "domains", "species", "viruses"], false],
      ["ref-chem-periodic-table", "chemistry", "Periodic Table of Elements (Z = 1–118)", "1  2  3  4  5  6  7  8  9  10 11 12 13 14 15 16 17 18\nH                                                  He\nLi Be                               B  C  N  O  F  Ne\nNa Mg                               Al Si P  S  Cl Ar\nK  Ca Sc Ti V  Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr\nRb Sr Y  Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I  Xe\nCs Ba *  Hf Ta W  Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn\nFr Ra ** Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og\n*  La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu (57-71)\n** Ac Th Pa U  Np Pu Am Cm Bk Cf Es Fm Md No Lr (89-103)", "• Groups (columns 1–18): 1 Alkali metals · 2 Alkaline earth · 3–12 Transition metals · 17 Halogens · 18 Noble gases (full valence shell, inert).\n• Periods (rows 1–7): Number of electron shells; atomic number (Z) = number of protons.\n• Periodic trends: Atomic radius increases down & left; ionization energy and electronegativity increase up & right (Fluorine is highest at 3.98).", "Common atomic numbers & molar masses (g/mol): H(1) 1.01 · C(6) 12.01 · N(7) 14.01 · O(8) 16.00 · Na(11) 22.99 · Mg(12) 24.31 · Al(13) 26.98 · Si(14) 28.09 · P(15) 30.97 · S(16) 32.06 · Cl(17) 35.45 · K(19) 39.10 · Ca(20) 40.08 · Fe(26) 55.85 · Cu(29) 63.55 · Ag(47) 107.9 · Au(79) 197.0 · Pb(82) 207.2", ["periodic-table", "elements", "atomic-number", "molar-mass", "chemistry"], true],
      ["ref-chem-moles-stoich", "chemistry", "Moles, Avogadro's Number & Stoichiometry", "n = mass (g) / Molar_Mass (g/mol)   |   N_A = 6.022 × 10²³ particles/mol", "• 1 mole of any substance contains 6.022 × 10²³ atoms, molecules, or ions.\n• Molar mass of a compound equals the sum of the atomic masses of its elements.\n• Balanced equations give mole ratios — convert mass → moles → target moles → mass.\n• Limiting reactant: Whichever reactant runs out first caps the maximum theoretical yield.", "Water (H₂O) molar mass = 2(1.008) + 16.00 = 18.02 g/mol. So 36.04 g of water equals 36.04 / 18.02 = 2.00 moles (~1.20 × 10²⁴ molecules).", ["moles", "avogadro", "stoichiometry", "molar-mass", "chemistry"], true],
      ["ref-chem-ph-acids", "chemistry", "pH Scale, Acids, Bases & Household Safety", "pH = −log₁₀[H⁺]   |   pH + pOH = 14 (25 °C)   |   Acid < 7 · Neutral = 7 · Base > 7", "• Logarithmic scale: Every 1-unit shift in pH is a 10× change in [H⁺] concentration (pH 3 is 100× more acidic than pH 5).\n• Common benchmarks: Battery acid ~1 · Lemon/vinegar 2–3 · Coffee ~5 · Pure water 7 · Baking soda ~8.3 · Ammonia ~11 · Bleach ~12–13.\n• Neutralization: Acid + Base → Salt + Water (e.g., HCl + NaOH → NaCl + H₂O).\n• Household safety rule: NEVER mix bleach (NaOCl) with ammonia (creates toxic chloramine gas) or with vinegar/acids (creates toxic chlorine gas).", "A solution with [H⁺] = 1 × 10⁻⁴ M has pH = 4 (mildly acidic) and pOH = 10.", ["ph", "acids", "bases", "bleach", "safety", "chemistry"], false],
      ["ref-chem-solutions", "chemistry", "Solutions, Molarity & Dilution", "Molarity: M = moles_solute / Liters_solution   |   Dilution: C₁·V₁ = C₂·V₂", "• Concentration units: Molarity (mol/L), % w/v (g per 100 mL), ppm (≈ mg/L in water).\n• Dilution conserves total solute: C₁V₁ = C₂V₂ works with any consistent concentration and volume units (M, %, mL, oz).\n• Solubility rule: \"Like dissolves like\" — polar solvents (water) dissolve polar/ionic solutes; nonpolar solvents (oil, mineral spirits) dissolve nonpolar grease and waxes.", "To make 1,000 mL of 0.5% bleach sanitizing solution from 5% household bleach: V₁ = (0.5% × 1000 mL) / 5% = 100 mL bleach + 900 mL water.", ["molarity", "dilution", "solutions", "concentration", "chemistry"], false],
      ["ref-chem-gas-laws", "chemistry", "Ideal Gas Law & STP", "P·V = n·R·T   |   Combined: (P₁V₁)/T₁ = (P₂V₂)/T₂   |   R = 0.08206 L·atm/(mol·K) = 8.314 J/(mol·K)", "• Always use absolute temperature in Kelvin: K = °C + 273.15.\n• Boyle's Law (constant T): P₁V₁ = P₂V₂ (pressure and volume are inversely proportional).\n• Charles's Law (constant P): V₁/T₁ = V₂/T₂ (volume scales with Kelvin temperature).\n• STP (0 °C / 273.15 K, 1 atm): 1 mole of an ideal gas occupies ~22.4 L.", "Car tires filled to 35 psi (~49.7 psia) at 75 °F (297 K) drop in 35 °F (275 K) cold weather to ~49.7 × (275/297) ≈ 46.0 psia → ~31.3 psi gauge (~1 psi drop per 10 °F).", ["gas-laws", "ideal-gas", "pressure", "kelvin", "stp"], false],
      ["ref-chem-bonding", "chemistry", "Chemical Bonding & Reaction Types", "Ionic: electron transfer (metal + nonmetal)   |   Covalent: electron sharing (nonmetals)   |   Redox: OIL RIG", "• Ionic bonds: Electrostatic attraction between ions (e.g., Na⁺Cl⁻); high melting points, conduct electricity when dissolved.\n• Covalent bonds: Shared electrons — nonpolar (equal sharing, e.g., O₂, CH₄) or polar (unequal sharing, e.g., H₂O, enabling hydrogen bonding).\n• Redox mnemonic (OIL RIG): Oxidation Is Loss of electrons; Reduction Is Gain of electrons.\n• Endothermic vs. Exothermic: Endothermic absorbs heat (ΔH > 0, feels cold, e.g., instant cold packs); exothermic releases heat (ΔH < 0, feels hot, e.g., combustion).", "Rusting iron (4 Fe + 3 O₂ → 2 Fe₂O₃) is a slow exothermic redox reaction where iron is oxidized (loses electrons) and oxygen is reduced.", ["bonding", "ionic", "covalent", "redox", "reactions", "chemistry"], false],
      ["ref-hi-condo-hoa", "home-improvement", "Condo & HOA Renovation Checklist (Before Starting)", "Cosmetic (paint, hardware, fixtures): usually no HOA approval   |   Flooring / Plumbing / Electrical / Walls: check HOA + permits", "• Know your boundary: Condo owners typically own \"studs-in\" (paint, flooring, cabinets, appliances, interior non-load-bearing walls); HOA owns exterior, roof, windows, and shared risers.\n• Get written HOA approval before changing hard flooring (acoustic IIC/STC proof), moving plumbing/electrical, or altering walls.\n• Contractor requirements: Most HOAs require a licensed/insured contractor with a Certificate of Insurance (COI) naming the HOA, weekday work hours (e.g., 8 AM–5 PM), and elevator/hallway floor protection.\n• Locate your unit main water shutoff valve and electrical subpanel before any DIY project.", "Swapping cabinet pulls, faucets, or painting walls is usually DIY-friendly without HOA review; replacing carpet with LVP/wood almost always requires HOA approval of the underlayment acoustic rating.", ["condo", "hoa", "permits", "renovation", "checklist"], true],
      ["ref-hi-paint-sheens", "home-improvement", "Paint Coverage, Sheens & 2BR Condo Estimates", "1 gal ≈ 350–400 sq ft (1 coat)   |   Wall Area ≈ Perimeter × Height − Doors/Windows   |   2BR Condo (900–1,200 sq ft): ~6–8 gal walls (2 coats)", "• Ceilings: Flat / Matte (hides roller marks and drywall flaws).\n• Living room & bedrooms: Eggshell or Matte washable (low glare, wipeable).\n• Kitchen, bathrooms & hallways: Satin (better moisture and scrub resistance).\n• Trim, doors & baseboards: Semi-Gloss (durable, easy to wipe scuffs).\n• Primer rules: Always prime bare drywall, dark-to-light color changes, water/smoke stains (shellac/oil stain-blocking primer), and glossy cabinets before painting.", "A 12 × 14 ft bedroom with 8 ft ceilings has 52 ft perimeter × 8 ft = 416 sq ft of wall. Minus ~56 sq ft for door/window = 360 sq ft → 1 gallon covers 1 coat (~2 gallons for 2 full coats).", ["paint", "sheen", "coverage", "primer", "condo"], true],
      ["ref-hi-wall-mounting", "home-improvement", "Wall Mounting, Studs & Drywall Anchors (Condo Walls)", "Stud spacing: 16 in OC (standard) or 24 in OC   |   Plastic plug: ~10–25 lb   |   Self-drilling: ~30–50 lb   |   Snap toggle: ~75–100+ lb", "• Check stud type first: Wood-frame condos use wood studs (standard lag bolts/screws); mid/high-rise condos often use steel/metal studs (require snap toggles like Toggler Snaptoggle, NOT wood lag screws).\n• Heavy loads (TVs, floating shelves, mirrors): Anchor into at least 2 studs whenever possible; never hang a full-motion TV mount on drywall anchors alone.\n• Party walls (shared with neighbors): Often double-layer 5/8 in Type X fire-rated drywall or concrete/CMU — avoid deep cutouts that compromise fire/sound barriers.\n• Safe drilling zones: Avoid drilling directly above/below outlets, switches, or plumbing fixtures where wires and pipes run vertically.", "Mounting a 55 in TV (~40 lb) on metal studs: use 4 × 1/4 in steel snap toggles through the metal stud flanges rather than standard wood lag bolts, which strip out of thin-gauge steel.", ["studs", "drywall", "anchors", "tv-mount", "condo"], false],
      ["ref-hi-flooring-acoustics", "home-improvement", "Condo Flooring, Underlayment & Soundproofing (IIC / STC)", "HOA Acoustic Target: typically IIC ≥ 50–70 & STC ≥ 50+   |   Expansion Gap: 1/4–3/8 in around perimeter   |   Order +10% waste", "• IIC (Impact Insulation Class) measures footsteps/dropped objects; STC (Sound Transmission Class) measures airborne noise like voices/TV. Most condo HOAs require spec-sheet proof before installing hard flooring.\n• LVP (Luxury Vinyl Plank, 5–8 mm rigid core SPC): Waterproof, scratch-resistant, easy floating install; verify attached pad + extra cork/rubber underlayment meets HOA IIC.\n• Engineered hardwood: Real wood top layer, more stable than solid hardwood over concrete slabs; solid hardwood is rarely allowed over condo concrete.\n• Concrete subfloors: Require a 6-mil poly vapor barrier and floor leveling (within 3/16 in over 10 ft) so floating clicks do not flex or squeak.", "A 1,000 sq ft 2BR condo replacing 750 sq ft of flooring (living + 2 bedrooms) should order 750 × 1.10 = 825 sq ft of planks plus matching transition strips and baseboards/quarter-round.", ["flooring", "lvp", "underlayment", "iic", "stc", "soundproofing"], false],
      ["ref-hi-plumbing-moisture", "home-improvement", "Plumbing, Caulking & Leak Prevention (Condo Essentials)", "Wet areas (tub/shower/sink): 100% Silicone   |   Trim/baseboards: Paintable Acrylic Latex   |   Bath Fan: ≥1 CFM per sq ft", "• Water leaks are the #1 condo liability (damage flows into units below): place smart water-leak sensors under kitchen/bath sinks, dishwasher, fridge ice line, laundry, and water heater.\n• Supply lines: Replace rubber washing-machine hoses and plastic toilet/sink lines with braided stainless steel lines every 5–10 years; exercise quarter-turn angle stops yearly.\n• Caulking rule: Completely scrape old moldy caulk, wipe with isopropyl alcohol, let dry, then apply 100% silicone at tub/tile joints (leave bottom of toilet flange back uncaulked so leaks show early).\n• Moisture control: Run bathroom exhaust fans during showers and 20 min after; clean dryer lint ducts annually (condo runs are often long).", "A 60 sq ft condo bathroom needs at least a 60–80 CFM quiet exhaust fan (≤1.5 sones) paired with a humidity-sensing or countdown timer switch to prevent mildew.", ["plumbing", "caulk", "silicone", "leaks", "moisture", "condo"], false],
      ["ref-hi-lighting-roi", "home-improvement", "Lighting, Electrical Basics & High-ROI Condo Upgrades", "Living/Bedrooms: 2700K–3000K   |   Kitchen/Bath: 3000K–4000K   |   CRI ≥ 90   |   GFCI: within 6 ft of sinks/wet areas", "• Layered lighting: Combine overhead ambient light, task lighting (under-cabinet LED strips, vanity sconces), and warm lamps to make a 2BR condo feel larger.\n• Smart switches & dimmers: Use LED-compatible dimmers (CL/ELV rated) to avoid flicker; verify whether switch boxes have a neutral (white) wire before buying smart switches.\n• Highest-ROI low-disruption upgrades: Fresh neutral paint, matching matte/brushed cabinet hardware, modern faucets & showerheads, recessed/flush LED fixtures, and modular closet organizers.\n• Small-space wins: Pocket/sliding closet doors, wall-mounted shelving, under-cabinet organizers, and weatherstripping the unit entry door (cuts hallway noise and drafts).", "Swapping builder-grade 5000K harsh bulbs and boob-lights for 3000K CRI-90+ low-profile LED flush mounts + dimmers transforms a 2BR condo in an afternoon with zero HOA approval.", ["lighting", "led", "electrical", "gfci", "upgrades", "roi", "condo"], false],
      ["ref-health-child-tooth", "health-first-aid", "Knocked-Out or Broken Tooth (Baby vs. Permanent)", "Baby Tooth: Do NOT reinsert (risks adult bud)   |   Permanent Tooth: Hold crown only, rinse gently, reinsert or store in cold milk (<30–60 min)", "• Baby (primary) tooth knocked out: Do NOT try to push it back in — doing so can damage the developing permanent tooth underneath. Control bleeding with damp gauze, apply a cold compress to the lip/cheek, and call your pediatric dentist.\n• Permanent tooth knocked out (dental emergency): Pick up by the crown (white chewing surface) only — never touch the root. Gently rinse dirt with milk or saline (do not scrub), reinsert if child is calm/cooperative, or store in cold milk / saliva / Save-A-Tooth and see a dentist within 30–60 min.\n• Chipped or displaced tooth: Rinse mouth with warm water, save any broken pieces in milk or water, apply a cold compress for swelling, and call the dentist.\n• Lip, gum, or tongue cuts: Bleed heavily due to rich blood supply; apply firm pressure with clean damp gauze or a cold popsicle for 10 min. Seek care if a cut crosses the lip border, gapes open, or will not stop bleeding.", "Toddler falls and knocks out a front baby tooth: press damp gauze to the gum for 5–10 min, offer a cold compress or popsicle, do NOT reinsert the tooth, and call the pediatric dentist to check the socket.", ["toddler", "child", "tooth", "dental", "first-aid"], false],
      ["ref-health-child-nosebleed-foreign", "health-first-aid", "Nosebleeds & Objects in Nose / Ear / Swallowed", "Nosebleed: Lean FORWARD + pinch soft nose 10–15 min   |   Button Battery or 2+ Magnets Swallowed: ER IMMEDIATELY", "• Nosebleeds: Sit child upright leaning slightly forward (never tilt head back, which causes swallowing blood and vomiting). Pinch the soft lower nostrils continuously for 10–15 min without peeking; seek care if bleeding lasts >20 min or follows a hard head injury.\n• Object in nose or ear: Do NOT poke with tweezers or cotton swabs (pushes it deeper). Have a clinic remove it; a button battery in the nose or ear is an immediate ER emergency.\n• Swallowed button battery (ER immediately): Can burn the esophagus in under 2 hours. For children ≥12 months who swallowed a lithium coin battery within 12 hrs, guidelines allow 2 tsp (10 mL) of honey every 10 min en route to the ER (NEVER give honey to infants <12 mo).\n• Swallowed high-powered magnets (2+ magnets or magnet + metal): ER immediately — magnets can pinch bowel walls together.", "For a routine toddler nosebleed, set a 10-minute timer while pinching the soft part of the nose forward and reading a book — releasing early to check restarts bleeding.", ["toddler", "child", "nosebleed", "button-battery", "foreign-object", "first-aid"], false],
      ["ref-health-child-febrile-seizure", "health-first-aid", "Febrile Seizures & Child Breathing Red Flags (Croup)", "Febrile Seizure: Lay on side · Time it · Nothing in mouth · Call 911 if >5 min", "• Febrile seizures (ages ~6 mo–5 yr, triggered by rapid fever rise): Usually last 1–3 min and rarely cause harm. Place child on their side on a safe surface, clear nearby objects, time the episode, and never restrain or put anything in their mouth.\n• Call 911 if: seizure lasts >5 min, child has trouble breathing or turns blue, it is a first seizure with stiff neck/extreme lethargy, or child does not wake up normally afterward.\n• Croup (\"barking seal\" cough): Try 15–20 min of steamy bathroom air or cool night air; keep child calm because crying worsens airway swelling.\n• Breathing red flags (ER/911): Ribs or neck sucking in with each breath (retractions), nostrils flaring, grunting, high-pitched squeak (stridor) while resting calmly, or blue/gray lips.", "If a toddler with a 102 °F fever has a 90-second shaking episode, lay them on their side, start a phone timer, and call the pediatrician once it stops (or 911 immediately if it passes 5 minutes).", ["toddler", "child", "febrile-seizure", "croup", "breathing", "first-aid"], false],
      ["ref-health-child-bites-stings-splinters", "health-first-aid", "Insect Stings, Animal Bites, Splinters & Ticks", "Bee Sting: Scrape stinger flat (do not squeeze)   |   Tick: Fine tweezers close to skin, pull straight up", "• Bee/wasp stings: Scrape a bee stinger out sideways with a credit card edge (squeezing with tweezers injects more venom). Wash, apply a cold pack, and use weight-dosed OTC pain relief or hydrocortisone/antihistamine for itching; watch for anaphylaxis.\n• Splinters: Wash with soap and water; pull along the entry angle with alcohol-cleaned fine tweezers. Leave deep or glass splinters for a clinic.\n• Ticks: Grasp close to skin with fine-tipped tweezers and pull straight up with steady pressure (no twisting, petroleum jelly, or matches). Wash area and note date/rash.\n• Animal or human bites breaking skin: Wash thoroughly with soap and running water for 5+ min and call the pediatrician (cat and human puncture bites often need antibiotics).", "After removing a deer tick from a child, photograph it and note how long it was attached — Lyme transmission risk rises primarily after 36+ hours of attachment.", ["toddler", "child", "stings", "ticks", "splinters", "bites", "first-aid"], false],
      ["ref-health-child-eye-bumps", "health-first-aid", "Eye Flush, Head Bumps (\"Goose Eggs\") & Nursemaid's Elbow", "Eye Irritant/Chemical: Flush lukewarm water 15 min (inner → outer corner)   |   Head Bump: Monitor 24–48 hrs", "• Soap, sand, or chemical in eye: Stop child from rubbing the eye. Flush continuously with lukewarm tap water or saline from inner corner outward for 15 min (wrap toddler in a towel if needed); call Poison Control or ER for any household chemical.\n• Forehead/scalp \"goose egg\": Swells fast because scalp vessels are superficial. Apply wrapped ice 15–20 min; seek ER for vomiting >1×, worsening headache, unequal pupils, confusion, inconsolable crying, or falls >3 ft (infant) / >5 ft (toddler).\n• Nursemaid's elbow (pulled elbow, ages 1–4): Caused by yanking or swinging a toddler by the hand/wrist — child refuses to move the arm and holds it slightly bent against belly. Do NOT try to pop it back yourself; urgent care or pediatrician fixes it in seconds.", "Never swing a toddler by their hands or lift them onto a curb by one arm — lift under the armpits instead to prevent nursemaid's elbow.", ["toddler", "child", "eye-flush", "head-bump", "nursemaids-elbow", "first-aid"], false],
      ["ref-health-child-poison-choking-hazards", "health-first-aid", "Toddler Poisoning & Choking Prevention", "US Poison Control: 1-800-222-1222   |   Choking Rule: Quarter grapes/tomatoes lengthwise; <4 yr avoid whole nuts, popcorn, hot dogs", "• Suspected ingestion (meds, detergent pods, plants, cleaners): Stay calm, wipe residue from mouth, grab the container, and call Poison Control (1-800-222-1222) immediately. Call 911 if child is unconscious, seizing, or struggling to breathe. Never induce vomiting.\n• Top food choking hazards (<4 yr): Whole grapes, cherry tomatoes, hot dogs, raw carrots/apples, popcorn, nuts/seeds, thick globs of peanut butter, hard/sticky candy. Cut round foods into lengthwise quarters.\n• Top household hazards: Laundry/dishwasher pods, button batteries, water beads (expand in gut), small magnets, coins, and adult medications in purses or nightstands.", "Keep the exact bottle or package in hand when calling Poison Control — knowing the active ingredient, concentration, and estimated amount swallowed lets them quickly confirm whether home observation is safe.", ["toddler", "child", "poison", "choking-hazards", "safety", "first-aid"], false]
    ];
    return {
      version: 1,
      updatedAt: null,
      categories,
      items: rows.map(([id, categoryId, title, formula, body, example, tags, pinned]) => ({
        id, categoryId, title, formula, body, example, tags, pinned, createdAt: null, updatedAt: null
      }))
    };
  }

  function defaultFinances() {
    return {
      version: 1,
      updatedAt: null,
      currency: "$",
      overview: {
        monthlyNetIncome: 0,
        monthlyEssentials: 0,
        monthlyDiscretionary: 0,
        emergencyFundCash: 0,
        emergencyFundTargetMonths: 6,
        investmentsTotal: 0,
        debtTotal: 0,
        notes: ""
      },
      buckets: [
        { id: "fb-housing", name: "Housing (Rent / Mortgage / HOA)", kind: "Essential", budget: 0, actual: 0 },
        { id: "fb-groceries", name: "Groceries & Household", kind: "Essential", budget: 0, actual: 0 },
        { id: "fb-child", name: "Child / Family Care", kind: "Essential", budget: 0, actual: 0 },
        { id: "fb-utilities", name: "Utilities, Insurance & Transit", kind: "Essential", budget: 0, actual: 0 },
        { id: "fb-discretionary", name: "Fun, Dining & Discretionary", kind: "Flexible", budget: 0, actual: 0 },
        { id: "fb-savings", name: "Savings & Investing", kind: "Savings", budget: 0, actual: 0 }
      ],
      goals: [
        { id: "fg-efund", title: "6-Month Emergency Fund", target: 0, current: 0, due: "", notes: "Keep in high-yield liquid savings" }
      ],
      snapshots: []
    };
  }

  function defaultMemberState(firstGoalTitle) {
    const goals = firstGoalTitle
      ? [{
          id: "g-" + randHex(3),
          title: firstGoalTitle,
          lane: "Focus",
          tier: "Tier 1",
          status: "In Progress",
          notes: "Keep scope realistic for your current energy and week.",
          tasks: [{ id: "t-" + randHex(3), text: "Define one realistic 15-minute next step", done: false }]
        }]
      : [];
    return {
      version: 2,
      updatedAt: nowIso(),
      theme: localStorage.getItem("lifeos_theme") || "dark",
      weeklyHabits: [],
      upcomingTasks: [],
      goals
    };
  }

  function defaultHouseholdFromSetup(opts) {
    const mode = opts.mode === "household" ? "household" : "solo";
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "America/Los_Angeles";
    const primaryName = String(opts.primaryName || "Me").trim() || "Me";
    const primaryId = safeSlug(primaryName).replace(/-/g, "_") || "me";
    const partnerName = mode === "household" ? String(opts.partnerName || "").trim() : "";
    const childName = String(opts.childName || "").trim();
    const householdName = String(opts.householdName || "").trim() || (mode === "solo" ? `${primaryName}'s Life OS` : "Family Life OS");

    const members = [
      {
        id: primaryId,
        displayName: primaryName,
        role: "adult",
        accent: "accent",
        dashboard: "/index.html",
        dataDir: primaryId,
        careLogFile: "care_log.json",
        playnite: false,
        pages: ["/index.html", "/stats.html", "/housing.html", "/care-log.html", "/romance.html"],
        nav: [
          { href: "index.html", label: "Dashboard" },
          { href: "stats.html", label: "Stats" },
          { href: "care-log.html", label: "Care Log" },
          { href: "romance.html", label: "Romance" }
        ],
        health: { enabled: true, syncWeightToState: true, trackCycle: false }
      }
    ];

    if (partnerName) {
      let partnerId = safeSlug(partnerName).replace(/-/g, "_") || "partner";
      if (partnerId === primaryId) partnerId = partnerId + "_2";
      members.push({
        id: partnerId,
        displayName: partnerName,
        role: "adult",
        accent: "purple",
        dashboard: "/personal.html",
        dataDir: partnerId,
        careLogFile: "care_log.json",
        playnite: false,
        pages: ["/personal.html"],
        nav: [{ href: "personal.html", label: "Dashboard" }],
        health: { enabled: true, syncWeightToState: false, trackCycle: false }
      });
    }

    const dependents = childName
      ? [{ id: "child", displayName: childName, dataFile: "shared/child.json", mealsField: "child", page: "/child.html" }]
      : [];

    const modules = defaultModules(Boolean(childName));
    if (mode === "solo") {
      // Solo users still have Today, Priority Goals, Meals, Finances, History, Health active; archive couple-only sync/conflicts by default (still accessible anytime via Priorities -> Page Manager).
      modules.forEach(m => {
        if (m.id === "family") m.label = "Today";
        if (m.id === "conflicts" || m.id === "sync") {
          m.status = "archived";
          m.enabled = false;
        }
      });
    }

    return {
      version: 1,
      householdName,
      timezone: tz,
      members,
      dependents,
      shared: {
        wallboard: {
          enabled: mode === "household",
          id: "family",
          displayName: "Family Wallboard",
          home: "/family.html"
        },
        modules
      },
      ui: {
        maxNavCategories: 6,
        aiConsentPages: ["/diary.html", "/intimacy.html"]
      },
      legacyRedirects: {}
    };
  }

  /* ---------------- Household & Auth Helpers ---------------- */
  async function loadHousehold() {
    return await dbGet("system/household.json", null);
  }

  function getMember(hh, uid) {
    if (!hh || !uid) return null;
    return (hh.members || []).find(m => m && m.id === uid) || null;
  }

  function getMemberPages(member) {
    const out = new Set();
    if (!member) return [];
    if (member.dashboard) out.add(member.dashboard.startsWith("/") ? member.dashboard : "/" + member.dashboard);
    (member.pages || []).forEach(p => {
      if (p) out.add(p.startsWith("/") ? p : "/" + p);
    });
    return Array.from(out).sort();
  }

  const PERSONAL_AI_CONSENT_PATHS = new Set([
    "/index.html",
    "/personal.html",
    "/health.html",
    "/intimacy.html",
    "/housing.html",
    "/care-log.html",
    "/romance.html",
    "/stats.html"
  ]);

  function normalizeAiConsentPageKey(raw) {
    const clean = String(raw || "").trim().split("#")[0].trim();
    if (!clean || clean.length > 200 || clean.startsWith("http://") || clean.startsWith("https://") || clean.includes("..")) return "";
    const qIdx = clean.indexOf("?");
    let pathPart = (qIdx >= 0 ? clean.slice(0, qIdx) : clean).trim();
    const queryPart = qIdx >= 0 ? clean.slice(qIdx + 1) : "";
    if (!pathPart) return "";
    if (!pathPart.startsWith("/")) pathPart = "/" + pathPart;
    if (pathPart === "/") pathPart = "/index.html";
    if (pathPart === "/goal-page.html" && queryPart) {
      const slug = new URLSearchParams(queryPart).get("slug") || "";
      if (slug.trim()) return "/goal-page.html?slug=" + slug.trim();
    }
    return pathPart;
  }

  function getAiConsentPages(hh, profileId) {
    const ui = (hh && hh.ui && typeof hh.ui === "object") ? hh.ui : {};
    const out = [];
    const seen = new Set();
    (Array.isArray(ui.aiConsentPages) ? ui.aiConsentPages : []).forEach(x => {
      const k = normalizeAiConsentPageKey(x);
      if (k && !seen.has(k)) { seen.add(k); out.push(k); }
    });
    const byProf = (ui.aiConsentPagesByProfile && typeof ui.aiConsentPagesByProfile === "object") ? ui.aiConsentPagesByProfile : {};
    if (profileId && Array.isArray(byProf[profileId])) {
      byProf[profileId].forEach(x => {
        const k = normalizeAiConsentPageKey(x);
        if (k && !seen.has(k)) { seen.add(k); out.push(k); }
      });
    }
    return out;
  }

  const DEFAULT_THEMES = {
    dark: { primary: "#58a6ff", secondary: "#a371f7" },
    light: { primary: "#0969da", secondary: "#8250df" },
    colorful: { primary: "#6366f1", secondary: "#ec4899" }
  };
  const DEFAULT_COLORFUL_THEME = { ...DEFAULT_THEMES.colorful };
  const HEX_COLOR_RE = /^#[0-9a-fA-F]{6}$/;

  function sanitizeThemePair(raw, defaults) {
    const out = { ...defaults };
    if (!raw || typeof raw !== "object") return out;
    const p = String(raw.primary || "").trim();
    const s = String(raw.secondary || "").trim();
    if (HEX_COLOR_RE.test(p)) out.primary = p.toLowerCase();
    if (HEX_COLOR_RE.test(s)) out.secondary = s.toLowerCase();
    return out;
  }

  function sanitizeColorfulTheme(raw) {
    return sanitizeThemePair(raw, DEFAULT_THEMES.colorful);
  }

  function sanitizeThemes(ui) {
    const u = (ui && typeof ui === "object") ? ui : {};
    const rt = (u.themes && typeof u.themes === "object") ? u.themes : {};
    const cf = sanitizeColorfulTheme(u.colorfulTheme);
    return {
      dark: sanitizeThemePair(rt.dark, DEFAULT_THEMES.dark),
      light: sanitizeThemePair(rt.light, DEFAULT_THEMES.light),
      colorful: sanitizeThemePair(rt.colorful, cf)
    };
  }

  function buildPublicHousehold(hh, profileId) {
    if (!hh) return { version: 1, householdName: "Life OS", timezone: "UTC", members: [], dependents: [], shared: { modules: [] }, ui: { maxNavCategories: 6, navOrder: [], navLabels: {}, aiConsentPages: [], colorfulTheme: { ...DEFAULT_COLORFUL_THEME }, themes: sanitizeThemes({}) } };
    const navOrderMap = (hh.ui && hh.ui.navOrderByProfile && typeof hh.ui.navOrderByProfile === "object") ? hh.ui.navOrderByProfile : {};
    const userOrder = (profileId && Array.isArray(navOrderMap[profileId])) ? navOrderMap[profileId].filter(x => typeof x === "string" && x.trim()) : [];
    const navLabelsMap = (hh.ui && hh.ui.navLabelsByProfile && typeof hh.ui.navLabelsByProfile === "object") ? hh.ui.navLabelsByProfile : {};
    const rawUserLabels = (profileId && navLabelsMap[profileId] && typeof navLabelsMap[profileId] === "object") ? navLabelsMap[profileId] : {};
    const userLabels = {};
    Object.entries(rawUserLabels).forEach(([k, v]) => {
      const ks = String(k || "").trim();
      const vs = String(v || "").trim();
      if (ks && vs) userLabels[ks] = vs;
    });
    return {
      version: hh.version || 1,
      householdName: hh.householdName || "Family Life OS",
      timezone: hh.timezone || "UTC",
      members: (hh.members || []).map(m => ({
        id: m.id,
        displayName: m.displayName || m.id,
        role: m.role || "adult",
        accent: m.accent || "accent",
        dashboard: m.dashboard || "/personal.html",
        pages: getMemberPages(m),
        nav: m.nav || [],
        health: m.health || {}
      })),
      dependents: (hh.dependents || []).map(d => ({
        id: d.id || "child",
        displayName: d.displayName || "Child",
        mealsField: d.mealsField || "child",
        page: d.page || "/child.html"
      })),
      shared: hh.shared || { modules: [] },
      ui: {
        maxNavCategories: typeof (hh.ui && hh.ui.maxNavCategories) === "number" ? hh.ui.maxNavCategories : 6,
        navOrder: userOrder,
        navLabels: userLabels,
        aiConsentPages: getAiConsentPages(hh, profileId),
        colorfulTheme: sanitizeThemes(hh.ui).colorful,
        themes: sanitizeThemes(hh.ui)
      }
    };
  }

  async function loadAuthConfig(hh) {
    const cfg = await dbGet("system/auth_config.json", { version: 1, admin: { pin: "" }, profiles: {} });
    cfg.profiles = cfg.profiles || {};
    cfg.admin = cfg.admin && typeof cfg.admin === "object" ? cfg.admin : { pin: "" };
    if (typeof cfg.admin.pin !== "string") cfg.admin.pin = "";
    if (hh) {
      (hh.members || []).forEach(m => {
        const cur = cfg.profiles[m.id] || {};
        cfg.profiles[m.id] = {
          displayName: m.displayName || m.id,
          home: m.dashboard || "/personal.html",
          accent: m.accent || "accent",
          role: m.role || "adult",
          pin: cur.pin || ""
        };
      });
      const wb = hh.shared && hh.shared.wallboard;
      if (wb && wb.enabled) {
        const wid = wb.id || "family";
        const cur = cfg.profiles[wid] || {};
        cfg.profiles[wid] = {
          displayName: wb.displayName || "Family Wallboard",
          home: wb.home || "/family.html",
          accent: "green",
          role: "wallboard",
          pin: cur.pin || ""
        };
      }
    }
    return cfg;
  }

  function getSessionUser(hh) {
    const u = localStorage.getItem(SESSION_KEY) || "";
    if (!u || !hh) return null;
    if (getMember(hh, u)) return u;
    const wb = hh.shared && hh.shared.wallboard;
    if (wb && wb.enabled && (wb.id || "family") === u) return u;
    return null;
  }

  async function appendActivity(hh, actor, source, area, page, summary, details) {
    const act = await dbGet("shared/activity.json", { version: 1, updatedAt: null, lastSeen: {}, entries: [] });
    const entry = {
      id: "act-" + randHex(4),
      timestamp: nowIsoMs(),
      actor,
      source: source || "web",
      area: area || "family",
      page: page || "/family.html",
      summary: String(summary || ""),
      details: Array.isArray(details) ? details : []
    };
    act.entries = [entry, ...(act.entries || [])].slice(0, 200);
    act.updatedAt = entry.timestamp;
    act.lastSeen = act.lastSeen || {};
    act.lastSeen[actor] = entry.timestamp;
    await dbSet("shared/activity.json", act);
    return entry;
  }

  async function appendHistory(key, newEntries) {
    const doc = await dbGet(key, { version: 1, updatedAt: null, entries: [] });
    const stamped = newEntries.map(e => ({
      id: e.id || ("hist-" + randHex(4)),
      timestamp: e.timestamp || nowIsoMs(),
      ...e
    }));
    doc.entries = [...stamped, ...(doc.entries || [])].slice(0, 1000);
    doc.updatedAt = nowIsoMs();
    await dbSet(key, doc);
    return stamped;
  }

  async function runSearch(hh, user, member, query) {
    const q = String(query || "").trim().toLowerCase();
    if (q.length < 2) return [];
    const hits = [];
    function maybeAdd(title, snippet, href, area, scope) {
      const hay = `${title} ${snippet} ${area}`.toLowerCase();
      if (hay.includes(q)) {
        hits.push({
          title: trunc(title, 72),
          snippet: trunc(snippet, 110),
          href,
          area,
          scope: scope || "shared"
        });
      }
    }

    const prios = await dbGet("shared/priorities.json", {});
    (prios.goals || []).forEach(g => {
      if (g) maybeAdd(g.title || "", `[${g.bucket || ""}] ${g.why || ""} ${g.nextAction || ""}`, "priorities.html", "Priority Goals");
    });

    const child = await dbGet("shared/child.json", {});
    const depName = child.childName || ((hh.dependents || [])[0] && hh.dependents[0].displayName) || "Child";
    const cProf = (child.profile && typeof child.profile === "object") ? child.profile : {};
    [
      ["birthDate", "Birthdate"], ["nickname", "Nickname"], ["bloodType", "Blood Type"],
      ["allergies", "Allergies"], ["pediatrician", "Pediatrician"], ["clothingSize", "Clothing Size"],
      ["shoeSize", "Shoe Size"], ["diaperSize", "Diaper Size"], ["emergencyContact", "Emergency Contact"], ["notes", "Profile Notes"]
    ].forEach(([pk, plbl]) => {
      if (cProf[pk]) maybeAdd(`${depName} — ${plbl}`, String(cProf[pk]), "child.html", depName);
    });
    (child.facts || []).forEach(f => {
      if (f) maybeAdd(`${depName} Fact: ${f.label || ""}`, `[${f.category || "General"}] ${f.value || ""}`, "child.html", depName);
    });
    (child.growthLog || []).forEach(gr => {
      if (gr) maybeAdd(`${depName} Growth (${gr.date || ""})`, `Weight ${gr.weightLbs ?? "—"} lbs · Length/Height ${gr.heightIn ?? "—"} in · ${gr.notes || ""}`, "child.html", depName);
    });
    (child.wordAndMilestoneLog || []).forEach(m => {
      if (m) maybeAdd(`${depName} (${m.type || "Log"})`, `${m.date || ""}: ${m.entry || ""} ${m.notes || ""}`, "child.html?tab=milestones", depName);
    });
    (child.upcomingMilestones || []).forEach(u => {
      if (u) {
        const stepsTxt = (u.encourageSteps || []).filter(Boolean).join(" · ");
        maybeAdd(`${depName} Upcoming: ${u.title || ""}`, `[${u.domain || ""} · ${u.targetAge || ""} · ${u.status || ""}] ${u.whyItMatters || ""} ${stepsTxt}`, "child.html?tab=upcoming", depName);
      }
    });
    const cPlans = (child.carePlans && typeof child.carePlans === "object") ? child.carePlans : {};
    [
      ["food", "Food Plan"],
      ["bath", "Bath Plan"],
      ["diaperChanges", "Diaper Changes Plan"],
      ["sleep", "Sleep Plan"]
    ].forEach(([ck, clbl]) => {
      if (cPlans[ck]) maybeAdd(`${depName} — ${clbl}`, String(cPlans[ck]), "child.html?tab=schedule", depName);
    });
    (child.monthlyExpectations || []).forEach(e => {
      if (e) maybeAdd(`${depName} — ${e.area || ""}`, e.expectation || "", "child.html?tab=schedule", depName);
    });
    (child.games || []).forEach(g => {
      if (g) maybeAdd(`Game: ${g.name || ""}`, g.goal || "", "child.html?tab=schedule", depName);
    });

    const meals = await dbGet("shared/meals.json", {});
    (meals.groceryList || []).forEach(g => {
      if (g) maybeAdd(`Grocery: ${g.item || ""}`, `${g.store || ""} · ${g.checked ? "Done" : "Open"}`, "meals.html#groceries", "Meals");
    });
    (meals.recipes || []).forEach(r => {
      if (r) maybeAdd(`Recipe: ${r.name || ""}`, `${r.servings || ""} · ${r.notes || ""}`, "meals.html", "Meals");
    });

    const sync = await dbGet("shared/sync.json", {});
    (sync.nextAgenda || []).forEach(a => {
      if (a) maybeAdd("Sync Agenda", a.text || "", "sync.html", "Weekly Sync");
    });
    (sync.activeAgreements || []).forEach(ag => {
      if (ag) maybeAdd(`Agreement: ${ag.title || ""}`, ag.summary || "", "sync.html#agreements", "Weekly Sync");
    });

    const conflicts = await dbGet("shared/conflicts.json", {});
    (conflicts.conflicts || []).forEach(c => {
      if (c) maybeAdd(c.title || "", `${c.category || ""} · ${c.currentPlan || ""} ${c.sharedGround || ""}`, "conflicts.html", "Conflicts");
    });

    const fin = await dbGet("shared/finances.json", {});
    (fin.goals || []).forEach(fg => {
      if (fg) maybeAdd(`Financial Goal: ${fg.title || ""}`, fg.notes || "", "finances.html", "Financial Health");
    });
    (fin.buckets || []).forEach(fb => {
      if (fb) maybeAdd(`Budget: ${fb.name || ""}`, `${fb.kind || ""} · budget ${fb.budget || 0}`, "finances.html", "Financial Health");
    });

    const house = await dbGet("shared/house.json", {});
    const hb = house.basics || {};
    const hBits = ["name", "address", "propertyType", "yearBuilt", "hoaName", "trashDay", "recyclingDay"]
      .map(k => String(hb[k] || "").trim()).filter(Boolean).join(" · ");
    if (hBits || house.notes) {
      maybeAdd(hb.name || "House Facts", `${hBits} ${house.notes || ""}`.trim(), "house.html", "House");
    }
    (house.systems || []).forEach(hs => {
      if (hs) maybeAdd(hs.label || "House Spec", `${hs.category || "System"} · ${hs.value || ""} · ${hs.notes || ""}`, "house.html", "House");
    });
    (house.contacts || []).forEach(hc => {
      if (hc) maybeAdd(hc.name || "House Contact", `${hc.category || "Contact"} · ${hc.phone || ""} · ${hc.account || ""} · ${hc.notes || ""}`, "house.html", "House");
    });

    const contactsDoc = await dbGet("shared/contacts.json", {});
    (contactsDoc.contacts || []).forEach(ct => {
      if (ct) {
        const logText = (ct.noteLog || []).map(n => n && n.text ? n.text : "").join(" ");
        const bits = [ct.category, ct.relationship, ct.company, ct.role, ct.phone, ct.email, ct.address, (ct.tags || []).join(", "), ct.notes, logText]
          .filter(Boolean).join(" · ");
        maybeAdd(ct.name || ct.company || "Contact", bits, "contacts.html", "Contacts");
      }
    });

    const ftDoc = await dbGet("shared/family_tree.json", {});
    (ftDoc.people || []).forEach(fp => {
      if (fp) {
        const lifespan = [fp.birthYear, fp.deathYear].filter(Boolean).join("-");
        const bits = [fp.relationLabel, fp.branch, lifespan, fp.location, fp.notes].filter(Boolean).join(" · ");
        maybeAdd(fp.name || "Family Member", bits, "family-tree.html", "Family Tree");
      }
    });

    const mediaDoc = await dbGet("shared/media.json", {});
    (mediaDoc.items || []).forEach(mi => {
      if (mi) {
        const ratingS = mi.rating ? `${mi.rating}/5` : "";
        const bits = [mi.mediaType, mi.status, mi.creator, mi.year, mi.releaseDate, ratingS, (mi.tags || []).join(", "), mi.review]
          .filter(Boolean).join(" · ");
        maybeAdd(mi.title || "Media Item", bits, "media.html", "Media & Books");
      }
    });

    const maint = await dbGet("shared/maintenance.json", {});
    (maint.tasks || []).forEach(mt => {
      if (mt) {
        const cad = `every ${mt.intervalValue || 1} ${mt.intervalUnit || "weeks"}${mt.preferredDay ? ` (${mt.preferredDay})` : ""}`;
        maybeAdd(mt.title || "", `${mt.category || "General"} · ${cad} · next ${mt.nextDue || "unscheduled"} · ${mt.notes || ""}`, "maintenance.html", "Home Maintenance");
      }
    });

    const storage = await dbGet("shared/storage.json", {});
    const storageLocMap = {};
    (storage.locations || []).forEach(loc => {
      if (loc && loc.id) {
        storageLocMap[String(loc.id)] = String(loc.name || "").trim();
        const lmeta = [loc.area, loc.notes].filter(Boolean).join(" · ");
        maybeAdd(`Location: ${loc.name || ""}`, lmeta || "Storage location", "storage.html", "Home Storage");
      }
    });
    (storage.items || []).forEach(si => {
      if (si) {
        const locName = storageLocMap[String(si.locationId || "")] || "Unassigned";
        const qtyS = si.quantity ? `Qty ${si.quantity}` : "";
        const imeta = [locName, si.category, qtyS, si.notes].filter(Boolean).join(" · ");
        maybeAdd(si.name || "Storage Item", imeta, "storage.html", "Home Storage");
      }
    });

    const petsDoc = await dbGet("shared/pets.json", {});
    (petsDoc.pets || []).forEach(pet => {
      if (!pet) return;
      const feedBits = (pet.feedingSchedule || []).map(s => [s.label, s.time, s.amount, s.food].filter(Boolean).join(" ")).filter(Boolean);
      const pmeta = [pet.species, pet.breed, pet.foodBrand, feedBits.join("; "), pet.vetName, pet.notes].filter(Boolean).join(" · ");
      maybeAdd(pet.name || "Pet", pmeta || "Pet profile", "pets.html", "Pets");
    });

    const techDoc = await dbGet("shared/tech_notes.json", {});
    (techDoc.entries || []).forEach(entry => {
      if (!entry) return;
      const tagsS = (entry.tags || []).filter(Boolean).join(", ");
      const tmeta = [entry.category, entry.url, entry.ipAddress, entry.deviceModel, entry.location, tagsS, entry.notes].filter(Boolean).join(" · ");
      maybeAdd(entry.title || "Tech Note", tmeta || "Tech note", "tech-notes.html", "Tech Notes");
    });
    if (String(techDoc.notes || "").trim()) {
      maybeAdd("General Tech Notes", String(techDoc.notes || "").trim(), "tech-notes.html", "Tech Notes");
    }

    const exDoc = await dbGet("shared/exercises.json", defaultExercises());
    (exDoc.routines || []).forEach(r => {
      if (!r) return;
      const eqS = (r.equipment || []).filter(Boolean).join(", ");
      const tagsS = (r.tags || []).filter(Boolean).join(", ");
      const durS = r.durationMin ? `${r.durationMin} min` : "";
      const rmeta = [r.category, durS, r.difficulty, r.targetMuscles, eqS, tagsS, r.body].filter(Boolean).join(" · ");
      maybeAdd(r.title || "Exercise Routine", rmeta || "Exercise routine", "exercises.html", "Exercises");
    });
    if (String(exDoc.notes || "").trim()) {
      maybeAdd("General Exercise Notes", String(exDoc.notes || "").trim(), "exercises.html", "Exercises");
    }

    const mhDoc = await dbGet("shared/mental_health.json", { version: 1, updatedAt: null, entries: [], spirals: [] });
    (mhDoc.entries || []).forEach(item => {
      if (!item) return;
      const title = String(item.title || "").trim();
      const feelingsS = (item.feelings || []).filter(Boolean).join(", ");
      const tagsS = (item.tags || []).filter(Boolean).join(", ");
      const authorS = String(item.authorName || item.author || "").trim();
      const dateS = String(item.date || "").trim();
      const heading = title || feelingsS || (dateS ? `Mental Health Note (${dateS})` : "Mental Health Note");
      const snippet = [authorS, dateS, title ? feelingsS : "", tagsS, String(item.body || "").trim()].filter(Boolean).join(" · ");
      maybeAdd(heading, snippet || "Mental health note", "mental-health.html", "Mental Health");
    });
    (mhDoc.spirals || []).forEach(item => {
      if (!item) return;
      const trigger = String(item.trigger || "").trim();
      const patternsS = (item.patterns || []).filter(Boolean).join(", ");
      const helpedS = (item.helped || []).filter(Boolean).join(", ");
      const tagsS = (item.tags || []).filter(Boolean).join(", ");
      const authorS = String(item.authorName || item.author || "").trim();
      const dateS = String(item.date || "").trim();
      const heading = trigger || patternsS || (dateS ? `Thought Spiral (${dateS})` : "Thought Spiral");
      const snippet = [
        authorS,
        dateS,
        patternsS,
        String(item.thought || "").trim(),
        String(item.reframe || "").trim(),
        helpedS,
        tagsS
      ].filter(Boolean).join(" · ");
      maybeAdd(heading, snippet || "Thought spiral entry", "mental-health.html#spirals", "Mental Health · Thought Spirals");
    });

    const refDoc = await dbGet("shared/references.json", defaultReferences());
    const refCatMap = {};
    (refDoc.categories || []).forEach(cat => {
      if (!cat || !cat.id) return;
      refCatMap[cat.id] = cat;
      if (String(cat.notes || "").trim()) {
        maybeAdd(`${cat.name || cat.id} Notes`, String(cat.notes).trim(), `references.html?cat=${cat.id}`, `References · ${cat.name || cat.id}`);
      }
    });
    (refDoc.items || []).forEach(item => {
      if (!item) return;
      const cid = String(item.categoryId || "").trim();
      const cname = (refCatMap[cid] && refCatMap[cid].name) || cid || "General";
      const tagsS = (item.tags || []).filter(Boolean).join(", ");
      const rmeta = [item.formula, item.body, item.example, tagsS].filter(Boolean).join(" · ");
      const rtitle = String(item.title || "").trim() || String(item.body || "Reference").slice(0, 60);
      maybeAdd(rtitle, rmeta || cname, cid ? `references.html?cat=${cid}` : "references.html", `References · ${cname}`);
    });

    const vehDoc = await dbGet("shared/vehicles.json", {});
    (vehDoc.vehicles || []).forEach(vh => {
      if (!vh) return;
      const ymm = [vh.year, vh.make, vh.model, vh.trim].filter(Boolean).join(" ");
      const vtitle = (vh.nickname || "").trim() || ymm || "Vehicle";
      const vmeta = [
        vtitle !== ymm ? ymm : "",
        vh.color,
        vh.licensePlate ? `Plate ${vh.licensePlate}` : "",
        vh.vin ? `VIN ${vh.vin}` : "",
        vh.odometer ? `${vh.odometer} mi` : "",
        vh.insurance,
        vh.notes
      ].filter(Boolean).join(" · ");
      maybeAdd(vtitle, vmeta, "vehicles.html", "Vehicles");
      (vh.maintenanceLog || []).forEach(le => {
        if (!le) return;
        const lmeta = [
          le.date,
          le.category,
          le.odometer ? `${le.odometer} mi` : "",
          String(le.cost ?? "").trim() ? `$${le.cost}` : "",
          le.shop,
          le.notes
        ].filter(Boolean).join(" · ");
        maybeAdd(`${vtitle}: ${le.service || "Service"}`, lmeta, "vehicles.html", "Vehicles");
      });
    });

    const shopping = await dbGet("shared/shopping.json", {});
    (shopping.items || []).forEach(si => {
      if (si) {
        const qtyS = si.qty ? ` (${si.qty})` : "";
        maybeAdd(`Shopping: ${si.name || ""}${qtyS}`, `${si.store || "Other"} · ${si.checked ? "Done" : "Open"} · ${si.notes || ""}`, "shopping.html", "Shopping List");
      }
    });
    (shopping.defaults || []).forEach(sd => {
      if (sd) {
        maybeAdd(`Staple: ${sd.name || ""}`, `${sd.store || "Other"} · Quick-add default · ${sd.notes || ""}`, "shopping.html", "Shopping List");
      }
    });

    const foodReviews = await dbGet("shared/food_reviews.json", {});
    (foodReviews.reviews || []).forEach(rev => {
      if (rev) {
        const meal = String(rev.meal || "").trim();
        const src = String(rev.sourceName || "").trim();
        const ratingS = rev.rating !== undefined && rev.rating !== null && rev.rating !== "" ? `${rev.rating}/5` : "";
        const title = src ? `${meal} (${src})` : (meal || "Food Review");
        const snippet = [ratingS, rev.sourceType || "", rev.date || "", rev.description || ""].filter(Boolean).join(" · ");
        maybeAdd(title, snippet, "food-reviews.html", "Food Reviews");
      }
    });

    const allEntries = await dbGetAllEntries();
    Object.keys(allEntries).forEach(k => {
      if (k.startsWith("shared/custom_pages/") && k.endsWith(".json")) {
        const cp = allEntries[k] || {};
        const slug = cp.slug || k.slice("shared/custom_pages/".length, -5);
        maybeAdd(cp.title || slug, cp.summary || "", `goal-page.html?slug=${encodeURIComponent(slug)}`, "Custom Goal");
        (cp.items || []).forEach(it => {
          if (it) maybeAdd(`${cp.title || slug}: ${it.text || it.label || it.option || ""}`, it.notes || "", `goal-page.html?slug=${encodeURIComponent(slug)}`, "Custom Goal");
        });
      }
    });

    if (member) {
      const homeHref = String(member.dashboard || "/personal.html").replace(/^\//, "");
      const st = await dbGet(`${member.dataDir || member.id}/state.json`, {});
      (st.goals || []).forEach(g => {
        if (g) maybeAdd(g.title || "", `[${g.status || ""}] ${g.notes || ""}`, homeHref, "My Goals", "personal");
      });
      (st.upcomingTasks || []).forEach(u => {
        if (u) maybeAdd(`Milestone: ${u.text || ""}`, `${u.category || ""} · ${u.due || ""}`, homeHref, "My Goals", "personal");
      });
    }

    return hits.slice(0, 30);
  }

  /* ---------------- Local API Router ---------------- */
  function jsonResponse(status, payload) {
    return new Response(JSON.stringify(payload), {
      status,
      headers: { "Content-Type": "application/json; charset=utf-8" }
    });
  }

  async function readJsonBody(init) {
    if (!init || init.body === undefined || init.body === null) return {};
    if (typeof init.body === "string") {
      try { return JSON.parse(init.body); } catch { return {}; }
    }
    return {};
  }

  async function handleLocalApi(urlObj, method, init) {
    const path = urlObj.pathname;
    const qs = urlObj.searchParams;
    const hh = await loadHousehold();
    const user = getSessionUser(hh);
    const member = getMember(hh, user);

    /* --- Local-only setup, backup export/import, reset --- */
    if (path === "/api/local/setup" && method === "POST") {
      const body = await readJsonBody(init);
      const newHh = defaultHouseholdFromSetup(body);
      await dbSet("system/household.json", newHh);
      const authCfg = await loadAuthConfig(newHh);
      await dbSet("system/auth_config.json", authCfg);

      const firstGoal = String(body.firstGoal || "").trim();
      for (let i = 0; i < newHh.members.length; i++) {
        const m = newHh.members[i];
        const stKey = `${m.dataDir || m.id}/state.json`;
        if (!(await dbHas(stKey))) {
          await dbSet(stKey, defaultMemberState(i === 0 ? firstGoal : ""));
        }
      }
      if (!(await dbHas("shared/priorities.json"))) {
        const prioGoals = firstGoal
          ? [{
              id: "pg-" + randHex(3),
              title: firstGoal,
              bucket: "active",
              owner: newHh.members[0].displayName,
              why: "Top realistic priority for this month",
              nextAction: "Take one small concrete step this week",
              updatedAt: nowIso()
            }]
          : [];
        await dbSet("shared/priorities.json", {
          version: 1,
          updatedAt: nowIso(),
          maxActive: 3,
          currentContext: String(body.contextNote || "").trim(),
          goals: prioGoals
        });
      }
      if (!(await dbHas("shared/finances.json"))) {
        await dbSet("shared/finances.json", defaultFinances());
      }
      if (newHh.dependents.length && !(await dbHas("shared/child.json"))) {
        await dbSet("shared/child.json", {
          version: 1,
          childName: newHh.dependents[0].displayName,
          carePlans: { food: "", bath: "", diaperChanges: "", sleep: "" },
          dailyRhythm: [],
          monthlyExpectations: [],
          games: [],
          wordAndMilestoneLog: [],
          growthLog: [],
          caregiverNotes: []
        });
      }

      const primary = newHh.members[0];
      localStorage.setItem(SESSION_KEY, primary.id);
      return jsonResponse(200, {
        ok: true,
        user: primary.id,
        displayName: primary.displayName,
        home: primary.dashboard || "/index.html"
      });
    }

    if (path === "/api/local/export" && method === "GET") {
      const files = await dbGetAllEntries();
      return jsonResponse(200, {
        format: "lifeos-local-backup-v1",
        exportedAt: nowIso(),
        files
      });
    }

    if (path === "/api/local/import" && method === "POST") {
      const body = await readJsonBody(init);
      if (!body || body.format !== "lifeos-local-backup-v1" || typeof body.files !== "object" || !body.files) {
        return jsonResponse(400, { error: "Invalid Life OS backup JSON file" });
      }
      await dbClearAll();
      const entries = Object.entries(body.files);
      for (const [k, v] of entries) {
        if (typeof k === "string" && k.length < 160 && !k.includes("..")) {
          await dbSet(k, v);
        }
      }
      const restoredHh = await loadHousehold();
      if (restoredHh && restoredHh.members && restoredHh.members[0]) {
        localStorage.setItem(SESSION_KEY, restoredHh.members[0].id);
      }
      return jsonResponse(200, { ok: true, count: entries.length });
    }

    if (path === "/api/local/import-ai" && method === "POST") {
      const body = await readJsonBody(init);
      if (!body || typeof body !== "object") {
        return jsonResponse(400, { error: "Expected a JSON object from your AI chat" });
      }
      // Accept full backup JSON directly if pasted
      if (body.format === "lifeos-local-backup-v1" && body.files && typeof body.files === "object") {
        await dbClearAll();
        const entries = Object.entries(body.files);
        for (const [k, v] of entries) {
          if (typeof k === "string" && k.length < 160 && !k.includes("..")) {
            await dbSet(k, v);
          }
        }
        const restoredHh = await loadHousehold();
        const primary = restoredHh && restoredHh.members && restoredHh.members[0];
        if (primary) localStorage.setItem(SESSION_KEY, primary.id);
        return jsonResponse(200, { ok: true, user: primary ? primary.id : null, home: primary ? (primary.dashboard || "/index.html") : "/index.html" });
      }

      // Compact AI setup payload (lifeos-local-setup-v1)
      const mode = (body.mode === "household" || String(body.partnerName || "").trim()) ? "household" : "solo";
      const newHh = defaultHouseholdFromSetup({
        mode,
        primaryName: body.primaryName || (hh && hh.members && hh.members[0] && hh.members[0].displayName) || "Me",
        partnerName: body.partnerName || "",
        childName: body.childName || "",
        householdName: body.householdName || ""
      });
      await dbSet("system/household.json", newHh);
      const authCfg = await loadAuthConfig(newHh);
      await dbSet("system/auth_config.json", authCfg);

      const primary = newHh.members[0];
      const stKey = `${primary.dataDir || primary.id}/state.json`;
      const existingSt = await dbGet(stKey, defaultMemberState(""));
      const rawGoals = Array.isArray(body.personalGoals) ? body.personalGoals : [];
      const goals = rawGoals.map(g => {
        if (typeof g === "string") {
          return { id: "g-" + randHex(3), title: g.trim(), lane: "Focus", tier: "Tier 1", status: "In Progress", notes: "", tasks: [] };
        }
        const tasks = Array.isArray(g.tasks)
          ? g.tasks.map(t => typeof t === "string"
              ? { id: "t-" + randHex(3), text: t.trim(), done: false }
              : { id: t.id || ("t-" + randHex(3)), text: String(t.text || "").trim(), done: Boolean(t.done) })
            .filter(t => t.text)
          : [];
        return {
          id: g.id || ("g-" + randHex(3)),
          title: String(g.title || "Goal").trim(),
          lane: String(g.lane || "Focus").trim(),
          tier: String(g.tier || "Tier 1").trim(),
          status: String(g.status || "In Progress").trim(),
          notes: String(g.notes || "").trim(),
          tasks
        };
      }).filter(g => g.title);

      const rawHabits = Array.isArray(body.weeklyHabits) ? body.weeklyHabits : [];
      const weeklyHabits = rawHabits.map(h => typeof h === "string"
        ? { id: "h-" + randHex(3), label: h.trim(), target: 3, done: 0 }
        : { id: h.id || ("h-" + randHex(3)), label: String(h.label || h.name || "").trim(), target: Number(h.target || 3), done: Number(h.done || 0) }
      ).filter(h => h.label);

      const rawUpcoming = Array.isArray(body.upcomingTasks) ? body.upcomingTasks : [];
      const upcomingTasks = rawUpcoming.map(u => typeof u === "string"
        ? { id: "u-" + randHex(3), text: u.trim(), due: "", category: "Focus", done: false }
        : { id: u.id || ("u-" + randHex(3)), text: String(u.text || "").trim(), due: String(u.due || "").trim(), category: String(u.category || "Focus").trim(), done: Boolean(u.done) }
      ).filter(u => u.text);

      await dbSet(stKey, {
        ...existingSt,
        version: 2,
        updatedAt: nowIso(),
        goals: goals.length ? goals : (existingSt.goals || []),
        weeklyHabits: weeklyHabits.length ? weeklyHabits : (existingSt.weeklyHabits || []),
        upcomingTasks: upcomingTasks.length ? upcomingTasks : (existingSt.upcomingTasks || [])
      });

      for (let i = 1; i < newHh.members.length; i++) {
        const m = newHh.members[i];
        const mk = `${m.dataDir || m.id}/state.json`;
        if (!(await dbHas(mk))) await dbSet(mk, defaultMemberState(""));
      }

      const rawPrios = Array.isArray(body.priorities) ? body.priorities : [];
      const prioGoals = rawPrios.map((p, idx) => {
        if (typeof p === "string") {
          return { id: "pg-" + randHex(3), title: p.trim(), bucket: idx < 3 ? "active" : "parked", owner: primary.displayName, why: "", nextAction: "", updatedAt: nowIso() };
        }
        return {
          id: p.id || ("pg-" + randHex(3)),
          title: String(p.title || "").trim(),
          bucket: ["active", "maintenance", "parked", "archived"].includes(p.bucket) ? p.bucket : (idx < 3 ? "active" : "parked"),
          owner: String(p.owner || primary.displayName).trim(),
          why: String(p.why || "").trim(),
          nextAction: String(p.nextAction || "").trim(),
          updatedAt: nowIso()
        };
      }).filter(p => p.title);

      const existingPrios = await dbGet("shared/priorities.json", { version: 1, maxActive: 3, currentContext: "", goals: [] });
      await dbSet("shared/priorities.json", {
        version: 1,
        updatedAt: nowIso(),
        maxActive: Number(body.maxActive || existingPrios.maxActive || 3),
        currentContext: String(body.currentContext || body.contextNote || existingPrios.currentContext || "").trim(),
        goals: prioGoals.length ? prioGoals : (existingPrios.goals || [])
      });

      if (Array.isArray(body.groceries) && body.groceries.length) {
        const meals = await dbGet("shared/meals.json", { version: 1, days: [], recipes: [], groceryList: [] });
        const added = body.groceries.map(g => typeof g === "string"
          ? { id: "gr-" + randHex(3), item: g.trim(), store: "Grocery", checked: false }
          : { id: g.id || ("gr-" + randHex(3)), item: String(g.item || g.name || "").trim(), store: String(g.store || "Grocery").trim(), checked: Boolean(g.checked) }
        ).filter(g => g.item);
        meals.groceryList = [...added, ...(meals.groceryList || [])];
        meals.updatedAt = nowIso();
        await dbSet("shared/meals.json", meals);
      }

      if (!(await dbHas("shared/finances.json"))) {
        await dbSet("shared/finances.json", defaultFinances());
      }
      if (newHh.dependents.length && !(await dbHas("shared/child.json"))) {
        await dbSet("shared/child.json", {
          version: 1,
          childName: newHh.dependents[0].displayName,
          carePlans: { food: "", bath: "", diaperChanges: "", sleep: "" },
          dailyRhythm: [],
          monthlyExpectations: [],
          games: [],
          wordAndMilestoneLog: [],
          growthLog: [],
          caregiverNotes: []
        });
      }

      localStorage.setItem(SESSION_KEY, primary.id);
      return jsonResponse(200, {
        ok: true,
        user: primary.id,
        displayName: primary.displayName,
        home: primary.dashboard || "/index.html"
      });
    }

    if (path === "/api/local/reset" && method === "POST") {
      await dbClearAll();
      return jsonResponse(200, { ok: true });
    }

    /* --- Household & Auth --- */
    if (path === "/api/household" && method === "GET") {
      return jsonResponse(200, buildPublicHousehold(hh, profile));
    }

    if (path === "/api/auth/profiles" && method === "GET") {
      if (!hh) {
        return jsonResponse(200, { householdName: "Life OS", profiles: [], localMode: true, initialized: false });
      }
      const authCfg = await loadAuthConfig(hh);
      const ordered = (hh.members || []).map(m => m.id);
      const wb = hh.shared && hh.shared.wallboard;
      if (wb && wb.enabled && !ordered.includes(wb.id || "family")) {
        ordered.push(wb.id || "family");
      }
      const profiles = ordered.filter(id => authCfg.profiles[id]).map(id => {
        const info = authCfg.profiles[id];
        return {
          id,
          displayName: info.displayName || id,
          home: info.home || "/family.html",
          accent: info.accent || "accent",
          role: info.role || "adult",
          hasPin: Boolean(String(info.pin || "").trim())
        };
      });
      return jsonResponse(200, {
        householdName: hh.householdName || "Family Life OS",
        profiles,
        localMode: true,
        initialized: true
      });
    }

    if (path === "/api/auth/me" && method === "GET") {
      if (!hh || !user) {
        return jsonResponse(200, { authenticated: false, user: null, localMode: true, initialized: Boolean(hh) });
      }
      const authCfg = await loadAuthConfig(hh);
      const info = authCfg.profiles[user] || {};
      return jsonResponse(200, {
        authenticated: true,
        localMode: true,
        user,
        displayName: info.displayName || user,
        home: info.home || "/family.html",
        accent: info.accent || "accent",
        role: info.role || "adult",
        pages: member ? getMemberPages(member) : [],
        nav: member ? (member.nav || []) : [],
        hasPin: Boolean(String(info.pin || "").trim())
      });
    }

    if (path === "/api/auth/login" && method === "POST") {
      if (!hh) return jsonResponse(400, { error: "Run Quick Setup first" });
      const body = await readJsonBody(init);
      const pid = String(body.profile || "").trim().toLowerCase();
      const pinIn = String(body.pin || "").trim();
      const authCfg = await loadAuthConfig(hh);
      const info = authCfg.profiles[pid];
      if (!info) return jsonResponse(400, { error: "Unknown profile" });
      const expected = String(info.pin || "").trim();
      if (expected && pinIn !== expected) return jsonResponse(403, { error: "Incorrect PIN" });
      localStorage.setItem(SESSION_KEY, pid);
      return jsonResponse(200, {
        ok: true,
        user: pid,
        displayName: info.displayName || pid,
        home: info.home || "/family.html"
      });
    }

    if (path === "/api/auth/logout" && method === "POST") {
      localStorage.removeItem(SESSION_KEY);
      try { sessionStorage.removeItem("lifeos_admin_unlocked"); } catch {}
      return jsonResponse(200, { ok: true });
    }

    if (path === "/api/admin/status" && method === "GET") {
      if (!user) return jsonResponse(401, { error: "Not signed in" });
      const authCfg = await loadAuthConfig(hh);
      const pin = String((authCfg.admin && authCfg.admin.pin) || "").trim();
      const hasPin = Boolean(pin);
      let unlocked = !hasPin;
      if (hasPin) {
        try { unlocked = sessionStorage.getItem("lifeos_admin_unlocked") === `${user}:${pin}`; } catch {}
      }
      return jsonResponse(200, { ok: true, user, isMember: Boolean(member), hasPin, unlocked });
    }

    if (path === "/api/admin/prompt-context" && method === "GET") {
      if (!user || !hh) return jsonResponse(401, { error: "Not signed in" });
      const authCfg = await loadAuthConfig(hh);
      const pin = String((authCfg.admin && authCfg.admin.pin) || "").trim();
      if (pin) {
        let ok = false;
        try { ok = sessionStorage.getItem("lifeos_admin_unlocked") === `${user}:${pin}`; } catch {}
        if (!ok) return jsonResponse(403, { error: "Admin PIN required", adminLocked: true });
      }
      const members = (hh.members || []).map((m) => ({
        id: m.id,
        displayName: m.displayName || m.id,
        accent: m.accent || "accent",
        role: m.role || "adult",
        isCurrentUser: m.id === user,
        accessible: m.id === user,
        workspacePath: `profiles/${m.id}/GEMINI.md`,
        briefCommand: `python3 scripts/lifeos_cli.py brief --profile ${m.id} --mark-seen`,
        files: []
      }));
      return jsonResponse(200, {
        ok: true,
        offline: true,
        currentUser: user,
        note: "Core AI prompt files (GEMINI.md, profiles/*/GEMINI.md, coach_rules.md) live on the host filesystem and require the local server.",
        shared: { id: "family", displayName: "Core & Family (Shared)", files: [] },
        members
      });
    }

    if (path === "/api/admin/prompt-context" && method === "POST") {
      return jsonResponse(501, { error: "Editing AI prompt files requires the local server (server.py)." });
    }

    if (path === "/api/admin/unlock" && method === "POST") {
      if (!user) return jsonResponse(401, { error: "Not signed in" });
      const body = await readJsonBody(init);
      const pinIn = String(body.pin || "").trim();
      const authCfg = await loadAuthConfig(hh);
      const pin = String((authCfg.admin && authCfg.admin.pin) || "").trim();
      if (!pin) return jsonResponse(200, { ok: true, hasPin: false, unlocked: true });
      if (pinIn !== pin) return jsonResponse(403, { error: "Incorrect Admin PIN" });
      try { sessionStorage.setItem("lifeos_admin_unlocked", `${user}:${pin}`); } catch {}
      return jsonResponse(200, { ok: true, hasPin: true, unlocked: true });
    }

    if (path === "/api/admin/lock" && method === "POST") {
      if (!user) return jsonResponse(401, { error: "Not signed in" });
      try { sessionStorage.removeItem("lifeos_admin_unlocked"); } catch {}
      return jsonResponse(200, { ok: true, unlocked: false });
    }

    if (path === "/api/admin/pin" && method === "POST") {
      if (!user) return jsonResponse(401, { error: "Not signed in" });
      const body = await readJsonBody(init);
      const curPin = String(body.currentPin || "").trim();
      const newPin = String(body.newPin || "").trim();
      const authCfg = await loadAuthConfig(hh);
      const existing = String((authCfg.admin && authCfg.admin.pin) || "").trim();
      if (existing && curPin !== existing) return jsonResponse(403, { error: "Current Admin PIN does not match" });
      if (newPin && (newPin.length < 4 || newPin.length > 16)) {
        return jsonResponse(400, { error: "Admin PIN must be 4–16 characters (or blank to disable)" });
      }
      authCfg.admin = { pin: newPin };
      await dbSet("system/auth_config.json", authCfg);
      try {
        if (newPin) sessionStorage.setItem("lifeos_admin_unlocked", `${user}:${newPin}`);
        else sessionStorage.removeItem("lifeos_admin_unlocked");
      } catch {}
      return jsonResponse(200, { ok: true, hasPin: Boolean(newPin), unlocked: true });
    }

    if (path === "/api/admin/household" && method === "POST") {
      if (!user || !hh) return jsonResponse(401, { error: "Not signed in" });
      const authCfg = await loadAuthConfig(hh);
      const pin = String((authCfg.admin && authCfg.admin.pin) || "").trim();
      if (pin) {
        let ok = false;
        try { ok = sessionStorage.getItem("lifeos_admin_unlocked") === `${user}:${pin}`; } catch {}
        if (!ok) return jsonResponse(403, { error: "Admin PIN required", adminLocked: true });
      }
      const body = await readJsonBody(init);
      const changes = [];
      if ("householdName" in body) {
        const nm = String(body.householdName || "").trim();
        if (!nm || nm.length > 80) return jsonResponse(400, { error: "Household name must be 1–80 characters" });
        if (nm !== hh.householdName) { changes.push(`Household name: ${hh.householdName || ""} → ${nm}`); hh.householdName = nm; }
      }
      if ("timezone" in body) {
        const tz = String(body.timezone || "").trim();
        if (!tz || tz.length > 64) return jsonResponse(400, { error: "Timezone must be 1–64 characters" });
        if (tz !== hh.timezone) { changes.push(`Timezone: ${hh.timezone || ""} → ${tz}`); hh.timezone = tz; }
      }
      if (body.wallboard && typeof body.wallboard === "object") {
        hh.shared = hh.shared || {};
        hh.shared.wallboard = hh.shared.wallboard || { enabled: true, id: "family", displayName: "Family Wallboard", home: "/family.html" };
        if ("displayName" in body.wallboard) {
          const wn = String(body.wallboard.displayName || "").trim();
          if (wn && wn.length <= 60 && wn !== hh.shared.wallboard.displayName) {
            changes.push(`Wallboard name: ${hh.shared.wallboard.displayName || ""} → ${wn}`);
            hh.shared.wallboard.displayName = wn;
          }
        }
        if ("enabled" in body.wallboard) {
          const we = Boolean(body.wallboard.enabled);
          if (we !== Boolean(hh.shared.wallboard.enabled !== false)) {
            changes.push(`Wallboard enabled: ${Boolean(hh.shared.wallboard.enabled !== false)} → ${we}`);
            hh.shared.wallboard.enabled = we;
          }
        }
      }
      if (Array.isArray(body.members)) {
        const validAccents = new Set(["accent", "purple", "green", "yellow", "red"]);
        body.members.forEach(mi => {
          const target = (hh.members || []).find(m => m && m.id === mi.id);
          if (!target) return;
          if ("displayName" in mi) {
            const dn = String(mi.displayName || "").trim();
            if (dn && dn.length <= 60 && dn !== target.displayName) {
              changes.push(`Member ${target.id} name: ${target.displayName || ""} → ${dn}`);
              target.displayName = dn;
            }
          }
          if ("accent" in mi && validAccents.has(mi.accent) && mi.accent !== target.accent) {
            changes.push(`Member ${target.id} accent: ${target.accent || ""} → ${mi.accent}`);
            target.accent = mi.accent;
          }
        });
      }
      if (Array.isArray(body.dependents)) {
        body.dependents.forEach(di => {
          const target = (hh.dependents || []).find(d => d && d.id === di.id);
          if (!target) return;
          if ("displayName" in di) {
            const dn = String(di.displayName || "").trim();
            if (dn && dn.length <= 60 && dn !== target.displayName) {
              changes.push(`Dependent ${target.id} name: ${target.displayName || ""} → ${dn}`);
              target.displayName = dn;
            }
          }
        });
      }
      if (body.ui && typeof body.ui === "object") {
        if ("maxNavCategories" in body.ui) {
          const mc = Number(body.ui.maxNavCategories);
          if (Number.isInteger(mc) && mc >= 0 && mc <= 20) {
            hh.ui = hh.ui || {};
            if (mc !== hh.ui.maxNavCategories) {
              changes.push(`Max visible nav tabs: ${hh.ui.maxNavCategories ?? 6} → ${mc}`);
              hh.ui.maxNavCategories = mc;
            }
          }
        }
        if ("colorfulTheme" in body.ui) {
          const ct = body.ui.colorfulTheme;
          if (!ct || typeof ct !== "object") {
            return jsonResponse(400, { error: "colorfulTheme must be an object with primary and secondary hex colors" });
          }
          const rawP = String(ct.primary || "").trim();
          const rawS = String(ct.secondary || "").trim();
          if (!HEX_COLOR_RE.test(rawP) || !HEX_COLOR_RE.test(rawS)) {
            return jsonResponse(400, { error: "Colorful theme colors must be valid 6-digit hex values (e.g. #6366f1)" });
          }
          hh.ui = hh.ui || {};
          const oldCt = sanitizeColorfulTheme(hh.ui.colorfulTheme);
          const newCt = { primary: rawP.toLowerCase(), secondary: rawS.toLowerCase() };
          if (newCt.primary !== oldCt.primary) changes.push(`Colorful theme primary: ${oldCt.primary} → ${newCt.primary}`);
          if (newCt.secondary !== oldCt.secondary) changes.push(`Colorful theme secondary: ${oldCt.secondary} → ${newCt.secondary}`);
          hh.ui.colorfulTheme = newCt;
        }
      }
      if (Array.isArray(body.modules)) {
        const mods = (hh.shared && hh.shared.modules) || [];
        body.modules.forEach(mi => {
          const target = mods.find(m => m && m.id === mi.id);
          if (!target) return;
          if ("label" in mi) {
            const lbl = String(mi.label || "").trim();
            if (lbl && lbl.length <= 60 && lbl !== target.label) {
              changes.push(`Module ${target.id} label: ${target.label || ""} → ${lbl}`);
              target.label = lbl;
            }
          }
          if ("status" in mi && (mi.status === "active" || mi.status === "archived")) {
            if (!["family", "history", "priorities"].includes(target.id) || mi.status === "active") {
              if (mi.status !== (target.status || "active")) {
                changes.push(`Module ${target.id} status: ${target.status || "active"} → ${mi.status}`);
                target.status = mi.status;
                if (mi.status === "archived") target.archivedAt = nowIso();
                else delete target.archivedAt;
              }
            }
          }
        });
      }
      await dbSet("system/household.json", hh);
      return jsonResponse(200, { ok: true, changes, household: buildPublicHousehold(hh, user) });
    }

    if (path === "/api/admin/reset" && method === "POST") {
      if (!user || !hh) return jsonResponse(401, { error: "Not signed in" });
      const authCfg = await loadAuthConfig(hh);
      const pin = String((authCfg.admin && authCfg.admin.pin) || "").trim();
      if (pin) {
        let ok = false;
        try { ok = sessionStorage.getItem("lifeos_admin_unlocked") === `${user}:${pin}`; } catch {}
        if (!ok) return jsonResponse(403, { error: "Admin PIN required", adminLocked: true });
      }
      const body = await readJsonBody(init);
      const scope = String(body.scope || "").trim().toLowerCase();
      if (scope === "ui") {
        hh.ui = { maxNavCategories: 6 };
        await dbSet("system/household.json", hh);
        return jsonResponse(200, { ok: true, scope: "ui", summary: "Reset navigation & UI preferences to defaults", household: buildPublicHousehold(hh, user) });
      }
      if (scope === "modules") {
        ((hh.shared && hh.shared.modules) || []).forEach(m => {
          if (m) { m.enabled = true; m.status = "active"; delete m.archivedAt; }
        });
        await dbSet("system/household.json", hh);
        return jsonResponse(200, { ok: true, scope: "modules", summary: "Restored all shared modules to active defaults", household: buildPublicHousehold(hh, user) });
      }
      if (scope === "personal") {
        if (!member) return jsonResponse(400, { error: "Switch to a personal member profile to reset personal dashboard defaults" });
        const key = `${member.dataDir || member.id}/state.json`;
        await dbSet(key, {
          version: 2,
          owner: member.displayName || member.id,
          updatedAt: nowIso(),
          theme: "dark",
          metrics: { weightStart: 180, weightCurrent: 180, weightGoal: 170, capLabel: "Annual Habit Cap", capUnit: "unit", capYear: new Date().getFullYear(), capCount: 0, capMax: 12, capPaceDays: 30, capLastLogged: null, capTargetFinish: null },
          weeklyHabits: [],
          weeklySchedule: [],
          upcomingTasks: [],
          goals: []
        });
        return jsonResponse(200, { ok: true, scope: "personal", summary: "Reset personal dashboard state to defaults" });
      }
      return jsonResponse(400, { error: "Unknown reset scope" });
    }

    if (path === "/api/auth/pin" && method === "POST") {
      if (!user) return jsonResponse(401, { error: "Not signed in" });
      const body = await readJsonBody(init);
      const curPin = String(body.currentPin || "").trim();
      const newPin = String(body.newPin || "").trim();
      const authCfg = await loadAuthConfig(hh);
      const info = authCfg.profiles[user] || {};
      const existing = String(info.pin || "").trim();
      if (existing && curPin !== existing) return jsonResponse(403, { error: "Current PIN does not match" });
      if (newPin && (newPin.length < 4 || newPin.length > 16)) {
        return jsonResponse(400, { error: "PIN must be 4–16 characters (or blank to disable)" });
      }
      authCfg.profiles[user].pin = newPin;
      await dbSet("system/auth_config.json", authCfg);
      return jsonResponse(200, { ok: true, hasPin: Boolean(newPin) });
    }

    // All remaining endpoints require an active local session
    if (!hh || !user) {
      return jsonResponse(401, { error: "Authentication required" });
    }

    /* --- Activity & Recaps --- */
    if (path === "/api/activity" && method === "GET") {
      const act = await dbGet("shared/activity.json", { version: 1, lastSeen: {}, entries: [] });
      const entries = act.entries || [];
      const lastSeen = String((act.lastSeen || {})[user] || "");
      const unread = member
        ? entries.filter(e => e.actor !== user && (!lastSeen || String(e.timestamp || "") > lastSeen))
        : [];
      return jsonResponse(200, {
        currentUser: user,
        lastSeen,
        unreadCount: unread.length,
        unread: unread.slice(0, 25),
        recent: entries.slice(0, 30)
      });
    }

    if (path === "/api/activity/seen" && method === "POST") {
      const act = await dbGet("shared/activity.json", { version: 1, lastSeen: {}, entries: [] });
      const ts = nowIsoMs();
      act.lastSeen = act.lastSeen || {};
      act.lastSeen[user] = ts;
      act.updatedAt = ts;
      await dbSet("shared/activity.json", act);
      return jsonResponse(200, { ok: true, lastSeen: ts });
    }

    if (path === "/api/activity/log" && method === "POST") {
      const body = await readJsonBody(init);
      const summary = String(body.summary || "").trim();
      if (!summary) return jsonResponse(400, { error: "Missing summary" });
      const entry = await appendActivity(hh, user, body.source || "web", body.area || "family", body.page || "/family.html", summary, body.details || []);
      return jsonResponse(200, { ok: true, entry });
    }

    /* --- Member Private Endpoints --- */
    if (path === "/api/member/state") {
      if (!member) return jsonResponse(403, { error: "Member profile required" });
      const key = `${member.dataDir || member.id}/state.json`;
      if (method === "GET") {
        const st = await dbGet(key, defaultMemberState(""));
        return jsonResponse(200, st);
      }
      if (method === "POST") {
        const data = await readJsonBody(init);
        if (!data || !Array.isArray(data.goals)) return jsonResponse(400, { error: "Invalid state payload" });
        const old = await dbGet(key, { goals: [] });
        data.updatedAt = nowIso();
        await dbSet(key, data);

        // Log concise goal status/count changes into private member history
        const oldMap = {};
        (old.goals || []).forEach(g => { if (g && g.id) oldMap[g.id] = g; });
        const audit = [];
        (data.goals || []).forEach(g => {
          if (!g || !g.id) return;
          const prev = oldMap[g.id];
          if (!prev) {
            audit.push({
              scope: "personal",
              area: "goals",
              category: g.lane || "Goals",
              subjectId: String(g.id),
              subjectTitle: g.title || "Untitled Goal",
              actor: user,
              source: "web",
              summary: `Added personal goal: ${g.title || "Untitled Goal"}`,
              details: [`Status: ${g.status || "—"}`]
            });
          } else if (prev.status !== g.status) {
            audit.push({
              scope: "personal",
              area: "goals",
              category: g.lane || "Goals",
              subjectId: String(g.id),
              subjectTitle: g.title || "Untitled Goal",
              actor: user,
              source: "web",
              summary: `Updated "${g.title || "Goal"}" status: ${prev.status || "—"} → ${g.status || "—"}`,
              details: []
            });
          }
        });
        if (audit.length) {
          await appendHistory(`${member.dataDir || member.id}/history.json`, audit);
        }
        return jsonResponse(200, { ok: true, updatedAt: data.updatedAt });
      }
    }

    if (path === "/api/member/housing") {
      if (!member) return jsonResponse(403, { error: "Member profile required" });
      const key = `${member.dataDir || member.id}/housing.json`;
      if (method === "GET") return jsonResponse(200, await dbGet(key, {}));
      if (method === "POST") {
        const data = await readJsonBody(init);
        data.updatedAt = nowIso();
        await dbSet(key, data);
        return jsonResponse(200, { ok: true, updatedAt: data.updatedAt });
      }
    }

    if (path === "/api/member/care-log") {
      if (!member) return jsonResponse(403, { error: "Member profile required" });
      const key = `${member.dataDir || member.id}/${member.careLogFile || "care_log.json"}`;
      if (method === "GET") return jsonResponse(200, await dbGet(key, { version: 1, entries: [] }));
      if (method === "POST") {
        const data = await readJsonBody(init);
        if (!Array.isArray(data.entries)) return jsonResponse(400, { error: "Invalid care-log payload" });
        data.updatedAt = nowIso();
        await dbSet(key, data);
        return jsonResponse(200, { ok: true, updatedAt: data.updatedAt });
      }
    }

    if (path === "/api/member/romance") {
      if (!member) return jsonResponse(403, { error: "Member profile required" });
      const key = `${member.dataDir || member.id}/romance.json`;
      const defRom = {
        version: 1,
        updatedAt: null,
        partnerProfile: { notes: "", loveSignals: [], frictionBlockers: [] },
        ideas: [],
        plans: []
      };
      if (method === "GET") return jsonResponse(200, await dbGet(key, defRom));
      if (method === "POST") {
        const data = await readJsonBody(init);
        if (!Array.isArray(data.ideas) || !Array.isArray(data.plans)) return jsonResponse(400, { error: "Invalid romance payload" });
        data.updatedAt = nowIso();
        await dbSet(key, data);
        return jsonResponse(200, { ok: true, updatedAt: data.updatedAt });
      }
    }

    if (path === "/api/member/diary") {
      if (!member) return jsonResponse(403, { error: "Member profile required" });
      const key = `${member.dataDir || member.id}/diary.json`;
      if (method === "GET") return jsonResponse(200, await dbGet(key, { version: 1, updatedAt: null, entries: [] }));
      if (method === "POST") {
        const data = await readJsonBody(init);
        if (!Array.isArray(data.entries)) return jsonResponse(400, { error: "Invalid diary payload" });
        data.updatedAt = nowIso();
        await dbSet(key, data);
        return jsonResponse(200, { ok: true, updatedAt: data.updatedAt });
      }
    }

    if (path === "/api/member/steam" && method === "GET") {
      return jsonResponse(200, { configured: false, games: [], message: "Steam sync requires a local Python server." });
    }

    if (path === "/api/member/playnite" && method === "GET") {
      if (!member) return jsonResponse(403, { error: "Member profile required" });
      const key = `${member.dataDir || member.id}/playnite_games.json`;
      return jsonResponse(200, await dbGet(key, { updatedAt: null, games: [] }));
    }

    /* --- Shared Household Endpoints --- */
    const sharedRoutes = {
      "/api/shared/child": {
        key: "shared/child.json",
        area: "child",
        page: "/child.html",
        def: () => ({
          version: 1,
          childName: ((hh.dependents || [])[0] && hh.dependents[0].displayName) || "Child",
          profile: {},
          facts: [],
          growthLog: [],
          upcomingMilestones: [],
          carePlans: { food: "", bath: "", diaperChanges: "", sleep: "" },
          dailyRhythm: [],
          monthlyExpectations: [],
          games: [],
          wordAndMilestoneLog: [],
          caregiverNotes: []
        })
      },
      "/api/shared/meals": {
        key: "shared/meals.json",
        area: "meals",
        page: "/meals.html",
        def: () => ({ version: 1, days: [], recipes: [], groceryList: [] })
      },
      "/api/shared/sync": {
        key: "shared/sync.json",
        area: "sync",
        page: "/sync.html",
        def: () => ({ version: 1, cadence: "", nextAgenda: [], activeAgreements: [] })
      },
      "/api/shared/conflicts": {
        key: "shared/conflicts.json",
        area: "conflicts",
        page: "/conflicts.html",
        def: () => ({
          version: 1,
          updatedAt: null,
          partners: (hh.members || []).slice(0, 2).map(m => m.displayName || m.id),
          guide: "",
          conflicts: []
        })
      },
      "/api/shared/priorities": {
        key: "shared/priorities.json",
        area: "priorities",
        page: "/priorities.html",
        def: () => ({ version: 1, updatedAt: null, maxActive: 3, currentContext: "", goals: [] })
      },
      "/api/shared/finances": {
        key: "shared/finances.json",
        area: "finances",
        page: "/finances.html",
        def: defaultFinances
      },
      "/api/shared/house": {
        key: "shared/house.json",
        area: "house",
        page: "/house.html",
        def: () => ({ version: 1, updatedAt: null, basics: {}, systems: [], contacts: [], notes: "" })
      },
      "/api/shared/maintenance": {
        key: "shared/maintenance.json",
        area: "maintenance",
        page: "/maintenance.html",
        def: () => ({ version: 1, updatedAt: null, notes: "", tasks: [] })
      },
      "/api/shared/storage": {
        key: "shared/storage.json",
        area: "storage",
        page: "/storage.html",
        def: () => ({ version: 1, updatedAt: null, notes: "", locations: [], items: [] })
      },
      "/api/shared/pets": {
        key: "shared/pets.json",
        area: "pets",
        page: "/pets.html",
        def: () => ({ version: 1, updatedAt: null, notes: "", pets: [] })
      },
      "/api/shared/vehicles": {
        key: "shared/vehicles.json",
        area: "vehicles",
        page: "/vehicles.html",
        def: () => ({ version: 1, updatedAt: null, notes: "", vehicles: [] })
      },
      "/api/shared/tech-notes": {
        key: "shared/tech_notes.json",
        area: "tech-notes",
        page: "/tech-notes.html",
        def: () => ({ version: 1, updatedAt: null, notes: "", entries: [] })
      },
      "/api/shared/shopping": {
        key: "shared/shopping.json",
        area: "shopping",
        page: "/shopping.html",
        def: () => ({
          version: 1,
          updatedAt: null,
          stores: ["Grocery", "Warehouse Club", "Target", "Pharmacy", "Hardware", "Other"],
          defaults: [
            { id: "def-milk", name: "Milk", store: "Grocery", qty: "", notes: "" },
            { id: "def-eggs", name: "Eggs", store: "Grocery", qty: "", notes: "" },
            { id: "def-bread", name: "Bread", store: "Grocery", qty: "", notes: "" },
            { id: "def-bananas", name: "Bananas", store: "Grocery", qty: "", notes: "" },
            { id: "def-spinach", name: "Spinach / Greens", store: "Grocery", qty: "", notes: "" },
            { id: "def-chicken", name: "Chicken", store: "Grocery", qty: "", notes: "" },
            { id: "def-paper-towels", name: "Paper Towels", store: "Warehouse Club", qty: "", notes: "" },
            { id: "def-toilet-paper", name: "Toilet Paper", store: "Warehouse Club", qty: "", notes: "" },
            { id: "def-trash-bags", name: "Trash Bags", store: "Warehouse Club", qty: "", notes: "" },
            { id: "def-dish-soap", name: "Dish Soap", store: "Warehouse Club", qty: "", notes: "" },
            { id: "def-laundry", name: "Laundry Detergent", store: "Warehouse Club", qty: "", notes: "" },
            { id: "def-hand-soap", name: "Hand Soap", store: "Target", qty: "", notes: "" },
            { id: "def-storage-bags", name: "Food Storage Bags", store: "Target", qty: "", notes: "" },
            { id: "def-toothpaste", name: "Toothpaste", store: "Pharmacy", qty: "", notes: "" },
            { id: "def-batteries", name: "AA / AAA Batteries", store: "Hardware", qty: "", notes: "" }
          ],
          items: []
        })
      },
      "/api/shared/food-reviews": {
        key: "shared/food_reviews.json",
        area: "food-reviews",
        page: "/food-reviews.html",
        def: () => ({ version: 1, updatedAt: null, reviews: [] })
      },
      "/api/shared/contacts": {
        key: "shared/contacts.json",
        area: "contacts",
        page: "/contacts.html",
        def: () => ({ version: 1, updatedAt: null, contacts: [] })
      },
      "/api/shared/family-tree": {
        key: "shared/family_tree.json",
        area: "family-tree",
        page: "/family-tree.html",
        def: () => ({ version: 1, updatedAt: null, people: [] })
      },
      "/api/shared/media": {
        key: "shared/media.json",
        area: "media",
        page: "/media.html",
        def: () => ({ version: 1, updatedAt: null, items: [] })
      },
      "/api/shared/references": {
        key: "shared/references.json",
        area: "references",
        page: "/references.html",
        def: defaultReferences
      },
      "/api/shared/diary": {
        key: "shared/diary.json",
        area: "diary",
        page: "/diary.html",
        def: () => ({ version: 1, updatedAt: null, entries: [] })
      },
      "/api/shared/exercises": {
        key: "shared/exercises.json",
        area: "exercises",
        page: "/exercises.html",
        def: defaultExercises
      },
      "/api/shared/mental-health": {
        key: "shared/mental_health.json",
        area: "mental-health",
        page: "/mental-health.html",
        def: () => ({ version: 1, updatedAt: null, entries: [] })
      },
      "/api/shared/intimacy": {
        key: "shared/intimacy.json",
        area: "intimacy",
        page: "/intimacy.html",
        def: () => ({
          version: 1,
          updatedAt: null,
          starterSeeded: false,
          goals: { targetCount: 2, period: "week", checkInNotes: "", preferences: "", updatedAt: null },
          entries: [],
          ideas: []
        })
      }
    };

    if (sharedRoutes[path]) {
      const cfg = sharedRoutes[path];
      if (method === "GET") {
        return jsonResponse(200, await dbGet(cfg.key, cfg.def()));
      }
      if (method === "POST") {
        const data = await readJsonBody(init);
        data.updatedAt = nowIso();
        await dbSet(cfg.key, data);
        const label = cfg.area.charAt(0).toUpperCase() + cfg.area.slice(1);
        const summary = `Updated ${label}`;
        await appendActivity(hh, user, "web", cfg.area, cfg.page, summary, []);
        await appendHistory("shared/history.json", [{
          scope: "shared",
          area: cfg.area,
          category: label,
          subjectId: `shared-${cfg.area}`,
          subjectTitle: `Shared — ${label}`,
          actor: user,
          source: "web",
          summary,
          details: []
        }]);
        return jsonResponse(200, { ok: true, updatedAt: data.updatedAt });
      }
    }

    /* --- Sync Digest --- */
    if (path === "/api/shared/sync-digest" && method === "GET") {
      const days = Math.max(1, Math.min(30, parseInt(qs.get("days") || "7", 10) || 7));
      const cutoff = new Date(Date.now() - days * 86400000).toISOString();
      const hist = ((await dbGet("shared/history.json", { entries: [] })).entries || []).filter(e => String(e.timestamp || "") >= cutoff);
      const meals = await dbGet("shared/meals.json", {});
      const openGroceries = (meals.groceryList || []).filter(g => g && !g.checked);
      const prios = await dbGet("shared/priorities.json", {});
      const activePrios = (prios.goals || []).filter(g => g && g.bucket === "active");
      const conflicts = (await dbGet("shared/conflicts.json", {})).conflicts || [];
      const needsDisc = conflicts.filter(c => c && (c.status === "Needs Discussion" || c.status === "Experimenting"));
      const childEvents = hist.filter(e => e.area === "child");
      const suggested = [];
      if (activePrios.length) {
        suggested.push(`Check realistic progress on active priorities (${activePrios.length}/${prios.maxActive || 3}): ${activePrios.slice(0, 2).map(g => trunc(g.title, 36)).join(", ")}`);
      }
      if (openGroceries.length) {
        suggested.push(`Confirm next week's meals + ${openGroceries.length} open groceries`);
      }
      if (needsDisc.length) {
        suggested.push(`Review open topic: ${trunc(needsDisc[0].title, 60)}`);
      }
      return jsonResponse(200, {
        generatedAt: nowIso(),
        windowDays: days,
        since: cutoff.slice(0, 10),
        counts: {
          recentEvents: hist.length,
          childEvents: childEvents.length,
          openGroceries: openGroceries.length,
          activePriorities: activePrios.length,
          maxActive: prios.maxActive || 3,
          conflictsNeedsDiscussion: needsDisc.length
        },
        activePriorities: activePrios.map(g => ({ title: g.title, nextAction: g.nextAction || "" })),
        recentHighlights: hist.slice(0, 10).map(e => ({ timestamp: e.timestamp, area: e.area, category: e.category, summary: e.summary })),
        suggestedBullets: suggested
      });
    }

    /* --- Search --- */
    if (path === "/api/search" && method === "GET") {
      const q = qs.get("q") || "";
      const hits = await runSearch(hh, user, member, q);
      return jsonResponse(200, { query: q, count: hits.length, results: hits });
    }

    /* --- Household UI Preferences --- */
    if (path === "/api/household/ui" && method === "POST") {
      if (!profile) return jsonResponse(403, { error: "Sign in required" });
      const body = await readJsonBody(init);
      if (!("maxNavCategories" in body) && !("navOrder" in body) && !("navLabels" in body) && !("aiConsentPage" in body) && !("colorfulTheme" in body) && !("themes" in body)) {
        return jsonResponse(400, { error: "Provide maxNavCategories, navOrder, navLabels, aiConsentPage, colorfulTheme, and/or themes" });
      }
      hh.ui = hh.ui && typeof hh.ui === "object" ? hh.ui : {};
      if ("maxNavCategories" in body) {
        const maxCats = Number(body.maxNavCategories);
        if (!Number.isInteger(maxCats) || maxCats < 0 || maxCats > 20) {
          return jsonResponse(400, { error: "maxNavCategories must be an integer between 0 (all) and 20" });
        }
        hh.ui.maxNavCategories = maxCats;
      }
      hh.ui.navOrderByProfile = hh.ui.navOrderByProfile && typeof hh.ui.navOrderByProfile === "object" ? hh.ui.navOrderByProfile : {};
      if ("navOrder" in body) {
        const rawOrder = body.navOrder;
        if (rawOrder === null || (Array.isArray(rawOrder) && rawOrder.length === 0)) {
          delete hh.ui.navOrderByProfile[profile];
        } else if (Array.isArray(rawOrder) && rawOrder.length <= 50) {
          const seen = new Set();
          const cleaned = [];
          rawOrder.forEach(x => {
            const s = String(x || "").trim();
            if (s && s.length <= 200 && !seen.has(s)) {
              seen.add(s);
              cleaned.push(s);
            }
          });
          if (cleaned.length) hh.ui.navOrderByProfile[profile] = cleaned;
          else delete hh.ui.navOrderByProfile[profile];
        } else {
          return jsonResponse(400, { error: "navOrder must be an array of page paths" });
        }
      }
      hh.ui.navLabelsByProfile = hh.ui.navLabelsByProfile && typeof hh.ui.navLabelsByProfile === "object" ? hh.ui.navLabelsByProfile : {};
      if ("navLabels" in body) {
        const rawLabels = body.navLabels;
        if (rawLabels === null || (typeof rawLabels === "object" && !Array.isArray(rawLabels) && Object.keys(rawLabels).length === 0)) {
          delete hh.ui.navLabelsByProfile[profile];
        } else if (rawLabels && typeof rawLabels === "object" && !Array.isArray(rawLabels) && Object.keys(rawLabels).length <= 50) {
          const cleanedLabels = {};
          Object.entries(rawLabels).forEach(([k, v]) => {
            const ks = String(k || "").trim();
            const vs = String(v || "").trim();
            if (ks && ks.length <= 200 && vs && vs.length <= 60) {
              cleanedLabels[ks] = vs;
            }
          });
          if (Object.keys(cleanedLabels).length) hh.ui.navLabelsByProfile[profile] = cleanedLabels;
          else delete hh.ui.navLabelsByProfile[profile];
        } else {
          return jsonResponse(400, { error: "navLabels must be an object mapping page paths to tab labels" });
        }
      }
      if ("aiConsentPage" in body) {
        const cfg = body.aiConsentPage;
        if (!cfg || typeof cfg !== "object" || Array.isArray(cfg)) {
          return jsonResponse(400, { error: "aiConsentPage must be { page, restricted }" });
        }
        const pageKey = normalizeAiConsentPageKey(cfg.page || "");
        if (!pageKey) {
          return jsonResponse(400, { error: "Provide a valid page path for aiConsentPage" });
        }
        const restricted = Boolean(cfg.restricted);
        const isPersonal = PERSONAL_AI_CONSENT_PATHS.has(pageKey.split("?")[0]);
        if (isPersonal) {
          hh.ui.aiConsentPagesByProfile = (hh.ui.aiConsentPagesByProfile && typeof hh.ui.aiConsentPagesByProfile === "object") ? hh.ui.aiConsentPagesByProfile : {};
          const cur = (Array.isArray(hh.ui.aiConsentPagesByProfile[profile]) ? hh.ui.aiConsentPagesByProfile[profile] : [])
            .map(normalizeAiConsentPageKey)
            .filter(x => x && x !== pageKey);
          if (restricted) cur.push(pageKey);
          if (cur.length) hh.ui.aiConsentPagesByProfile[profile] = cur;
          else delete hh.ui.aiConsentPagesByProfile[profile];
        } else {
          const cur = (Array.isArray(hh.ui.aiConsentPages) ? hh.ui.aiConsentPages : [])
            .map(normalizeAiConsentPageKey)
            .filter(x => x && x !== pageKey);
          if (restricted) cur.push(pageKey);
          hh.ui.aiConsentPages = cur;
        }
      }
      if ("colorfulTheme" in body) {
        const ct = body.colorfulTheme;
        if (!ct || typeof ct !== "object" || Array.isArray(ct)) {
          return jsonResponse(400, { error: "colorfulTheme must be an object with primary and secondary hex colors" });
        }
        const rawP = String(ct.primary || "").trim();
        const rawS = String(ct.secondary || "").trim();
        if (!HEX_COLOR_RE.test(rawP) || !HEX_COLOR_RE.test(rawS)) {
          return jsonResponse(400, { error: "Colorful theme colors must be valid 6-digit hex values (e.g. #6366f1)" });
        }
        const curThemes = sanitizeThemes(hh.ui);
        curThemes.colorful = { primary: rawP.toLowerCase(), secondary: rawS.toLowerCase() };
        hh.ui.themes = curThemes;
        hh.ui.colorfulTheme = curThemes.colorful;
      }
      if ("themes" in body) {
        const tin = body.themes;
        if (!tin || typeof tin !== "object" || Array.isArray(tin)) {
          return jsonResponse(400, { error: "themes must be an object mapping dark/light/colorful to { primary, secondary }" });
        }
        const curThemes = sanitizeThemes(hh.ui);
        for (const modeKey of ["dark", "light", "colorful"]) {
          if (!(modeKey in tin)) continue;
          const pair = tin[modeKey];
          if (!pair || typeof pair !== "object" || Array.isArray(pair)) {
            return jsonResponse(400, { error: `themes.${modeKey} must be an object with primary and secondary hex colors` });
          }
          const rawP = String(pair.primary || "").trim();
          const rawS = String(pair.secondary || "").trim();
          if (!HEX_COLOR_RE.test(rawP) || !HEX_COLOR_RE.test(rawS)) {
            return jsonResponse(400, { error: `themes.${modeKey} colors must be valid 6-digit hex values (e.g. #6366f1)` });
          }
          curThemes[modeKey] = { primary: rawP.toLowerCase(), secondary: rawS.toLowerCase() };
        }
        hh.ui.themes = curThemes;
        hh.ui.colorfulTheme = curThemes.colorful;
      }
      await dbSet("system/household.json", hh);
      const savedThemes = sanitizeThemes(hh.ui);
      return jsonResponse(200, {
        ok: true,
        ui: {
          maxNavCategories: typeof hh.ui.maxNavCategories === "number" ? hh.ui.maxNavCategories : 6,
          navOrder: hh.ui.navOrderByProfile[profile] || [],
          navLabels: hh.ui.navLabelsByProfile[profile] || {},
          aiConsentPages: getAiConsentPages(hh, profile),
          colorfulTheme: savedThemes.colorful,
          themes: savedThemes
        }
      });
    }

    /* --- Household Modules (Pin / Archive) --- */
    if (path === "/api/household/modules" && method === "POST") {
      if (!member) return jsonResponse(403, { error: "Member profile required" });
      const body = await readJsonBody(init);
      const modId = String(body.id || "").trim();
      const newStatus = String(body.status || "").trim().toLowerCase();
      if (!modId || (newStatus !== "active" && newStatus !== "archived")) {
        return jsonResponse(400, { error: "Provide module id and status ('active' or 'archived')" });
      }
      if (["family", "history", "priorities"].includes(modId) && newStatus === "archived") {
        return jsonResponse(400, { error: "Core navigation pages stay pinned" });
      }
      hh.shared = hh.shared || {};
      hh.shared.modules = hh.shared.modules || [];
      const target = hh.shared.modules.find(m => m && m.id === modId);
      if (!target) return jsonResponse(404, { error: "Module not found" });
      target.status = newStatus;
      target.enabled = "enabled" in body ? Boolean(body.enabled) : true;
      if (newStatus === "archived") target.archivedAt = nowIso();
      else delete target.archivedAt;
      await dbSet("system/household.json", hh);
      return jsonResponse(200, { ok: true, module: target, modules: hh.shared.modules });
    }

    /* --- Custom Goal Pages --- */
    if (path === "/api/household/custom-page" && method === "POST") {
      if (!member) return jsonResponse(403, { error: "Member profile required" });
      const body = await readJsonBody(init);
      const title = String(body.title || "").trim();
      if (!title) return jsonResponse(400, { error: "Missing page title" });
      let template = String(body.template || "checklist-tracker").trim().toLowerCase();
      if (!["habit-sprint", "checklist-tracker", "decision-matrix"].includes(template)) template = "checklist-tracker";
      let slug = safeSlug(body.slug || title);
      if (await dbHas(`shared/custom_pages/${slug}.json`)) {
        slug = `${slug}-${randHex(2)}`;
      }
      const ts = nowIso();
      const pageDoc = {
        version: 1,
        slug,
        moduleId: `custom-${slug}`,
        title,
        template,
        horizon: String(body.horizon || "Next 30 Days").trim(),
        summary: String(body.summary || "").trim(),
        createdAt: ts,
        updatedAt: ts,
        items: [],
        notes: ""
      };
      if (template === "habit-sprint") {
        pageDoc.sprintDays = parseInt(body.sprintDays || "30", 10) || 30;
        pageDoc.items = [{ id: "hs-" + randHex(2), label: "Daily Core Habit", log: [] }];
      } else if (template === "decision-matrix") {
        pageDoc.criteria = ["Realistic Effort", "Family Impact", "Cost / Time"];
        pageDoc.items = [{ id: "dm-" + randHex(2), option: "Option A", pros: "", cons: "", score: 3, status: "Evaluating" }];
      } else {
        pageDoc.items = [{ id: "ck-" + randHex(2), text: "Define clear done criteria", owner: "Shared", done: false }];
      }
      await dbSet(`shared/custom_pages/${slug}.json`, pageDoc);

      const mod = {
        id: `custom-${slug}`,
        label: title,
        href: `/goal-page.html?slug=${slug}`,
        enabled: true,
        status: "active",
        custom: true,
        slug
      };
      hh.shared = hh.shared || {};
      hh.shared.modules = hh.shared.modules || [];
      hh.shared.modules.push(mod);
      await dbSet("system/household.json", hh);
      return jsonResponse(200, { ok: true, slug, module: mod, page: pageDoc });
    }

    if (path === "/api/shared/custom-page") {
      const slug = safeSlug(qs.get("slug") || "");
      const key = `shared/custom_pages/${slug}.json`;
      if (method === "GET") {
        if (!(await dbHas(key))) return jsonResponse(404, { error: "Custom goal page not found" });
        return jsonResponse(200, await dbGet(key, {}));
      }
      if (method === "POST") {
        if (!(await dbHas(key))) return jsonResponse(404, { error: "Custom goal page not found" });
        const data = await readJsonBody(init);
        data.slug = slug;
        data.updatedAt = nowIso();
        await dbSet(key, data);
        return jsonResponse(200, { ok: true, updatedAt: data.updatedAt });
      }
    }

    /* --- History & Audit --- */
    if (path === "/api/history" && method === "GET") {
      const scopeFilter = (qs.get("scope") || "all").toLowerCase();
      const areaFilter = (qs.get("area") || "").toLowerCase();
      const catFilter = (qs.get("category") || "").toLowerCase();
      const subjFilter = (qs.get("subject") || "").toLowerCase();
      const qFilter = (qs.get("q") || "").toLowerCase();
      const fromDate = qs.get("from") || "";
      const toDate = qs.get("to") || "";
      const limit = Math.min(500, Math.max(10, parseInt(qs.get("limit") || "250", 10) || 250));

      const sharedHist = (await dbGet("shared/history.json", { entries: [] })).entries || [];
      const personalHist = member
        ? ((await dbGet(`${member.dataDir || member.id}/history.json`, { entries: [] })).entries || [])
        : [];
      const combined = [...sharedHist, ...personalHist].sort((a, b) => String(b.timestamp || "").localeCompare(String(a.timestamp || "")));

      const goalsFacet = [];
      if (member) {
        const st = await dbGet(`${member.dataDir || member.id}/state.json`, { goals: [] });
        (st.goals || []).forEach(g => {
          if (g && g.id) {
            goalsFacet.push({ id: String(g.id), title: g.title || "Untitled", lane: g.lane || g.tier || "", status: g.status || "" });
          }
        });
      }
      const childCats = Array.from(new Set(combined.filter(e => e.area === "child" && e.category).map(e => String(e.category)))).sort();
      const allCats = Array.from(new Set(combined.filter(e => e.category).map(e => String(e.category)))).sort();

      const filtered = combined.filter(e => {
        if ((scopeFilter === "personal" || scopeFilter === "shared") && e.scope !== scopeFilter) return false;
        if (areaFilter && String(e.area || "").toLowerCase() !== areaFilter) return false;
        if (catFilter && String(e.category || "").toLowerCase() !== catFilter) return false;
        if (subjFilter) {
          const sid = String(e.subjectId || "").toLowerCase();
          const st = String(e.subjectTitle || "").toLowerCase();
          if (!sid.includes(subjFilter) && !st.includes(subjFilter)) return false;
        }
        const dStr = String(e.timestamp || "").slice(0, 10);
        if (fromDate && dStr && dStr < fromDate) return false;
        if (toDate && dStr && dStr > toDate) return false;
        if (qFilter) {
          const hay = [e.summary, e.subjectTitle, e.category, e.area, ...(e.details || [])].join(" ").toLowerCase();
          if (!hay.includes(qFilter)) return false;
        }
        return true;
      });

      return jsonResponse(200, {
        currentUser: user,
        isMember: Boolean(member),
        totalCount: filtered.length,
        entries: filtered.slice(0, limit),
        facets: { goals: goalsFacet, childCategories: childCats, categories: allCats }
      });
    }

    if (path === "/api/history/snapshot" && method === "POST") {
      const body = await readJsonBody(init);
      const kind = String(body.kind || "child").toLowerCase();
      const label = String(body.label || "").trim();
      const note = String(body.note || "").trim();

      if (kind === "child") {
        const child = await dbGet("shared/child.json", {});
        const depName = child.childName || ((hh.dependents || [])[0] && hh.dependents[0].displayName) || "Child";
        const win = label || child.windowLabel || `${todayLocal()} Snapshot`;
        const details = [];
        if (note) details.push(`Note: ${note}`);
        details.push(`${(child.dailyRhythm || []).length} rhythm blocks · ${(child.wordAndMilestoneLog || []).length} milestones/words`);
        const [entry] = await appendHistory("shared/history.json", [{
          scope: "shared",
          area: "child",
          category: "Snapshot",
          subjectId: "child-snapshot",
          subjectTitle: `${depName} — ${win}`,
          actor: user,
          source: "snapshot",
          summary: `Saved ${depName} development snapshot: ${win}`,
          details,
          snapshot: child
        }]);
        return jsonResponse(200, { ok: true, entry });
      }

      if (kind === "goal") {
        if (!member) return jsonResponse(403, { error: "Member profile required" });
        const st = await dbGet(`${member.dataDir || member.id}/state.json`, { goals: [] });
        const goal = (st.goals || []).find(g => g && String(g.id) === String(body.goalId || ""));
        if (!goal) return jsonResponse(404, { error: "Goal not found" });
        const title = goal.title || "Untitled Goal";
        const details = [`Status: ${goal.status || "—"}`];
        if (note) details.unshift(`Note: ${note}`);
        const [entry] = await appendHistory(`${member.dataDir || member.id}/history.json`, [{
          scope: "personal",
          area: "goals",
          category: goal.lane || "Snapshot",
          subjectId: String(goal.id),
          subjectTitle: title,
          actor: user,
          source: "snapshot",
          summary: `Saved goal snapshot: ${label || title}`,
          details,
          snapshot: goal
        }]);
        return jsonResponse(200, { ok: true, entry });
      }
      return jsonResponse(400, { error: "Unknown snapshot kind" });
    }

    if (path === "/api/history/note" && method === "POST") {
      const body = await readJsonBody(init);
      const scope = String(body.scope || "shared").toLowerCase();
      const summary = String(body.summary || "").trim();
      if (!summary) return jsonResponse(400, { error: "Missing summary" });
      const area = String(body.area || (scope === "personal" ? "goals" : "child")).toLowerCase();
      const category = String(body.category || "Note").trim();
      const details = Array.isArray(body.details) ? body.details : (body.note ? [String(body.note)] : []);
      const targetKey = scope === "personal" && member ? `${member.dataDir || member.id}/history.json` : "shared/history.json";
      const [entry] = await appendHistory(targetKey, [{
        scope: scope === "personal" && member ? "personal" : "shared",
        area,
        category,
        subjectId: String(body.subjectId || ""),
        subjectTitle: String(body.subjectTitle || category),
        actor: user,
        source: "manual",
        summary,
        details
      }]);
      return jsonResponse(200, { ok: true, entry });
    }

    /* --- Health --- */
    function computeCycleSummaryLocal(cycleObj) {
      const cycle = cycleObj && typeof cycleObj === "object" ? cycleObj : {};
      const rawPeriods = Array.isArray(cycle.periods) ? cycle.periods.filter(p => p && p.startDate) : [];
      const rawFlows = Array.isArray(cycle.flows) ? cycle.flows.filter(f => f && f.date) : [];
      const byStart = {};
      rawPeriods.forEach((p, idx) => {
        const sd = String(p.startDate).slice(0, 10);
        if (!/^\d{4}-\d{2}-\d{2}$/.test(sd)) return;
        const rawEd = String(p.endDate || "").trim().slice(0, 10);
        const ed = /^\d{4}-\d{2}-\d{2}$/.test(rawEd) && rawEd >= sd ? rawEd : "";
        const rec = {
          id: String(p.id || `period|${sd}|${idx}`),
          startDate: sd,
          endDate: ed,
          flow: String(p.flow || "").trim().toLowerCase(),
          notes: String(p.notes || "").trim(),
          source: String(p.source || "Health Connect"),
          updatedAt: String(p.updatedAt || "")
        };
        const prev = byStart[sd];
        if (!prev) {
          byStart[sd] = rec;
        } else {
          const prevMan = prev.source.toLowerCase() === "manual";
          const curMan = rec.source.toLowerCase() === "manual";
          if ((curMan && !prevMan) || (curMan === prevMan && rec.endDate >= prev.endDate)) {
            byStart[sd] = rec;
          }
        }
      });

      const periodsAsc = Object.values(byStart).sort((a, b) => a.startDate.localeCompare(b.startDate));
      const flows = rawFlows.slice().sort((a, b) => String(b.date || "").localeCompare(String(a.date || ""))).slice(0, 30);
      if (!periodsAsc.length) {
        return {
          hasData: false,
          lastPeriodStart: null,
          lastPeriodEnd: null,
          cycleDay: null,
          avgCycleLength: null,
          avgPeriodLength: null,
          nextExpectedStart: null,
          nextExpectedEnd: null,
          estimatedOvulationDate: null,
          nextExpectedIsDefault28: true,
          periods: [],
          flows
        };
      }

      const dayDiff = (a, b) => {
        const da = new Date(a + "T00:00:00");
        const db = new Date(b + "T00:00:00");
        return Math.round((db - da) / 86400000);
      };
      const addDays = (iso, n) => {
        const d = new Date(iso + "T00:00:00");
        d.setDate(d.getDate() + n);
        return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
      };

      const gaps = [];
      const durations = [];
      const enriched = periodsAsc.map((p, i) => {
        const item = { ...p, durationDays: null, cycleLength: null };
        if (p.endDate) {
          const d = dayDiff(p.startDate, p.endDate) + 1;
          if (d >= 1 && d <= 20) {
            item.durationDays = d;
            if (d <= 15) durations.push(d);
          }
        }
        if (i + 1 < periodsAsc.length) {
          const gap = dayDiff(p.startDate, periodsAsc[i + 1].startDate);
          if (gap > 0) item.cycleLength = gap;
          if (gap >= 18 && gap <= 60) gaps.push(gap);
        }
        return item;
      });

      const avgLen = gaps.length ? Math.round(gaps.reduce((a, b) => a + b, 0) / gaps.length) : null;
      const avgPeriodLen = durations.length ? Math.round(durations.reduce((a, b) => a + b, 0) / durations.length) : null;
      const latest = enriched[enriched.length - 1];
      const now = new Date();
      const todayIso = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
      const cycleDay = dayDiff(latest.startDate, todayIso) + 1;
      const estLen = avgLen || 28;
      const estDur = avgPeriodLen || 5;
      const nextExpectedStart = addDays(latest.startDate, estLen);
      const nextExpectedEnd = addDays(nextExpectedStart, Math.max(estDur - 1, 0));
      const estimatedOvulationDate = addDays(nextExpectedStart, -14);

      return {
        hasData: true,
        lastPeriodStart: latest.startDate,
        lastPeriodEnd: latest.endDate || null,
        cycleDay,
        avgCycleLength: avgLen,
        avgPeriodLength: avgPeriodLen,
        nextExpectedStart,
        nextExpectedEnd,
        estimatedOvulationDate,
        nextExpectedIsDefault28: avgLen === null,
        periods: enriched.slice().reverse(),
        flows
      };
    }

    if (path === "/api/health" && method === "GET") {
      const health = await dbGet("system/health_data.json", { updatedAt: null, users: {} });
      const cfg = await dbGet("system/sync_config.json", { users: {} });
      const healthMembers = [];
      const shared = {};
      const scopedConfig = {};
      (hh.members || []).forEach(m => {
        const hm = m.health || {};
        if (hm.enabled === false) return;
        const uid = m.id;
        const ucfg = (cfg.users && cfg.users[uid]) || {
          token: "local-device-only",
          sharing: { steps: true, workouts: true, sleep: false, weight: false, cycle: false, cycleEdit: false }
        };
        const prefs = ucfg.sharing || {};
        const udata = (health.users && health.users[uid]) || { daily: {}, workouts: [] };
        shared[uid] = {
          displayName: m.displayName || uid,
          sharing: prefs,
          daily: udata.daily || {},
          workouts: prefs.workouts ? (udata.workouts || []).slice(0, 30) : [],
          cycle: prefs.cycle ? computeCycleSummaryLocal(udata.cycle) : null
        };
        scopedConfig[uid] = {
          displayName: m.displayName || uid,
          sharing: prefs,
          ...(uid === user ? { token: ucfg.token || "local-device-only" } : {})
        };
        healthMembers.push({
          id: uid,
          displayName: m.displayName || uid,
          accent: m.accent || "accent",
          trackCycle: Boolean(hm.trackCycle)
        });
      });
      const scopedUsers = {};
      if (member) {
        const ownRaw = (health.users && health.users[user]) || { daily: {}, workouts: [] };
        scopedUsers[user] = { ...ownRaw, cycleSummary: computeCycleSummaryLocal(ownRaw.cycle) };
      }
      return jsonResponse(200, {
        currentUser: user,
        updatedAt: health.updatedAt || null,
        members: healthMembers,
        users: scopedUsers,
        shared,
        config: scopedConfig
      });
    }

    if (path === "/api/health-prefs" && method === "POST") {
      const body = await readJsonBody(init);
      if (body.user !== user) return jsonResponse(403, { error: "You can only edit your own preferences" });
      const cfg = await dbGet("system/sync_config.json", { users: {} });
      cfg.users = cfg.users || {};
      cfg.users[user] = cfg.users[user] || { token: "local-device-only", sharing: {} };
      ["steps", "workouts", "sleep", "weight", "cycle", "cycleEdit"].forEach(k => {
        if (body.sharing && k in body.sharing) cfg.users[user].sharing[k] = Boolean(body.sharing[k]);
      });
      if (body.sharing && "cycle" in body.sharing && !body.sharing.cycle && !body.sharing.cycleEdit) {
        cfg.users[user].sharing.cycleEdit = false;
      } else if (cfg.users[user].sharing.cycleEdit) {
        cfg.users[user].sharing.cycle = true;
      }
      await dbSet("system/sync_config.json", cfg);
      return jsonResponse(200, { ok: true, sharing: cfg.users[user].sharing });
    }

    if (path === "/api/health-cycle" && method === "POST") {
      const body = await readJsonBody(init);
      const userId = String(body.user || user);
      if (userId !== user) {
        const cfg = await dbGet("system/sync_config.json", { users: {} });
        const targetSharing = (cfg.users && cfg.users[userId] && cfg.users[userId].sharing) || {};
        if (!(targetSharing.cycle && targetSharing.cycleEdit)) {
          return jsonResponse(403, { error: "You do not have permission to edit this member's cycle log" });
        }
      }
      const action = String(body.action || "upsert").trim().toLowerCase();
      const health = await dbGet("system/health_data.json", { updatedAt: null, users: {} });
      health.users = health.users || {};
      health.users[userId] = health.users[userId] || { daily: {}, workouts: [] };
      const cycleStore = health.users[userId].cycle || { periods: [], flows: [] };
      cycleStore.periods = Array.isArray(cycleStore.periods) ? cycleStore.periods : [];
      cycleStore.flows = Array.isArray(cycleStore.flows) ? cycleStore.flows : [];
      const ts = nowIso();

      if (action === "delete") {
        const recId = String(body.id || "").trim();
        const startMatch = String(body.startDate || "").trim().slice(0, 10);
        const before = cycleStore.periods.length;
        cycleStore.periods = cycleStore.periods.filter(p => {
          if (!p) return false;
          if (recId && String(p.id || "") === recId) return false;
          if (!recId && startMatch && String(p.startDate || "").slice(0, 10) === startMatch) return false;
          return true;
        });
        if (cycleStore.periods.length === before) return jsonResponse(404, { error: "Period entry not found" });
      } else if (action === "upsert") {
        const startDate = String(body.startDate || "").trim().slice(0, 10);
        const endDate = String(body.endDate || "").trim().slice(0, 10);
        const flow = String(body.flow || "").trim().toLowerCase();
        const notes = String(body.notes || "").trim().slice(0, 500);
        let recId = String(body.id || "").trim();
        if (!/^\d{4}-\d{2}-\d{2}$/.test(startDate)) return jsonResponse(400, { error: "startDate is required (YYYY-MM-DD)" });
        if (endDate && (!/^\d{4}-\d{2}-\d{2}$/.test(endDate) || endDate < startDate)) {
          return jsonResponse(400, { error: "endDate must be YYYY-MM-DD and >= startDate" });
        }
        let idx = recId ? cycleStore.periods.findIndex(p => p && String(p.id || "") === recId) : -1;
        if (idx < 0) {
          idx = cycleStore.periods.findIndex(p => p && String(p.startDate || "").slice(0, 10) === startDate);
          if (idx >= 0) recId = String(cycleStore.periods[idx].id || `manual|${startDate}|${Math.random().toString(16).slice(2, 10)}`);
        }
        const source = String(body.source || "").trim() || (idx >= 0 ? String(cycleStore.periods[idx].source || "Manual") : "Manual");
        const item = {
          id: recId || `manual|${startDate}|${Math.random().toString(16).slice(2, 10)}`,
          startDate,
          endDate,
          flow,
          notes,
          source,
          updatedAt: ts
        };
        if (idx >= 0) cycleStore.periods[idx] = item;
        else cycleStore.periods.push(item);
        cycleStore.periods.sort((a, b) => String(a.startDate || "").localeCompare(String(b.startDate || "")));
      } else {
        return jsonResponse(400, { error: "Unsupported action: " + action });
      }

      health.users[userId].cycle = cycleStore;
      health.updatedAt = ts;
      await dbSet("system/health_data.json", health);
      return jsonResponse(200, { ok: true, user: userId, cycle: computeCycleSummaryLocal(cycleStore), updatedAt: ts });
    }

    if (path === "/api/health-import" && method === "POST") {
      const body = await readJsonBody(init);
      if ((body.user || user) !== user) return jsonResponse(403, { error: "Own account only" });
      const health = await dbGet("system/health_data.json", { updatedAt: null, users: {} });
      health.users = health.users || {};
      health.users[user] = health.users[user] || { daily: {}, workouts: [] };
      let added = 0;
      if (body.format === "json") {
        const parsed = typeof body.content === "string" ? JSON.parse(body.content) : (body.content || {});
        if (parsed.daily && typeof parsed.daily === "object") {
          Object.assign(health.users[user].daily, parsed.daily);
          added = Object.keys(parsed.daily).length;
        }
      } else if (body.format === "csv" && typeof body.content === "string") {
        const lines = body.content.trim().split(/\r?\n/);
        if (lines.length > 1) {
          const hdr = lines[0].toLowerCase().split(",").map(s => s.trim());
          const dIdx = hdr.findIndex(h => h.includes("date") || h.includes("time"));
          const wIdx = hdr.findIndex(h => h.includes("weight"));
          const sIdx = hdr.findIndex(h => h.includes("step"));
          const slIdx = hdr.findIndex(h => h.includes("sleep"));
          for (let i = 1; i < lines.length; i++) {
            const cols = lines[i].split(",").map(s => s.trim());
            const date = dIdx >= 0 ? String(cols[dIdx] || "").slice(0, 10) : "";
            if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) continue;
            const rec = health.users[user].daily[date] || {};
            if (wIdx >= 0 && cols[wIdx]) rec.weightLbs = parseFloat(cols[wIdx]);
            if (sIdx >= 0 && cols[sIdx]) rec.steps = parseInt(cols[sIdx], 10);
            if (slIdx >= 0 && cols[slIdx]) rec.sleepHours = parseFloat(cols[slIdx]);
            health.users[user].daily[date] = rec;
            added++;
          }
        }
      }
      health.updatedAt = nowIso();
      await dbSet("system/health_data.json", health);
      return jsonResponse(200, { ok: true, user, stats: { imported: added } });
    }

    if (path === "/api/health-sync") {
      return jsonResponse(200, {
        ok: true,
        localMode: true,
        hint: "Webhook push sync requires server.py on a home PC. Use manual JSON/CSV import in Phone-Only Local Mode."
      });
    }

    return jsonResponse(404, { error: "Not found in local mode: " + path });
  }

  /* ---------------- Server Offline Cache, Outbox & Phone->Server Bridge ---------------- */
  const PUBLIC_CACHE_PATHS = new Set([
    "/api/household",
    "/api/interstitial",
    "/api/interstitial/config"
  ]);

  const WHOLE_DOC_PATHS = new Set([
    "/api/member/state",
    "/api/member/housing",
    "/api/member/care-log",
    "/api/member/romance",
    "/api/member/diary",
    "/api/shared/meals",
    "/api/shared/shopping",
    "/api/shared/food-reviews",
    "/api/shared/house",
    "/api/shared/maintenance",
    "/api/shared/storage",
    "/api/shared/pets",
    "/api/shared/vehicles",
    "/api/shared/tech-notes",
    "/api/shared/contacts",
    "/api/shared/family-tree",
    "/api/shared/media",
    "/api/shared/references",
    "/api/shared/diary",
    "/api/shared/exercises",
    "/api/shared/mental-health",
    "/api/shared/intimacy",
    "/api/shared/priorities",
    "/api/shared/sync",
    "/api/shared/child",
    "/api/shared/finances",
    "/api/shared/conflicts",
    "/api/shared/custom-page",
    "/api/interstitial/config",
    "/api/health-prefs"
  ]);

  const NON_CACHEABLE_GET_PATHS = new Set([
    "/api/ping",
    "/api/backup",
    "/api/auth/profiles",
    "/api/sync/bundle",
    "/api/health-sync"
  ]);

  function fetchWithTimeout(url, init, timeoutMs) {
    const ms = timeoutMs || 5000;
    const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    const merged = ctrl ? Object.assign({}, init || {}, { signal: ctrl.signal }) : init;
    let timer = null;
    const timeoutPromise = new Promise((_, reject) => {
      timer = setTimeout(() => {
        if (ctrl) {
          try { ctrl.abort(); } catch {}
        }
        reject(new TypeError("Request timed out"));
      }, ms);
    });
    return Promise.race([realFetch(url, merged), timeoutPromise]).finally(() => {
      if (timer) clearTimeout(timer);
    });
  }

  function getBridgeConfig() {
    try {
      const raw = localStorage.getItem(BRIDGE_CONFIG_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return (parsed && parsed.serverUrl && parsed.token) ? parsed : null;
    } catch {
      return null;
    }
  }

  function saveBridgeConfig(cfg) {
    try {
      if (!cfg) localStorage.removeItem(BRIDGE_CONFIG_KEY);
      else localStorage.setItem(BRIDGE_CONFIG_KEY, JSON.stringify(cfg));
    } catch {}
    emitSyncState();
  }

  function getSyncStatus() {
    const bridge = getBridgeConfig();
    return {
      mode: resolvedMode,
      offline: resolvedMode === "offline-server",
      pendingCount: cachedOutboxCount,
      syncing: syncBusy,
      needsAuth: syncNeedsAuth,
      lastSyncOkAt,
      lastSyncError,
      bridge: bridge ? {
        serverUrl: bridge.serverUrl,
        profileId: bridge.profileId,
        displayName: bridge.displayName,
        lastSyncAt: bridge.lastSyncAt || null,
        autoSync: bridge.autoSync !== false
      } : null
    };
  }

  function emitSyncState() {
    try {
      window.dispatchEvent(new CustomEvent("lifeos:sync-state", { detail: getSyncStatus() }));
    } catch {}
  }

  function cacheKeyFor(user, pathWithQuery) {
    const basePath = pathWithQuery.split("?")[0];
    if (PUBLIC_CACHE_PATHS.has(basePath)) {
      return `${SRV_CACHE_PREFIX}__public__::${pathWithQuery}`;
    }
    return `${SRV_CACHE_PREFIX}${user || "__anon__"}::${pathWithQuery}`;
  }

  async function saveServerCache(user, pathWithQuery, payload) {
    const basePath = pathWithQuery.split("?")[0];
    if (NON_CACHEABLE_GET_PATHS.has(basePath)) return;
    await dbSet(cacheKeyFor(user, pathWithQuery), {
      body: payload,
      cachedAt: nowIso(),
      user: PUBLIC_CACHE_PATHS.has(basePath) ? "__public__" : (user || "__anon__")
    });
  }

  async function readServerCache(user, pathWithQuery) {
    const rec = await dbGet(cacheKeyFor(user, pathWithQuery), null);
    if (rec && rec.body !== undefined) return rec;
    return null;
  }

  async function clearUserServerCache(user) {
    await dbDelete(SRV_SESSION_KEY);
    if (user) {
      await dbDeleteByPrefix(`${SRV_CACHE_PREFIX}${user}::`);
    }
    currentServerUser = null;
    emitSyncState();
  }

  async function loadOutbox() {
    const list = await dbGet(SRV_OUTBOX_KEY, []);
    const arr = Array.isArray(list) ? list : [];
    cachedOutboxCount = currentServerUser
      ? arr.filter(x => !x.user || x.user === currentServerUser).length
      : arr.length;
    return arr;
  }

  async function saveOutbox(list) {
    const arr = Array.isArray(list) ? list : [];
    await dbSet(SRV_OUTBOX_KEY, arr);
    cachedOutboxCount = currentServerUser
      ? arr.filter(x => !x.user || x.user === currentServerUser).length
      : arr.length;
    emitSyncState();
  }

  async function extractBodyText(init) {
    if (!init || init.body == null) return "";
    if (typeof init.body === "string") return init.body;
    if (typeof Blob !== "undefined" && init.body instanceof Blob) {
      try { return await init.body.text(); } catch { return ""; }
    }
    try { return JSON.stringify(init.body); } catch { return ""; }
  }

  async function enqueueOutbox(pathWithQuery, method, init) {
    const basePath = pathWithQuery.split("?")[0];
    const bodyText = await extractBodyText(init);
    const list = await loadOutbox();
    const user = currentServerUser || null;
    const entry = {
      id: "ob-" + randHex(5),
      user,
      path: pathWithQuery,
      method,
      bodyText,
      createdAt: nowIso(),
      attempts: 0,
      lastError: null
    };

    if (WHOLE_DOC_PATHS.has(basePath)) {
      const idx = list.findIndex(x => x.user === user && x.path === pathWithQuery && x.method === method);
      if (idx >= 0) {
        list[idx] = entry;
      } else {
        list.push(entry);
      }
      // Optimistically update the cached GET response so offline reloads reflect the edit immediately
      if (bodyText) {
        try {
          const parsed = JSON.parse(bodyText);
          if (parsed && typeof parsed === "object") {
            if (!parsed.updatedAt) parsed.updatedAt = nowIso();
            await saveServerCache(user, pathWithQuery, parsed);
          }
        } catch {}
      }
    } else {
      list.push(entry);
    }

    await saveOutbox(list);
    startReconnectWatcher();
    return entry;
  }

  async function pingHomeServer() {
    try {
      const res = await fetchWithTimeout("/api/ping", { cache: "no-store" }, 800);
      if (!res.ok) return false;
      const data = await res.json().catch(() => null);
      return Boolean(data && data.ok);
    } catch {
      return false;
    }
  }

  async function flushOutbox(opts) {
    if (syncBusy) return { ok: false, busy: true };
    const all = await loadOutbox();
    const mine = all.filter(x => !x.user || !currentServerUser || x.user === currentServerUser);
    if (!mine.length && resolvedMode === "server") {
      return { ok: true, flushed: 0, remaining: 0 };
    }

    syncBusy = true;
    lastSyncError = null;
    emitSyncState();

    let flushed = 0;
    try {
      const alive = await pingHomeServer();
      if (!alive) {
        resolvedMode = "offline-server";
        window.LIFEOS_SERVER_OFFLINE = true;
        return { ok: false, offline: true, flushed: 0, remaining: mine.length };
      }

      resolvedMode = "server";
      window.LIFEOS_SERVER_OFFLINE = false;
      syncNeedsAuth = false;

      const remaining = [];
      let aborted = false;

      for (let i = 0; i < all.length; i++) {
        const item = all[i];
        if (aborted || (item.user && currentServerUser && item.user !== currentServerUser)) {
          remaining.push(item);
          continue;
        }
        try {
          const headers = { "X-LifeOS-Client-Sync": "outbox" };
          if (item.bodyText) headers["Content-Type"] = "application/json";
          const res = await fetchWithTimeout(item.path, {
            method: item.method,
            headers,
            body: item.bodyText || undefined
          }, 8000);

          if (res.ok) {
            flushed += 1;
            continue;
          }
          if (res.status === 401) {
            syncNeedsAuth = true;
            lastSyncError = "Sign in to sync pending offline edits.";
            remaining.push(item);
            aborted = true;
            continue;
          }
          if (res.status >= 500 || res.status === 408 || res.status === 429) {
            item.attempts = (item.attempts || 0) + 1;
            item.lastError = `HTTP ${res.status}`;
            remaining.push(item);
            aborted = true;
            continue;
          }
          // Non-retryable 4xx: drop to avoid blocking the queue permanently
          lastSyncError = `Skipped ${item.path} (HTTP ${res.status})`;
        } catch (err) {
          item.attempts = (item.attempts || 0) + 1;
          item.lastError = String(err && err.message ? err.message : "Network error");
          remaining.push(item);
          resolvedMode = "offline-server";
          window.LIFEOS_SERVER_OFFLINE = true;
          aborted = true;
        }
      }

      await saveOutbox(remaining);
      if (!aborted) {
        lastSyncOkAt = nowIso();
        if (flushed > 0 && !(opts && opts.silent)) {
          window.dispatchEvent(new CustomEvent("lifeos:outbox-flushed", { detail: { flushed } }));
        }
      }
      return { ok: !aborted, flushed, remaining: remaining.length, needsAuth: syncNeedsAuth };
    } finally {
      syncBusy = false;
      emitSyncState();
    }
  }

  function prewarmServerCache(me) {
    if (!me || !me.authenticated || !me.user) return;
    try {
      const last = Number(localStorage.getItem(PREWARM_STAMP_KEY) || "0");
      if (Date.now() - last < 5 * 60 * 1000) return;
      localStorage.setItem(PREWARM_STAMP_KEY, String(Date.now()));
    } catch {}

    const urls = [
      "/api/household",
      "/api/activity",
      "/api/shared/meals",
      "/api/shared/shopping",
      "/api/shared/food-reviews",
      "/api/shared/house",
      "/api/shared/maintenance",
      "/api/shared/storage",
      "/api/shared/pets",
      "/api/shared/vehicles",
      "/api/shared/tech-notes",
      "/api/shared/contacts",
    "/api/shared/family-tree",
      "/api/shared/media",
      "/api/shared/references",
      "/api/shared/diary",
      "/api/shared/exercises",
      "/api/shared/mental-health",
    "/api/shared/intimacy",
      "/api/shared/priorities",
      "/api/shared/sync",
      "/api/shared/child",
      "/api/shared/finances",
      "/api/shared/conflicts"
    ];
    if (me.role !== "wallboard") {
      urls.push("/api/member/state", "/api/member/diary", "/api/member/romance", "/api/health");
    }

    setTimeout(async () => {
      if (resolvedMode !== "server") return;
      for (const u of urls) {
        if (resolvedMode !== "server") break;
        try {
          const r = await realFetch(u, { cache: "no-store" });
          const ct = (r.headers.get("content-type") || "").toLowerCase();
          if (r.ok && ct.includes("application/json")) {
            const payload = await r.json();
            await saveServerCache(me.user, u, payload);
          }
        } catch {}
      }
    }, 1200);
  }

  function startReconnectWatcher() {
    if (watcherStarted) return;
    watcherStarted = true;

    const trySync = () => {
      if (resolvedMode === "offline-server" || cachedOutboxCount > 0) {
        flushOutbox({ silent: false }).catch(() => {});
      } else if (resolvedMode === "local") {
        maybeAutoSyncBridge().catch(() => {});
      }
    };

    window.addEventListener("online", trySync);
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") trySync();
    });

    reconnectTimer = setInterval(() => {
      if (document.visibilityState === "hidden") return;
      if (resolvedMode === "offline-server" || cachedOutboxCount > 0) {
        flushOutbox({ silent: false }).catch(() => {});
      }
    }, 30000);
  }

  /* ---------------- Phone-Only -> Home Server Sync Bridge ---------------- */
  function normalizeServerUrl(raw) {
    let s = String(raw || "").trim().replace(/\/+$/, "");
    if (!s) return "";
    if (!/^https?:\/\//i.test(s)) {
      s = "http://" + s;
    }
    return s;
  }

  async function testServerBridge(rawUrl) {
    const serverUrl = normalizeServerUrl(rawUrl);
    if (!serverUrl) throw new Error("Enter your home server URL (e.g. http://192.168.1.50:8765)");
    const res = await fetchWithTimeout(`${serverUrl}/api/auth/profiles`, { cache: "no-store" }, 5000);
    if (!res.ok) throw new Error(`Server returned HTTP ${res.status}`);
    const data = await res.json();
    if (!data || !Array.isArray(data.profiles)) {
      throw new Error("URL did not return Life OS profiles");
    }
    return {
      ok: true,
      serverUrl,
      householdName: data.householdName || "Family Life OS",
      profiles: data.profiles
    };
  }

  async function connectServerBridge(rawUrl, profileId, pin) {
    const serverUrl = normalizeServerUrl(rawUrl);
    if (!serverUrl) throw new Error("Server URL is required");
    if (!profileId) throw new Error("Select a profile on the server");
    const res = await fetchWithTimeout(`${serverUrl}/api/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ profile: profileId, pin: pin || "", includeToken: true })
    }, 7000);
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.ok || !data.sessionToken) {
      throw new Error(data.error || `Login failed (HTTP ${res.status})`);
    }
    const cfg = {
      serverUrl,
      profileId: data.user || profileId,
      displayName: data.displayName || profileId,
      token: data.sessionToken,
      lastSyncAt: null,
      lastDirection: null,
      autoSync: true
    };
    saveBridgeConfig(cfg);
    startReconnectWatcher();
    return cfg;
  }

  async function pushLocalToServer(opts) {
    const cfg = getBridgeConfig();
    if (!cfg) throw new Error("No home server connected");
    const strategy = (opts && opts.strategy) || "merge";
    const files = await dbGetAllEntries(false);
    const localHh = files["system/household.json"];
    const firstMember = localHh && Array.isArray(localHh.members) && localHh.members[0];
    const sourceMemberDataDir = firstMember ? String(firstMember.dataDir || firstMember.id || "") : "";

    const res = await fetchWithTimeout(`${cfg.serverUrl}/api/sync/bundle`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Authorization": `Bearer ${cfg.token}`
      },
      body: JSON.stringify({
        format: "lifeos-local-backup-v1",
        strategy,
        sourceMemberDataDir,
        files
      })
    }, 12000);
    const data = await res.json().catch(() => ({}));
    if (res.status === 401) {
      throw new Error("Server session expired — reconnect with your PIN.");
    }
    if (!res.ok || !data.ok) {
      throw new Error(data.error || `Push failed (HTTP ${res.status})`);
    }
    cfg.lastSyncAt = data.syncedAt || nowIso();
    cfg.lastDirection = "push";
    saveBridgeConfig(cfg);
    return data;
  }

  async function pullServerToLocal() {
    const cfg = getBridgeConfig();
    if (!cfg) throw new Error("No home server connected");
    const res = await fetchWithTimeout(`${cfg.serverUrl}/api/sync/bundle`, {
      headers: { "Authorization": `Bearer ${cfg.token}` },
      cache: "no-store"
    }, 12000);
    const data = await res.json().catch(() => ({}));
    if (res.status === 401) {
      throw new Error("Server session expired — reconnect with your PIN.");
    }
    if (!res.ok || !data || typeof data.files !== "object") {
      throw new Error(data.error || `Pull failed (HTTP ${res.status})`);
    }
    const entries = Object.entries(data.files);
    for (const [k, v] of entries) {
      if (typeof k === "string" && k.length < 160 && !k.includes("..") && !k.startsWith(SRV_PREFIX)) {
        await dbSet(k, v);
      }
    }
    if (data.user) {
      localStorage.setItem(SESSION_KEY, data.user);
    }
    cfg.lastSyncAt = nowIso();
    cfg.lastDirection = "pull";
    saveBridgeConfig(cfg);
    return { ok: true, count: entries.length, user: data.user || cfg.profileId };
  }

  async function syncBridgeNow(opts) {
    if (syncBusy) return { ok: false, busy: true };
    const cfg = getBridgeConfig();
    if (!cfg) throw new Error("No home server connected");
    syncBusy = true;
    lastSyncError = null;
    emitSyncState();
    try {
      const pushed = await pushLocalToServer({ strategy: (opts && opts.strategy) || "merge" });
      const pulled = await pullServerToLocal();
      lastSyncOkAt = nowIso();
      return { ok: true, pushed, pulled };
    } catch (err) {
      lastSyncError = String(err && err.message ? err.message : "Sync failed");
      throw err;
    } finally {
      syncBusy = false;
      emitSyncState();
    }
  }

  async function maybeAutoSyncBridge() {
    if (resolvedMode !== "local" || syncBusy) return false;
    const cfg = getBridgeConfig();
    if (!cfg || cfg.autoSync === false) return false;
    try {
      const last = Number(localStorage.getItem(BRIDGE_AUTOSYNC_STAMP_KEY) || "0");
      if (Date.now() - last < 2 * 60 * 1000) return false;
      localStorage.setItem(BRIDGE_AUTOSYNC_STAMP_KEY, String(Date.now()));
    } catch {}
    try {
      const ping = await fetchWithTimeout(`${cfg.serverUrl}/api/ping`, { cache: "no-store" }, 800);
      if (!ping.ok) return false;
      await syncBridgeNow({ strategy: "merge", silent: true });
      return true;
    } catch {
      return false;
    }
  }

  /* ---------------- Backend Detection & Fetch Interception ---------------- */
  function requestPersistentStorage() {
    try {
      if (navigator.storage && typeof navigator.storage.persist === "function") {
        navigator.storage.persist().catch(() => {});
      }
    } catch {}
  }

  function detectMode() {
    if (modePromise) return modePromise;
    modePromise = (async () => {
      const override = localStorage.getItem(MODE_OVERRIDE_KEY);
      if (override === "local") {
        resolvedMode = "local";
        requestPersistentStorage();
        startReconnectWatcher();
        setTimeout(() => maybeAutoSyncBridge().catch(() => {}), 1500);
        return "local";
      }
      if (window.location.protocol === "file:") {
        resolvedMode = "local";
        requestPersistentStorage();
        startReconnectWatcher();
        return "local";
      }
      // GitHub Pages and static preview hosts never run server.py unless explicitly overridden.
      if (override !== "server" && /\.github\.io$/i.test(window.location.hostname)) {
        resolvedMode = "local";
        requestPersistentStorage();
        startReconnectWatcher();
        setTimeout(() => maybeAutoSyncBridge().catch(() => {}), 1500);
        return "local";
      }
      try {
        const seenBefore = localStorage.getItem(SEEN_SERVER_KEY) === window.location.origin;
        const res = await fetchWithTimeout("/api/auth/me", { cache: "no-store" }, seenBefore ? 600 : 1200);
        const ct = (res.headers.get("content-type") || "").toLowerCase();
        if (res.ok && ct.includes("application/json")) {
          const data = await res.clone().json();
          if (data && typeof data.authenticated === "boolean") {
            try { localStorage.setItem(SEEN_SERVER_KEY, window.location.origin); } catch {}
            resolvedMode = "server";
            window.LIFEOS_SERVER_OFFLINE = false;
            requestPersistentStorage();
            if (data.authenticated && data.user) {
              currentServerUser = data.user;
              await dbSet(SRV_SESSION_KEY, data);
              await loadOutbox();
              if (cachedOutboxCount > 0) {
                setTimeout(() => flushOutbox({ silent: false }).catch(() => {}), 400);
              }
              prewarmServerCache(data);
            }
            startReconnectWatcher();
            emitSyncState();
            return "server";
          }
        }
        // 404/405 or HTML response means static host without server.py
        resolvedMode = "local";
        requestPersistentStorage();
        startReconnectWatcher();
        setTimeout(() => maybeAutoSyncBridge().catch(() => {}), 1500);
        return "local";
      } catch {
        // Network error: check if this origin previously talked to a live server.py
        if (localStorage.getItem(SEEN_SERVER_KEY) === window.location.origin) {
          resolvedMode = "offline-server";
          window.LIFEOS_SERVER_OFFLINE = true;
          const cachedSession = await dbGet(SRV_SESSION_KEY, null);
          if (cachedSession && cachedSession.authenticated && cachedSession.user) {
            currentServerUser = cachedSession.user;
          }
          await loadOutbox();
          startReconnectWatcher();
          emitSyncState();
          return "offline-server";
        }
        resolvedMode = "local";
        requestPersistentStorage();
        startReconnectWatcher();
        setTimeout(() => maybeAutoSyncBridge().catch(() => {}), 1500);
        return "local";
      }
    })();
    return modePromise;
  }

  function extractUrl(input) {
    try {
      const raw = typeof input === "string" ? input : (input && input.url ? input.url : "");
      return new URL(raw, window.location.href);
    } catch {
      return null;
    }
  }

  async function handleOfflineServerApi(urlObj, method, init) {
    const pathWithQuery = urlObj.pathname + (urlObj.search || "");
    const basePath = urlObj.pathname;

    if (method === "GET") {
      if (basePath === "/api/auth/me") {
        const cachedSession = await dbGet(SRV_SESSION_KEY, null);
        if (cachedSession && cachedSession.authenticated) {
          return jsonResponse(200, Object.assign({}, cachedSession, { offlineCached: true }));
        }
        throw new TypeError("Home Life OS server is unreachable");
      }
      const cached = await readServerCache(currentServerUser, pathWithQuery);
      if (cached) {
        return jsonResponse(200, cached.body);
      }
      return jsonResponse(503, { error: "Not cached offline yet — connect to your home server once to cache this page.", offline: true });
    }

    if (basePath === "/api/auth/logout") {
      await clearUserServerCache(currentServerUser);
      return jsonResponse(200, { ok: true, offline: true });
    }
    if (basePath === "/api/auth/login" || basePath === "/api/auth/pin" || basePath.startsWith("/api/admin/")) {
      return jsonResponse(503, { error: "Home Life OS server is offline right now.", offline: true });
    }

    // Queue write into outbox and return optimistic OK
    await enqueueOutbox(pathWithQuery, method, init);
    return jsonResponse(200, {
      ok: true,
      offlineQueued: true,
      updatedAt: nowIso(),
      queuedAt: nowIso()
    });
  }

  window.fetch = async function lifeosFetch(input, init) {
    const urlObj = extractUrl(input);
    const isApi = urlObj && urlObj.origin === window.location.origin && urlObj.pathname.startsWith("/api/");
    if (!isApi) {
      return realFetch(input, init);
    }
    const mode = await detectMode();
    const method = ((init && init.method) || (typeof input === "object" && input && input.method) || "GET").toUpperCase();
    const pathWithQuery = urlObj.pathname + (urlObj.search || "");
    const basePath = urlObj.pathname;

    if (mode === "server") {
      if (basePath === "/api/auth/logout" && method === "POST") {
        await clearUserServerCache(currentServerUser);
        try { return await fetchWithTimeout(input, init, 1500); } catch { return jsonResponse(200, { ok: true }); }
      }
      const isSlowEndpoint = basePath === "/api/member/steam" || basePath === "/api/backup" || basePath === "/api/sync/bundle" || basePath === "/api/health-import";
      try {
        const res = isSlowEndpoint ? await realFetch(input, init) : await fetchWithTimeout(input, init, 1500);
        const ct = (res.headers.get("content-type") || "").toLowerCase();
        if (method === "GET" && res.ok && ct.includes("application/json")) {
          res.clone().json().then(async (payload) => {
            if (basePath === "/api/auth/me") {
              if (payload && payload.authenticated && payload.user) {
                currentServerUser = payload.user;
                await dbSet(SRV_SESSION_KEY, payload);
              }
            } else {
              await saveServerCache(currentServerUser, pathWithQuery, payload);
            }
          }).catch(() => {});
        } else if (basePath === "/api/auth/login" && method === "POST" && res.ok) {
          res.clone().json().then(async (payload) => {
            if (payload && payload.ok && payload.user) {
              currentServerUser = payload.user;
              syncNeedsAuth = false;
              await loadOutbox();
              if (cachedOutboxCount > 0) flushOutbox({ silent: false }).catch(() => {});
            }
          }).catch(() => {});
        }
        return res;
      } catch (err) {
        // Server went offline mid-session — seamlessly switch to offline-server cache/outbox!
        resolvedMode = "offline-server";
        window.LIFEOS_SERVER_OFFLINE = true;
        startReconnectWatcher();
        emitSyncState();
        return handleOfflineServerApi(urlObj, method, init);
      }
    }

    if (mode === "offline-server") {
      return handleOfflineServerApi(urlObj, method, init);
    }

    return handleLocalApi(urlObj, method, init);
  };

  /* ---------------- Local Backup & Data Modal Helpers ---------------- */
  async function downloadLocalBackup() {
    const res = await fetch("/api/local/export", { cache: "no-store" });
    const data = await res.json();
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `life-os-local-backup-${todayLocal()}.json`;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      a.remove();
      URL.revokeObjectURL(url);
    }, 1000);
  }

  async function importLocalBackupFile(file) {
    const text = await file.text();
    const parsed = JSON.parse(text);
    const res = await fetch("/api/local/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(parsed)
    });
    const out = await res.json();
    if (!res.ok) throw new Error(out.error || "Import failed");
    return out;
  }

  function extractJsonFromText(rawText) {
    const text = String(rawText || "").trim();
    if (!text) throw new Error("Paste the JSON output from your AI chat first.");
    const fenced = text.match(/```(?:json)?\s*([\s\S]*?)```/i);
    const candidate = fenced ? fenced[1].trim() : text;
    try {
      return JSON.parse(candidate);
    } catch {
      const first = candidate.indexOf("{");
      const last = candidate.lastIndexOf("}");
      if (first >= 0 && last > first) {
        return JSON.parse(candidate.slice(first, last + 1));
      }
      throw new Error("Could not find valid JSON in pasted text. Ask your AI for a single ```json code block.");
    }
  }

  async function copyTextToClipboard(text) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch {}
    }
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch {}
    ta.remove();
    return ok;
  }

  async function buildAiSetupPrompt() {
    const hh = await loadHousehold();
    const prios = await dbGet("shared/priorities.json", null);
    let currentSummary = "";
    if (hh && hh.members && hh.members.length) {
      const m = hh.members[0];
      const st = await dbGet(`${m.dataDir || m.id}/state.json`, { goals: [] });
      const activeP = (prios && prios.goals ? prios.goals : []).filter(g => g.bucket === "active").map(g => g.title);
      const pGoals = (st.goals || []).map(g => `${g.title} [${g.status || "In Progress"}]`);
      currentSummary = `\nCurrent local setup (update or refine this):\n- Space: ${hh.householdName || "Life OS"} (${hh.members.map(x => x.displayName).join(", ")})\n- Active priorities: ${activeP.length ? activeP.join("; ") : "none yet"}\n- Personal goals: ${pGoals.length ? pGoals.join("; ") : "none yet"}\n`;
    }

    return [
      "You are helping me set up my 100% local Life OS app on my phone.",
      "Core rule: BE REALISTIC with my actual energy, sleep, caregiving load, work hours, and budget—never idealized fantasy schedules. Cap active priorities at 1–3 and park the rest.",
      currentSummary,
      "Please interview me in 2 short rounds (2–4 concise questions per round):",
      "Round 1: Ask whether this is Solo or Couple/Household, names (and optional child/dependent), and my real weekly constraints/energy right now.",
      "Round 2: Help me narrow down 1–3 realistic 30-day priorities, 1–3 small weekly habits, and any quick starter tasks or groceries.",
      "",
      "After I confirm, output ONLY ONE fenced ```json code block matching this exact schema so I can paste it straight into my Life OS app:",
      "```json",
      JSON.stringify({
        format: "lifeos-local-setup-v1",
        mode: "solo",
        householdName: "My Life OS",
        primaryName: "Your Name",
        partnerName: "",
        childName: "",
        currentContext: "1-2 sentences on real energy and weekly bandwidth",
        priorities: [
          { title: "Top realistic 30-day priority", bucket: "active", why: "Why it matters now", nextAction: "One concrete 15-min next step" }
        ],
        personalGoals: [
          { title: "Personal goal", lane: "Focus", status: "In Progress", notes: "Realistic scope", tasks: ["First small step"] }
        ],
        weeklyHabits: [
          { label: "Walk 20 min", target: 4 }
        ],
        groceries: [
          { item: "Example grocery item", store: "Grocery" }
        ]
      }, null, 2),
      "```"
    ].join("\n");
  }

  async function copyAiSetupPrompt() {
    const prompt = await buildAiSetupPrompt();
    const ok = await copyTextToClipboard(prompt);
    return { ok, prompt };
  }

  async function importAiText(rawText) {
    const parsed = extractJsonFromText(rawText);
    const res = await fetch("/api/local/import-ai", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(parsed)
    });
    const out = await res.json();
    if (!res.ok) throw new Error(out.error || "Could not apply AI setup JSON");
    return out;
  }

  function formatShortTime(iso) {
    if (!iso) return "never";
    try {
      const d = new Date(iso);
      return d.toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
    } catch {
      return iso;
    }
  }

  function escHtml(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, c => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    }[c]));
  }

  async function openSyncStatusModal() {
    if (document.getElementById("lifeosSyncModalBackdrop")) return;
    if (!document.getElementById("lifeos-session-styles") && !document.getElementById("lifeos-local-modal-styles")) {
      const st = document.createElement("style");
      st.id = "lifeos-local-modal-styles";
      st.textContent = `
        .lifeos-pin-backdrop { position:fixed; inset:0; background:rgba(0,0,0,0.55); display:flex; align-items:center; justify-content:center; z-index:9999; padding:16px; }
        .lifeos-pin-modal { background:var(--surface,#161b22); border:1px solid var(--border,#2d3540); border-radius:12px; padding:20px; width:100%; max-width:440px; display:flex; flex-direction:column; gap:12px; color:var(--text,#e6edf3); }
      `;
      document.head.appendChild(st);
    }

    const outbox = await loadOutbox();
    const mine = outbox.filter(x => !x.user || !currentServerUser || x.user === currentServerUser);
    const st = getSyncStatus();

    const backdrop = document.createElement("div");
    backdrop.className = "lifeos-pin-backdrop";
    backdrop.id = "lifeosSyncModalBackdrop";

    const listHtml = mine.length
      ? `<ul style="margin:0; padding-left:18px; font-size:12px; color:var(--text-muted,#8b949e); max-height:140px; overflow-y:auto;">${mine.map(item =>
          `<li><code>${escHtml(item.method)} ${escHtml(item.path)}</code> <span style="opacity:.75;">(${escHtml(formatShortTime(item.createdAt))})</span>${item.lastError ? ` — <span style="color:var(--red,#f85149);">${escHtml(item.lastError)}</span>` : ""}</li>`
        ).join("")}</ul>`
      : `<div style="font-size:12.5px; color:var(--text-muted,#8b949e);">No pending offline edits. All changes are synced with your home server.</div>`;

    backdrop.innerHTML = `
      <div class="lifeos-pin-modal" style="max-width:460px;">
        <h3 style="font-size:16px; margin:0;">Home Server Sync Status</h3>
        <div style="font-size:12.5px; color:var(--text-muted,#8b949e); line-height:1.45;">
          Status: <strong style="color:${st.offline ? "var(--yellow,#d29922)" : "var(--green,#3fb950)"};">${st.offline ? "Offline (using cached data)" : "Connected to home server"}</strong><br/>
          Pending offline edits: <strong>${mine.length}</strong>${st.lastSyncOkAt ? ` · Last synced: ${escHtml(formatShortTime(st.lastSyncOkAt))}` : ""}
        </div>
        ${st.needsAuth ? `<div style="font-size:12.5px; color:var(--yellow,#d29922);">Your server session expired while offline. Sign in again to flush pending edits.</div>` : ""}
        ${listHtml}
        <div id="lifeosSyncModalMsg" style="font-size:12px; min-height:16px;"></div>
        <div style="display:flex; gap:8px; flex-wrap:wrap; justify-content:flex-end;">
          ${mine.length ? `<button type="button" id="lifeosSyncClearBtn" style="color:var(--red,#f85149); margin-right:auto;">Discard Pending</button>` : ""}
          ${st.needsAuth ? `<button type="button" class="primary" id="lifeosSyncLoginBtn">Sign In</button>` : ""}
          <button type="button" class="primary" id="lifeosSyncNowBtn">${st.syncing ? "Syncing…" : "Sync Now"}</button>
          <button type="button" id="lifeosSyncCloseBtn">Close</button>
        </div>
      </div>
    `;
    document.body.appendChild(backdrop);

    const msg = backdrop.querySelector("#lifeosSyncModalMsg");
    backdrop.querySelector("#lifeosSyncCloseBtn").onclick = () => backdrop.remove();
    backdrop.onclick = (e) => { if (e.target === backdrop) backdrop.remove(); };

    const loginBtn = backdrop.querySelector("#lifeosSyncLoginBtn");
    if (loginBtn) {
      loginBtn.onclick = () => {
        const next = encodeURIComponent(window.location.pathname + window.location.search);
        window.location.href = `login.html?next=${next}`;
      };
    }

    const clearBtn = backdrop.querySelector("#lifeosSyncClearBtn");
    if (clearBtn) {
      clearBtn.onclick = async () => {
        if (!confirm("Discard pending offline edits for this profile? This cannot be undone.")) return;
        const all = await loadOutbox();
        const kept = all.filter(x => x.user && currentServerUser && x.user !== currentServerUser);
        await saveOutbox(kept);
        backdrop.remove();
      };
    }

    backdrop.querySelector("#lifeosSyncNowBtn").onclick = async () => {
      msg.style.color = "var(--text-muted,#8b949e)";
      msg.textContent = "Checking home server…";
      const out = await flushOutbox({ silent: false });
      if (out && out.offline) {
        msg.style.color = "var(--yellow,#d29922)";
        msg.textContent = "Home server is still unreachable. Will auto-sync when it comes back online.";
      } else if (out && out.needsAuth) {
        msg.style.color = "var(--yellow,#d29922)";
        msg.textContent = "Server is back! Please sign in to flush your pending edits.";
      } else if (out && out.ok) {
        msg.style.color = "var(--green,#3fb950)";
        msg.textContent = out.flushed > 0 ? `Synced ${out.flushed} edit(s)! Refreshing…` : "Connected & up to date!";
        setTimeout(() => { backdrop.remove(); if (out.flushed > 0) window.location.reload(); }, 700);
      } else {
        msg.style.color = "var(--red,#f85149)";
        msg.textContent = lastSyncError || "Sync could not complete.";
      }
    };
  }

  function openLocalDataModal() {
    if (document.getElementById("lifeosLocalDataBackdrop")) return;
    if (!document.getElementById("lifeos-session-styles") && !document.getElementById("lifeos-local-modal-styles")) {
      const st = document.createElement("style");
      st.id = "lifeos-local-modal-styles";
      st.textContent = `
        .lifeos-pin-backdrop { position:fixed; inset:0; background:rgba(0,0,0,0.55); display:flex; align-items:center; justify-content:center; z-index:9999; padding:16px; }
        .lifeos-pin-modal { background:var(--surface,#161b22); border:1px solid var(--border,#2d3540); border-radius:12px; padding:20px; width:100%; max-width:440px; display:flex; flex-direction:column; gap:12px; color:var(--text,#e6edf3); }
      `;
      document.head.appendChild(st);
    }
    const bridge = getBridgeConfig();
    const backdrop = document.createElement("div");
    backdrop.className = "lifeos-pin-backdrop";
    backdrop.id = "lifeosLocalDataBackdrop";

    const bridgeHtml = bridge ? `
      <div style="padding:10px 12px; border-radius:8px; background:var(--bg,#0d1117); border:1px solid var(--border,#2d3540); display:flex; flex-direction:column; gap:8px;">
        <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
          <strong style="font-size:13px; color:var(--green,#3fb950);">Home Server Sync Connected</strong>
          <button type="button" id="lifeosBridgeDisconnectBtn" style="font-size:11px; padding:2px 7px; color:var(--red,#f85149);">Disconnect</button>
        </div>
        <div style="font-size:12px; color:var(--text-muted,#8b949e); line-height:1.4;">
          Server: <code>${escHtml(bridge.serverUrl)}</code><br/>
          Profile: <strong>${escHtml(bridge.displayName || bridge.profileId)}</strong> · Last synced: ${escHtml(formatShortTime(bridge.lastSyncAt))}
        </div>
        <label style="display:flex; align-items:center; gap:7px; font-size:12px; color:var(--text,#e6edf3); cursor:pointer;">
          <input type="checkbox" id="lifeosBridgeAutoChk" ${bridge.autoSync !== false ? "checked" : ""} />
          Auto-sync automatically when home server is reachable
        </label>
        <div style="display:flex; gap:6px; flex-wrap:wrap;">
          <button type="button" class="primary" id="lifeosBridgeSyncNowBtn" style="flex:1;">Sync Now (Merge)</button>
          <button type="button" id="lifeosBridgePushBtn">Push</button>
          <button type="button" id="lifeosBridgePullBtn">Pull</button>
        </div>
      </div>
    ` : `
      <div style="padding:10px 12px; border-radius:8px; background:var(--bg,#0d1117); border:1px solid var(--border,#2d3540); display:flex; flex-direction:column; gap:8px;">
        <strong style="font-size:13px;">Sync with a Home Life OS Server</strong>
        <div style="font-size:12px; color:var(--text-muted,#8b949e); line-height:1.4;">
          Connect this phone to a home <code>server.py</code> (LAN IP or Tailscale URL) to sync your data automatically whenever the server is reachable.
        </div>
        <div style="display:flex; gap:6px;">
          <input type="text" id="lifeosBridgeUrlInp" placeholder="http://192.168.1.50:8765 or https://home.ts.net" style="flex:1; font-size:12.5px;" />
          <button type="button" id="lifeosBridgeTestBtn">Check</button>
        </div>
        <div id="lifeosBridgeLoginWrap" style="display:none; flex-direction:column; gap:6px;">
          <select id="lifeosBridgeProfileSel" style="font-size:12.5px;"></select>
          <input type="password" id="lifeosBridgePinInp" placeholder="Optional PIN (leave blank if none)" style="font-size:12.5px;" />
          <button type="button" class="primary" id="lifeosBridgeConnectBtn">Connect &amp; Sync</button>
        </div>
      </div>
    `;

    backdrop.innerHTML = `
      <div class="lifeos-pin-modal" style="max-width:460px; max-height:90vh; overflow-y:auto;">
        <h3 style="font-size:16px;">On-Device Local Storage</h3>
        <p style="font-size:12.5px; color:var(--text-muted, #8b949e); line-height:1.45;">
          Your Life OS data is stored <strong>100% locally on this device</strong> in browser IndexedDB (never sent to any cloud server). Export a JSON backup periodically or connect to a home Life OS server below.
        </p>
        ${bridgeHtml}
        <div style="display:flex; flex-direction:column; gap:8px;">
          <button type="button" id="lifeosLocalCopyAiBtn" style="border-color:var(--purple, #a371f7); color:var(--purple, #a371f7);">Copy AI Setup / Sync Prompt (Gemini / ChatGPT / Claude)</button>
          <button type="button" id="lifeosLocalTogglePasteBtn">Paste AI JSON Output…</button>
          <div id="lifeosLocalPasteWrap" style="display:none; flex-direction:column; gap:8px; padding:10px; border-radius:8px; background:var(--bg, #0d1117); border:1px solid var(--border, #2d3540);">
            <textarea id="lifeosLocalPasteInp" rows="5" placeholder="Paste the JSON block from Gemini, ChatGPT, or Claude here..." style="width:100%; font-family:monospace; font-size:12.5px; resize:vertical;"></textarea>
            <button type="button" class="primary" id="lifeosLocalApplyPasteBtn">Apply Pasted AI JSON</button>
          </div>
          <button type="button" class="primary" id="lifeosLocalExportBtn">Download JSON Backup</button>
          <label style="display:flex; align-items:center; justify-content:center; padding:8px 12px; border-radius:7px; border:1px solid var(--border, #2d3540); background:var(--surface-2, #1f2630); cursor:pointer; font-size:13px; font-weight:600;">
            Import JSON Backup File
            <input type="file" id="lifeosLocalImportInp" accept="application/json,.json" style="display:none;" />
          </label>
          <button type="button" id="lifeosLocalResetBtn" style="color:var(--red, #f85149);">Reset Local Device Data</button>
        </div>
        <div id="lifeosLocalModalMsg" style="font-size:12px; color:var(--green, #3fb950); min-height:16px;"></div>
        <div style="display:flex; justify-content:flex-end;">
          <button type="button" id="lifeosLocalCloseBtn">Close</button>
        </div>
      </div>
    `;
    document.body.appendChild(backdrop);
    const msg = backdrop.querySelector("#lifeosLocalModalMsg");
    backdrop.querySelector("#lifeosLocalCloseBtn").onclick = () => backdrop.remove();
    backdrop.onclick = (e) => { if (e.target === backdrop) backdrop.remove(); };

    // Wire Home Server Sync Bridge controls
    if (bridge) {
      backdrop.querySelector("#lifeosBridgeAutoChk").onchange = (e) => {
        const cur = getBridgeConfig();
        if (cur) {
          cur.autoSync = Boolean(e.target.checked);
          saveBridgeConfig(cur);
        }
      };
      backdrop.querySelector("#lifeosBridgeDisconnectBtn").onclick = () => {
        if (!confirm("Disconnect this phone from the home server? Your local data stays on this device.")) return;
        saveBridgeConfig(null);
        backdrop.remove();
        openLocalDataModal();
      };
      backdrop.querySelector("#lifeosBridgeSyncNowBtn").onclick = async () => {
        msg.style.color = "var(--text-muted,#8b949e)";
        msg.textContent = "Syncing with home server…";
        try {
          const out = await syncBridgeNow({ strategy: "merge" });
          msg.style.color = "var(--green,#3fb950)";
          msg.textContent = `Synced! Pushed ${(out.pushed && out.pushed.applied || []).length} file(s), pulled ${(out.pulled && out.pulled.count) || 0} file(s). Reloading…`;
          setTimeout(() => window.location.reload(), 700);
        } catch (err) {
          msg.style.color = "var(--red,#f85149)";
          msg.textContent = err.message || "Sync failed";
        }
      };
      backdrop.querySelector("#lifeosBridgePushBtn").onclick = async () => {
        msg.style.color = "var(--text-muted,#8b949e)";
        msg.textContent = "Pushing local data to home server…";
        try {
          const out = await pushLocalToServer({ strategy: "merge" });
          msg.style.color = "var(--green,#3fb950)";
          msg.textContent = `Pushed ${(out.applied || []).length} file(s) to home server.`;
        } catch (err) {
          msg.style.color = "var(--red,#f85149)";
          msg.textContent = err.message || "Push failed";
        }
      };
      backdrop.querySelector("#lifeosBridgePullBtn").onclick = async () => {
        msg.style.color = "var(--text-muted,#8b949e)";
        msg.textContent = "Pulling data from home server…";
        try {
          const out = await pullServerToLocal();
          msg.style.color = "var(--green,#3fb950)";
          msg.textContent = `Pulled ${out.count} file(s) from home server! Reloading…`;
          setTimeout(() => window.location.reload(), 700);
        } catch (err) {
          msg.style.color = "var(--red,#f85149)";
          msg.textContent = err.message || "Pull failed";
        }
      };
    } else {
      const urlInp = backdrop.querySelector("#lifeosBridgeUrlInp");
      const loginWrap = backdrop.querySelector("#lifeosBridgeLoginWrap");
      const profSel = backdrop.querySelector("#lifeosBridgeProfileSel");
      const pinInp = backdrop.querySelector("#lifeosBridgePinInp");
      backdrop.querySelector("#lifeosBridgeTestBtn").onclick = async () => {
        msg.style.color = "var(--text-muted,#8b949e)";
        msg.textContent = "Checking server…";
        try {
          const info = await testServerBridge(urlInp.value);
          urlInp.value = info.serverUrl;
          profSel.innerHTML = info.profiles.map(p =>
            `<option value="${escHtml(p.id)}">${escHtml(p.displayName || p.id)}${p.hasPin ? " (PIN)" : ""}</option>`
          ).join("");
          loginWrap.style.display = "flex";
          msg.style.color = "var(--green,#3fb950)";
          msg.textContent = `Found "${info.householdName}"! Choose your profile and tap Connect & Sync.`;
        } catch (err) {
          msg.style.color = "var(--red,#f85149)";
          msg.textContent = err.message || "Could not reach server. Make sure you're on home Wi-Fi or Tailscale.";
        }
      };
      backdrop.querySelector("#lifeosBridgeConnectBtn").onclick = async () => {
        msg.style.color = "var(--text-muted,#8b949e)";
        msg.textContent = "Connecting and syncing…";
        try {
          await connectServerBridge(urlInp.value, profSel.value, pinInp.value);
          const out = await syncBridgeNow({ strategy: "merge" });
          msg.style.color = "var(--green,#3fb950)";
          msg.textContent = `Connected & synced (${(out.pulled && out.pulled.count) || 0} files)! Reloading…`;
          setTimeout(() => window.location.reload(), 700);
        } catch (err) {
          msg.style.color = "var(--red,#f85149)";
          msg.textContent = err.message || "Connection failed";
        }
      };
    }
    backdrop.querySelector("#lifeosLocalCopyAiBtn").onclick = async () => {
      try {
        const { ok } = await copyAiSetupPrompt();
        msg.style.color = "var(--green, #3fb950)";
        msg.textContent = ok ? "Copied! Paste into Gemini, ChatGPT, or Claude, then paste the JSON back here." : "Prompt ready—clipboard blocked by browser.";
      } catch (e) {
        msg.style.color = "var(--red, #f85149)";
        msg.textContent = "Copy failed: " + e.message;
      }
    };
    backdrop.querySelector("#lifeosLocalTogglePasteBtn").onclick = () => {
      const w = backdrop.querySelector("#lifeosLocalPasteWrap");
      const show = w.style.display === "none";
      w.style.display = show ? "flex" : "none";
      if (show) backdrop.querySelector("#lifeosLocalPasteInp").focus();
    };
    backdrop.querySelector("#lifeosLocalApplyPasteBtn").onclick = async () => {
      try {
        await importAiText(backdrop.querySelector("#lifeosLocalPasteInp").value);
        msg.style.color = "var(--green, #3fb950)";
        msg.textContent = "Applied AI JSON! Reloading...";
        setTimeout(() => window.location.reload(), 600);
      } catch (err) {
        msg.style.color = "var(--red, #f85149)";
        msg.textContent = err.message || "Could not parse pasted JSON";
      }
    };
    backdrop.querySelector("#lifeosLocalExportBtn").onclick = async () => {
      try {
        await downloadLocalBackup();
        msg.style.color = "var(--green, #3fb950)";
        msg.textContent = "Backup downloaded.";
      } catch (e) {
        msg.style.color = "var(--red, #f85149)";
        msg.textContent = "Backup failed: " + e.message;
      }
    };
    backdrop.querySelector("#lifeosLocalImportInp").onchange = async (e) => {
      const f = e.target.files && e.target.files[0];
      if (!f) return;
      try {
        await importLocalBackupFile(f);
        msg.style.color = "var(--green, #3fb950)";
        msg.textContent = "Backup restored! Reloading...";
        setTimeout(() => window.location.reload(), 600);
      } catch (err) {
        msg.style.color = "var(--red, #f85149)";
        msg.textContent = err.message || "Could not import backup";
      }
    };
    backdrop.querySelector("#lifeosLocalResetBtn").onclick = async () => {
      if (!confirm("Erase all local Life OS data on this device? Export a backup first if you want to keep it.")) return;
      await fetch("/api/local/reset", { method: "POST" });
      window.location.href = "login.html";
    };
  }

  window.LIFEOS_LOCAL = {
    detectMode,
    isLocalMode: async () => (await detectMode()) === "local",
    modeSync: () => resolvedMode,
    getSyncStatus,
    flushOutbox,
    openSyncStatusModal,
    getBridgeConfig,
    testServerBridge,
    connectServerBridge,
    pushLocalToServer,
    pullServerToLocal,
    syncBridgeNow,
    downloadBackup: downloadLocalBackup,
    importBackupFile: importLocalBackupFile,
    buildAiSetupPrompt,
    copyAiSetupPrompt,
    importAiText,
    openBackupModal: openLocalDataModal
  };
})();
