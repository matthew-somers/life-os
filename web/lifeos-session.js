(function () {
  const SHARED_PATHS = new Set([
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

  const TOP_NAV_EXCLUDED_PATHS = new Set([
    "/priorities.html",
    "/shopping.html",
    "/food-reviews.html",
    "/maintenance.html",
    "/storage.html",
    "/pets.html",
    "/vehicles.html",
    "/tech-notes.html",
    "/housing.html",
    "/conflicts.html",
    "/exercises.html",
    "/mental-health.html",
    "/intimacy.html",
    "/family-tree.html",
    "/stats.html",
    "/care-log.html",
    "/romance.html",
    "/history.html",
    "/admin.html",
    "/dashboard-settings.html"
  ]);

  const NAV_PARENT_MAP = {
    "/priorities.html": "/family.html",
    "/shopping.html": "/meals.html",
    "/food-reviews.html": "/meals.html",
    "/maintenance.html": "/house.html",
    "/storage.html": "/house.html",
    "/pets.html": "/house.html",
    "/vehicles.html": "/house.html",
    "/tech-notes.html": "/house.html",
    "/housing.html": "/house.html",
    "/conflicts.html": "/sync.html",
    "/exercises.html": "/health.html",
    "/mental-health.html": "/health.html",
    "/intimacy.html": "/health.html",
    "/family-tree.html": "/contacts.html",
    "/stats.html": "/index.html",
    "/care-log.html": "/index.html",
    "/romance.html": "/index.html"
  };

  const NAV_SUBTAB_GROUPS = {
    "/index.html": ["/index.html", "/stats.html", "/care-log.html", "/romance.html"],
    "/family.html": ["/family.html", "/priorities.html"],
    "/meals.html": ["/meals.html", "/shopping.html", "/food-reviews.html"],
    "/house.html": ["/house.html", "/maintenance.html", "/storage.html", "/pets.html", "/vehicles.html", "/tech-notes.html", "/housing.html"],
    "/sync.html": ["/sync.html", "/conflicts.html"],
    "/health.html": ["/health.html", "/exercises.html", "/mental-health.html", "/intimacy.html"],
    "/contacts.html": ["/contacts.html", "/family-tree.html"]
  };

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, c => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    }[c]));
  }

  function normPath(href) {
    const clean = String(href || "").split("#")[0].split("?")[0].trim();
    if (!clean || clean.startsWith("http://") || clean.startsWith("https://")) return null;
    return clean.startsWith("/") ? clean : "/" + clean;
  }

  function normHrefKey(href) {
    const clean = String(href || "").split("#")[0].trim();
    if (!clean || clean.startsWith("http://") || clean.startsWith("https://")) return null;
    return clean.startsWith("/") ? clean : "/" + clean;
  }

  function pagePath() {
    const p = window.location.pathname || "/";
    if (p.endsWith("/")) return "/";
    const last = p.slice(p.lastIndexOf("/"));
    return last || "/";
  }

  function currentHrefKey() {
    let p = pagePath();
    if (p === "/") p = "/index.html";
    return p + (window.location.search || "");
  }

  function normAiConsentPageKey(raw) {
    const clean = String(raw || "").trim().split("#")[0].trim();
    if (!clean || clean.startsWith("http://") || clean.startsWith("https://") || clean.includes("..")) return "";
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

  function currentAiConsentPageKey() {
    return normAiConsentPageKey(currentHrefKey());
  }

  function relHref(href) {
    return String(href || "").replace(/^\/+/, "");
  }

  const THEME_MODES = ["dark", "light", "colorful"];
  const THEME_STORAGE_KEY = "lifeos_theme";
  const COLORFUL_STORAGE_KEY = "lifeos_colorful_theme";
  const THEMES_STORAGE_KEY = "lifeos_themes";
  const DEFAULT_THEMES = {
    dark: { primary: "#58a6ff", secondary: "#a371f7" },
    light: { primary: "#0969da", secondary: "#8250df" },
    colorful: { primary: "#6366f1", secondary: "#ec4899" }
  };
  const DEFAULT_COLORFUL_THEME = { ...DEFAULT_THEMES.colorful };
  const HEX_COLOR_RE = /^#[0-9a-fA-F]{6}$/;

  function normalizeThemeMode(raw) {
    const v = String(raw || "").trim().toLowerCase();
    return THEME_MODES.includes(v) ? v : "dark";
  }

  function sanitizeThemePair(raw, defaults) {
    const out = { ...defaults };
    if (!raw || typeof raw !== "object") return out;
    const p = String(raw.primary || "").trim();
    const s = String(raw.secondary || "").trim();
    if (HEX_COLOR_RE.test(p)) out.primary = p.toLowerCase();
    if (HEX_COLOR_RE.test(s)) out.secondary = s.toLowerCase();
    return out;
  }

  function sanitizeColorfulPalette(raw) {
    return sanitizeThemePair(raw, DEFAULT_THEMES.colorful);
  }

  function sanitizeAllThemes(raw) {
    const src = (raw && typeof raw === "object") ? raw : {};
    return {
      dark: sanitizeThemePair(src.dark, DEFAULT_THEMES.dark),
      light: sanitizeThemePair(src.light, DEFAULT_THEMES.light),
      colorful: sanitizeThemePair(src.colorful, DEFAULT_THEMES.colorful)
    };
  }

  function hexToRgb(hex) {
    const clean = String(hex || "#6366f1").replace("#", "");
    return {
      r: parseInt(clean.slice(0, 2), 16) || 0,
      g: parseInt(clean.slice(2, 4), 16) || 0,
      b: parseInt(clean.slice(4, 6), 16) || 0
    };
  }

  function rgbToHex(r, g, b) {
    const clamp = (n) => Math.max(0, Math.min(255, Math.round(n)));
    return "#" + [clamp(r), clamp(g), clamp(b)].map(v => v.toString(16).padStart(2, "0")).join("");
  }

  function mixHex(hexA, hexB, weightB) {
    const a = hexToRgb(hexA);
    const b = hexToRgb(hexB);
    const w = Math.max(0, Math.min(1, Number(weightB) || 0));
    return rgbToHex(
      a.r + (b.r - a.r) * w,
      a.g + (b.g - a.g) * w,
      a.b + (b.b - a.b) * w
    );
  }

  function rgbaHex(hex, alpha) {
    const { r, g, b } = hexToRgb(hex);
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
  }

  function relativeLuminance(hex) {
    const { r, g, b } = hexToRgb(hex);
    const toLin = (c) => {
      const s = c / 255;
      return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
    };
    return 0.2126 * toLin(r) + 0.7152 * toLin(g) + 0.0722 * toLin(b);
  }

  function contrastText(hex) {
    return relativeLuminance(hex) < 0.44 ? "#ffffff" : "#111827";
  }

  function readableAccent(hex) {
    const lum = relativeLuminance(hex);
    if (lum > 0.55) return mixHex(hex, "#111827", 0.42);
    if (lum > 0.40) return mixHex(hex, "#111827", 0.24);
    return hex;
  }

  function readableDarkAccent(hex) {
    const lum = relativeLuminance(hex);
    if (lum < 0.08) return mixHex(hex, "#ffffff", 0.48);
    if (lum < 0.16) return mixHex(hex, "#ffffff", 0.28);
    return hex;
  }

  function loadStoredThemeMode() {
    try {
      return normalizeThemeMode(localStorage.getItem(THEME_STORAGE_KEY));
    } catch {
      return "dark";
    }
  }

  function loadStoredThemes() {
    try {
      const raw = localStorage.getItem(THEMES_STORAGE_KEY);
      if (raw) return sanitizeAllThemes(JSON.parse(raw));
    } catch {}
    const out = sanitizeAllThemes({});
    try {
      const legacy = localStorage.getItem(COLORFUL_STORAGE_KEY);
      if (legacy) out.colorful = sanitizeColorfulPalette(JSON.parse(legacy));
    } catch {}
    return out;
  }

  let _currentThemeMode = loadStoredThemeMode();
  let _currentThemes = loadStoredThemes();

  function formatThemeButtonLabel(mode) {
    const m = normalizeThemeMode(mode);
    if (m === "light") return "Theme: Light";
    if (m === "colorful") return "Theme: Colorful";
    return "Theme: Dark";
  }

  function buildAllThemesCss(themes) {
    const all = sanitizeAllThemes(themes);

    // Dark mode custom accents
    const dp = all.dark.primary;
    const ds = all.dark.secondary;
    const dpInk = readableDarkAccent(dp);
    const dsInk = readableDarkAccent(ds);
    const dpContrast = contrastText(dp);
    const darkBorderHover = mixHex("#2d3540", dp, 0.38);

    // Light mode custom accents
    const lp = all.light.primary;
    const ls = all.light.secondary;
    const lpInk = readableAccent(lp);
    const lsInk = readableAccent(ls);
    const lpContrast = contrastText(lp);
    const lightBorderHover = mixHex("#afb8c1", lp, 0.35);

    // Colorful mode full-canvas palette
    const primary = all.colorful.primary;
    const secondary = all.colorful.secondary;
    const primaryInk = readableAccent(primary);
    const secondaryInk = readableAccent(secondary);
    const primaryContrast = contrastText(primary);
    const secondaryContrast = contrastText(secondary);
    const bgSolid = mixHex(primary, "#ffffff", 0.90);
    const bgStart = mixHex(primary, "#ffffff", 0.85);
    const bgEnd = mixHex(secondary, "#ffffff", 0.86);
    const surface = mixHex(primary, "#ffffff", 0.97);
    const surface2 = mixHex(secondary, "#ffffff", 0.91);
    const border = mixHex(primary, "#ffffff", 0.70);
    const borderHover = mixHex(secondary, "#ffffff", 0.48);
    const text = mixHex(primary, "#0f172a", 0.85);
    const textMuted = mixHex(primary, "#475569", 0.74);

    return `
      body:not(.light):not(.colorful) {
        --accent: ${dpInk};
        --accent-soft: ${rgbaHex(dp, 0.15)};
        --purple: ${dsInk};
        --purple-soft: ${rgbaHex(ds, 0.16)};
        --border-hover: ${darkBorderHover};
      }
      body:not(.light):not(.colorful) nav.tabs a.active,
      body:not(.light):not(.colorful) .tab.active,
      body:not(.light):not(.colorful) .lifeos-nav-more-btn.active {
        background: ${dp};
        border-color: ${dp};
        color: ${dpContrast};
      }
      body:not(.light):not(.colorful) button.primary,
      body:not(.light):not(.colorful) .btn.primary {
        background: ${dp};
        border-color: ${dp};
        color: ${dpContrast};
      }
      body.light {
        --accent: ${lpInk};
        --accent-soft: ${rgbaHex(lp, 0.11)};
        --purple: ${lsInk};
        --purple-soft: ${rgbaHex(ls, 0.12)};
        --border-hover: ${lightBorderHover};
      }
      body.light nav.tabs a.active,
      body.light .tab.active,
      body.light .lifeos-nav-more-btn.active {
        background: ${lp};
        border-color: ${lp};
        color: ${lpContrast};
      }
      body.light button.primary,
      body.light .btn.primary {
        background: ${lp};
        border-color: ${lp};
        color: ${lpContrast};
      }
      body.colorful {
        --colorful-primary: ${primary};
        --colorful-secondary: ${secondary};
        --colorful-primary-ink: ${primaryInk};
        --colorful-secondary-ink: ${secondaryInk};
        --colorful-primary-contrast: ${primaryContrast};
        --colorful-secondary-contrast: ${secondaryContrast};
        --bg: ${bgSolid};
        --surface: ${surface};
        --surface-2: ${surface2};
        --border: ${border};
        --border-hover: ${borderHover};
        --text: ${text};
        --text-muted: ${textMuted};
        --accent: ${primaryInk};
        --accent-soft: ${rgbaHex(primary, 0.14)};
        --purple: ${secondaryInk};
        --purple-soft: ${rgbaHex(secondary, 0.15)};
        --green: #15803d;
        --green-soft: rgba(21, 128, 61, 0.12);
        --yellow: #a16207;
        --yellow-soft: rgba(161, 98, 7, 0.13);
        --red: #dc2626;
        --red-soft: rgba(220, 38, 38, 0.12);
        --gray-soft: ${rgbaHex(primary, 0.10)};
        background: linear-gradient(135deg, ${bgStart} 0%, ${bgEnd} 100%) fixed;
        color-scheme: light;
      }
      body.colorful header {
        border-bottom: 2px solid ${rgbaHex(primary, 0.30)};
      }
      body.colorful header .title-group h1 {
        background: linear-gradient(100deg, ${primaryInk}, ${secondaryInk});
        -webkit-background-clip: text;
        background-clip: text;
        color: transparent;
      }
      body.colorful nav.tabs a.active,
      body.colorful .tab.active,
      body.colorful .lifeos-nav-more-btn.active {
        background: linear-gradient(120deg, ${primary}, ${secondary}) !important;
        border-color: transparent !important;
        color: ${primaryContrast} !important;
      }
      body.colorful button.primary,
      body.colorful .btn.primary {
        background: linear-gradient(120deg, ${primary}, ${secondary});
        border-color: transparent;
        color: ${primaryContrast};
      }
      body.colorful button.primary:hover,
      body.colorful .btn.primary:hover {
        filter: brightness(1.06);
      }
      body.colorful .card,
      body.colorful section.card,
      body.colorful .panel,
      body.colorful .goal-card,
      body.colorful .kpi-card {
        box-shadow: 0 2px 10px ${rgbaHex(primary, 0.08)};
      }
      body.colorful .card:hover,
      body.colorful section.card:hover {
        border-color: ${rgbaHex(secondary, 0.48)};
      }
      body.colorful .lifeos-more-menu,
      body.colorful .lifeos-mobile-bar {
        background: ${surface};
        border-color: ${rgbaHex(primary, 0.28)};
      }
      body.colorful input[type="date"],
      body.colorful input[type="time"],
      body.colorful select {
        color-scheme: light;
      }
    `;
  }

  function injectThemeStyles(themes) {
    const all = sanitizeAllThemes(themes || _currentThemes);
    let el = document.getElementById("lifeos-colorful-theme-styles");
    if (!el) {
      el = document.createElement("style");
      el.id = "lifeos-colorful-theme-styles";
      document.head.appendChild(el);
    }
    el.textContent = buildAllThemesCss(all);
  }

  function updateThemeButtons() {
    const label = formatThemeButtonLabel(_currentThemeMode);
    document.querySelectorAll("[data-lifeos-theme-btn]").forEach(btn => {
      btn.textContent = label;
      btn.title = "Switch theme (Dark → Light → Colorful)";
      btn.setAttribute("aria-label", `${label} — click to switch theme`);
    });
  }

  function updateThemeColorMeta() {
    const meta = document.querySelector('meta[name="theme-color"]');
    if (!meta) return;
    if (_currentThemeMode === "light") {
      meta.setAttribute("content", "#f6f8fa");
    } else if (_currentThemeMode === "colorful") {
      meta.setAttribute("content", _currentThemes.colorful.primary || DEFAULT_THEMES.colorful.primary);
    } else {
      meta.setAttribute("content", "#0d1117");
    }
  }

  function applyThemeState() {
    injectThemeStyles(_currentThemes);
    document.body.classList.toggle("light", _currentThemeMode === "light");
    document.body.classList.toggle("colorful", _currentThemeMode === "colorful");
    updateThemeButtons();
    updateThemeColorMeta();
  }

  function persistThemesToStorage() {
    try {
      localStorage.setItem(THEMES_STORAGE_KEY, JSON.stringify(_currentThemes));
      localStorage.setItem(COLORFUL_STORAGE_KEY, JSON.stringify(_currentThemes.colorful));
    } catch {}
  }

  function emitThemeChange() {
    try {
      window.dispatchEvent(new CustomEvent("lifeos-theme-change", {
        detail: {
          mode: _currentThemeMode,
          palette: { ..._currentThemes[_currentThemeMode] },
          themes: sanitizeAllThemes(_currentThemes)
        }
      }));
    } catch {}
  }

  function setThemeMode(mode, opts) {
    const next = normalizeThemeMode(mode);
    _currentThemeMode = next;
    if (!opts || opts.persist !== false) {
      try { localStorage.setItem(THEME_STORAGE_KEY, next); } catch {}
    }
    applyThemeState();
    emitThemeChange();
    return _currentThemeMode;
  }

  function cycleThemeMode() {
    const idx = THEME_MODES.indexOf(_currentThemeMode);
    const next = THEME_MODES[(idx + 1) % THEME_MODES.length];
    return setThemeMode(next);
  }

  function setThemePalette(mode, palette, opts) {
    const m = normalizeThemeMode(mode);
    _currentThemes[m] = sanitizeThemePair(palette, DEFAULT_THEMES[m]);
    if (!opts || opts.persist !== false) {
      persistThemesToStorage();
    }
    applyThemeState();
    emitThemeChange();
    return { ..._currentThemes[m] };
  }

  function setThemes(themesObj, opts) {
    if (themesObj && typeof themesObj === "object") {
      THEME_MODES.forEach(m => {
        if (themesObj[m] && typeof themesObj[m] === "object") {
          _currentThemes[m] = sanitizeThemePair(themesObj[m], DEFAULT_THEMES[m]);
        }
      });
    }
    if (!opts || opts.persist !== false) {
      persistThemesToStorage();
    }
    applyThemeState();
    emitThemeChange();
    return sanitizeAllThemes(_currentThemes);
  }

  function setColorfulPalette(palette, opts) {
    return setThemePalette("colorful", palette, opts);
  }

  window.LIFEOS_THEME = {
    MODES: [...THEME_MODES],
    DEFAULT_THEMES: sanitizeAllThemes(DEFAULT_THEMES),
    DEFAULT_PALETTE: { ...DEFAULT_COLORFUL_THEME },
    getMode: () => _currentThemeMode,
    setMode: (mode, opts) => setThemeMode(mode, opts),
    cycleMode: () => cycleThemeMode(),
    getThemes: () => sanitizeAllThemes(_currentThemes),
    getPalette: (mode) => ({ ..._currentThemes[mode ? normalizeThemeMode(mode) : _currentThemeMode] }),
    setThemePalette: (mode, palette, opts) => setThemePalette(mode, palette, opts),
    setThemes: (themesObj, opts) => setThemes(themesObj, opts),
    setPalette: (palette, opts) => setColorfulPalette(palette, opts),
    apply: () => applyThemeState(),
    sanitizePalette: sanitizeColorfulPalette
  };

  let deferredInstallPrompt = null;
  function registerPwaInstall() {
    if ("serviceWorker" in navigator) {
      const proto = window.location.protocol;
      const host = window.location.hostname;
      if (proto === "https:" || host === "localhost" || host === "127.0.0.1") {
        navigator.serviceWorker.register("./sw.js").catch(() => {});
      }
    }
    window.addEventListener("beforeinstallprompt", (e) => {
      e.preventDefault();
      deferredInstallPrompt = e;
      const btn = document.getElementById("lifeosBtnInstall");
      if (btn) btn.style.display = "inline-flex";
    });
    window.addEventListener("appinstalled", () => {
      deferredInstallPrompt = null;
      const btn = document.getElementById("lifeosBtnInstall");
      if (btn) btn.style.display = "none";
    });
  }

  function injectStyles() {
    if (document.getElementById("lifeos-session-styles")) return;
    const style = document.createElement("style");
    style.id = "lifeos-session-styles";
    style.textContent = `
      header {
        display: flex;
        flex-wrap: wrap;
        justify-content: space-between;
        align-items: center;
        gap: 12px;
        padding-bottom: 16px;
        border-bottom: 1px solid var(--border, #2d3540);
        margin-bottom: 16px;
      }
      header .title-group h1 {
        font-size: 20px;
        font-weight: 650;
        letter-spacing: -0.02em;
        line-height: 1.3;
      }
      header .subtitle-row,
      header .subtitle {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 10px;
        margin-top: 3px;
        font-size: 12px;
        color: var(--text-muted, #8b949e);
      }
      header .header-actions {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
        align-items: center;
      }
      header .header-actions > a[href^="reminder.png"] {
        display: inline-flex;
        align-items: center;
        flex-shrink: 0;
      }
      header .reminder-thumb {
        width: 52px;
        height: 52px;
        border-radius: 10px;
        object-fit: cover;
        object-position: center 35%;
        border: 2px solid var(--accent, #58a6ff);
        flex-shrink: 0;
        display: block;
      }
      @media (max-width: 640px) {
        header {
          gap: 10px;
          padding-bottom: 12px;
        }
        header .reminder-thumb {
          width: 44px;
          height: 44px;
        }
      }
      .lifeos-user-pill {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 9px;
        border-radius: 99px;
        font-size: 12px;
        font-weight: 600;
        background: var(--surface-2, #1f2630);
        border: 1px solid var(--border, #2d3540);
        color: var(--text, #e6edf3);
      }
      .lifeos-user-dot {
        width: 8px;
        height: 8px;
        border-radius: 50%;
        background: var(--accent, #58a6ff);
        flex-shrink: 0;
      }
      .lifeos-user-dot.purple { background: var(--purple, #a371f7); }
      .lifeos-user-dot.green { background: var(--green, #3fb950); }
      .lifeos-user-dot.yellow { background: var(--yellow, #d29922); }
      .lifeos-mini-btn {
        background: transparent;
        border: 1px solid var(--border, #2d3540);
        color: var(--text-muted, #8b949e);
        border-radius: 5px;
        padding: 2px 6px;
        font-size: 11px;
        font-weight: 600;
        cursor: pointer;
      }
      .lifeos-mini-btn:hover {
        color: var(--text, #e6edf3);
        border-color: var(--border-hover, #445060);
      }
      .lifeos-recap-banner {
        background: var(--surface, #161b22);
        border: 1px solid var(--border, #2d3540);
        border-left: 4px solid var(--purple, #a371f7);
        border-radius: 10px;
        padding: 13px 16px;
        margin-bottom: 16px;
        display: flex;
        flex-direction: column;
        gap: 10px;
      }
      .lifeos-recap-head {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
      }
      .lifeos-recap-title {
        font-size: 14px;
        font-weight: 700;
        display: flex;
        align-items: center;
        gap: 8px;
      }
      .lifeos-recap-count {
        font-size: 11px;
        font-weight: 700;
        padding: 2px 8px;
        border-radius: 99px;
        background: var(--purple-soft, rgba(163, 113, 247, 0.16));
        color: var(--purple, #a371f7);
      }
      .lifeos-recap-list {
        list-style: none;
        display: flex;
        flex-direction: column;
        gap: 7px;
        margin: 0;
        padding: 0;
      }
      .lifeos-recap-item {
        display: flex;
        flex-wrap: wrap;
        align-items: baseline;
        gap: 8px;
        font-size: 13px;
        padding: 7px 10px;
        border-radius: 7px;
        background: var(--bg, #0d1117);
        border: 1px solid var(--border, #2d3540);
      }
      .lifeos-recap-actor {
        font-size: 11px;
        font-weight: 700;
        padding: 1px 7px;
        border-radius: 99px;
        background: var(--accent-soft, rgba(88, 166, 255, 0.15));
        color: var(--accent, #58a6ff);
      }
      .lifeos-recap-actor.purple {
        background: var(--purple-soft, rgba(163, 113, 247, 0.15));
        color: var(--purple, #a371f7);
      }
      .lifeos-recap-actor.green {
        background: var(--green-soft, rgba(63, 185, 80, 0.15));
        color: var(--green, #3fb950);
      }
      .lifeos-recap-area {
        font-size: 11px;
        font-weight: 600;
        color: var(--text-muted, #8b949e);
        text-transform: uppercase;
        letter-spacing: 0.04em;
      }
      .lifeos-recap-summary {
        color: var(--text, #e6edf3);
        font-weight: 500;
        flex: 1;
        min-width: 180px;
      }
      .lifeos-recap-details {
        width: 100%;
        padding-left: 16px;
        margin-top: 3px;
        font-size: 12px;
        color: var(--text-muted, #8b949e);
      }
      .lifeos-recap-time {
        font-size: 11px;
        color: var(--text-muted, #8b949e);
        font-family: var(--mono, monospace);
      }
      .lifeos-recap-link {
        font-size: 12px;
        color: var(--accent, #58a6ff);
        text-decoration: none;
        font-weight: 600;
      }
      .lifeos-recap-link:hover { text-decoration: underline; }
      .lifeos-pin-backdrop {
        position: fixed;
        inset: 0;
        background: rgba(0, 0, 0, 0.55);
        display: flex;
        align-items: center;
        justify-content: center;
        z-index: 9999;
        padding: 16px;
      }
      .lifeos-pin-modal {
        background: var(--surface, #161b22);
        border: 1px solid var(--border, #2d3540);
        border-radius: 12px;
        padding: 20px;
        width: 100%;
        max-width: 380px;
        display: flex;
        flex-direction: column;
        gap: 12px;
      }
      .lifeos-jump-modal {
        background: var(--surface, #161b22);
        border: 1px solid var(--border, #2d3540);
        border-radius: 12px;
        padding: 14px;
        width: 100%;
        max-width: 480px;
        display: flex;
        flex-direction: column;
        gap: 10px;
      }
      .lifeos-jump-list {
        list-style: none;
        display: flex;
        flex-direction: column;
        gap: 5px;
        max-height: 320px;
        overflow-y: auto;
        margin: 0;
        padding: 0;
      }
      .lifeos-jump-item {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 8px 10px;
        border-radius: 7px;
        background: var(--bg, #0d1117);
        border: 1px solid var(--border, #2d3540);
        color: var(--text, #e6edf3);
        text-decoration: none;
        font-size: 13px;
        font-weight: 600;
        cursor: pointer;
      }
      .lifeos-jump-item:hover { border-color: var(--accent, #58a6ff); }
      .lifeos-jump-sec {
        font-size: 11px;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: var(--text-muted, #8b949e);
        font-weight: 700;
        padding: 4px 2px 2px;
      }
      .lifeos-more-wrap {
        position: relative;
        display: inline-flex;
        align-items: center;
      }
      .lifeos-more-btn {
        min-width: 34px;
        padding: 5px 10px;
        font-size: 15px;
        font-weight: 700;
        line-height: 1;
        letter-spacing: 0.08em;
      }
      .lifeos-more-menu {
        display: none;
        position: absolute;
        top: calc(100% + 6px);
        right: 0;
        z-index: 950;
        min-width: 175px;
        max-width: calc(100vw - 24px);
        padding: 6px;
        border-radius: 10px;
        background: var(--surface, #161b22);
        border: 1px solid var(--border, #2d3540);
        box-shadow: 0 10px 28px rgba(0, 0, 0, 0.35);
        flex-direction: column;
        gap: 3px;
      }
      .lifeos-more-menu.open {
        display: flex;
      }
      .lifeos-more-menu button {
        width: 100%;
        text-align: left;
        justify-content: flex-start;
        background: transparent !important;
        border: 1px solid transparent !important;
        border-radius: 7px;
        padding: 8px 10px;
        font-size: 13px;
        font-weight: 500;
        color: var(--text, #e6edf3);
        cursor: pointer;
      }
      .lifeos-more-menu button:hover {
        background: var(--surface-2, #1f2630) !important;
        border-color: var(--border, #2d3540) !important;
      }
      .lifeos-more-menu button.danger {
        color: var(--red, #f85149);
        margin-top: 4px;
        border-top: 1px solid var(--border, #2d3540) !important;
        border-top-left-radius: 0;
        border-top-right-radius: 0;
        padding-top: 9px;
      }
      .lifeos-more-menu button.danger:hover {
        background: var(--red-soft, rgba(248, 81, 73, 0.14)) !important;
      }
      .lifeos-more-menu button.lifeos-ai-consent-item {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
      }
      .lifeos-ai-consent-pill {
        font-size: 10.5px;
        font-weight: 700;
        padding: 2px 7px;
        border-radius: 999px;
        border: 1px solid var(--border, #2d3540);
        color: var(--text-muted, #8b949e);
        background: var(--surface-2, #1f2630);
        text-transform: uppercase;
        letter-spacing: 0.03em;
        white-space: nowrap;
      }
      .lifeos-ai-consent-pill.on {
        color: var(--purple, #a371f7);
        background: var(--purple-soft, rgba(163, 113, 247, 0.14));
        border-color: rgba(163, 113, 247, 0.35);
      }
      .lifeos-ai-consent-banner {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 12px;
        margin: 0 0 14px;
        padding: 9px 13px;
        border-radius: 9px;
        border: 1px solid rgba(163, 113, 247, 0.32);
        background: var(--purple-soft, rgba(163, 113, 247, 0.12));
        color: var(--text-muted, #8b949e);
        font-size: 12.5px;
        line-height: 1.45;
      }
      .lifeos-ai-consent-banner strong {
        color: var(--text, #e6edf3);
      }
      .lifeos-ai-consent-banner button {
        font-size: 11.5px;
        padding: 4px 9px;
        flex-shrink: 0;
      }
      nav.tabs[data-lifeos-nav] {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 6px;
        margin-bottom: 16px;
      }
      nav.tabs[data-lifeos-nav] .tab-btn {
        background: transparent;
        border: 1px solid transparent;
        color: var(--text-muted, #8b949e);
        padding: 7px 13px;
        border-radius: 7px;
        font-family: inherit;
        font-size: 13px;
        font-weight: 600;
        line-height: 1.25;
        text-decoration: none;
        display: inline-flex;
        align-items: center;
        gap: 6px;
        cursor: pointer;
        white-space: nowrap;
      }
      nav.tabs[data-lifeos-nav] .tab-btn:hover {
        color: var(--text, #e6edf3);
        border-color: var(--border, #2d3540);
      }
      nav.tabs[data-lifeos-nav] .tab-btn.active {
        background: var(--surface, #161b22);
        border-color: var(--border, #2d3540);
        color: var(--text, #e6edf3);
      }
      nav.sub-tabs {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 6px;
        padding: 6px 10px;
        margin-bottom: 16px;
        background: var(--surface, #161b22);
        border: 1px solid var(--border, #2d3540);
        border-radius: var(--radius, 10px);
      }
      nav.sub-tabs .sub-tabs-label {
        font-size: 11px;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: var(--text-muted, #8b949e);
        margin-right: 4px;
      }
      nav.sub-tabs .sub-tab {
        text-decoration: none;
        color: var(--text-muted, #8b949e);
        font-size: 12.5px;
        font-weight: 600;
        padding: 5px 11px;
        border-radius: 7px;
        border: 1px solid transparent;
        display: inline-flex;
        align-items: center;
        gap: 6px;
      }
      nav.sub-tabs .sub-tab:hover {
        color: var(--text, #e6edf3);
        background: var(--surface-2, #1f2630);
        border-color: var(--border, #2d3540);
      }
      nav.sub-tabs .sub-tab.active {
        color: var(--accent, #58a6ff);
        background: var(--accent-soft, rgba(88, 166, 255, 0.14));
        border-color: var(--accent, #58a6ff);
      }
      .lifeos-cat-more-wrap {
        position: relative;
        display: inline-flex;
        align-items: center;
      }
      .lifeos-cat-more-btn {
        letter-spacing: 0.06em;
      }
      .lifeos-cat-active-dot {
        width: 7px;
        height: 7px;
        border-radius: 50%;
        background: var(--accent, #58a6ff);
        flex-shrink: 0;
      }
      .lifeos-cat-more-menu {
        display: none;
        position: absolute;
        top: calc(100% + 6px);
        left: 0;
        z-index: 940;
        min-width: 220px;
        max-width: calc(100vw - 24px);
        padding: 6px;
        border-radius: 10px;
        background: var(--surface, #161b22);
        border: 1px solid var(--border, #2d3540);
        box-shadow: 0 10px 28px rgba(0, 0, 0, 0.35);
        flex-direction: column;
        gap: 2px;
      }
      .lifeos-cat-more-menu.open {
        display: flex;
      }
      .lifeos-cat-more-sec {
        font-size: 10.5px;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: var(--text-muted, #8b949e);
        padding: 6px 10px 3px;
      }
      .lifeos-cat-more-item {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        padding: 8px 10px;
        border-radius: 7px;
        border: 1px solid transparent;
        color: var(--text, #e6edf3);
        text-decoration: none;
        font-size: 13px;
        font-weight: 500;
        white-space: nowrap;
      }
      .lifeos-cat-more-item:hover {
        background: var(--surface-2, #1f2630);
        border-color: var(--border, #2d3540);
      }
      .lifeos-cat-more-item.active {
        background: var(--accent-soft, rgba(88, 166, 255, 0.14));
        border-color: var(--accent, #58a6ff);
        color: var(--text, #e6edf3);
        font-weight: 650;
      }
      .lifeos-cat-more-tag {
        font-size: 10.5px;
        color: var(--text-muted, #8b949e);
        font-weight: 600;
      }
      .lifeos-cat-limit-row {
        margin-top: 4px;
        padding: 7px 8px 4px;
        border-top: 1px solid var(--border, #2d3540);
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        font-size: 12px;
        color: var(--text-muted, #8b949e);
      }
      .lifeos-cat-limit-controls {
        display: inline-flex;
        align-items: center;
        gap: 4px;
      }
      .lifeos-cat-limit-controls button {
        padding: 2px 7px !important;
        font-size: 12px !important;
        min-width: 24px;
        border-radius: 5px !important;
        background: var(--surface-2, #1f2630) !important;
        border: 1px solid var(--border, #2d3540) !important;
        color: var(--text, #e6edf3) !important;
        cursor: pointer;
        width: auto !important;
        justify-content: center !important;
        text-align: center !important;
      }
      .lifeos-cat-limit-controls button:hover {
        border-color: var(--border-hover, #445060) !important;
      }
      .lifeos-cat-limit-val {
        min-width: 24px;
        text-align: center;
        font-weight: 700;
        color: var(--text, #e6edf3);
        font-family: var(--mono, monospace);
      }
      .lifeos-cat-reorder-btn {
        width: 100%;
        text-align: left;
        background: transparent !important;
        border: 1px solid transparent !important;
        border-radius: 7px;
        padding: 7px 10px;
        font-size: 12.5px;
        font-weight: 600;
        color: var(--accent, #58a6ff) !important;
        cursor: pointer;
        margin-top: 2px;
      }
      .lifeos-cat-reorder-btn:hover {
        background: var(--surface-2, #1f2630) !important;
        border-color: var(--border, #2d3540) !important;
      }
      .lifeos-reorder-modal {
        background: var(--surface, #161b22);
        border: 1px solid var(--border, #2d3540);
        border-radius: 12px;
        padding: 18px;
        width: 100%;
        max-width: 440px;
        max-height: 85vh;
        display: flex;
        flex-direction: column;
        gap: 10px;
      }
      .lifeos-reorder-list {
        list-style: none;
        margin: 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 5px;
        overflow-y: auto;
        max-height: 52vh;
      }
      .lifeos-reorder-item {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        padding: 7px 10px;
        border-radius: 7px;
        background: var(--bg, #0d1117);
        border: 1px solid var(--border, #2d3540);
        color: var(--text, #e6edf3);
        font-size: 13px;
        font-weight: 500;
        cursor: grab;
        user-select: none;
      }
      .lifeos-reorder-item.dragging {
        opacity: 0.45;
        border-color: var(--accent, #58a6ff);
      }
      .lifeos-reorder-item.drag-over {
        border-color: var(--accent, #58a6ff);
        box-shadow: 0 -2px 0 0 var(--accent, #58a6ff);
      }
      .lifeos-reorder-left {
        display: flex;
        align-items: center;
        gap: 8px;
        min-width: 0;
        flex: 1;
      }
      .lifeos-reorder-handle {
        color: var(--text-muted, #8b949e);
        font-size: 13px;
        letter-spacing: -1px;
        flex-shrink: 0;
      }
      .lifeos-reorder-label {
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }
      .lifeos-reorder-btns {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        flex-shrink: 0;
      }
      .lifeos-reorder-btns button {
        padding: 2px 7px;
        font-size: 12px;
        min-width: 26px;
        border-radius: 5px;
        background: var(--surface-2, #1f2630);
        border: 1px solid var(--border, #2d3540);
        color: var(--text, #e6edf3);
        cursor: pointer;
      }
      .lifeos-reorder-btns button:disabled {
        opacity: 0.35;
        cursor: default;
      }
      .lifeos-reorder-divider {
        display: flex;
        align-items: center;
        gap: 8px;
        font-size: 11px;
        font-weight: 600;
        color: var(--text-muted, #8b949e);
        padding: 4px 2px;
      }
      .lifeos-reorder-divider::before,
      .lifeos-reorder-divider::after {
        content: "";
        flex: 1;
        height: 1px;
        background: var(--border, #2d3540);
      }
      @media (display-mode: standalone) {
        body {
          padding-top: max(12px, env(safe-area-inset-top, 0px)) !important;
        }
      }
      .lifeos-ios-tip {
        background: var(--surface, #161b22);
        border: 1px solid var(--border, #2d3540);
        border-left: 4px solid var(--accent, #58a6ff);
        border-radius: 10px;
        padding: 10px 14px;
        margin-bottom: 14px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        font-size: 12.5px;
        color: var(--text, #e6edf3);
      }
      .lifeos-mobile-bar {
        display: none;
      }
      @media (max-width: 720px) {
        body { padding-bottom: 76px !important; }
        input:not([type="checkbox"]):not([type="radio"]), select, textarea {
          font-size: 16px !important;
        }
        .lifeos-mobile-bar {
          position: fixed;
          left: 0;
          right: 0;
          bottom: 0;
          z-index: 900;
          display: flex;
          justify-content: space-around;
          align-items: center;
          background: var(--surface, #161b22);
          border-top: 1px solid var(--border, #2d3540);
          padding: 7px 6px calc(7px + env(safe-area-inset-bottom, 0px));
          gap: 4px;
        }
        .lifeos-mobile-bar a, .lifeos-mobile-bar button {
          flex: 1;
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: center;
          gap: 2px;
          padding: 6px 4px;
          border-radius: 8px;
          border: none;
          background: transparent;
          color: var(--text-muted, #8b949e);
          font-size: 11px;
          font-weight: 600;
          text-decoration: none;
          min-height: 44px;
        }
        .lifeos-mobile-bar a.active {
          color: var(--accent, #58a6ff);
          background: var(--accent-soft, rgba(88, 166, 255, 0.14));
        }
      }
    `;
    document.head.appendChild(style);
  }

  function formatStamp(iso) {
    if (!iso) return "";
    try {
      const d = new Date(iso);
      return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
    } catch {
      return iso.slice(0, 16);
    }
  }

  const NAV_MAX_STORAGE_KEY = "lifeos_nav_max_categories";
  const DEFAULT_MAX_NAV_CATEGORIES = 6;
  let _navState = { me: null, household: null };

  function getMaxNavCategories(household) {
    const cfg = household?.ui?.maxNavCategories;
    if (typeof cfg === "number" && Number.isInteger(cfg) && cfg >= 0 && cfg <= 20) {
      try { localStorage.setItem(NAV_MAX_STORAGE_KEY, String(cfg)); } catch {}
      return cfg;
    }
    try {
      const saved = localStorage.getItem(NAV_MAX_STORAGE_KEY);
      if (saved !== null && saved !== "") {
        const parsed = parseInt(saved, 10);
        if (Number.isInteger(parsed) && parsed >= 0 && parsed <= 20) return parsed;
      }
    } catch {}
    return DEFAULT_MAX_NAV_CATEGORIES;
  }

  function setMaxNavCategories(nextVal) {
    const val = Math.max(0, Math.min(20, parseInt(nextVal, 10) || 0));
    try { localStorage.setItem(NAV_MAX_STORAGE_KEY, String(val)); } catch {}
    if (_navState.household) {
      _navState.household.ui = _navState.household.ui || {};
      _navState.household.ui.maxNavCategories = val;
    }
    if (_navState.me && _navState.household) {
      renderStandardNav(_navState.me, _navState.household);
    }
    return fetch("/api/household/ui", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ maxNavCategories: val })
    }).catch(() => {});
  }

  function navOrderStorageKey(me) {
    return "lifeos_nav_order_" + String(me?.id || "default");
  }

  function getNavOrder(me, household) {
    const cfg = household?.ui?.navOrder;
    if (Array.isArray(cfg) && cfg.length) {
      const cleaned = cfg.map(normHrefKey).filter(Boolean);
      try { localStorage.setItem(navOrderStorageKey(me), JSON.stringify(cleaned)); } catch {}
      return cleaned;
    }
    if (Array.isArray(cfg) && cfg.length === 0 && household?.ui && "navOrder" in household.ui) {
      try { localStorage.removeItem(navOrderStorageKey(me)); } catch {}
      return [];
    }
    try {
      const raw = localStorage.getItem(navOrderStorageKey(me));
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) return parsed.map(normHrefKey).filter(Boolean);
      }
    } catch {}
    return [];
  }

  function setNavOrder(orderKeys) {
    const cleaned = Array.isArray(orderKeys) ? orderKeys.map(normHrefKey).filter(Boolean) : [];
    const me = _navState.me;
    const hh = _navState.household;
    if (me) {
      try {
        if (cleaned.length) localStorage.setItem(navOrderStorageKey(me), JSON.stringify(cleaned));
        else localStorage.removeItem(navOrderStorageKey(me));
      } catch {}
    }
    if (hh) {
      hh.ui = hh.ui || {};
      hh.ui.navOrder = cleaned;
    }
    if (me && hh) {
      renderStandardNav(me, hh);
    }
    return fetch("/api/household/ui", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ navOrder: cleaned })
    }).catch(() => {});
  }

  function navLabelsStorageKey(me) {
    return "lifeos_nav_labels_" + String(me?.id || "default");
  }

  function sanitizeNavLabels(raw) {
    const out = {};
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) return out;
    Object.entries(raw).forEach(([k, v]) => {
      const key = normHrefKey(k);
      const val = String(v || "").trim().slice(0, 60);
      if (key && val) out[key] = val;
    });
    return out;
  }

  function getNavLabels(me, household) {
    const cfg = household?.ui?.navLabels;
    if (cfg && typeof cfg === "object" && !Array.isArray(cfg)) {
      const cleaned = sanitizeNavLabels(cfg);
      try {
        if (Object.keys(cleaned).length) localStorage.setItem(navLabelsStorageKey(me), JSON.stringify(cleaned));
        else localStorage.removeItem(navLabelsStorageKey(me));
      } catch {}
      return cleaned;
    }
    try {
      const raw = localStorage.getItem(navLabelsStorageKey(me));
      if (raw) return sanitizeNavLabels(JSON.parse(raw));
    } catch {}
    return {};
  }

  function setNavLabels(labelsMap) {
    const cleaned = sanitizeNavLabels(labelsMap);
    const me = _navState.me;
    const hh = _navState.household;
    if (me) {
      try {
        if (Object.keys(cleaned).length) localStorage.setItem(navLabelsStorageKey(me), JSON.stringify(cleaned));
        else localStorage.removeItem(navLabelsStorageKey(me));
      } catch {}
    }
    if (hh) {
      hh.ui = hh.ui || {};
      hh.ui.navLabels = cleaned;
    }
    if (me && hh) {
      renderStandardNav(me, hh);
    }
    return fetch("/api/household/ui", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ navLabels: cleaned })
    }).catch(() => {});
  }

  function getAiConsentPages(household) {
    const raw = household?.ui?.aiConsentPages;
    if (!Array.isArray(raw)) return [];
    const out = [];
    const seen = new Set();
    raw.forEach(item => {
      const k = normAiConsentPageKey(item);
      if (k && !seen.has(k)) {
        seen.add(k);
        out.push(k);
      }
    });
    return out;
  }

  function isCurrentPageAiConsentRestricted(household) {
    const key = currentAiConsentPageKey();
    if (!key) return false;
    return getAiConsentPages(household).includes(key);
  }

  function setCurrentPageAiConsentRestricted(restricted) {
    const key = currentAiConsentPageKey();
    const hh = _navState.household;
    if (!key || !hh) return;
    const next = Boolean(restricted);
    const cur = getAiConsentPages(hh).filter(k => k !== key);
    if (next) cur.push(key);
    hh.ui = hh.ui || {};
    hh.ui.aiConsentPages = cur;
    syncAiConsentControl();
    fetch("/api/household/ui", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ aiConsentPage: { page: key, restricted: next } })
    })
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (data?.ui && Array.isArray(data.ui.aiConsentPages) && _navState.household) {
          _navState.household.ui = _navState.household.ui || {};
          _navState.household.ui.aiConsentPages = data.ui.aiConsentPages;
          syncAiConsentControl();
        }
      })
      .catch(() => {});
  }

  function syncAiConsentBanner(restricted) {
    const existing = document.getElementById("lifeosAiConsentBanner");
    if (!restricted) {
      if (existing) existing.remove();
      return;
    }
    if (existing) return;
    const banner = document.createElement("div");
    banner.id = "lifeosAiConsentBanner";
    banner.className = "lifeos-ai-consent-banner";
    banner.setAttribute("role", "status");
    banner.innerHTML = `
      <div style="display:flex; align-items:center; gap:9px;">
        <span style="font-size:14px; line-height:1.2;">🔒</span>
        <span><strong>AI Consent Restricted:</strong> AI coaching tools will not read, search, or summarize this page without your explicit consent in conversation.</span>
      </div>
      <button type="button" id="lifeosAiConsentDisableBtn" title="Allow AI coaching tools to read this page by default">Disable</button>
    `;
    banner.querySelector("#lifeosAiConsentDisableBtn").addEventListener("click", () => {
      setCurrentPageAiConsentRestricted(false);
    });
    const nav = document.querySelector('nav.tabs[data-lifeos-nav]') || document.querySelector("nav.tabs");
    const header = document.querySelector("header");
    const anchor = nav || header;
    if (anchor && anchor.parentNode) {
      anchor.parentNode.insertBefore(banner, anchor.nextSibling);
    }
  }

  function syncAiConsentControl() {
    if (_navState.me && _navState.me.role === "child") return;
    const hh = _navState.household;
    if (!hh) return;
    const restricted = isCurrentPageAiConsentRestricted(hh);
    syncAiConsentBanner(restricted);

    const menu = document.getElementById("lifeosMoreMenu");
    if (!menu) return;
    const existing = menu.querySelector("#lifeosAiConsentBtn");
    if (existing) existing.remove();

    const btn = document.createElement("button");
    btn.type = "button";
    btn.id = "lifeosAiConsentBtn";
    btn.className = "lifeos-ai-consent-item";
    btn.setAttribute("role", "menuitemcheckbox");
    btn.setAttribute("aria-checked", restricted ? "true" : "false");
    btn.title = "Default: Not blocked (AI can read). Set to Blocked to require explicit consent in conversation before AI coaching tools read, search, or summarize this page.";
    btn.innerHTML = `
      <span>🔒 AI Consent</span>
      <span class="lifeos-ai-consent-pill${restricted ? " on" : ""}">${restricted ? "Blocked" : "Not blocked"}</span>
    `;
    btn.addEventListener("click", () => {
      setCurrentPageAiConsentRestricted(!isCurrentPageAiConsentRestricted(_navState.household));
    });

    const dangerBtn = menu.querySelector("button.danger");
    if (dangerBtn) {
      menu.insertBefore(btn, dangerBtn);
    } else {
      menu.appendChild(btn);
    }
  }

  function buildStandardNavItems(me, household, ignoreCustomOrder) {
    const items = [];
    const seen = new Set();
    const customLabels = getNavLabels(me, household);
    function addItem(hrefRaw, label, scope) {
      const href = relHref(hrefRaw);
      const key = normHrefKey(hrefRaw);
      const np = normPath(hrefRaw);
      if (!href || !key || seen.has(key) || (np && TOP_NAV_EXCLUDED_PATHS.has(np))) return;
      seen.add(key);
      const defaultLabel = String(label || href);
      items.push({ href, key, path: np, defaultLabel, label: customLabels[key] || defaultLabel, scope });
    }

    const isChild = Boolean(me && me.role === "child");
    const childAllowedSet = isChild ? new Set((me.pages || []).map(normPath).filter(Boolean)) : null;

    const personalNav = (me && me.role !== "wallboard" && !isChild && Array.isArray(me.nav)) ? me.nav : [];
    if (personalNav.length) {
      const homeNav = personalNav[0];
      addItem(homeNav.href || me.home || "index.html", homeNav.label || "Dashboard", "personal");
    }

    const modules = (household?.shared?.modules || []).filter(m => m.enabled !== false && m.status !== "archived");
    modules.forEach(mod => {
      if (isChild && !childAllowedSet.has(normPath(mod.href))) return;
      addItem(mod.href, mod.label, "shared");
    });

    if (isChild) {
      const fallbackLabels = {
        "/child.html": me.displayName || "Child",
        "/family.html": "Family",
        "/meals.html": "Meals",
        "/shopping.html": "Shopping List",
        "/food-reviews.html": "Food Reviews",
        "/media.html": "Media",
        "/references.html": "References",
        "/priorities.html": "Priorities",
        "/contacts.html": "People",
        "/family-tree.html": "Family Tree"
      };
      (me.pages || []).forEach(p => {
        const np = normPath(p);
        if (np) addItem(np, fallbackLabels[np] || np.replace(/^\//, "").replace(/\.html$/, ""), "shared");
      });
    }

    personalNav.slice(1).forEach(n => {
      addItem(n.href, n.label, "personal");
    });

    if (ignoreCustomOrder) return items;

    const savedOrder = getNavOrder(me, household);
    if (!savedOrder.length) return items;

    const rank = new Map();
    savedOrder.forEach((k, idx) => {
      if (!rank.has(k)) rank.set(k, idx);
    });
    return items
      .map((item, idx) => ({ item, idx, r: rank.has(item.key) ? rank.get(item.key) : 10000 + idx }))
      .sort((a, b) => a.r - b.r || a.idx - b.idx)
      .map(x => x.item);
  }

  function openNavReorderModal() {
    if (document.getElementById("lifeosReorderBackdrop")) return;
    const me = _navState.me;
    const household = _navState.household;
    if (!me || !household) return;

    let draft = buildStandardNavItems(me, household, false).slice();
    const maxCats = getMaxNavCategories(household);

    const backdrop = document.createElement("div");
    backdrop.className = "lifeos-pin-backdrop";
    backdrop.id = "lifeosReorderBackdrop";
    backdrop.innerHTML = `
      <div class="lifeos-reorder-modal">
        <div>
          <h3 style="font-size:16px; margin-bottom:3px;">Reorder Category Tabs</h3>
          <p style="font-size:12px; color:var(--text-muted, #8b949e);">
            Drag rows or use ↑ / ↓ to arrange tabs for <strong>${esc(me.displayName || "your profile")}</strong>.
            ${maxCats > 0 ? `Top ${maxCats} stay visible; the rest appear in <strong>...</strong>.` : "All tabs are currently visible."}
          </p>
        </div>
        <ul class="lifeos-reorder-list" id="lifeosReorderList"></ul>
        <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-top:4px;">
          <button type="button" id="lifeosReorderReset" style="font-size:12px;">Reset Default</button>
          <div style="display:flex; gap:8px;">
            <button type="button" id="lifeosReorderCancel">Cancel</button>
            <button type="button" class="primary" id="lifeosReorderSave">Save Order</button>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(backdrop);

    const listEl = backdrop.querySelector("#lifeosReorderList");
    let dragFromIdx = null;

    function renderList() {
      listEl.innerHTML = "";
      draft.forEach((item, idx) => {
        if (maxCats > 0 && idx === maxCats) {
          const div = document.createElement("li");
          div.className = "lifeos-reorder-divider";
          div.textContent = "Shown in ... overflow menu";
          listEl.appendChild(div);
        }
        const li = document.createElement("li");
        li.className = "lifeos-reorder-item";
        li.draggable = true;
        li.dataset.idx = String(idx);
        li.innerHTML = `
          <div class="lifeos-reorder-left">
            <span class="lifeos-reorder-handle" title="Drag to reorder">⋮⋮</span>
            <span class="lifeos-reorder-label">${esc(item.label)}</span>
            ${item.scope === "personal" ? `<span class="lifeos-cat-more-tag">Private</span>` : ""}
          </div>
          <div class="lifeos-reorder-btns">
            <button type="button" data-move="-1" ${idx === 0 ? "disabled" : ""} title="Move up">↑</button>
            <button type="button" data-move="1" ${idx === draft.length - 1 ? "disabled" : ""} title="Move down">↓</button>
          </div>
        `;
        li.querySelectorAll("[data-move]").forEach(btn => {
          btn.addEventListener("click", (e) => {
            e.stopPropagation();
            const delta = parseInt(btn.getAttribute("data-move"), 10);
            const targetIdx = idx + delta;
            if (targetIdx < 0 || targetIdx >= draft.length) return;
            const [moved] = draft.splice(idx, 1);
            draft.splice(targetIdx, 0, moved);
            renderList();
          });
        });
        li.addEventListener("dragstart", (e) => {
          dragFromIdx = idx;
          li.classList.add("dragging");
          if (e.dataTransfer) {
            e.dataTransfer.effectAllowed = "move";
            e.dataTransfer.setData("text/plain", String(idx));
          }
        });
        li.addEventListener("dragend", () => {
          dragFromIdx = null;
          listEl.querySelectorAll(".dragging, .drag-over").forEach(el => el.classList.remove("dragging", "drag-over"));
        });
        li.addEventListener("dragover", (e) => {
          e.preventDefault();
          if (dragFromIdx === null || dragFromIdx === idx) return;
          listEl.querySelectorAll(".drag-over").forEach(el => el.classList.remove("drag-over"));
          li.classList.add("drag-over");
        });
        li.addEventListener("drop", (e) => {
          e.preventDefault();
          if (dragFromIdx === null || dragFromIdx === idx) return;
          const [moved] = draft.splice(dragFromIdx, 1);
          draft.splice(idx, 0, moved);
          dragFromIdx = null;
          renderList();
        });
        listEl.appendChild(li);
      });
    }

    renderList();

    function close() {
      document.removeEventListener("keydown", onEsc);
      backdrop.remove();
    }
    function onEsc(e) {
      if (e.key === "Escape") close();
    }
    document.addEventListener("keydown", onEsc);
    backdrop.addEventListener("click", (e) => { if (e.target === backdrop) close(); });
    backdrop.querySelector("#lifeosReorderCancel").onclick = close;
    backdrop.querySelector("#lifeosReorderReset").onclick = () => {
      draft = buildStandardNavItems(me, household, true).slice();
      renderList();
    };
    backdrop.querySelector("#lifeosReorderSave").onclick = () => {
      const defKeys = buildStandardNavItems(me, household, true).map(i => i.key);
      const curKeys = draft.map(i => i.key);
      const isDefault = defKeys.length === curKeys.length && defKeys.every((k, i) => k === curKeys[i]);
      setNavOrder(isDefault ? [] : curKeys);
      close();
    };
  }

  function openNavRenameModal(initialKey) {
    if (document.getElementById("lifeosRenameBackdrop")) return;
    const me = _navState.me;
    const household = _navState.household;
    if (!me || !household) return;

    const items = buildStandardNavItems(me, household, false);
    if (!items.length) return;
    const activeItem = (initialKey && items.find(i => i.key === initialKey))
      || items.find(isNavItemActive)
      || items[0];

    const backdrop = document.createElement("div");
    backdrop.className = "lifeos-pin-backdrop";
    backdrop.id = "lifeosRenameBackdrop";
    backdrop.innerHTML = `
      <div class="lifeos-pin-modal">
        <div>
          <h3 style="font-size:16px; margin-bottom:3px;">Rename Nav Header Tab</h3>
          <p style="font-size:12px; color:var(--text-muted, #8b949e);">
            Customize the navigation tab label for <strong>${esc(me.displayName || "your profile")}</strong>.
          </p>
        </div>
        <div style="display:flex; flex-direction:column; gap:6px;">
          <label for="lifeosRenameSelect" style="font-size:11.5px; color:var(--text-muted, #8b949e);">Tab</label>
          <select id="lifeosRenameSelect" style="width:100%; padding:8px 10px; border-radius:7px; border:1px solid var(--border, #2d3540); background:var(--bg, #0d1117); color:var(--text, #e6edf3); font-size:13px;"></select>
        </div>
        <div style="display:flex; flex-direction:column; gap:6px;">
          <label for="lifeosRenameInput" style="font-size:11.5px; color:var(--text-muted, #8b949e);">Tab label</label>
          <input type="text" id="lifeosRenameInput" maxlength="60" autocomplete="off" placeholder="Enter tab name..." style="width:100%; padding:8px 10px; border-radius:7px; border:1px solid var(--border, #2d3540); background:var(--bg, #0d1117); color:var(--text, #e6edf3); font-size:13.5px;" />
          <div id="lifeosRenameHint" style="font-size:11.5px; color:var(--text-muted, #8b949e);"></div>
        </div>
        <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-top:4px;">
          <button type="button" id="lifeosRenameReset" style="font-size:12px;">Reset Default</button>
          <div style="display:flex; gap:8px;">
            <button type="button" id="lifeosRenameCancel">Cancel</button>
            <button type="button" class="primary" id="lifeosRenameSave">Save</button>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(backdrop);

    const sel = backdrop.querySelector("#lifeosRenameSelect");
    const inp = backdrop.querySelector("#lifeosRenameInput");
    const hint = backdrop.querySelector("#lifeosRenameHint");
    const resetBtn = backdrop.querySelector("#lifeosRenameReset");

    items.forEach(it => {
      const opt = document.createElement("option");
      opt.value = it.key;
      opt.textContent = it.label + (it.scope === "personal" ? " (Private)" : "") + (isNavItemActive(it) ? " • Current page" : "");
      if (it.key === activeItem.key) opt.selected = true;
      sel.appendChild(opt);
    });

    function getSelectedItem() {
      return items.find(i => i.key === sel.value) || activeItem;
    }

    function syncSelectedUI(selectText) {
      const item = getSelectedItem();
      const labels = getNavLabels(me, household);
      const currentVal = labels[item.key] || item.defaultLabel;
      inp.value = currentVal;
      inp.placeholder = item.defaultLabel;
      const isCustom = Boolean(labels[item.key] && labels[item.key] !== item.defaultLabel);
      hint.textContent = isCustom
        ? `Default name: "${item.defaultLabel}"`
        : `Currently using default name ("${item.defaultLabel}").`;
      resetBtn.disabled = !isCustom;
      if (selectText) {
        inp.focus();
        inp.select();
      }
    }

    syncSelectedUI(true);
    sel.addEventListener("change", () => syncSelectedUI(true));

    function close() {
      document.removeEventListener("keydown", onEsc);
      backdrop.remove();
    }
    function onEsc(e) {
      if (e.key === "Escape") close();
    }
    function saveCurrent() {
      const item = getSelectedItem();
      const next = inp.value.trim().slice(0, 60);
      const labels = Object.assign({}, getNavLabels(me, household));
      if (!next || next === item.defaultLabel) {
        delete labels[item.key];
      } else {
        labels[item.key] = next;
      }
      setNavLabels(labels);
      close();
    }

    document.addEventListener("keydown", onEsc);
    backdrop.addEventListener("click", (e) => { if (e.target === backdrop) close(); });
    backdrop.querySelector("#lifeosRenameCancel").onclick = close;
    resetBtn.onclick = () => {
      const item = getSelectedItem();
      const labels = Object.assign({}, getNavLabels(me, household));
      delete labels[item.key];
      setNavLabels(labels);
      close();
    };
    backdrop.querySelector("#lifeosRenameSave").onclick = saveCurrent;
    inp.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        saveCurrent();
      }
    });
  }

  function isNavItemActive(item) {
    const curFull = currentHrefKey();
    let curPath = pagePath();
    if (curPath === "/") curPath = "/index.html";
    if (item.key.includes("?")) {
      return curFull === item.key;
    }
    if ((curPath === "/stats.html" || curPath === "/care-log.html" || curPath === "/romance.html") && _navState.me?.home) {
      const homePath = normPath(_navState.me.home);
      if (homePath && item.path === homePath) return true;
    }
    return curPath === item.path || NAV_PARENT_MAP[curPath] === item.path;
  }

  function createLimitRowElement(maxCats, totalItems) {
    const row = document.createElement("div");
    row.className = "lifeos-cat-limit-row";
    const labelText = maxCats === 0 ? "All" : String(maxCats);
    row.innerHTML = `
      <span>Max tabs</span>
      <span class="lifeos-cat-limit-controls">
        <button type="button" data-nav-step="-1" title="Show fewer category tabs">−</button>
        <span class="lifeos-cat-limit-val">${esc(labelText)}</span>
        <button type="button" data-nav-step="1" title="Show more category tabs">+</button>
        <button type="button" data-nav-all="1" title="Show all category tabs without overflow">All</button>
      </span>
    `;
    row.addEventListener("click", (e) => {
      e.stopPropagation();
      const stepBtn = e.target.closest("[data-nav-step]");
      if (stepBtn) {
        const delta = parseInt(stepBtn.getAttribute("data-nav-step"), 10);
        const cur = getMaxNavCategories(_navState.household);
        if (cur === 0) {
          const base = Math.max(1, Math.min(20, (totalItems || 8) - 1));
          setMaxNavCategories(delta < 0 ? base : 0);
        } else {
          const next = cur + delta;
          if (next < 1) return;
          setMaxNavCategories(next > 20 ? 0 : next);
        }
        return;
      }
      if (e.target.closest("[data-nav-all]")) {
        const cur = getMaxNavCategories(_navState.household);
        setMaxNavCategories(cur === 0 ? DEFAULT_MAX_NAV_CATEGORIES : 0);
      }
    });
    return row;
  }

  let _catMenuCleanup = null;

  function lastSubtabStorageKey(me) {
    return "lifeos_last_subtab_" + String(me?.id || "default");
  }

  function loadLastSubtabs(me) {
    try {
      const raw = localStorage.getItem(lastSubtabStorageKey(me));
      if (!raw) return {};
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
      const out = {};
      Object.entries(parsed).forEach(([k, v]) => {
        const pk = normPath(k);
        const pv = normPath(v);
        if (pk && pv) out[pk] = pv;
      });
      return out;
    } catch {
      return {};
    }
  }

  function saveLastSubtabs(me, map) {
    try {
      const cleaned = {};
      if (map && typeof map === "object") {
        Object.entries(map).forEach(([k, v]) => {
          const pk = normPath(k);
          const pv = normPath(v);
          if (pk && pv) cleaned[pk] = pv;
        });
      }
      if (Object.keys(cleaned).length) {
        localStorage.setItem(lastSubtabStorageKey(me), JSON.stringify(cleaned));
      } else {
        localStorage.removeItem(lastSubtabStorageKey(me));
      }
    } catch {}
  }

  function computeAllowedPathSets(me, household) {
    const isChild = Boolean(me && me.role === "child");
    const modules = (household?.shared?.modules || []).filter(m => m.enabled !== false && m.status !== "archived");
    let enabledSharedPaths;
    if (isChild) {
      enabledSharedPaths = new Set((me.pages || []).map(normPath).filter(Boolean));
    } else {
      enabledSharedPaths = new Set(modules.map(m => normPath(m.href)).filter(Boolean));
      if (enabledSharedPaths.has("/family.html")) {
        enabledSharedPaths.add("/priorities.html");
      }
      if (enabledSharedPaths.has("/meals.html")) {
        enabledSharedPaths.add("/shopping.html");
        enabledSharedPaths.add("/food-reviews.html");
      }
      if (enabledSharedPaths.has("/house.html")) {
        enabledSharedPaths.add("/maintenance.html");
        enabledSharedPaths.add("/storage.html");
        enabledSharedPaths.add("/pets.html");
        enabledSharedPaths.add("/vehicles.html");
        enabledSharedPaths.add("/tech-notes.html");
      }
      if (enabledSharedPaths.has("/sync.html")) {
        enabledSharedPaths.add("/conflicts.html");
      }
      if (enabledSharedPaths.has("/health.html")) {
        enabledSharedPaths.add("/exercises.html");
        enabledSharedPaths.add("/mental-health.html");
        enabledSharedPaths.add("/intimacy.html");
      }
      if (enabledSharedPaths.has("/contacts.html")) {
        enabledSharedPaths.add("/family-tree.html");
      }
      enabledSharedPaths.add("/history.html");
      enabledSharedPaths.add("/goal-page.html");
      enabledSharedPaths.add("/admin.html");
      enabledSharedPaths.add("/dashboard-settings.html");
    }
    const allowedPrivate = new Set((me?.pages || []).map(normPath).filter(Boolean));
    const allPrivate = new Set();
    (household?.members || []).forEach(m => {
      (m.pages || []).forEach(p => {
        const np = normPath(p);
        if (np && !SHARED_PATHS.has(np)) allPrivate.add(np);
      });
    });
    return { isChild, enabledSharedPaths, allowedPrivate, allPrivate };
  }

  function getValidSubtabsForParent(parentPath, me, household, accessSets) {
    const normParent = normPath(parentPath);
    if (!normParent) return [];
    let candidates = NAV_SUBTAB_GROUPS[normParent];
    if (!candidates && me?.home && normPath(me.home) === normParent) {
      candidates = [normParent, "/stats.html", "/care-log.html", "/romance.html"];
    }
    if (!Array.isArray(candidates) || !candidates.length) return [];
    const { enabledSharedPaths, allowedPrivate, allPrivate } = accessSets || computeAllowedPathSets(me, household);
    return candidates.filter(p => {
      const np = normPath(p);
      if (!np) return false;
      if (allPrivate.has(np) && !allowedPrivate.has(np)) return false;
      if (SHARED_PATHS.has(np) && enabledSharedPaths.size && !enabledSharedPaths.has(np)) return false;
      return true;
    });
  }

  function recordCurrentSubtab(me, household, accessSets) {
    let curPath = pagePath();
    if (curPath === "/") curPath = "/index.html";
    let parentPath = curPath;
    if ((curPath === "/stats.html" || curPath === "/care-log.html" || curPath === "/romance.html") && me?.home) {
      parentPath = normPath(me.home) || "/index.html";
    } else if (NAV_PARENT_MAP[curPath]) {
      parentPath = NAV_PARENT_MAP[curPath];
    }
    const valid = getValidSubtabsForParent(parentPath, me, household, accessSets);
    if (valid.length <= 1 || !valid.includes(curPath)) return;
    const saved = loadLastSubtabs(me);
    if (saved[parentPath] !== curPath) {
      saved[parentPath] = curPath;
      saveLastSubtabs(me, saved);
    }
  }

  function resolveNavItemHref(item, me, household, accessSets) {
    if (!item || item.key.includes("?")) return item?.href || "";
    const valid = getValidSubtabsForParent(item.path, me, household, accessSets);
    if (valid.length <= 1) return item.href;
    const saved = loadLastSubtabs(me);
    const remembered = saved[item.path];
    if (remembered && valid.includes(remembered)) {
      return relHref(remembered);
    }
    if (remembered && !valid.includes(remembered)) {
      delete saved[item.path];
      saveLastSubtabs(me, saved);
    }
    return relHref(valid[0]) || item.href;
  }

  function renderStandardNav(me, household) {
    const navEl = document.querySelector('nav.tabs[data-lifeos-nav]');
    if (!navEl) return;
    if (_catMenuCleanup) {
      _catMenuCleanup();
      _catMenuCleanup = null;
    }

    const accessSets = computeAllowedPathSets(me, household);
    const items = buildStandardNavItems(me, household);
    const maxCats = getMaxNavCategories(household);
    const hasOverflow = maxCats > 0 && items.length > maxCats;
    const visible = hasOverflow ? items.slice(0, maxCats) : items;
    const overflow = hasOverflow ? items.slice(maxCats) : [];

    navEl.innerHTML = "";
    visible.forEach(item => {
      const a = document.createElement("a");
      a.href = resolveNavItemHref(item, me, household, accessSets);
      a.className = "tab-btn" + (isNavItemActive(item) ? " active" : "");
      a.textContent = item.label;
      navEl.appendChild(a);
    });

    if (overflow.length) {
      const activeOverflow = overflow.find(isNavItemActive);
      const wrap = document.createElement("div");
      wrap.className = "lifeos-cat-more-wrap";

      const trigger = document.createElement("button");
      trigger.type = "button";
      trigger.className = "tab-btn lifeos-cat-more-btn" + (activeOverflow ? " active" : "");
      trigger.setAttribute("aria-haspopup", "menu");
      trigger.setAttribute("aria-expanded", "false");
      trigger.title = `More categories (${overflow.length})`;
      if (activeOverflow) {
        trigger.innerHTML = `<span class="lifeos-cat-active-dot"></span><span>${esc(activeOverflow.label)}</span><span style="opacity:0.7;">...</span>`;
      } else {
        trigger.textContent = "...";
      }

      const menu = document.createElement("div");
      menu.className = "lifeos-cat-more-menu";
      menu.setAttribute("role", "menu");

      const sharedOverflow = overflow.filter(i => i.scope === "shared");
      const personalOverflow = overflow.filter(i => i.scope === "personal");

      function appendOverflowGroup(list, heading) {
        if (!list.length) return;
        if (heading) {
          const sec = document.createElement("div");
          sec.className = "lifeos-cat-more-sec";
          sec.textContent = heading;
          menu.appendChild(sec);
        }
        list.forEach(item => {
          const a = document.createElement("a");
          a.href = resolveNavItemHref(item, me, household, accessSets);
          a.className = "lifeos-cat-more-item" + (isNavItemActive(item) ? " active" : "");
          a.setAttribute("role", "menuitem");
          a.innerHTML = `<span>${esc(item.label)}</span>${item.scope === "personal" ? `<span class="lifeos-cat-more-tag">Private</span>` : ""}`;
          menu.appendChild(a);
        });
      }

      if (sharedOverflow.length && personalOverflow.length) {
        appendOverflowGroup(sharedOverflow, "Shared");
        appendOverflowGroup(personalOverflow, "Private");
      } else {
        appendOverflowGroup(overflow, "");
      }

      const settingsBtn = document.createElement("button");
      settingsBtn.type = "button";
      settingsBtn.className = "lifeos-cat-reorder-btn";
      settingsBtn.textContent = "Dashboard Settings";
      settingsBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        setOpen(false);
        window.location.href = "dashboard-settings.html";
      });
      menu.appendChild(settingsBtn);

      wrap.appendChild(trigger);
      wrap.appendChild(menu);
      navEl.appendChild(wrap);

      function setOpen(open) {
        if (open) {
          const rect = trigger.getBoundingClientRect();
          const spaceRight = window.innerWidth - rect.left;
          const flipRight = spaceRight < 240 && rect.right > 240;
          menu.style.left = flipRight ? "auto" : "0";
          menu.style.right = flipRight ? "0" : "auto";
        }
        menu.classList.toggle("open", open);
        trigger.setAttribute("aria-expanded", open ? "true" : "false");
      }

      trigger.addEventListener("click", (e) => {
        e.stopPropagation();
        setOpen(!menu.classList.contains("open"));
      });

      const onDocClick = (e) => {
        if (!wrap.contains(e.target)) setOpen(false);
      };
      const onDocKey = (e) => {
        if (e.key === "Escape") setOpen(false);
      };
      document.addEventListener("click", onDocClick);
      document.addEventListener("keydown", onDocKey);
      _catMenuCleanup = () => {
        document.removeEventListener("click", onDocClick);
        document.removeEventListener("keydown", onDocKey);
      };
    }
  }

  function syncHeaderNavLimitControl() {
    // Nav customization controls (Max Tabs, Reorder Tabs, Rename Nav Tab) now live on dashboard-settings.html.
  }

  function syncNavAndLabels(me, household) {
    _navState = { me, household };
    const accessSets = computeAllowedPathSets(me, household);
    const { isChild, enabledSharedPaths, allowedPrivate, allPrivate } = accessSets;
    if (isChild) {
      ["lifeosDashboardSettingsMenuBtn", "lifeosAdminMenuBtn", "lifeosInterstitialMenuBtn"].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.style.display = "none";
      });
    }

    // Record the currently viewed sub-tab for this top-level nav category
    recordCurrentSubtab(me, household, accessSets);

    // Rebuild standardized <nav class="tabs" data-lifeos-nav="..."> cleanly from household.json + user nav
    renderStandardNav(me, household);
    syncHeaderNavLimitControl();
    syncAiConsentControl();

    // Filter any remaining static links on personal / specialty pages
    document.querySelectorAll("a[href]").forEach(a => {
      if (a.closest('nav.tabs[data-lifeos-nav]')) return;
      const np = normPath(a.getAttribute("href"));
      if (!np) return;
      if (allPrivate.has(np) && !allowedPrivate.has(np)) {
        a.style.display = "none";
      } else if (SHARED_PATHS.has(np) && enabledSharedPaths.size && !enabledSharedPaths.has(np)) {
        a.style.display = "none";
      }
    });

    // Hydrate declarative labels
    const dep = (household?.dependents || [])[0];
    document.querySelectorAll("[data-lifeos-user]").forEach(el => {
      el.textContent = me.displayName || "Member";
    });
    document.querySelectorAll("[data-lifeos-child]").forEach(el => {
      el.textContent = dep?.displayName || "Child";
    });
    document.querySelectorAll("[data-lifeos-household]").forEach(el => {
      el.textContent = household?.householdName || "Family Life OS";
    });
  }

  function openPinDialog(me) {
    const backdrop = document.createElement("div");
    backdrop.className = "lifeos-pin-backdrop";
    backdrop.innerHTML = `
      <div class="lifeos-pin-modal">
        <h3 style="font-size:16px;">Optional PIN for ${esc(me.displayName)}</h3>
        <p style="font-size:12.5px; color:var(--text-muted, #8b949e);">
          ${me.hasPin
            ? "A PIN is currently enabled for your profile. Leave New PIN blank to remove it."
            : "Add an optional 4–16 character PIN when signing in on a new browser or device."}
        </p>
        ${me.hasPin ? `<input type="password" id="lifeosCurPin" placeholder="Current PIN" />` : ""}
        <input type="password" id="lifeosNewPin" placeholder="New PIN (blank to disable)" />
        <div id="lifeosPinMsg" style="font-size:12px; color:var(--red, #f85149);"></div>
        <div style="display:flex; justify-content:flex-end; gap:8px;">
          <button type="button" id="lifeosPinCancel">Cancel</button>
          <button type="button" class="primary" id="lifeosPinSave">Save PIN</button>
        </div>
      </div>
    `;
    document.body.appendChild(backdrop);
    backdrop.querySelector("#lifeosPinCancel").onclick = () => backdrop.remove();
    backdrop.onclick = (e) => { if (e.target === backdrop) backdrop.remove(); };
    backdrop.querySelector("#lifeosPinSave").onclick = async () => {
      const curEl = backdrop.querySelector("#lifeosCurPin");
      const newPin = backdrop.querySelector("#lifeosNewPin").value.trim();
      const msgEl = backdrop.querySelector("#lifeosPinMsg");
      msgEl.textContent = "";
      try {
        const res = await fetch("/api/auth/pin", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ currentPin: curEl ? curEl.value.trim() : "", newPin })
        });
        const out = await res.json();
        if (!res.ok) {
          msgEl.textContent = out.error || "Could not update PIN";
          return;
        }
        me.hasPin = Boolean(out.hasPin);
        backdrop.remove();
      } catch {
        msgEl.textContent = "Server error";
      }
    };
  }

  function injectPwaTags() {
    if (!document.querySelector('link[rel="manifest"]')) {
      const link = document.createElement("link");
      link.rel = "manifest";
      link.href = "manifest.json";
      link.crossOrigin = "use-credentials";
      document.head.appendChild(link);
    } else {
      const link = document.querySelector('link[rel="manifest"]');
      if (link && !link.getAttribute("crossorigin")) {
        link.crossOrigin = "use-credentials";
      }
    }
    if (!document.querySelector('link[rel="apple-touch-icon"]')) {
      const icon = document.createElement("link");
      icon.rel = "apple-touch-icon";
      icon.href = "apple-touch-icon.png";
      document.head.appendChild(icon);
    }
    if (!document.querySelector('meta[name="theme-color"]')) {
      const meta = document.createElement("meta");
      meta.name = "theme-color";
      meta.content = "#0d1117";
      document.head.appendChild(meta);
    }
    if (!document.querySelector('meta[name="apple-mobile-web-app-capable"]')) {
      const m2 = document.createElement("meta");
      m2.name = "apple-mobile-web-app-capable";
      m2.content = "yes";
      document.head.appendChild(m2);
    }
    if (!document.querySelector('meta[name="apple-mobile-web-app-status-bar-style"]')) {
      const m3 = document.createElement("meta");
      m3.name = "apple-mobile-web-app-status-bar-style";
      m3.content = "black-translucent";
      document.head.appendChild(m3);
    }
    if (!document.querySelector('meta[name="apple-mobile-web-app-title"]')) {
      const m4 = document.createElement("meta");
      m4.name = "apple-mobile-web-app-title";
      m4.content = "Life OS";
      document.head.appendChild(m4);
    }
  }

  function isIosBrowserNotStandalone() {
    const ua = navigator.userAgent || "";
    const isIos = /iphone|ipad|ipod/i.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    const isStandalone = Boolean(window.navigator.standalone) || (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches);
    return isIos && !isStandalone;
  }

  function renderIosInstallHint(me) {
    if (!isIosBrowserNotStandalone()) return;
    if (localStorage.getItem("lifeos_ios_install_dismissed") === "1") return;
    if (document.getElementById("lifeosIosTip")) return;
    const page = pagePath();
    if (page !== me.home && page !== "/family.html" && page !== "/") return;

    const tip = document.createElement("div");
    tip.id = "lifeosIosTip";
    tip.className = "lifeos-ios-tip";
    tip.innerHTML = `
      <span><strong>Install on iPhone / iPad:</strong> Tap <strong>Share (↑)</strong> → <strong>Add to Home Screen</strong> for full-screen offline use and persistent local storage.</span>
      <button type="button" class="lifeos-mini-btn" id="lifeosDismissIosTip">Dismiss</button>
    `;
    const anchor = document.querySelector("nav.tabs") || document.querySelector("header");
    if (anchor && anchor.parentNode) {
      anchor.parentNode.insertBefore(tip, anchor.nextSibling);
      tip.querySelector("#lifeosDismissIosTip").onclick = () => {
        try { localStorage.setItem("lifeos_ios_install_dismissed", "1"); } catch {}
        tip.remove();
      };
    }
  }

  function renderMobileBar(me, household) {
    if (document.getElementById("lifeosMobileBar")) return;
    const isChild = Boolean(me && me.role === "child");
    const depName = (household?.dependents || [])[0]?.displayName || "Child";
    const activeModIds = new Set(
      (household?.shared?.modules || [])
        .filter(m => m.enabled !== false && m.status !== "archived")
        .map(m => m.id)
    );
    const cur = pagePath();
    let navItems;
    if (isChild) {
      const shortLabels = {
        "/child.html": (me.displayName || "Me").slice(0, 8),
        "/family.html": "Today",
        "/meals.html": "Meals",
        "/shopping.html": "Shop",
        "/food-reviews.html": "Reviews",
        "/media.html": "Media",
        "/references.html": "Refs",
        "/priorities.html": "Focus",
        "/contacts.html": "Contacts",
        "/family-tree.html": "Family Tree"
      };
      navItems = (me.pages || ["/child.html"]).slice(0, 4).map(p => {
        const np = normPath(p);
        return { href: relHref(np), label: shortLabels[np] || relHref(np).replace(/\.html$/, "").slice(0, 8) };
      });
    } else {
      navItems = [
        { href: "family.html", label: "Today" },
        { href: "priorities.html", label: "Focus" }
      ];
      if (activeModIds.has("child")) {
        navItems.push({ href: "child.html", label: depName.slice(0, 8) });
      } else if (me && me.role !== "wallboard" && me.home) {
        navItems.push({ href: relHref(me.home), label: "Mine" });
      }
      if (activeModIds.has("meals")) {
        navItems.push({ href: "meals.html", label: "Meals" });
      } else if (activeModIds.has("finances")) {
        navItems.push({ href: "finances.html", label: "Money" });
      }
      navItems.push({ href: "history.html", label: "History" });
    }
    const bar = document.createElement("nav");
    bar.id = "lifeosMobileBar";
    bar.className = "lifeos-mobile-bar";
    bar.innerHTML = navItems.map(it => {
      const active = cur === "/" + it.href ? " active" : "";
      return `<a href="${esc(it.href)}" class="${active}">${esc(it.label)}</a>`;
    }).join("") + `<button type="button" id="lifeosMobileSearch">Search</button>`;
    document.body.appendChild(bar);
    bar.querySelector("#lifeosMobileSearch").onclick = () => openQuickJump(me, household);
  }

  function openQuickJump(me, household) {
    if (document.getElementById("lifeosJumpBackdrop")) return;
    const customLabels = getNavLabels(me, household);
    const items = [];
    const seenJump = new Set();
    function pushJump(hrefRaw, defaultLabel, tag) {
      const key = normHrefKey(hrefRaw);
      const href = (hrefRaw || "").replace(/^\//, "");
      if (!href || !key || seenJump.has(key)) return;
      seenJump.add(key);
      items.push({
        label: (key && customLabels[key]) || defaultLabel,
        defaultLabel,
        href,
        tag
      });
    }
    const isChild = Boolean(me && me.role === "child");
    const childAllowedSet = isChild ? new Set((me.pages || []).map(normPath).filter(Boolean)) : null;
    (household?.shared?.modules || []).forEach(m => {
      if (isChild && !childAllowedSet.has(normPath(m.href))) return;
      const archived = m.status === "archived" || m.enabled === false;
      pushJump(m.href, m.label, archived ? "Archived Reference" : "Shared Page");
    });
    if (!isChild) {
      pushJump("/priorities.html", "Priorities", "Family Sub-page");
      pushJump("/shopping.html", "Shopping List", "Meals Sub-page");
      pushJump("/food-reviews.html", "Food Reviews", "Meals Sub-page");
      pushJump("/maintenance.html", "Home Maintenance", "Home Sub-page");
      pushJump("/storage.html", "Home Storage Inventory", "Home Sub-page");
      pushJump("/pets.html", "Pets & Food Schedule", "Home Sub-page");
      pushJump("/vehicles.html", "Vehicles", "Home Sub-page");
      pushJump("/tech-notes.html", "Tech Notes", "Home Sub-page");
      pushJump("/conflicts.html", "Conflicts & Alignment", "Partner Sync Sub-page");
      pushJump("/exercises.html", "Exercises & Routines", "Health Sub-page");
      pushJump("/mental-health.html", "Mental Health", "Health Sub-page");
      pushJump("/intimacy.html", "Intimacy", "Health Sub-page");
      pushJump("/family-tree.html", "Family Tree", "People Sub-page");
      pushJump("/history.html", "History & Audit", "Top Menu");
      pushJump("/dashboard-settings.html", "Dashboard Settings", "Top Menu");
      pushJump("/admin.html", "Admin Settings", "Top Menu");
    }
    if (me && me.role !== "wallboard" && !isChild) {
      (me.nav || []).forEach(n => {
        pushJump(n.href, n.label, `${me.displayName} (Private)`);
      });
      if ((me.pages || []).map(normPath).includes("/housing.html")) {
        pushJump("/housing.html", "Housing Financial Model", "Home Sub-page (Private)");
      }
    }

    const backdrop = document.createElement("div");
    backdrop.className = "lifeos-pin-backdrop";
    backdrop.id = "lifeosJumpBackdrop";
    backdrop.innerHTML = `
      <div class="lifeos-jump-modal" style="max-width:560px;">
        <input type="search" id="lifeosJumpInput" placeholder="Jump to page or search goals, milestones, recipes, agreements..." autocomplete="off" />
        <ul class="lifeos-jump-list" id="lifeosJumpList" style="max-height:380px;"></ul>
        <div style="font-size:11px; color:var(--text-muted, #8b949e); display:flex; justify-content:space-between;">
          <span>Pages + live content search (2+ chars) · Enter to open · Esc to close</span>
          <span>Ctrl+K</span>
        </div>
      </div>
    `;
    document.body.appendChild(backdrop);
    const inp = backdrop.querySelector("#lifeosJumpInput");
    const list = backdrop.querySelector("#lifeosJumpList");
    let currentTargets = [];
    let searchTimer = null;

    function renderCombined(contentHits) {
      const q = inp.value.trim().toLowerCase();
      const matchedPages = items.filter(it => !q || it.label.toLowerCase().includes(q) || (it.defaultLabel || "").toLowerCase().includes(q) || it.tag.toLowerCase().includes(q));
      currentTargets = [];
      let html = "";

      if (matchedPages.length) {
        html += `<li class="lifeos-jump-sec">Pages</li>`;
        matchedPages.forEach(it => {
          currentTargets.push(it.href);
          html += `
            <li>
              <a class="lifeos-jump-item" href="${esc(it.href)}">
                <span>${esc(it.label)}</span>
                <span style="font-size:11px; color:var(--text-muted, #8b949e);">${esc(it.tag)}</span>
              </a>
            </li>
          `;
        });
      }

      if (contentHits && contentHits.length) {
        html += `<li class="lifeos-jump-sec">Matching Content (${contentHits.length})</li>`;
        contentHits.forEach(h => {
          currentTargets.push(h.href);
          html += `
            <li>
              <a class="lifeos-jump-item" href="${esc(h.href)}" style="flex-direction:column; align-items:stretch; gap:3px;">
                <div style="display:flex; justify-content:space-between; gap:8px;">
                  <span>${esc(h.title)}</span>
                  <span style="font-size:11px; color:var(--text-muted, #8b949e);">${esc(h.area)}${h.scope === "personal" ? " · Private" : ""}</span>
                </div>
                ${h.snippet ? `<div style="font-size:11.5px; font-weight:400; color:var(--text-muted, #8b949e);">${esc(h.snippet)}</div>` : ""}
              </a>
            </li>
          `;
        });
      }

      if (!html) {
        html = `<li style="font-size:12.5px; color:var(--text-muted, #8b949e); padding:8px;">No matching pages or records.</li>`;
      }
      list.innerHTML = html;
    }

    renderCombined([]);
    inp.focus();
    inp.oninput = () => {
      const q = inp.value.trim();
      renderCombined([]);
      clearTimeout(searchTimer);
      if (q.length >= 2) {
        searchTimer = setTimeout(async () => {
          try {
            const res = await fetch("/api/search?q=" + encodeURIComponent(q), { cache: "no-store" });
            if (res.ok) {
              const out = await res.json();
              if (inp.value.trim() === q) renderCombined(out.results || []);
            }
          } catch {}
        }, 180);
      }
    };
    inp.onkeydown = (e) => {
      if (e.key === "Escape") backdrop.remove();
      if (e.key === "Enter" && currentTargets.length) {
        window.location.href = currentTargets[0];
      }
    };
    backdrop.onclick = (e) => { if (e.target === backdrop) backdrop.remove(); };
  }

  function renderProfilePill(me, household) {
    const actions = document.querySelector(".header-actions");
    if (!actions || document.getElementById("lifeosUserPill")) return;

    const dotCls = me.accent || (me.role === "wallboard" ? "green" : "accent");
    const isLocal = Boolean(me.localMode);
    const pill = document.createElement("div");
    pill.id = "lifeosUserPill";
    pill.className = "lifeos-user-pill";
    pill.innerHTML = `
      <span class="lifeos-user-dot ${esc(dotCls)}"></span>
      <span>${esc(me.displayName)}</span>
      <button type="button" class="lifeos-mini-btn" id="lifeosBtnInstall" style="display:${deferredInstallPrompt ? "inline-flex" : "none"}; border-color:var(--green, #3fb950); color:var(--green, #3fb950);" title="Install Life OS as an app on this device">Install</button>
      <button type="button" class="lifeos-mini-btn" id="lifeosBtnSync" style="display:none;" title="Offline cache & home server sync status"></button>
      ${isLocal ? `<button type="button" class="lifeos-mini-btn" id="lifeosBtnLocal" title="On-device storage, backups & Home Server Sync Bridge">Local</button>` : ""}
      <button type="button" class="lifeos-mini-btn" id="lifeosBtnJump" title="Search pages, goals, milestones, and records (Ctrl+K)">Search</button>
      ${me.role !== "wallboard" && me.role !== "child" ? `<button type="button" class="lifeos-mini-btn" id="lifeosBtnPin" title="Set or remove optional login PIN">PIN</button>` : ""}
      <button type="button" class="lifeos-mini-btn" id="lifeosBtnSwitch" title="Switch profile">Switch</button>
    `;
    actions.insertBefore(pill, actions.firstChild);

    const installBtn = pill.querySelector("#lifeosBtnInstall");
    if (installBtn) {
      installBtn.onclick = async () => {
        if (!deferredInstallPrompt) return;
        deferredInstallPrompt.prompt();
        try { await deferredInstallPrompt.userChoice; } catch {}
        deferredInstallPrompt = null;
        installBtn.style.display = "none";
      };
    }
    const localBtn = pill.querySelector("#lifeosBtnLocal");
    if (localBtn && window.LIFEOS_LOCAL) {
      localBtn.onclick = () => window.LIFEOS_LOCAL.openBackupModal();
    }

    const syncBtn = pill.querySelector("#lifeosBtnSync");
    if (syncBtn && window.LIFEOS_LOCAL && typeof window.LIFEOS_LOCAL.getSyncStatus === "function") {
      const renderSyncPill = (st) => {
        if (!st) return;
        if (st.mode === "local") {
          if (st.bridge) {
            syncBtn.style.display = "inline-flex";
            syncBtn.style.borderColor = st.syncing ? "var(--accent, #58a6ff)" : "var(--green, #3fb950)";
            syncBtn.style.color = st.syncing ? "var(--accent, #58a6ff)" : "var(--green, #3fb950)";
            syncBtn.textContent = st.syncing ? "Syncing…" : "Server";
            syncBtn.title = `Connected to ${st.bridge.serverUrl} — click to sync`;
          } else {
            syncBtn.style.display = "none";
          }
          return;
        }
        if (st.syncing) {
          syncBtn.style.display = "inline-flex";
          syncBtn.style.borderColor = "var(--accent, #58a6ff)";
          syncBtn.style.color = "var(--accent, #58a6ff)";
          syncBtn.textContent = "Syncing…";
        } else if (st.needsAuth && st.pendingCount > 0) {
          syncBtn.style.display = "inline-flex";
          syncBtn.style.borderColor = "var(--yellow, #d29922)";
          syncBtn.style.color = "var(--yellow, #d29922)";
          syncBtn.textContent = `Sign in (${st.pendingCount})`;
        } else if (st.offline) {
          syncBtn.style.display = "inline-flex";
          syncBtn.style.borderColor = "var(--yellow, #d29922)";
          syncBtn.style.color = "var(--yellow, #d29922)";
          syncBtn.textContent = st.pendingCount > 0 ? `Offline · ${st.pendingCount}` : "Offline";
        } else if (st.pendingCount > 0) {
          syncBtn.style.display = "inline-flex";
          syncBtn.style.borderColor = "var(--accent, #58a6ff)";
          syncBtn.style.color = "var(--accent, #58a6ff)";
          syncBtn.textContent = `Sync (${st.pendingCount})`;
        } else {
          syncBtn.style.display = "none";
        }
      };
      syncBtn.onclick = () => {
        const st = window.LIFEOS_LOCAL.getSyncStatus();
        if (st && st.mode === "local") window.LIFEOS_LOCAL.openBackupModal();
        else window.LIFEOS_LOCAL.openSyncStatusModal();
      };
      renderSyncPill(window.LIFEOS_LOCAL.getSyncStatus());
      window.addEventListener("lifeos:sync-state", (e) => renderSyncPill(e.detail));
      window.addEventListener("lifeos:outbox-flushed", (e) => {
        const n = e && e.detail ? e.detail.flushed : 0;
        if (!n) return;
        syncBtn.style.display = "inline-flex";
        syncBtn.style.borderColor = "var(--green, #3fb950)";
        syncBtn.style.color = "var(--green, #3fb950)";
        syncBtn.textContent = `Synced ${n} ✓`;
        setTimeout(() => renderSyncPill(window.LIFEOS_LOCAL.getSyncStatus()), 2800);
      });
    }
    pill.querySelector("#lifeosBtnJump").onclick = () => openQuickJump(me, household);
    const pinBtn = pill.querySelector("#lifeosBtnPin");
    if (pinBtn) pinBtn.onclick = () => openPinDialog(me);

    pill.querySelector("#lifeosBtnSwitch").onclick = async () => {
      try { await fetch("/api/auth/logout", { method: "POST" }); } catch {}
      window.location.href = "login.html";
    };

    if (isLocal && window.LIFEOS_LOCAL) {
      document.querySelectorAll('a[href="/api/backup"]').forEach(a => {
        a.textContent = "Backup JSON";
        a.title = "Download a local JSON backup of all Life OS data on this device";
        a.onclick = (e) => {
          e.preventDefault();
          window.LIFEOS_LOCAL.downloadBackup();
        };
      });
    }

    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openQuickJump(me, household);
      }
    });
  }

  async function renderRecapBanner(me, household) {
    if (me.role === "wallboard" || me.role === "child") return;
    const page = pagePath();
    if (page !== me.home && page !== "/family.html" && page !== "/") return;

    try {
      const res = await fetch("/api/activity", { cache: "no-store" });
      if (!res.ok) return;
      const data = await res.json();
      if (!data.unreadCount || !Array.isArray(data.unread) || !data.unread.length) return;

      const memberMap = {};
      (household?.members || []).forEach(m => { memberMap[m.id] = m; });
      const depName = (household?.dependents || [])[0]?.displayName || "Child";
      const areaLabels = {
        child: depName,
        goals: "Goals",
        priorities: "Priority Goals",
        finances: "Financial Health",
        house: "Household",
        maintenance: "Home Maintenance",
        storage: "Home Storage",
        pets: "Pets",
        vehicles: "Vehicles",
        "tech-notes": "Tech Notes",
        references: "References",
        exercises: "Exercises",
        "mental-health": "Mental Health",
        intimacy: "Intimacy",
        meals: "Meals",
        "food-reviews": "Food Reviews",
        sync: "Weekly Sync",
        conflicts: "Conflicts",
        family: "Family"
      };

      const banner = document.createElement("section");
      banner.className = "lifeos-recap-banner";
      banner.id = "lifeosRecapBanner";

      const itemsHtml = data.unread.map(item => {
        const mInfo = memberMap[item.actor];
        const actorLabel = mInfo ? mInfo.displayName : (item.actor === "family" ? "Family" : item.actor);
        const actorAccent = mInfo ? (mInfo.accent || "accent") : "green";
        const areaLabel = areaLabels[item.area] || item.area || "Family";
        const details = Array.isArray(item.details) && item.details.length > 1
          ? `<ul class="lifeos-recap-details">${item.details.map(d => `<li>${esc(d)}</li>`).join("")}</ul>`
          : "";
        return `
          <li class="lifeos-recap-item">
            <span class="lifeos-recap-actor ${esc(actorAccent)}">${esc(actorLabel)}</span>
            <span class="lifeos-recap-area">${esc(areaLabel)}</span>
            <span class="lifeos-recap-summary">${esc(item.summary)}</span>
            <span class="lifeos-recap-time">${esc(formatStamp(item.timestamp))}</span>
            ${item.page ? `<a class="lifeos-recap-link" href="${esc(relHref(item.page))}">Open →</a>` : ""}
            ${details}
          </li>
        `;
      }).join("");

      banner.innerHTML = `
        <div class="lifeos-recap-head">
          <div class="lifeos-recap-title">
            <span>Family Updates Since Last Visit</span>
            <span class="lifeos-recap-count">${data.unreadCount} new</span>
          </div>
          <button type="button" class="primary small" id="lifeosMarkSeenBtn">Mark Caught Up</button>
        </div>
        <ul class="lifeos-recap-list">${itemsHtml}</ul>
      `;

      const nav = document.querySelector("nav.tabs");
      const header = document.querySelector("header");
      const anchor = nav || header;
      if (anchor && anchor.parentNode) {
        anchor.parentNode.insertBefore(banner, anchor.nextSibling);
      }

      let markSeenPromise = null;
      const markSeen = (keepalive = false) => {
        if (!markSeenPromise) {
          markSeenPromise = (async () => {
            try {
              const r = await fetch("/api/activity/seen", {
                method: "POST",
                ...(keepalive ? { keepalive: true } : {})
              });
              if (r.ok) banner.remove();
            } catch {}
          })();
        }
        return markSeenPromise;
      };

      banner.querySelector("#lifeosMarkSeenBtn").onclick = () => markSeen();

      if (data.unreadCount === 1 && data.unread.length === 1) {
        const openLink = banner.querySelector(".lifeos-recap-link");
        if (openLink) {
          openLink.addEventListener("click", async (e) => {
            if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) {
              markSeen(true);
              return;
            }
            e.preventDefault();
            await markSeen();
            window.location.href = openLink.href;
          });
          openLink.addEventListener("auxclick", (e) => {
            if (e.button === 1) markSeen(true);
          });
        }
      }
    } catch {}
  }

  function collapseHeaderUtilities() {
    const header = document.querySelector("header");
    const actions = document.querySelector(".header-actions");
    if (!actions || document.getElementById("lifeosMoreWrap")) return;

    // Normalize reminder thumbnail: remove any stray/duplicate thumbs
    // and ensure a single linked thumbnail sits at the far right of .header-actions.
    if (header) {
      header.querySelectorAll("img.reminder-thumb").forEach(img => {
        if (!actions.contains(img)) {
          const parentA = img.closest("a");
          if (parentA && parentA.children.length === 1) parentA.remove();
          else img.remove();
        }
      });
    }
    const existingLinks = Array.from(actions.querySelectorAll('a[href^="reminder.png"]'));
    let reminderLink = existingLinks[0] || (actions.querySelector("img.reminder-thumb")?.closest("a")) || null;
    existingLinks.slice(1).forEach(dup => dup.remove());
    if (!reminderLink) {
      reminderLink = document.createElement("a");
      reminderLink.href = "reminder.png";
      reminderLink.target = "_blank";
      reminderLink.title = "Profile Picture";
      const img = document.createElement("img");
      img.src = "reminder.png";
      img.alt = "Profile Picture";
      img.className = "reminder-thumb";
      img.onerror = () => { img.style.display = "none"; };
      reminderLink.appendChild(img);
      actions.appendChild(reminderLink);
    } else {
      const img = reminderLink.querySelector("img");
      if (img && !img.onerror) {
        img.onerror = () => { img.style.display = "none"; };
      }
      actions.appendChild(reminderLink);
    }

    const overflowIds = [
      "btnReloadDisk", "btnReload", "reloadBtn",
      "btnExport", "btnExportMd", "btnImport",
      "btnTheme", "themeBtn",
      "btnReset", "btnResetInputs"
    ];
    const seen = new Set();
    const toMove = [];
    overflowIds.forEach(id => {
      const btn = actions.querySelector(`#${id}`);
      if (btn && !seen.has(btn)) {
        seen.add(btn);
        toMove.push(btn);
      }
    });
    actions.querySelectorAll("[data-lifeos-overflow]").forEach(btn => {
      if (!seen.has(btn)) {
        seen.add(btn);
        toMove.push(btn);
      }
    });

    const wrap = document.createElement("div");
    wrap.id = "lifeosMoreWrap";
    wrap.className = "lifeos-more-wrap";

    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.id = "lifeosMoreBtn";
    trigger.className = "lifeos-more-btn";
    trigger.textContent = "...";
    trigger.title = "More options";
    trigger.setAttribute("aria-label", "More options");
    trigger.setAttribute("aria-haspopup", "menu");
    trigger.setAttribute("aria-expanded", "false");

    const menu = document.createElement("div");
    menu.id = "lifeosMoreMenu";
    menu.className = "lifeos-more-menu";
    menu.setAttribute("role", "menu");

    const dashSettingsBtn = document.createElement("button");
    dashSettingsBtn.type = "button";
    dashSettingsBtn.id = "lifeosDashboardSettingsMenuBtn";
    dashSettingsBtn.setAttribute("role", "menuitem");
    dashSettingsBtn.textContent = "Dashboard Settings";
    dashSettingsBtn.title = "Open Dashboard Settings (pin/archive pages, max tabs, reorder & rename nav tabs)";
    dashSettingsBtn.addEventListener("click", () => {
      window.location.href = "dashboard-settings.html";
    });
    menu.appendChild(dashSettingsBtn);

    const adminBtn = document.createElement("button");
    adminBtn.type = "button";
    adminBtn.id = "lifeosAdminMenuBtn";
    adminBtn.setAttribute("role", "menuitem");
    adminBtn.textContent = "Admin";
    adminBtn.title = "Open Admin settings (PIN, household metadata, history & audit, reset defaults)";
    adminBtn.addEventListener("click", () => {
      window.location.href = "admin.html";
    });
    menu.appendChild(adminBtn);

    const interstitialBtn = document.createElement("button");
    interstitialBtn.type = "button";
    interstitialBtn.id = "lifeosInterstitialMenuBtn";
    interstitialBtn.setAttribute("role", "menuitem");
    interstitialBtn.textContent = "Interstitial";
    interstitialBtn.title = "Open Life OS loading-screen reminders & phone setup";
    interstitialBtn.addEventListener("click", () => {
      window.location.href = "interstitial.html";
    });
    menu.appendChild(interstitialBtn);

    const hasReload = toMove.some(b => b.id === "btnReloadDisk" || b.id === "btnReload" || b.id === "reloadBtn");
    const hasTheme = toMove.some(b => b.id === "btnTheme" || b.id === "themeBtn");

    toMove.forEach(btn => {
      if (btn.id === "btnTheme" || btn.id === "themeBtn") {
        const cleanBtn = document.createElement("button");
        cleanBtn.type = "button";
        cleanBtn.id = btn.id;
        cleanBtn.setAttribute("role", "menuitem");
        cleanBtn.setAttribute("data-lifeos-theme-btn", "1");
        cleanBtn.textContent = formatThemeButtonLabel(_currentThemeMode);
        cleanBtn.title = "Switch theme (Dark → Light → Colorful)";
        cleanBtn.addEventListener("click", () => cycleThemeMode());
        btn.remove();
        menu.appendChild(cleanBtn);
      } else {
        btn.setAttribute("role", "menuitem");
        menu.appendChild(btn);
      }
    });

    if (!hasReload) {
      const fallbackReload = document.createElement("button");
      fallbackReload.type = "button";
      fallbackReload.id = "lifeosFallbackReloadBtn";
      fallbackReload.setAttribute("role", "menuitem");
      fallbackReload.textContent = "Reload";
      fallbackReload.addEventListener("click", () => window.location.reload());
      menu.appendChild(fallbackReload);
    }

    if (!hasTheme) {
      const fallbackTheme = document.createElement("button");
      fallbackTheme.type = "button";
      fallbackTheme.id = "lifeosFallbackThemeBtn";
      fallbackTheme.setAttribute("role", "menuitem");
      fallbackTheme.setAttribute("data-lifeos-theme-btn", "1");
      fallbackTheme.textContent = formatThemeButtonLabel(_currentThemeMode);
      fallbackTheme.title = "Switch theme (Dark → Light → Colorful)";
      fallbackTheme.addEventListener("click", () => cycleThemeMode());
      menu.appendChild(fallbackTheme);
    }

    wrap.appendChild(trigger);
    wrap.appendChild(menu);

    actions.insertBefore(wrap, reminderLink);

    function setOpen(open) {
      if (open) {
        const rect = trigger.getBoundingClientRect();
        const flipLeft = rect.right < 200;
        menu.style.left = flipLeft ? "0" : "auto";
        menu.style.right = flipLeft ? "auto" : "0";
      }
      menu.classList.toggle("open", open);
      trigger.setAttribute("aria-expanded", open ? "true" : "false");
    }

    trigger.addEventListener("click", (e) => {
      e.stopPropagation();
      setOpen(!menu.classList.contains("open"));
    });

    menu.addEventListener("click", (e) => {
      if (e.target.closest("button")) {
        setTimeout(() => setOpen(false), 0);
      }
    });

    document.addEventListener("click", (e) => {
      if (!wrap.contains(e.target)) setOpen(false);
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") setOpen(false);
    });
  }

  function applyReminderImageMeta(info, userId) {
    const ver = info && info.version ? String(info.version) : "";
    const hasImg = !info || info.source !== "none";
    const qsParts = [];
    if (userId) qsParts.push(`u=${encodeURIComponent(userId)}`);
    if (ver) qsParts.push(`v=${encodeURIComponent(ver)}`);
    const qs = qsParts.length ? `?${qsParts.join("&")}` : "";

    const manifestLink = document.querySelector('link[rel="manifest"]');
    if (manifestLink) {
      manifestLink.crossOrigin = "use-credentials";
      manifestLink.href = `manifest.json${qs}`;
    }

    const appleIcon = document.querySelector('link[rel="apple-touch-icon"]');
    if (appleIcon) {
      appleIcon.href = `apple-touch-icon.png${qs}`;
    }

    const pngFavicon = document.querySelector('link[rel="icon"][type="image/png"]');
    if (pngFavicon) {
      if (hasImg) {
        pngFavicon.href = `reminder.png${qs}`;
      } else {
        pngFavicon.href = `icon-192.png${qs}`;
      }
    }

    const thumbUrl = `reminder.png${qs}`;
    document.querySelectorAll("img.reminder-thumb").forEach(img => {
      const parentA = img.closest("a");
      if (parentA) parentA.href = thumbUrl;
      if (hasImg) {
        img.style.display = "";
        img.onerror = () => { img.style.display = "none"; };
        if (img.getAttribute("src") !== thumbUrl) {
          img.src = thumbUrl;
        }
      } else {
        img.style.display = "none";
      }
    });
  }

  window.LIFEOS_REMINDER = {
    refresh(info, userId) {
      applyReminderImageMeta(info, userId);
    }
  };

  window.LIFEOS_CONTEXT = (async function initSession() {
    injectStyles();
    applyThemeState();
    collapseHeaderUtilities();
    injectPwaTags();
    registerPwaInstall();
    try {
      const [meRes, hhRes] = await Promise.all([
        fetch("/api/auth/me", { cache: "no-store" }),
        fetch("/api/household", { cache: "no-store" })
      ]);
      if (!meRes.ok) return null;
      const me = await meRes.json();
      const household = hhRes.ok ? await hhRes.json() : null;
      if (household && household.ui) {
        if (household.ui.themes) {
          setThemes(household.ui.themes, { persist: true });
        } else if (household.ui.colorfulTheme) {
          setColorfulPalette(household.ui.colorfulTheme, { persist: true });
        }
      }
      if (!me.authenticated) {
        const next = encodeURIComponent(pagePath() + window.location.search);
        window.location.href = `login.html?next=${next}`;
        return null;
      }
      const curPage = pagePath();
      if ((curPage === "/" || curPage === "/index.html") && me.home && me.home !== "/index.html" && !(me.pages || []).includes("/index.html")) {
        window.location.href = relHref(me.home);
        return null;
      }
      syncNavAndLabels(me, household);
      applyReminderImageMeta(me.reminderImage, me.user);
      renderProfilePill(me, household);
      renderMobileBar(me, household);
      renderIosInstallHint(me);
      renderRecapBanner(me, household);
      return { me, household };
    } catch {
      if (window.LIFEOS_SERVER_OFFLINE && !document.getElementById("lifeosOfflineBanner")) {
        const b = document.createElement("div");
        b.id = "lifeosOfflineBanner";
        b.className = "lifeos-recap-banner";
        b.style.borderLeftColor = "var(--yellow, #d29922)";
        b.style.margin = "12px";
        b.innerHTML = `
          <div class="lifeos-recap-head">
            <div class="lifeos-recap-title">Home Life OS Server Offline</div>
            <button type="button" class="lifeos-mini-btn" onclick="window.location.reload()">Retry</button>
          </div>
          <div style="font-size:12.5px; color:var(--text-muted, #8b949e);">
            Could not reach your home server. Connect to home Wi-Fi or Tailscale and tap Retry.
          </div>
        `;
        document.body.insertBefore(b, document.body.firstChild);
      }
      return null;
    }
  })();

  window.LIFEOS_NAV = {
    DEFAULT_MAX_TABS: DEFAULT_MAX_NAV_CATEGORIES,
    getState() {
      return _navState;
    },
    buildItems(ignoreCustomOrder) {
      if (!_navState.me || !_navState.household) return [];
      return buildStandardNavItems(_navState.me, _navState.household, Boolean(ignoreCustomOrder));
    },
    getMaxTabs() {
      return getMaxNavCategories(_navState.household);
    },
    setMaxTabs(nextVal) {
      return setMaxNavCategories(nextVal);
    },
    getNavOrder() {
      if (!_navState.me || !_navState.household) return [];
      return getNavOrder(_navState.me, _navState.household);
    },
    setNavOrder(orderKeys) {
      return setNavOrder(orderKeys);
    },
    getNavLabels() {
      if (!_navState.me || !_navState.household) return {};
      return getNavLabels(_navState.me, _navState.household);
    },
    setNavLabels(labelsMap) {
      return setNavLabels(labelsMap);
    },
    refresh(nextHousehold) {
      if (nextHousehold) _navState.household = nextHousehold;
      if (_navState.me && _navState.household) {
        renderStandardNav(_navState.me, _navState.household);
      }
    }
  };

  window.LIFEOS_SESSION = window.LIFEOS_CONTEXT.then(ctx => ctx ? ctx.me : null);
})();
