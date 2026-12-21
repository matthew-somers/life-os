(function () {
  const SHARED_PATHS = new Set(["/family.html", "/priorities.html", "/child.html", "/meals.html", "/sync.html", "/conflicts.html", "/health.html", "/history.html"]);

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
    const currentPath = window.location.pathname;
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

  function openQuickJump(me, household) {
    if (document.getElementById("lifeosJumpBackdrop")) return;
    const items = [];
    (household?.shared?.modules || []).forEach(m => {
      const archived = m.status === "archived" || m.enabled === false;
      items.push({
        label: m.label,
        href: (m.href || "").replace(/^\//, ""),
        tag: archived ? "Archived Reference" : "Shared"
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
      <div class="lifeos-jump-modal">
        <input type="search" id="lifeosJumpInput" placeholder="Jump to any page (active or archived)..." autocomplete="off" />
        <ul class="lifeos-jump-list" id="lifeosJumpList"></ul>
        <div style="font-size:11px; color:var(--text-muted, #8b949e); display:flex; justify-content:space-between;">
          <span>Press Enter to open top match · Esc to close</span>
          <span>Ctrl+K / ⌘K</span>
        </div>
      </div>
    `;
    document.body.appendChild(backdrop);
    const inp = backdrop.querySelector("#lifeosJumpInput");
    const list = backdrop.querySelector("#lifeosJumpList");

    function renderMatches() {
      const q = inp.value.trim().toLowerCase();
      const matched = items.filter(it => !q || it.label.toLowerCase().includes(q) || it.tag.toLowerCase().includes(q));
      list.innerHTML = matched.length
        ? matched.map(it => `
            <li>
              <a class="lifeos-jump-item" href="${esc(it.href)}">
                <span>${esc(it.label)}</span>
                <span style="font-size:11px; color:var(--text-muted, #8b949e);">${esc(it.tag)}</span>
              </a>
            </li>
          `).join("")
        : `<li style="font-size:12.5px; color:var(--text-muted, #8b949e); padding:8px;">No matching pages.</li>`;
      return matched;
    }

    let currentMatches = renderMatches();
    inp.focus();
    inp.oninput = () => { currentMatches = renderMatches(); };
    inp.onkeydown = (e) => {
      if (e.key === "Escape") backdrop.remove();
      if (e.key === "Enter" && currentMatches.length) {
        window.location.href = currentMatches[0].href;
      }
    };
    backdrop.onclick = (e) => { if (e.target === backdrop) backdrop.remove(); };
  }

  function renderProfilePill(me, household) {
    const actions = document.querySelector(".header-actions");
    if (!actions || document.getElementById("lifeosUserPill")) return;

    const dotCls = me.accent || (me.role === "wallboard" ? "green" : "accent");
    const pill = document.createElement("div");
    pill.id = "lifeosUserPill";
    pill.className = "lifeos-user-pill";
    pill.innerHTML = `
      <span class="lifeos-user-dot ${esc(dotCls)}"></span>
      <span>${esc(me.displayName)}</span>
      <button type="button" class="lifeos-mini-btn" id="lifeosBtnJump" title="Quick jump to any active or archived page (Ctrl+K / ⌘K)">⌘K</button>
      ${me.role !== "wallboard" ? `<button type="button" class="lifeos-mini-btn" id="lifeosBtnPin" title="Set or remove optional login PIN">PIN</button>` : ""}
      <button type="button" class="lifeos-mini-btn" id="lifeosBtnSwitch" title="Switch profile">Switch</button>
    `;
    actions.insertBefore(pill, actions.firstChild);

    pill.querySelector("#lifeosBtnJump").onclick = () => openQuickJump(me, household);
    const pinBtn = pill.querySelector("#lifeosBtnPin");
    if (pinBtn) pinBtn.onclick = () => openPinDialog(me);

    pill.querySelector("#lifeosBtnSwitch").onclick = async () => {
      try { await fetch("/api/auth/logout", { method: "POST" }); } catch {}
      window.location.href = "/login.html";
    };

    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openQuickJump(me, household);
      }
    });
  }

  async function renderRecapBanner(me, household) {
    if (me.role === "wallboard") return;
    const page = window.location.pathname;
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
            ${item.page ? `<a class="lifeos-recap-link" href="${esc(item.page)}">Open →</a>` : ""}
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

  window.LIFEOS_CONTEXT = (async function initSession() {
    injectStyles();
    try {
      const [meRes, hhRes] = await Promise.all([
        fetch("/api/auth/me", { cache: "no-store" }),
        fetch("/api/household", { cache: "no-store" })
      ]);
      if (!meRes.ok) return null;
      const me = await meRes.json();
      const household = hhRes.ok ? await hhRes.json() : null;
      if (!me.authenticated) {
        const next = encodeURIComponent(window.location.pathname + window.location.search);
        window.location.href = `/login.html?next=${next}`;
        return null;
      }
      syncNavAndLabels(me, household);
      renderProfilePill(me, household);
      renderRecapBanner(me, household);
      return { me, household };
    } catch {
      return null;
    }
  })();

  window.LIFEOS_SESSION = window.LIFEOS_CONTEXT.then(ctx => ctx ? ctx.me : null);
})();
