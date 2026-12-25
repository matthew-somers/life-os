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
    "/house.html",
    "/maintenance.html",
    "/storage.html",
    "/pets.html",
    "/vehicles.html",
    "/tech-notes.html",
    "/contacts.html",
    "/family-tree.html",
    "/media.html",
    "/diary.html",
    "/sync.html",
    "/conflicts.html",
    "/finances.html",
    "/health.html",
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
      { id: "house", label: "Home", href: "/house.html", enabled: true, status: "active" },
      { id: "sync", label: "Partner Sync", href: "/sync.html", enabled: true, status: "active" },
      { id: "conflicts", label: "Conflicts", href: "/conflicts.html", enabled: true, status: "active" },
      { id: "finances", label: "Finance", href: "/finances.html", enabled: true, status: "active" },
      { id: "health", label: "Health", href: "/health.html", enabled: true, status: "active" },
      { id: "contacts", label: "People", href: "/contacts.html", enabled: true, status: "active" },
      { id: "family-tree", label: "Family Tree", href: "/family-tree.html", enabled: true, status: "active" },
      { id: "media", label: "Media", href: "/media.html", enabled: true, status: "active" },
      { id: "diary", label: "Diary", href: "/diary.html", enabled: true, status: "active" }
    ];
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
        pages: ["/index.html", "/stats.html", "/housing.html", "/care-log.html"],
        nav: [
          { href: "index.html", label: "Dashboard" },
          { href: "stats.html", label: "Stats" },
          { href: "care-log.html", label: "Care Log" }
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
      "/api/shared/diary": {
        key: "shared/diary.json",
        area: "diary",
        page: "/diary.html",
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
    "/api/member/diary",
    "/api/shared/meals",
    "/api/shared/shopping",
    "/api/shared/house",
    "/api/shared/maintenance",
    "/api/shared/storage",
    "/api/shared/pets",
    "/api/shared/vehicles",
    "/api/shared/tech-notes",
    "/api/shared/contacts",
    "/api/shared/family-tree",
    "/api/shared/media",
    "/api/shared/diary",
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
      "/api/shared/house",
      "/api/shared/maintenance",
      "/api/shared/storage",
      "/api/shared/pets",
      "/api/shared/vehicles",
      "/api/shared/tech-notes",
      "/api/shared/contacts",
    "/api/shared/family-tree",
      "/api/shared/media",
      "/api/shared/diary",
    "/api/shared/intimacy",
      "/api/shared/priorities",
      "/api/shared/sync",
      "/api/shared/child",
      "/api/shared/finances",
      "/api/shared/conflicts"
    ];
    if (me.role !== "wallboard") {
      urls.push("/api/member/state", "/api/member/diary", "/api/health");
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
