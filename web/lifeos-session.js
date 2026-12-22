(function () {
  const SHARED_PATHS = new Set([
    "/family.html",
    "/priorities.html",
    "/child.html",
    "/meals.html",
    "/sync.html",
    "/conflicts.html",
    "/finances.html",
    "/health.html",
    "/history.html",
    "/goal-page.html"
  ]);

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

  function pagePath() {
    const p = window.location.pathname || "/";
    if (p.endsWith("/")) return "/";
    const last = p.slice(p.lastIndexOf("/"));
    return last || "/";
  }

  function relHref(href) {
    return String(href || "").replace(/^\/+/, "");
  }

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

  function syncNavAndLabels(me, household) {
    const currentPath = pagePath();
    const modules = (household?.shared?.modules || []).filter(m => m.enabled !== false && m.status !== "archived");
    const enabledSharedPaths = new Set(modules.map(m => normPath(m.href)).filter(Boolean));
    const allowedPrivate = new Set((me.pages || []).map(normPath).filter(Boolean));
    const allPrivate = new Set();
    (household?.members || []).forEach(m => {
      (m.pages || []).forEach(p => {
        const np = normPath(p);
        if (np && !SHARED_PATHS.has(np)) allPrivate.add(np);
      });
    });

    // Rebuild shared <nav class="tabs" data-lifeos-nav="shared"> cleanly from household.json
    const sharedNav = document.querySelector('nav.tabs[data-lifeos-nav="shared"]');
    if (sharedNav) {
      const links = [];
      modules.forEach(mod => {
        const href = (mod.href || "").replace(/^\//, "");
        const np = normPath(mod.href);
        const active = np === currentPath ? " active" : "";
        links.push(`<a href="${esc(href)}" class="tab-btn${active}">${esc(mod.label)}</a>`);
      });
      if (me.role !== "wallboard" && Array.isArray(me.nav) && me.nav.length) {
        const homeNav = me.nav[0];
        const href = (homeNav.href || me.home || "").replace(/^\//, "");
        links.push(`<a href="${esc(href)}" class="tab-btn">${esc(homeNav.label || `${me.displayName} Dashboard`)} →</a>`);
      }
      sharedNav.innerHTML = links.join("");
    }

    // Filter any remaining static links on personal / specialty pages
    document.querySelectorAll("a[href]").forEach(a => {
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
      document.head.appendChild(link);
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
    const depName = (household?.dependents || [])[0]?.displayName || "Child";
    const activeModIds = new Set(
      (household?.shared?.modules || [])
        .filter(m => m.enabled !== false && m.status !== "archived")
        .map(m => m.id)
    );
    const cur = pagePath();
    const navItems = [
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
    const items = [];
    (household?.shared?.modules || []).forEach(m => {
      const archived = m.status === "archived" || m.enabled === false;
      items.push({
        label: m.label,
        href: (m.href || "").replace(/^\//, ""),
        tag: archived ? "Archived Reference" : "Shared Page"
      });
    });
    if (me && me.role !== "wallboard") {
      (me.nav || []).forEach(n => {
        items.push({
          label: n.label,
          href: (n.href || "").replace(/^\//, ""),
          tag: `${me.displayName} (Private)`
        });
      });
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
      const matchedPages = items.filter(it => !q || it.label.toLowerCase().includes(q) || it.tag.toLowerCase().includes(q));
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
      ${isLocal ? `<button type="button" class="lifeos-mini-btn" id="lifeosBtnLocal" title="100% on-device storage — Export or Import JSON backup">Local</button>` : ""}
      <button type="button" class="lifeos-mini-btn" id="lifeosBtnJump" title="Search pages, goals, milestones, and records (Ctrl+K)">Search</button>
      ${me.role !== "wallboard" ? `<button type="button" class="lifeos-mini-btn" id="lifeosBtnPin" title="Set or remove optional login PIN">PIN</button>` : ""}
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
    if (me.role === "wallboard") return;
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
        meals: "Meals",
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

      banner.querySelector("#lifeosMarkSeenBtn").onclick = async () => {
        try {
          const r = await fetch("/api/activity/seen", { method: "POST" });
          if (r.ok) banner.remove();
        } catch {}
      };
    } catch {}
  }

  function collapseHeaderUtilities() {
    const actions = document.querySelector(".header-actions");
    if (!actions || document.getElementById("lifeosMoreWrap")) return;

    const overflowIds = ["btnReloadDisk", "btnReload", "btnExport", "btnImport", "btnTheme", "btnReset"];
    const toMove = overflowIds
      .map(id => actions.querySelector(`#${id}`))
      .filter(Boolean);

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

    toMove.forEach(btn => {
      btn.setAttribute("role", "menuitem");
      menu.appendChild(btn);
    });

    wrap.appendChild(trigger);
    wrap.appendChild(menu);

    const reminderLink = actions.querySelector('a[href="reminder.png"]');
    if (reminderLink) {
      actions.insertBefore(wrap, reminderLink);
    } else {
      actions.appendChild(wrap);
    }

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

  window.LIFEOS_CONTEXT = (async function initSession() {
    injectStyles();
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

  window.LIFEOS_SESSION = window.LIFEOS_CONTEXT.then(ctx => ctx ? ctx.me : null);
})();
