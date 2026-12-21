#!/usr/bin/env python3
"""Token-efficient, privacy-scoped CLI for Family Life OS.

Replaces multi-file raw JSON/Markdown reads and manual activity/history bookkeeping
with compact Markdown briefs, filtered module reads, search, and surgical writes.
Stdlib-only; reuses server.py helpers and enforces the profile privacy firewall in code.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from datetime import datetime, timedelta
from pathlib import Path

# Pre-scan --data-dir BEFORE importing server.py so module-level DATA_DIR resolves cleanly.
def _prescan_data_dir(argv: list[str]) -> str | None:
    for i, arg in enumerate(argv):
        if arg == "--data-dir" and i + 1 < len(argv):
            return argv[i + 1]
        if arg.startswith("--data-dir="):
            return arg.split("=", 1)[1]
    return None


_OVERRIDE_DATA_DIR = _prescan_data_dir(sys.argv[1:])
if _OVERRIDE_DATA_DIR:
    os.environ["LIFE_OS_DATA_DIR"] = _OVERRIDE_DATA_DIR

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import server as srv  # noqa: E402


DONE_STATUSES = {"done", "completed", "archived", "dropped", "cancelled"}
ACTIVE_CONFLICT_STATUSES = {"needs discussion", "experimenting", "open", "active"}


def _die(msg: str, code: int = 2) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def _require_enrolled() -> dict:
    if not srv.HOUSEHOLD_FILE.exists():
        _die(
            f"Household not enrolled yet ({srv.HOUSEHOLD_FILE} not found). "
            "Follow ENROLLMENT_PROMPT.md to initialize Life OS."
        )
    return srv.load_household()


def _resolve_profile(hh: dict, profile_id: str) -> tuple[str, dict | None]:
    """Validate profile_id and enforce member vs. family wallboard boundary."""
    pid = str(profile_id or "").strip()
    if not pid:
        _die("Missing --profile (expected a configured member id or 'family').")
    member = srv.get_member(hh, pid)
    if member:
        return pid, member
    wb_id = srv.get_wallboard_id(hh) or "family"
    if pid == wb_id or pid == "family":
        return wb_id, None
    valid = sorted(srv.get_all_profile_ids(hh))
    _die(f"Unknown profile '{pid}'. Valid profiles: {', '.join(valid)}")
    return pid, None  # unreachable


def _require_member_profile(hh: dict, profile_id: str) -> tuple[str, dict]:
    pid, member = _resolve_profile(hh, profile_id)
    if not member:
        _die(f"Profile '{pid}' is shared/family-only and cannot access personal member data.")
    return pid, member


def _clip_md(text: str, max_chars: int, label: str = "") -> str:
    clean = text.strip()
    if not clean:
        return ""
    if len(clean) <= max_chars:
        return clean
    cut = clean[:max_chars].rsplit("\n", 1)[0].rstrip()
    if not cut:
        cut = clean[:max_chars].rstrip()
    rem = len(clean) - len(cut)
    note = f"\n_(…truncated {rem} chars; use `read --module {label} --all` for full text)_" if label else "\n_(…truncated)_"
    return cut + note


def _summarize_health(hh: dict, member: dict, days: int = 7) -> dict | None:
    h_meta = member.get("health") or {}
    if not h_meta.get("enabled", True):
        return None
    if not srv.HEALTH_FILE.exists():
        return None
    health = srv.load_health(hh)
    uid = str(member["id"])
    udata = (health.get("users") or {}).get(uid) or {}
    daily = udata.get("daily") or {}
    workouts = udata.get("workouts") or []

    cutoff = (datetime.now().astimezone() - timedelta(days=max(1, days))).strftime("%Y-%m-%d")
    recent_dates = sorted(d for d in daily.keys() if str(d) >= cutoff)

    weights = [(d, daily[d].get("weightLbs")) for d in sorted(daily.keys()) if daily[d].get("weightLbs") is not None]
    steps = [daily[d].get("steps") for d in recent_dates if daily[d].get("steps") is not None]
    sleeps = [daily[d].get("sleepHours") for d in recent_dates if daily[d].get("sleepHours") is not None]
    recent_workouts = [w for w in workouts if isinstance(w, dict) and str(w.get("date") or w.get("start") or "")[:10] >= cutoff]

    out: dict = {
        "days": days,
        "latestWeight": {"date": weights[-1][0], "lbs": weights[-1][1]} if weights else None,
        "avgSteps": round(sum(steps) / len(steps)) if steps else None,
        "avgSleepHours": round(sum(sleeps) / len(sleeps), 1) if sleeps else None,
        "workoutCount": len(recent_workouts),
        "recentWorkouts": [
            {
                "date": str(w.get("date") or w.get("start") or "")[:10],
                "type": w.get("type") or w.get("title") or "Workout",
                "minutes": w.get("durationMin") or w.get("minutes"),
            }
            for w in recent_workouts[:5]
        ],
    }
    if h_meta.get("trackCycle") and udata.get("cycle"):
        cyc = srv.compute_cycle_summary(udata.get("cycle"))
        if cyc:
            out["cycle"] = {
                "cycleDay": cyc.get("cycleDay"),
                "phase": cyc.get("phase"),
                "nextPeriod": cyc.get("predictedNextStart"),
            }
    return out


def _get_unread_activity(hh: dict, member_id: str, mark_seen: bool = False) -> tuple[list[dict], str]:
    act = srv.load_activity(hh)
    last_seen = str((act.get("lastSeen") or {}).get(member_id) or "")
    entries = act.get("entries") or []
    unread = [
        e
        for e in entries
        if isinstance(e, dict)
        and str(e.get("actor") or "") != member_id
        and str(e.get("timestamp") or "") > last_seen
    ]
    new_ts = last_seen
    if mark_seen:
        new_ts = srv.now_iso_ms()
        act.setdefault("lastSeen", {})[member_id] = new_ts
        act["updatedAt"] = new_ts
        srv.atomic_write_json(srv.ACTIVITY_FILE, act)
    return unread, new_ts


def _load_coach_brief(member: dict, max_chars: int = 1800) -> tuple[str, str]:
    """Prefer hot coach_rules.md if present; fall back to clipped coach_notes.md."""
    rules_path = srv.get_member_file(member, "coach_rules.md")
    notes_path = srv.get_member_file(member, "coach_notes.md")
    if rules_path.exists():
        text = rules_path.read_text(encoding="utf-8")
        return "coach_rules.md", _clip_md(text, max_chars, "coach")
    if notes_path.exists():
        text = notes_path.read_text(encoding="utf-8")
        return "coach_notes.md", _clip_md(text, max_chars, "coach")
    return "", ""


def _today_meal_line(meals: dict) -> str | None:
    day_name = datetime.now().astimezone().strftime("%A").lower()
    short_name = day_name[:3]
    for d in meals.get("days") or []:
        if not isinstance(d, dict):
            continue
        dn = str(d.get("day") or "").strip().lower()
        if dn == day_name or dn.startswith(short_name):
            parts = []
            for k in ("breakfast", "lunch", "dinner", "child", "notes"):
                v = str(d.get(k) or "").strip()
                if v:
                    parts.append(f"{k}: {srv._trunc(v, 50)}")
            if parts:
                return f"{d.get('day')}: " + " | ".join(parts)
    return None


def _build_brief_data(hh: dict, pid: str, member: dict | None, days: int, mark_seen: bool) -> dict:
    shared_mods = [
        m.get("id")
        for m in ((hh.get("shared") or {}).get("modules") or [])
        if isinstance(m, dict) and m.get("enabled", True) and m.get("id")
    ]
    brief: dict = {
        "generatedAt": srv.now_iso(),
        "date": srv.today_local(),
        "weekday": datetime.now().astimezone().strftime("%A"),
        "household": hh.get("householdName", "Family Life OS"),
        "profile": {
            "id": pid,
            "displayName": member.get("displayName", pid) if member else "Family (Shared)",
            "mode": "member" if member else "family",
            "sharedModules": shared_mods,
        },
    }

    # Unread partner updates (member) or recent shared activity (family)
    if member:
        unread, new_seen = _get_unread_activity(hh, pid, mark_seen=mark_seen)
        brief["unreadPartnerUpdates"] = [
            {
                "timestamp": str(e.get("timestamp") or "")[:16],
                "actor": e.get("actor"),
                "area": e.get("area"),
                "summary": e.get("summary"),
            }
            for e in unread[:12]
        ]
        brief["unreadTotal"] = len(unread)
        brief["markedSeenAt"] = new_seen if mark_seen else None
    else:
        act = srv.load_activity(hh)
        cutoff = (datetime.now().astimezone() - timedelta(days=max(1, days))).isoformat(timespec="seconds")
        recent = [e for e in (act.get("entries") or []) if isinstance(e, dict) and str(e.get("timestamp") or "") >= cutoff]
        brief["recentActivity"] = [
            {
                "timestamp": str(e.get("timestamp") or "")[:16],
                "actor": e.get("actor"),
                "area": e.get("area"),
                "summary": e.get("summary"),
            }
            for e in recent[:8]
        ]

    # Shared: priorities (active only)
    prios = srv.load_json(srv.PRIORITIES_FILE, {})
    active_prios = [g for g in (prios.get("goals") or []) if isinstance(g, dict) and g.get("bucket") == "active"]
    brief["sharedPriorities"] = {
        "activeCount": len(active_prios),
        "maxActive": int(prios.get("maxActive") or 3),
        "context": srv._trunc(prios.get("currentContext") or "", 140),
        "active": [
            {
                "id": g.get("id"),
                "title": g.get("title"),
                "nextAction": srv._trunc(g.get("nextAction") or "", 90),
            }
            for g in active_prios
        ],
    }

    # Shared: open sync agenda + meals + open conflicts + child snapshot
    sync = srv.load_json(srv.SYNC_FILE, {})
    open_agenda = [a for a in (sync.get("nextAgenda") or []) if isinstance(a, dict) and not a.get("done")]
    brief["sync"] = {
        "cadence": sync.get("cadence") or "",
        "openAgenda": [{"id": a.get("id"), "text": srv._trunc(a.get("text") or "", 90)} for a in open_agenda[:6]],
        "agreementsCount": len(sync.get("activeAgreements") or []),
    }

    meals = srv.load_json(srv.MEALS_FILE, {})
    open_groceries = [g for g in (meals.get("groceryList") or []) if isinstance(g, dict) and not g.get("checked")]
    brief["meals"] = {
        "today": _today_meal_line(meals),
        "openGroceriesCount": len(open_groceries),
        "openGroceriesSample": [srv._trunc(g.get("item") or "", 32) for g in open_groceries[:6]],
    }

    conflicts = srv.load_json(srv.CONFLICTS_FILE, {}).get("conflicts") or []
    open_conflicts = [
        c
        for c in conflicts
        if isinstance(c, dict) and str(c.get("status") or "").strip().lower() in ACTIVE_CONFLICT_STATUSES
    ]
    brief["openConflicts"] = [
        {"id": c.get("id"), "title": srv._trunc(c.get("title") or "", 70), "status": c.get("status")}
        for c in open_conflicts[:5]
    ]

    dep = srv.get_dependent(hh)
    child_path = srv.get_child_file(hh)
    if child_path.exists():
        child = srv.load_json(child_path, {})
        word_log = child.get("wordAndMilestoneLog") or []
        brief["dependent"] = {
            "name": child.get("childName") or dep.get("displayName", "Child"),
            "ageMonths": child.get("currentAgeMonths"),
            "window": child.get("windowLabel") or "",
            "recentLogs": [
                f"{x.get('date', '')} [{x.get('type', 'Log')}] {srv._trunc(x.get('entry', ''), 70)}"
                for x in word_log[:3]
                if isinstance(x, dict)
            ],
        }

    fc_path = srv.DATA_DIR / "shared" / "family_context.md"
    if fc_path.exists():
        brief["familyContext"] = _clip_md(fc_path.read_text(encoding="utf-8"), 1000, "family-context")

    # Personal lane ONLY for authenticated member
    if member:
        state_path = srv.get_member_file(member, "state.json")
        state = srv.load_json(state_path, {})
        active_goals = []
        for g in state.get("goals") or []:
            if not isinstance(g, dict):
                continue
            status = str(g.get("status") or "").strip()
            if status.lower() in DONE_STATUSES:
                continue
            tasks = [t for t in (g.get("tasks") or []) if isinstance(t, dict)]
            done_n = sum(1 for t in tasks if t.get("done"))
            open_tasks = [{"id": t.get("id"), "text": srv._trunc(t.get("text") or "", 80)} for t in tasks if not t.get("done")]
            active_goals.append(
                {
                    "id": g.get("id"),
                    "title": g.get("title"),
                    "tier": g.get("tier"),
                    "status": status or "Active",
                    "progress": f"{done_n}/{len(tasks)}" if tasks else None,
                    "openTasks": open_tasks[:5],
                    "moreOpenTasks": max(0, len(open_tasks) - 5),
                }
            )
        open_milestones = [
            {
                "id": u.get("id"),
                "text": srv._trunc(u.get("text") or "", 80),
                "due": u.get("due") or "",
                "category": u.get("category") or "",
            }
            for u in (state.get("upcomingTasks") or [])
            if isinstance(u, dict) and not u.get("done")
        ]
        metrics = state.get("metrics") or {}
        compact_metrics = {k: v for k, v in metrics.items() if v not in (None, "", [], {})}

        coach_src, coach_text = _load_coach_brief(member)
        brief["personal"] = {
            "stateUpdatedAt": state.get("updatedAt"),
            "metrics": compact_metrics,
            "activeGoals": active_goals,
            "openMilestones": open_milestones[:8],
            "moreOpenMilestones": max(0, len(open_milestones) - 8),
            "coachSource": coach_src,
            "coachRules": coach_text,
            "health": _summarize_health(hh, member, days=days),
        }

    return brief


def _render_brief_md(b: dict) -> str:
    prof = b["profile"]
    lines = [
        f"# Life OS Brief — {prof['displayName']} (`{prof['id']}`)",
        f"Date: {b['date']} ({b['weekday']}) · Mode: {prof['mode']} · Shared modules: {', '.join(prof['sharedModules'])}",
    ]

    # Unread updates or recent activity
    if prof["mode"] == "member":
        unread = b.get("unreadPartnerUpdates") or []
        if unread:
            suffix = " (marked seen)" if b.get("markedSeenAt") else " (unread)"
            lines.append(f"\n## Unread Family Updates ({b.get('unreadTotal', len(unread))}){suffix}")
            for e in unread:
                lines.append(f"- [{e['timestamp']} · {e['actor']} · {e['area']}] {e['summary']}")
        else:
            lines.append("\n## Unread Family Updates\n- None since last check-in.")
    else:
        recent = b.get("recentActivity") or []
        lines.append(f"\n## Recent Shared Activity ({len(recent)})")
        if recent:
            for e in recent:
                lines.append(f"- [{e['timestamp']} · {e['actor']} · {e['area']}] {e['summary']}")
        else:
            lines.append("- None recently.")

    # Personal section
    p = b.get("personal")
    if p:
        lines.append("\n## Personal State (Active Only)")
        if p.get("metrics"):
            m_str = ", ".join(f"{k}={v}" for k, v in list(p["metrics"].items())[:8])
            lines.append(f"- Metrics: {m_str}")
        goals = p.get("activeGoals") or []
        if goals:
            for g in goals:
                meta = [x for x in (g.get("tier"), g.get("status"), g.get("progress")) if x]
                lines.append(f"- **{g['title']}** (`{g['id']}` · {' · '.join(meta)})")
                for t in g.get("openTasks") or []:
                    tid = f" `{t['id']}`" if t.get("id") else ""
                    lines.append(f"  - [ ] {t['text']}{tid}")
                if g.get("moreOpenTasks"):
                    lines.append(f"  - _(…+{g['moreOpenTasks']} more open tasks)_")
        else:
            lines.append("- No active goals in state.json.")
        ms = p.get("openMilestones") or []
        if ms:
            lines.append("- **Open Milestones:**")
            for u in ms:
                due = f" ({u['due']})" if u.get("due") else ""
                uid = f" `{u['id']}`" if u.get("id") else ""
                lines.append(f"  - [ ] {u['text']}{due}{uid}")
            if p.get("moreOpenMilestones"):
                lines.append(f"  - _(…+{p['moreOpenMilestones']} more)_")

        h = p.get("health")
        if h:
            hbits = []
            if h.get("latestWeight"):
                hbits.append(f"weight {h['latestWeight']['lbs']} lbs ({h['latestWeight']['date']})")
            if h.get("avgSteps") is not None:
                hbits.append(f"avg steps {h['avgSteps']}")
            if h.get("avgSleepHours") is not None:
                hbits.append(f"avg sleep {h['avgSleepHours']}h")
            hbits.append(f"workouts({h['days']}d): {h['workoutCount']}")
            if h.get("cycle") and h["cycle"].get("cycleDay"):
                hbits.append(f"cycle day {h['cycle']['cycleDay']} ({h['cycle'].get('phase', '')})")
            lines.append(f"- **Health ({h['days']}d):** " + " · ".join(hbits))

        if p.get("coachRules"):
            lines.append(f"\n## Coach Notes (`{p['coachSource']}`)")
            lines.append(p["coachRules"])

    # Shared snapshot
    lines.append("\n## Shared Household Snapshot")
    sp = b.get("sharedPriorities") or {}
    lines.append(f"- **Active Priorities ({sp.get('activeCount', 0)}/{sp.get('maxActive', 3)}):**")
    if sp.get("context"):
        lines.append(f"  - Context: {sp['context']}")
    for g in sp.get("active") or []:
        na = f" → {g['nextAction']}" if g.get("nextAction") else ""
        lines.append(f"  - `{g.get('id')}` {g.get('title')}{na}")
    if not (sp.get("active") or []):
        lines.append("  - None active.")

    ml = b.get("meals") or {}
    if ml.get("today"):
        lines.append(f"- **Today's Meals:** {ml['today']}")
    if ml.get("openGroceriesCount"):
        lines.append(f"- **Open Groceries ({ml['openGroceriesCount']}):** {', '.join(ml.get('openGroceriesSample') or [])}")

    sy = b.get("sync") or {}
    if sy.get("openAgenda"):
        items = "; ".join(a["text"] for a in sy["openAgenda"][:4])
        lines.append(f"- **Weekly Sync Agenda ({len(sy['openAgenda'])} open):** {items}")

    oc = b.get("openConflicts") or []
    if oc:
        items = "; ".join(f"{c['title']} [{c['status']}]" for c in oc)
        lines.append(f"- **Open Conflicts/Experiments ({len(oc)}):** {items}")

    dep = b.get("dependent")
    if dep:
        age = f" ({dep['ageMonths']}m)" if dep.get("ageMonths") is not None else ""
        win = f" · {dep['window']}" if dep.get("window") else ""
        lines.append(f"- **{dep['name']}{age}{win}:**")
        for x in dep.get("recentLogs") or []:
            lines.append(f"  - {x}")

    if b.get("familyContext"):
        lines.append("\n## Family Context")
        lines.append(b["familyContext"])

    return "\n".join(lines) + "\n"


def cmd_profiles(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    if args.format == "json":
        payload = {
            "householdName": hh.get("householdName"),
            "timezone": hh.get("timezone"),
            "members": [
                {"id": m.get("id"), "displayName": m.get("displayName"), "dataDir": m.get("dataDir")}
                for m in (hh.get("members") or [])
                if isinstance(m, dict)
            ],
            "dependents": [
                {"id": d.get("id"), "displayName": d.get("displayName")}
                for d in (hh.get("dependents") or [])
                if isinstance(d, dict)
            ],
            "wallboard": (hh.get("shared") or {}).get("wallboard"),
            "sharedModules": [
                m.get("id")
                for m in ((hh.get("shared") or {}).get("modules") or [])
                if isinstance(m, dict) and m.get("enabled", True)
            ],
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    print(f"# {hh.get('householdName', 'Family Life OS')} ({hh.get('timezone', '')})")
    print("Members:")
    for m in hh.get("members") or []:
        if isinstance(m, dict):
            print(f"- `{m.get('id')}`: {m.get('displayName')}")
    wb = (hh.get("shared") or {}).get("wallboard") or {}
    if wb.get("enabled", True):
        print(f"- `{wb.get('id', 'family')}`: {wb.get('displayName', 'Family (Shared)')} [shared]")
    deps = [d.get("displayName") for d in (hh.get("dependents") or []) if isinstance(d, dict)]
    if deps:
        print(f"Dependents: {', '.join(deps)}")
    mods = [m.get("id") for m in ((hh.get("shared") or {}).get("modules") or []) if isinstance(m, dict) and m.get("enabled", True)]
    print(f"Enabled shared modules: {', '.join(mods)}")
    return 0


def cmd_brief(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, member = _resolve_profile(hh, args.profile)
    data = _build_brief_data(hh, pid, member, days=args.days, mark_seen=args.mark_seen)
    if args.format == "json":
        print(json.dumps(data, ensure_ascii=False))
    else:
        print(_render_brief_md(data), end="")
    return 0


def cmd_read(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, member = _resolve_profile(hh, args.profile)
    mod = args.module.strip().lower()
    show_all = bool(args.all)
    limit = max(1, int(args.limit))
    days = max(1, int(args.days))

    personal_mods = {"state", "coach", "health", "history-personal", "housing", "care-log"}
    if mod in personal_mods and not member:
        _die(f"Module '{mod}' is personal and forbidden in shared/family mode.")

    result = None

    if mod == "family-context":
        p = srv.DATA_DIR / "shared" / "family_context.md"
        txt = p.read_text(encoding="utf-8") if p.exists() else ""
        print(txt if show_all else _clip_md(txt, 2500, "family-context"))
        return 0

    if mod == "coach":
        assert member is not None
        rules_fp = srv.get_member_file(member, "coach_rules.md")
        log_fp = srv.get_member_file(member, "coach_log.md")
        notes_fp = srv.get_member_file(member, "coach_notes.md")
        parts = []
        if rules_fp.exists():
            parts.append(f"## coach_rules.md\n{rules_fp.read_text(encoding='utf-8').strip()}")
        if log_fp.exists():
            log_txt = log_fp.read_text(encoding="utf-8").strip()
            if not show_all and len(log_txt) > 1500:
                log_txt = f"_(…older entries omitted; use `--all` for full log)_\n" + log_txt[-1500:].split("\n", 1)[-1]
            parts.append(f"## coach_log.md\n{log_txt}")
        if notes_fp.exists() and (show_all or not rules_fp.exists()):
            parts.append(f"## coach_notes.md\n{notes_fp.read_text(encoding='utf-8').strip()}")
        print("\n\n".join(parts) if parts else "(No coach notes found.)")
        return 0

    if mod == "state":
        assert member is not None
        st = srv.load_json(srv.get_member_file(member, "state.json"), {})
        if not show_all:
            goals = []
            for g in st.get("goals") or []:
                if not isinstance(g, dict):
                    continue
                if str(g.get("status") or "").strip().lower() in DONE_STATUSES:
                    continue
                g_copy = dict(g)
                g_copy["tasks"] = [t for t in (g.get("tasks") or []) if isinstance(t, dict) and not t.get("done")]
                goals.append(g_copy)
            result = {
                "updatedAt": st.get("updatedAt"),
                "metrics": st.get("metrics") or {},
                "goals": goals,
                "upcomingTasks": [u for u in (st.get("upcomingTasks") or []) if isinstance(u, dict) and not u.get("done")],
            }
        else:
            result = st

    elif mod == "health":
        assert member is not None
        if show_all:
            h = srv.load_health(hh)
            result = (h.get("users") or {}).get(pid, {"daily": {}, "workouts": []})
        else:
            result = _summarize_health(hh, member, days=days) or {"status": "disabled_or_empty"}

    elif mod == "housing":
        assert member is not None
        result = srv.load_json(srv.get_member_file(member, "housing.json"), {})

    elif mod == "care-log":
        assert member is not None
        fname = str(member.get("careLogFile") or "care_log.json")
        cl = srv.load_json(srv.get_member_file(member, fname), {"entries": []})
        if not show_all and isinstance(cl.get("entries"), list):
            cl = dict(cl)
            cl["entries"] = cl["entries"][:limit]
        result = cl

    elif mod == "history-personal":
        assert member is not None
        hist = srv.load_history_file(srv.get_member_file(member, "history.json"))
        entries = hist.get("entries") or []
        if not show_all:
            cutoff = (datetime.now().astimezone() - timedelta(days=days)).isoformat(timespec="seconds")
            entries = [e for e in entries if str(e.get("timestamp") or "") >= cutoff][:limit]
        result = {"count": len(entries), "entries": entries}

    elif mod == "priorities":
        pr = srv.load_json(srv.PRIORITIES_FILE, {"goals": []})
        if not show_all:
            pr = dict(pr)
            pr["goals"] = [g for g in (pr.get("goals") or []) if isinstance(g, dict) and g.get("bucket") in ("active", "maintenance")]
        result = pr

    elif mod == "meals":
        ml = srv.load_json(srv.MEALS_FILE, {})
        if not show_all:
            result = {
                "updatedAt": ml.get("updatedAt"),
                "days": ml.get("days") or [],
                "openGroceries": [g for g in (ml.get("groceryList") or []) if isinstance(g, dict) and not g.get("checked")],
                "recipeNames": [r.get("name") for r in (ml.get("recipes") or []) if isinstance(r, dict)],
            }
        else:
            result = ml

    elif mod == "sync":
        sy = srv.load_json(srv.SYNC_FILE, {})
        if not show_all:
            sy = dict(sy)
            sy["nextAgenda"] = [a for a in (sy.get("nextAgenda") or []) if isinstance(a, dict) and not a.get("done")]
        result = sy

    elif mod == "conflicts":
        cf = srv.load_json(srv.CONFLICTS_FILE, {"conflicts": []})
        if not show_all:
            cf = dict(cf)
            cf["conflicts"] = [
                c
                for c in (cf.get("conflicts") or [])
                if isinstance(c, dict) and str(c.get("status") or "").strip().lower() in ACTIVE_CONFLICT_STATUSES
            ]
        result = cf

    elif mod == "child":
        ch = srv.load_json(srv.get_child_file(hh), {})
        if not show_all:
            ch = dict(ch)
            if isinstance(ch.get("wordAndMilestoneLog"), list):
                ch["wordAndMilestoneLog"] = ch["wordAndMilestoneLog"][:limit]
            if isinstance(ch.get("growthLog"), list):
                ch["growthLog"] = ch["growthLog"][:limit]
        result = ch

    elif mod == "finances":
        fin = srv.load_json(srv.FINANCES_FILE, srv.default_finances_data())
        if not show_all and isinstance(fin.get("snapshots"), list):
            fin = dict(fin)
            fin["snapshots"] = fin["snapshots"][:3]
        result = fin

    elif mod == "activity":
        act = srv.load_activity(hh)
        entries = act.get("entries") or []
        if not show_all:
            entries = entries[:limit]
        result = {"lastSeen": act.get("lastSeen"), "count": len(entries), "entries": entries}

    elif mod == "history":
        hist = srv.load_history_file(srv.SHARED_HISTORY_FILE)
        entries = hist.get("entries") or []
        if not show_all:
            cutoff = (datetime.now().astimezone() - timedelta(days=days)).isoformat(timespec="seconds")
            entries = [e for e in entries if str(e.get("timestamp") or "") >= cutoff][:limit]
        result = {"count": len(entries), "entries": entries}

    elif mod == "digest":
        result = srv.build_sync_digest(hh, days=days)

    elif mod == "custom-pages":
        pages = []
        if srv.CUSTOM_PAGES_DIR.exists():
            for pf in sorted(srv.CUSTOM_PAGES_DIR.glob("*.json")):
                try:
                    cp = json.loads(pf.read_text(encoding="utf-8"))
                    pages.append({"slug": pf.stem, "title": cp.get("title"), "template": cp.get("template"), "status": cp.get("status")})
                except Exception:
                    pass
        result = {"customPages": pages}

    else:
        _die(f"Unknown module '{mod}'.")

    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(_render_module_md(mod, result, show_all=show_all), end="")
    return 0


def _render_module_md(mod: str, data: dict, show_all: bool = False) -> str:
    """Compact Markdown formatter for `read --module` (35-55% fewer tokens than indented JSON)."""
    lines: list[str] = []

    if mod == "state":
        lines.append(f"# Personal State ({'All' if show_all else 'Active Only'})")
        metrics = {k: v for k, v in (data.get("metrics") or {}).items() if v not in (None, "", [], {})}
        if metrics:
            lines.append("Metrics: " + ", ".join(f"{k}={v}" for k, v in metrics.items()))
        goals = data.get("goals") or []
        if goals:
            lines.append("\n## Goals")
            for g in goals:
                if not isinstance(g, dict):
                    continue
                meta = [str(x) for x in (g.get("tier"), g.get("lane"), g.get("status"), g.get("slot")) if x]
                lines.append(f"- **{g.get('title', 'Untitled')}** (`{g.get('id', '')}` · {' · '.join(meta)})")
                if g.get("notes"):
                    lines.append(f"  - Note: {srv._trunc(g['notes'], 160)}")
                for t in g.get("tasks") or []:
                    if not isinstance(t, dict):
                        continue
                    mark = "x" if t.get("done") else " "
                    tid = f" `{t['id']}`" if t.get("id") else ""
                    lines.append(f"  - [{mark}] {t.get('text', '')}{tid}")
        ms = data.get("upcomingTasks") or []
        if ms:
            lines.append("\n## Milestones")
            for u in ms:
                if not isinstance(u, dict):
                    continue
                mark = "x" if u.get("done") else " "
                meta = " · ".join(str(x) for x in (u.get("category"), u.get("due")) if x)
                meta_s = f" ({meta})" if meta else ""
                uid = f" `{u['id']}`" if u.get("id") else ""
                lines.append(f"- [{mark}] {u.get('text', '')}{meta_s}{uid}")
        return "\n".join(lines) + "\n"

    if mod == "priorities":
        goals = [g for g in (data.get("goals") or []) if isinstance(g, dict)]
        active_n = sum(1 for g in goals if g.get("bucket") == "active")
        lines.append(f"# Shared Priorities (Active: {active_n}/{data.get('maxActive', 3)})")
        if data.get("currentContext"):
            lines.append(f"Context: {data['currentContext']}")
        order = ["active", "maintenance", "parked", "archived"] if show_all else ["active", "maintenance"]
        for bucket in order:
            items = [g for g in goals if (g.get("bucket") or "parked") == bucket]
            if not items:
                continue
            lines.append(f"\n## {bucket.title()} ({len(items)})")
            for g in items:
                bits = [f"`{g.get('id', '')}` **{g.get('title', '')}**"]
                if g.get("nextAction"):
                    bits.append(f"next: {g['nextAction']}")
                if g.get("why"):
                    bits.append(f"why: {srv._trunc(g['why'], 90)}")
                if g.get("outcomeNote"):
                    bits.append(f"outcome: {srv._trunc(g['outcomeNote'], 90)}")
                lines.append("- " + " — ".join(bits))
        return "\n".join(lines) + "\n"

    if mod == "meals":
        lines.append(f"# Weekly Meals & Groceries ({'All' if show_all else 'Open'})")
        days = data.get("days") or []
        if days:
            lines.append("\n## Plan")
            for d in days:
                if not isinstance(d, dict):
                    continue
                parts = [f"{k}: {d[k]}" for k in ("breakfast", "lunch", "dinner", "child", "notes") if d.get(k)]
                if parts:
                    lines.append(f"- **{d.get('day', '')}:** " + " | ".join(parts))
        glist = data.get("groceryList") if show_all else data.get("openGroceries")
        glist = glist or []
        lines.append(f"\n## Groceries ({len(glist)})")
        for g in glist:
            if not isinstance(g, dict):
                continue
            mark = "x" if g.get("checked") else " "
            extra = " · ".join(str(x) for x in (g.get("qty"), g.get("store")) if x)
            extra_s = f" ({extra})" if extra else ""
            gid = f" `{g['id']}`" if g.get("id") else ""
            lines.append(f"- [{mark}] {g.get('item', '')}{extra_s}{gid}")
        if show_all and data.get("recipes"):
            lines.append(f"\n## Recipes ({len(data['recipes'])})")
            for r in data["recipes"]:
                if isinstance(r, dict):
                    meta = " · ".join(str(x) for x in (r.get("servings"), r.get("notes")) if x)
                    lines.append(f"- **{r.get('name', '')}**" + (f" — {meta}" if meta else ""))
        elif data.get("recipeNames"):
            lines.append(f"\nRecipes: {', '.join(str(x) for x in data['recipeNames'] if x)}")
        return "\n".join(lines) + "\n"

    if mod == "sync":
        lines.append("# Weekly Sync")
        if data.get("cadence"):
            lines.append(f"Cadence: {data['cadence']}")
        agenda = data.get("nextAgenda") or []
        lines.append(f"\n## Agenda ({len(agenda)})")
        for a in agenda:
            if isinstance(a, dict):
                mark = "x" if a.get("done") else " "
                aid = f" `{a['id']}`" if a.get("id") else ""
                lines.append(f"- [{mark}] {a.get('text', '')}{aid}")
        agrs = data.get("activeAgreements") or []
        if agrs:
            lines.append(f"\n## Active Agreements ({len(agrs)})")
            for ag in agrs:
                if isinstance(ag, dict):
                    lines.append(f"- **{ag.get('title', '')}:** {ag.get('summary', '')}")
        return "\n".join(lines) + "\n"

    if mod == "conflicts":
        items = data.get("conflicts") or []
        lines.append(f"# Conflicts & Experiments ({len(items)})")
        for c in items:
            if not isinstance(c, dict):
                continue
            lines.append(f"\n## {c.get('title', 'Untitled')} [{c.get('status', '')}] (`{c.get('id', '')}`)")
            for fk, lbl in (
                ("category", "Category"),
                ("priority", "Priority"),
                ("partnerAPerspective", "Partner A"),
                ("partnerBPerspective", "Partner B"),
                ("translation", "Translation"),
                ("sharedGround", "Shared Ground"),
                ("currentPlan", "Current Plan"),
                ("openQuestions", "Open Questions"),
            ):
                if c.get(fk):
                    lines.append(f"- **{lbl}:** {c[fk]}")
        return "\n".join(lines) + "\n"

    if mod == "child":
        name = data.get("childName") or "Child"
        age = f" ({data['currentAgeMonths']}m)" if data.get("currentAgeMonths") is not None else ""
        win = f" · {data['windowLabel']}" if data.get("windowLabel") else ""
        lines.append(f"# {name}{age}{win}")
        for sec_key, sec_title in (
            ("dailyRhythm", "Daily Rhythm"),
            ("monthlyExpectations", "30-Day Expectations"),
            ("games", "Play & Games"),
        ):
            arr = data.get(sec_key) or []
            if not arr:
                continue
            lines.append(f"\n## {sec_title}")
            for x in arr:
                if isinstance(x, dict):
                    vals = [f"{k}: {v}" for k, v in x.items() if v and k != "id"]
                    lines.append("- " + " · ".join(vals))
                else:
                    lines.append(f"- {x}")
        wlog = data.get("wordAndMilestoneLog") or []
        if wlog:
            lines.append(f"\n## Words & Milestones ({len(wlog)})")
            for m in wlog:
                if isinstance(m, dict):
                    lines.append(f"- {m.get('date', '')} [{m.get('type', 'Log')}] {m.get('entry', '')}")
        glog = data.get("growthLog") or []
        if glog:
            lines.append(f"\n## Growth Log ({len(glog)})")
            for g in glog:
                if isinstance(g, dict):
                    bits = [
                        f"{g['weightLbs']} lbs" if g.get("weightLbs") not in (None, "") else "",
                        f"{g['heightIn']} in" if g.get("heightIn") not in (None, "") else "",
                        str(g.get("notes") or ""),
                    ]
                    lines.append(f"- {g.get('date', '')}: " + " · ".join(b for b in bits if b))
        cnotes = data.get("caregiverNotes") or []
        if cnotes:
            lines.append("\n## Caregiver Notes")
            for n in cnotes:
                lines.append(f"- {n}")
        return "\n".join(lines) + "\n"

    if mod == "finances":
        cur = str(data.get("currency") or "$")
        ov = data.get("overview") or {}
        lines.append("# Household Financial Health")
        lines.append(
            f"Income: {cur}{ov.get('monthlyNetIncome', 0):,} · Essentials: {cur}{ov.get('monthlyEssentials', 0):,} · "
            f"Discretionary: {cur}{ov.get('monthlyDiscretionary', 0):,} · E-Fund: {cur}{ov.get('emergencyFundCash', 0):,} "
            f"(target {ov.get('emergencyFundTargetMonths', 6)}m) · Investments: {cur}{ov.get('investmentsTotal', 0):,} · "
            f"Debt: {cur}{ov.get('debtTotal', 0):,}"
        )
        if ov.get("notes"):
            lines.append(f"Notes: {ov['notes']}")
        buckets = data.get("buckets") or []
        if buckets:
            lines.append("\n| Bucket | Kind | Budget | Actual |")
            lines.append("| --- | --- | ---: | ---: |")
            for b in buckets:
                if isinstance(b, dict):
                    lines.append(f"| {b.get('name', '')} | {b.get('kind', '')} | {cur}{b.get('budget', 0):,} | {cur}{b.get('actual', 0):,} |")
        goals = data.get("goals") or []
        if goals:
            lines.append("\n## Financial Checkpoints")
            for g in goals:
                if isinstance(g, dict):
                    due = f" (due {g['due']})" if g.get("due") else ""
                    notes = f" — {g['notes']}" if g.get("notes") else ""
                    lines.append(f"- **{g.get('title', '')}:** {cur}{g.get('current', 0):,} / {cur}{g.get('target', 0):,}{due}{notes}")
        snaps = data.get("snapshots") or []
        if snaps:
            lines.append(f"\n## Recent Snapshots ({len(snaps)})")
            for s in snaps:
                if isinstance(s, dict):
                    vals = [f"{k}={v}" for k, v in s.items() if v not in (None, "")]
                    lines.append("- " + " · ".join(vals))
        return "\n".join(lines) + "\n"

    if mod == "health":
        if not show_all:
            if data.get("status") == "disabled_or_empty":
                return "# Health\n- Disabled or no health data recorded.\n"
            lines.append(f"# Health Summary ({data.get('days', 14)}d)")
            bits = []
            if data.get("latestWeight"):
                bits.append(f"Weight: {data['latestWeight']['lbs']} lbs ({data['latestWeight']['date']})")
            if data.get("avgSteps") is not None:
                bits.append(f"Avg steps: {data['avgSteps']}")
            if data.get("avgSleepHours") is not None:
                bits.append(f"Avg sleep: {data['avgSleepHours']}h")
            bits.append(f"Workouts: {data.get('workoutCount', 0)}")
            if data.get("cycle") and data["cycle"].get("cycleDay"):
                bits.append(f"Cycle day {data['cycle']['cycleDay']} ({data['cycle'].get('phase', '')})")
            lines.append("- " + " · ".join(bits))
            for w in data.get("recentWorkouts") or []:
                mins = f" ({w['minutes']}m)" if w.get("minutes") else ""
                lines.append(f"  - {w.get('date', '')}: {w.get('type', 'Workout')}{mins}")
            return "\n".join(lines) + "\n"
        daily = data.get("daily") or {}
        lines.append(f"# Health Full ({len(daily)} days, {len(data.get('workouts') or [])} workouts)")
        if daily:
            lines.append("\n| Date | Weight | Steps | Sleep |")
            lines.append("| --- | ---: | ---: | ---: |")
            for d in sorted(daily.keys(), reverse=True):
                r = daily[d] or {}
                lines.append(f"| {d} | {r.get('weightLbs', '')} | {r.get('steps', '')} | {r.get('sleepHours', '')} |")
        return "\n".join(lines) + "\n"

    if mod == "activity":
        lines.append(f"# Shared Activity ({data.get('count', 0)})")
        ls = data.get("lastSeen") or {}
        if ls:
            lines.append("lastSeen: " + ", ".join(f"{k}={str(v)[:16]}" for k, v in ls.items()))
        for e in data.get("entries") or []:
            if isinstance(e, dict):
                det = f" ({'; '.join(e['details'][:2])})" if e.get("details") else ""
                lines.append(f"- [{str(e.get('timestamp', ''))[:16]} · {e.get('actor', '')} · {e.get('area', '')}] {e.get('summary', '')}{det}")
        return "\n".join(lines) + "\n"

    if mod in ("history", "history-personal"):
        title = "Personal History" if mod == "history-personal" else "Shared History"
        lines.append(f"# {title} ({data.get('count', 0)})")
        for e in data.get("entries") or []:
            if isinstance(e, dict):
                det = f" — {'; '.join(e['details'][:3])}" if e.get("details") else ""
                lines.append(f"- [{str(e.get('timestamp', ''))[:16]} · {e.get('area', '')}/{e.get('category', '')} · {e.get('actor', '')}] {e.get('summary', '')}{det}")
        return "\n".join(lines) + "\n"

    if mod == "digest":
        c = data.get("counts") or {}
        lines.append(f"# Sync Digest ({data.get('windowDays', 7)}d since {data.get('since', '')})")
        lines.append(
            f"Events: {c.get('recentEvents', 0)} · Active priorities: {c.get('activePriorities', 0)}/{c.get('maxActive', 3)} · "
            f"Open groceries: {c.get('openGroceries', 0)} · Open conflicts: {c.get('conflictsNeedsDiscussion', 0)}"
        )
        if data.get("suggestedBullets"):
            lines.append("\n## Suggested Agenda")
            for s in data["suggestedBullets"]:
                lines.append(f"- {s}")
        if data.get("recentHighlights"):
            lines.append("\n## Recent Highlights")
            for h in data["recentHighlights"]:
                lines.append(f"- [{str(h.get('timestamp', ''))[:16]} · {h.get('area', '')}] {h.get('summary', '')}")
        return "\n".join(lines) + "\n"

    if mod == "custom-pages":
        pages = data.get("customPages") or []
        lines.append(f"# Custom Goal Pages ({len(pages)})")
        for cp in pages:
            lines.append(f"- `{cp.get('slug', '')}`: **{cp.get('title', '')}** ({cp.get('template', '')} · {cp.get('status', '')})")
        return "\n".join(lines) + "\n"

    if mod == "care-log":
        entries = data.get("entries") or []
        lines.append(f"# Care Log ({len(entries)})")
        for e in entries:
            if isinstance(e, dict):
                ts = e.get("date") or e.get("timestamp") or ""
                vals = [f"{k}: {v}" for k, v in e.items() if k not in ("id", "date", "timestamp") and v not in (None, "", [])]
                lines.append(f"- [{ts}] " + " · ".join(vals))
        return "\n".join(lines) + "\n"

    # Generic compact fallback (e.g., housing)
    return json.dumps(data, ensure_ascii=False) + "\n"


def cmd_search(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, member = _resolve_profile(hh, args.profile)
    hits = srv.run_global_search(hh, pid, member, args.query, limit=args.limit)
    if args.format == "json":
        print(json.dumps({"query": args.query, "count": len(hits), "results": hits}, ensure_ascii=False))
        return 0
    if not hits:
        print(f"No matches for '{args.query}'.")
        return 0
    print(f"# Search '{args.query}' ({len(hits)} hits)")
    for h in hits:
        print(f"- [{h['scope']}/{h['area']}] **{h['title']}** — {h['snippet']}")
    return 0


def cmd_activity_seen(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _require_member_profile(hh, args.profile)
    unread, ts = _get_unread_activity(hh, pid, mark_seen=True)
    print(f"Marked {len(unread)} partner update(s) seen for {pid} at {ts}.")
    return 0


def cmd_activity_log(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    entry = srv.append_activity(
        hh,
        actor=pid,
        source=args.source,
        area=args.area,
        page=args.page,
        summary=args.summary.strip(),
        details=args.detail or [],
    )
    print(f"Logged shared activity `{entry['id']}`: {entry['summary']}")
    return 0


def cmd_task_done(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, member = _require_member_profile(hh, args.profile)
    state_file = srv.get_member_file(member, "state.json")
    old_state = srv.load_json(state_file, {"goals": [], "upcomingTasks": []})
    new_state = json.loads(json.dumps(old_state))
    needle = args.match.strip().lower()
    target_done = not bool(args.reopen)
    matched: list[str] = []

    for g in new_state.get("goals") or []:
        if not isinstance(g, dict):
            continue
        for t in g.get("tasks") or []:
            if not isinstance(t, dict):
                continue
            tid = str(t.get("id") or "").lower()
            txt = str(t.get("text") or "").lower()
            if needle == tid or (needle and needle in txt):
                t["done"] = target_done
                matched.append(f"goal '{g.get('title')}': {t.get('text')}")
                break
        if matched:
            break

    if not matched:
        for u in new_state.get("upcomingTasks") or []:
            if not isinstance(u, dict):
                continue
            uid = str(u.get("id") or "").lower()
            txt = str(u.get("text") or "").lower()
            if needle == uid or (needle and needle in txt):
                u["done"] = target_done
                matched.append(f"milestone: {u.get('text')}")
                break

    if not matched:
        _die(f"No personal task or milestone matched '{args.match}'.", code=1)

    new_state["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(state_file, new_state)
    audit = srv.build_member_state_audit_entries(pid, old_state, new_state)
    for e in audit:
        e["source"] = args.source
    if audit:
        srv.append_history_entries(srv.get_member_file(member, "history.json"), audit)
    verb = "Reopened" if args.reopen else "Completed"
    print(f"{verb} {matched[0]} (saved to state.json + history.json).")
    return 0


def cmd_milestone_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, member = _require_member_profile(hh, args.profile)
    state_file = srv.get_member_file(member, "state.json")
    old_state = srv.load_json(state_file, {"goals": [], "upcomingTasks": []})
    new_state = json.loads(json.dumps(old_state))
    mid = f"ms-{datetime.now().strftime('%Y%m%d')}-{secrets.token_hex(2)}"
    item = {
        "id": mid,
        "text": args.text.strip(),
        "due": args.due.strip(),
        "category": args.category.strip(),
        "done": False,
    }
    new_state.setdefault("upcomingTasks", []).append(item)
    new_state["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(state_file, new_state)
    audit = srv.build_member_state_audit_entries(pid, old_state, new_state)
    for e in audit:
        e["source"] = args.source
    if audit:
        srv.append_history_entries(srv.get_member_file(member, "history.json"), audit)
    print(f"Added milestone `{mid}`: {item['text']} (due: {item['due']}).")
    return 0


def cmd_grocery_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.MEALS_FILE, {"days": [], "recipes": [], "groceryList": []})
    new_data = json.loads(json.dumps(old_data))
    gid = f"groc-{secrets.token_hex(3)}"
    rec = {
        "id": gid,
        "item": args.item.strip(),
        "store": args.store.strip(),
        "qty": args.qty.strip(),
        "checked": False,
    }
    new_data.setdefault("groceryList", []).append(rec)
    new_data["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(srv.MEALS_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "meals", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "meals", "/meals.html", summary, details)
    print(f"Added grocery `{gid}`: {rec['item']}" + (f" ({rec['store']})" if rec["store"] else ""))
    return 0


def cmd_grocery_check(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.MEALS_FILE, {"days": [], "recipes": [], "groceryList": []})
    new_data = json.loads(json.dumps(old_data))
    needle = args.match.strip().lower()
    target_checked = not bool(args.uncheck)
    found = None
    for g in new_data.get("groceryList") or []:
        if not isinstance(g, dict):
            continue
        if needle == str(g.get("id") or "").lower() or (needle and needle in str(g.get("item") or "").lower()):
            g["checked"] = target_checked
            found = g.get("item")
            break
    if not found:
        _die(f"No grocery item matched '{args.match}'.", code=1)
    new_data["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(srv.MEALS_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "meals", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "meals", "/meals.html", summary, details)
    verb = "Unchecked" if args.uncheck else "Checked off"
    print(f"{verb} grocery: {found}")
    return 0


def cmd_agenda_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.SYNC_FILE, {"version": 1, "cadence": "", "nextAgenda": [], "activeAgreements": []})
    new_data = json.loads(json.dumps(old_data))
    aid = f"ag-{secrets.token_hex(3)}"
    new_data.setdefault("nextAgenda", []).append({"id": aid, "text": args.text.strip(), "done": False})
    new_data["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(srv.SYNC_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "sync", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "sync", "/sync.html", summary, details)
    print(f"Added sync agenda item `{aid}`: {args.text.strip()}")
    return 0


def cmd_child_log(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    cfile = srv.get_child_file(hh)
    old_data = srv.load_json(cfile, {"wordAndMilestoneLog": []})
    new_data = json.loads(json.dumps(old_data))
    rec = {
        "date": (args.date or srv.today_local()).strip(),
        "type": args.type.strip(),
        "entry": args.entry.strip(),
    }
    new_data.setdefault("wordAndMilestoneLog", []).insert(0, rec)
    new_data["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(cfile, new_data)
    summary, details = srv.summarize_shared_change(hh, "child", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "child", "/child.html", summary, details)
    audit = srv.build_child_audit_entries(hh, pid, old_data, new_data)
    for e in audit:
        e["source"] = args.source
    if audit:
        srv.append_history_entries(srv.SHARED_HISTORY_FILE, audit)
    print(f"Logged {rec['type']} ({rec['date']}): {rec['entry']}")
    return 0


def cmd_priority_move(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.PRIORITIES_FILE, {"version": 1, "maxActive": 3, "goals": []})
    new_data = json.loads(json.dumps(old_data))
    needle = args.match.strip().lower()
    target = None
    for g in new_data.get("goals") or []:
        if not isinstance(g, dict):
            continue
        if needle == str(g.get("id") or "").lower() or (needle and needle in str(g.get("title") or "").lower()):
            target = g
            break
    if not target:
        _die(f"No shared priority matched '{args.match}'.", code=1)
    old_bucket = target.get("bucket")
    target["bucket"] = args.bucket
    if args.next_action is not None:
        target["nextAction"] = args.next_action.strip()
    if args.outcome is not None:
        target["outcomeNote"] = args.outcome.strip()
    new_data["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(srv.PRIORITIES_FILE, new_data)

    summary, details = srv.summarize_shared_change(hh, "priorities", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "priorities", "/priorities.html", summary, details)
    audit = srv.build_priorities_audit_entries(pid, old_data, new_data)
    for e in audit:
        e["source"] = args.source
    if audit:
        srv.append_history_entries(srv.SHARED_HISTORY_FILE, audit)

    active_n = sum(1 for g in (new_data.get("goals") or []) if isinstance(g, dict) and g.get("bucket") == "active")
    max_active = int(new_data.get("maxActive") or 3)
    warn = f" (NOTE: active count {active_n}/{max_active} exceeds WIP cap)" if active_n > max_active else f" (active: {active_n}/{max_active})"
    print(f"Moved '{target.get('title')}': {old_bucket} -> {args.bucket}{warn}")
    return 0


def cmd_coach_log_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, member = _require_member_profile(hh, args.profile)
    log_path = srv.get_member_file(member, "coach_log.md")
    date_str = (args.date or srv.today_local()).strip()
    entry_line = f"- **{date_str}:** {args.entry.strip()}\n"
    if not log_path.exists():
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text("# Coach Session Log\n\n" + entry_line, encoding="utf-8")
    else:
        existing = log_path.read_text(encoding="utf-8")
        sep = "" if existing.endswith("\n") else "\n"
        log_path.write_text(existing + sep + entry_line, encoding="utf-8")
    print(f"Appended coach log entry for {pid} ({date_str}).")
    return 0


def _split_coach_notes_text(raw: str) -> tuple[str, str]:
    """Deterministically separate evergreen coaching rules from dated session/check-in log sections."""
    import re

    date_or_log_heading = re.compile(
        r"^#{1,3}\s+.*(\b20\d{2}-\d{2}(-\d{2})?\b|session\s+log|check-?in\s+log|dated\s+notes|history|journal|recent\s+sessions)",
        re.IGNORECASE,
    )
    date_bullet = re.compile(r"^\s*[-*]\s+(\*\*)?20\d{2}-\d{2}-\d{2}")

    rules_lines: list[str] = []
    log_lines: list[str] = []
    in_log_section = False
    log_heading_level = 0

    for line in raw.splitlines():
        m_hdr = re.match(r"^(#{1,6})\s+", line)
        if m_hdr:
            lvl = len(m_hdr.group(1))
            if date_or_log_heading.match(line):
                in_log_section = True
                log_heading_level = lvl
                log_lines.append(line)
                continue
            elif in_log_section and lvl <= log_heading_level:
                in_log_section = False

        if in_log_section or date_bullet.match(line):
            log_lines.append(line)
        else:
            rules_lines.append(line)

    rules_txt = "\n".join(rules_lines).strip()
    log_txt = "\n".join(log_lines).strip()
    if rules_txt and not rules_txt.startswith("#"):
        rules_txt = "# Coach Rules\n\n" + rules_txt
    if log_txt and not log_txt.startswith("#"):
        log_txt = "# Coach Session Log\n\n" + log_txt
    return (rules_txt + "\n" if rules_txt else ""), (log_txt + "\n" if log_txt else "")


def cmd_coach_migrate(args: argparse.Namespace) -> int:
    """Split a member's coach_notes.md into hot coach_rules.md + cold coach_log.md (preserving coach_notes.md)."""
    hh = _require_enrolled()
    pid, member = _require_member_profile(hh, args.profile)
    notes_fp = srv.get_member_file(member, "coach_notes.md")
    rules_fp = srv.get_member_file(member, "coach_rules.md")
    log_fp = srv.get_member_file(member, "coach_log.md")

    if not notes_fp.exists():
        _die(f"No coach_notes.md found for profile '{pid}'.", code=1)
    if rules_fp.exists() and not args.force and args.apply:
        _die(f"coach_rules.md already exists for '{pid}'. Pass --force to overwrite.", code=1)

    raw = notes_fp.read_text(encoding="utf-8")
    rules_txt, log_txt = _split_coach_notes_text(raw)
    if not log_txt:
        log_txt = "# Coach Session Log\n\n"

    mode = "APPLIED" if args.apply else "DRY-RUN"
    if args.apply:
        rules_fp.write_text(rules_txt or "# Coach Rules\n", encoding="utf-8")
        log_fp.write_text(log_txt, encoding="utf-8")

    print(
        f"[{mode}] {pid}: coach_notes.md ({len(raw)} bytes, {len(raw.splitlines())} lines) -> "
        f"coach_rules.md ({len(rules_txt)} bytes, {len(rules_txt.splitlines())} lines) + "
        f"coach_log.md ({len(log_txt)} bytes, {len(log_txt.splitlines())} lines). "
        "Original coach_notes.md preserved."
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="lifeos_cli.py",
        description="Token-efficient, privacy-scoped CLI for Family Life OS.",
    )
    p.add_argument("--data-dir", help="Override LIFE_OS_DATA_DIR (defaults to env or .lifeos.local.json).")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("profiles", help="List configured profiles & enabled modules without reading private data.")
    sp.add_argument("--format", choices=("md", "json"), default="md")
    sp.set_defaults(func=cmd_profiles)

    sb = sub.add_parser("brief", help="Generate a compact turn-1 check-in brief for a profile.")
    sb.add_argument("--profile", required=True, help="Configured member id or 'family'.")
    sb.add_argument("--mark-seen", action="store_true", help="Advance lastSeen watermark for unread partner updates.")
    sb.add_argument("--days", type=int, default=7, help="Lookback window for health/recent activity (default: 7).")
    sb.add_argument("--format", choices=("md", "json"), default="md")
    sb.set_defaults(func=cmd_brief)

    sr = sub.add_parser("read", help="Read one module with hot/active filtering by default.")
    sr.add_argument("--profile", required=True)
    sr.add_argument(
        "--module",
        required=True,
        choices=(
            "family-context",
            "priorities",
            "meals",
            "sync",
            "conflicts",
            "child",
            "finances",
            "activity",
            "history",
            "digest",
            "custom-pages",
            "state",
            "coach",
            "health",
            "history-personal",
            "housing",
            "care-log",
        ),
    )
    sr.add_argument("--all", action="store_true", help="Include completed/archived/full history.")
    sr.add_argument("--days", type=int, default=14, help="Lookback window for windowed modules (default: 14).")
    sr.add_argument("--limit", type=int, default=20, help="Max entries for log modules (default: 20).")
    sr.add_argument("--format", choices=("md", "json"), default="md")
    sr.set_defaults(func=cmd_read)

    ss = sub.add_parser("search", help="Privacy-scoped search across permitted Life OS data.")
    ss.add_argument("--profile", required=True)
    ss.add_argument("--query", required=True)
    ss.add_argument("--limit", type=int, default=20)
    ss.add_argument("--format", choices=("md", "json"), default="md")
    ss.set_defaults(func=cmd_search)

    sas = sub.add_parser("activity-seen", help="Advance lastSeen watermark in shared/activity.json.")
    sas.add_argument("--profile", required=True)
    sas.set_defaults(func=cmd_activity_seen)

    sal = sub.add_parser("activity-log", help="Prepend a shared update to shared/activity.json.")
    sal.add_argument("--profile", required=True)
    sal.add_argument("--area", required=True)
    sal.add_argument("--summary", required=True)
    sal.add_argument("--page", default="/family.html")
    sal.add_argument("--detail", action="append", default=[])
    sal.add_argument("--source", default="chat")
    sal.set_defaults(func=cmd_activity_log)

    std = sub.add_parser("task-done", help="Toggle a personal goal task or upcoming milestone.")
    std.add_argument("--profile", required=True)
    std.add_argument("--match", required=True, help="Task/milestone id or case-insensitive substring.")
    std.add_argument("--reopen", action="store_true", help="Mark as not done instead of done.")
    std.add_argument("--source", default="chat")
    std.set_defaults(func=cmd_task_done)

    sma = sub.add_parser("milestone-add", help="Add an upcoming personal milestone to state.json.")
    sma.add_argument("--profile", required=True)
    sma.add_argument("--text", required=True)
    sma.add_argument("--due", default="Upcoming")
    sma.add_argument("--category", default="General")
    sma.add_argument("--source", default="chat")
    sma.set_defaults(func=cmd_milestone_add)

    sga = sub.add_parser("grocery-add", help="Add a grocery item to shared/meals.json + log activity.")
    sga.add_argument("--profile", required=True)
    sga.add_argument("--item", required=True)
    sga.add_argument("--store", default="")
    sga.add_argument("--qty", default="")
    sga.add_argument("--source", default="chat")
    sga.set_defaults(func=cmd_grocery_add)

    sgc = sub.add_parser("grocery-check", help="Check/uncheck a grocery item in shared/meals.json + log activity.")
    sgc.add_argument("--profile", required=True)
    sgc.add_argument("--match", required=True)
    sgc.add_argument("--uncheck", action="store_true")
    sgc.add_argument("--source", default="chat")
    sgc.set_defaults(func=cmd_grocery_check)

    saa = sub.add_parser("agenda-add", help="Add a Weekly Sync agenda item + log activity.")
    saa.add_argument("--profile", required=True)
    saa.add_argument("--text", required=True)
    saa.add_argument("--source", default="chat")
    saa.set_defaults(func=cmd_agenda_add)

    scl = sub.add_parser("child-log", help="Log a dependent word/milestone + log activity & history.")
    scl.add_argument("--profile", required=True)
    scl.add_argument("--type", default="Milestone")
    scl.add_argument("--entry", required=True)
    scl.add_argument("--date", default="")
    scl.add_argument("--source", default="chat")
    scl.set_defaults(func=cmd_child_log)

    spm = sub.add_parser("priority-move", help="Move/update a shared priority bucket + log activity & history.")
    spm.add_argument("--profile", required=True)
    spm.add_argument("--match", required=True)
    spm.add_argument("--bucket", required=True, choices=("active", "maintenance", "parked", "archived"))
    spm.add_argument("--next-action", default=None)
    spm.add_argument("--outcome", default=None)
    spm.add_argument("--source", default="chat")
    spm.set_defaults(func=cmd_priority_move)

    sclog = sub.add_parser("coach-log-add", help="Append a dated session note to a member's coach_log.md.")
    sclog.add_argument("--profile", required=True)
    sclog.add_argument("--entry", required=True)
    sclog.add_argument("--date", default="")
    sclog.set_defaults(func=cmd_coach_log_add)

    scmig = sub.add_parser("coach-migrate", help="Split coach_notes.md into hot coach_rules.md + cold coach_log.md.")
    scmig.add_argument("--profile", required=True)
    scmig.add_argument("--apply", action="store_true", help="Write coach_rules.md and coach_log.md (default is dry-run).")
    scmig.add_argument("--force", action="store_true", help="Overwrite existing coach_rules.md if present.")
    scmig.set_defaults(func=cmd_coach_migrate)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
