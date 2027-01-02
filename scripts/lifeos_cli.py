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
import re
import secrets
import sys
import time
from datetime import date, datetime, timedelta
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
    restricted_pages = srv.get_ai_consent_pages(hh, pid)
    restricted_set = set(restricted_pages)

    def _is_mod_restricted(mod_name: str) -> bool:
        return srv.is_module_ai_consent_restricted(hh, mod_name, pid)

    def _safe_activity_summary(entry: dict) -> str:
        pg = srv.normalize_ai_consent_page_key(entry.get("page") or "")
        if pg and pg in restricted_set:
            return f"Updated {entry.get('area') or 'page'} (AI Consent restricted)"
        return str(entry.get("summary") or "")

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
    if restricted_pages:
        brief["aiConsentRestrictedPages"] = restricted_pages

    # Unread partner updates (member) or recent shared activity (family)
    if member:
        unread, new_seen = _get_unread_activity(hh, pid, mark_seen=mark_seen)
        brief["unreadPartnerUpdates"] = [
            {
                "timestamp": str(e.get("timestamp") or "")[:16],
                "actor": e.get("actor"),
                "area": e.get("area"),
                "summary": _safe_activity_summary(e),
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
                "summary": _safe_activity_summary(e),
            }
            for e in recent[:8]
        ]

    # Shared: priorities (active only)
    if not _is_mod_restricted("priorities"):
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
    if not _is_mod_restricted("sync"):
        sync = srv.load_json(srv.SYNC_FILE, {})
        open_agenda = [a for a in (sync.get("nextAgenda") or []) if isinstance(a, dict) and not a.get("done")]
        brief["sync"] = {
            "cadence": sync.get("cadence") or "",
            "openAgenda": [{"id": a.get("id"), "text": srv._trunc(a.get("text") or "", 90)} for a in open_agenda[:6]],
            "agreementsCount": len(sync.get("activeAgreements") or []),
        }

    if not _is_mod_restricted("meals"):
        meals = srv.load_json(srv.MEALS_FILE, {})
        open_groceries = [g for g in (meals.get("groceryList") or []) if isinstance(g, dict) and not g.get("checked")]
        brief["meals"] = {
            "today": _today_meal_line(meals),
            "openGroceriesCount": len(open_groceries),
            "openGroceriesSample": [srv._trunc(g.get("item") or "", 32) for g in open_groceries[:6]],
        }

    if not _is_mod_restricted("shopping"):
        shop = srv.load_json(srv.SHOPPING_FILE, {})
        open_shop = [it for it in (shop.get("items") or []) if isinstance(it, dict) and not it.get("checked")]
        brief["shopping"] = {
            "openCount": len(open_shop),
            "openSample": [
                f"{srv._trunc(it.get('name') or '', 28)} ({it.get('store') or 'Other'})"
                for it in open_shop[:6]
            ],
        }

    if not _is_mod_restricted("food-reviews"):
        fr = srv.load_json(srv.FOOD_REVIEWS_FILE, {})
        revs = [r for r in (fr.get("reviews") or []) if isinstance(r, dict)]
        revs.sort(key=lambda r: (str(r.get("date") or ""), str(r.get("createdAt") or "")), reverse=True)
        brief["foodReviews"] = {
            "count": len(revs),
            "recent": [
                {
                    "meal": srv._trunc(r.get("meal") or "", 32),
                    "sourceName": srv._trunc(r.get("sourceName") or "", 24),
                    "rating": r.get("rating"),
                    "date": r.get("date") or "",
                }
                for r in revs[:3]
            ],
        }

    if not _is_mod_restricted("mental-health"):
        mh = srv.load_json(srv.MENTAL_HEALTH_FILE, {})
        mh_entries = [e for e in (mh.get("entries") or []) if isinstance(e, dict)]
        mh_entries.sort(
            key=lambda e: (str(e.get("date") or ""), str(e.get("time") or ""), str(e.get("createdAt") or "")),
            reverse=True,
        )
        brief["mentalHealth"] = {
            "count": len(mh_entries),
            "recent": [
                {
                    "date": e.get("date") or "",
                    "authorName": srv._trunc(e.get("authorName") or e.get("author") or "", 24),
                    "feelings": [str(f).strip() for f in (e.get("feelings") or []) if str(f or "").strip()][:3],
                    "title": srv._trunc(e.get("title") or "", 36),
                }
                for e in mh_entries[:3]
            ],
        }

    if not _is_mod_restricted("maintenance"):
        maint = srv.load_json(srv.MAINTENANCE_FILE, {})
        soon_s = (datetime.now().astimezone().date() + timedelta(days=7)).isoformat()
        today_s = srv.today_local()
        maint_due = []
        for t in (maint.get("tasks") or []):
            if not isinstance(t, dict) or t.get("paused"):
                continue
            nd = str(t.get("nextDue") or "")
            if not nd or nd > soon_s:
                continue
            assignee = str(t.get("assignee") or "").strip().lower()
            if member and assignee and assignee != pid.lower():
                continue
            maint_due.append(t)
        maint_due.sort(key=lambda t: str(t.get("nextDue") or "9999-99-99"))
        brief["maintenance"] = {
            "dueCount": len(maint_due),
            "overdueCount": sum(1 for t in maint_due if str(t.get("nextDue") or "") < today_s),
            "dueSoon": [
                {
                    "id": t.get("id"),
                    "title": srv._trunc(t.get("title") or "", 55),
                    "nextDue": t.get("nextDue"),
                    "assignee": t.get("assignee") or "",
                    "owner": t.get("owner") or "",
                }
                for t in maint_due[:5]
            ],
        }

    if not _is_mod_restricted("vehicles"):
        vdoc = srv.load_json(srv.VEHICLES_FILE, {})
        soon_v = (datetime.now().astimezone().date() + timedelta(days=30)).isoformat()
        veh_alerts = []
        active_vehicles = [
            v for v in (vdoc.get("vehicles") or [])
            if isinstance(v, dict) and str(v.get("status") or "active") == "active"
        ]
        for v in active_vehicles:
            ymm = " ".join(str(v.get(k) or "").strip() for k in ("year", "make", "model") if str(v.get(k) or "").strip())
            vname = str(v.get("nickname") or "").strip() or ymm or "Vehicle"
            for label, field in (("Registration", "registrationExpires"), ("Inspection", "inspectionExpires")):
                ds = str(v.get(field) or "").strip()
                if ds and ds <= soon_v:
                    veh_alerts.append({"vehicle": vname, "item": label, "due": ds})
            seen_svc = set()
            logs_sorted = sorted(
                [le for le in (v.get("maintenanceLog") or []) if isinstance(le, dict)],
                key=lambda x: str(x.get("date") or ""),
                reverse=True,
            )
            for le in logs_sorted:
                svc = str(le.get("service") or "").strip()
                sk = svc.lower()
                if not sk or sk in seen_svc:
                    continue
                seen_svc.add(sk)
                nd = str(le.get("nextDueDate") or "").strip()
                if nd and nd <= soon_v:
                    veh_alerts.append({"vehicle": vname, "item": srv._trunc(svc, 40), "due": nd})
        veh_alerts.sort(key=lambda x: str(x.get("due") or "9999-99-99"))
        brief["vehicles"] = {
            "activeCount": len(active_vehicles),
            "dueSoon": veh_alerts[:5],
        }

    if not _is_mod_restricted("conflicts"):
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
    if child_path.exists() and not _is_mod_restricted("child"):
        child = srv.load_json(child_path, {})
        word_log = child.get("wordAndMilestoneLog") or []
        growth_log = sorted(
            [g for g in (child.get("growthLog") or []) if isinstance(g, dict)],
            key=lambda g: str(g.get("date") or ""),
            reverse=True,
        )
        latest_g = growth_log[0] if growth_log else None
        dep_summary = {
            "name": child.get("childName") or dep.get("displayName", "Child"),
            "ageMonths": child.get("currentAgeMonths"),
            "window": child.get("windowLabel") or "",
            "recentLogs": [
                f"{x.get('date', '')} [{x.get('type', 'Log')}] {srv._trunc(x.get('entry', ''), 70)}"
                for x in word_log[:3]
                if isinstance(x, dict)
            ],
        }
        if latest_g:
            dep_summary["latestGrowth"] = {
                "date": latest_g.get("date"),
                "weightLbs": latest_g.get("weightLbs"),
                "heightIn": latest_g.get("heightIn"),
                "headCircumferenceIn": latest_g.get("headCircumferenceIn"),
            }
        upcoming_active = [
            u for u in (child.get("upcomingMilestones") or [])
            if isinstance(u, dict) and u.get("status") != "Achieved"
        ]
        if upcoming_active:
            dep_summary["upcomingMilestones"] = [
                f"[{u.get('domain', 'Dev')} · {u.get('status', 'Coming Up')}] {u.get('title', '')}"
                for u in upcoming_active[:3]
            ]
        brief["dependent"] = dep_summary

    fc_path = srv.DATA_DIR / "shared" / "family_context.md"
    if fc_path.exists() and not _is_mod_restricted("family-context"):
        brief["familyContext"] = _clip_md(fc_path.read_text(encoding="utf-8"), 1000, "family-context")

    # Personal lane ONLY for authenticated member
    if member:
        state_restricted = _is_mod_restricted("state")
        health_restricted = _is_mod_restricted("health")
        coach_src, coach_text = _load_coach_brief(member)
        if state_restricted:
            brief["personal"] = {
                "stateRestricted": True,
                "coachSource": coach_src,
                "coachRules": coach_text,
                "health": None if health_restricted else _summarize_health(hh, member, days=days),
            }
        else:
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
                    "due": _format_window_due_note(u) if (u.get("window") or u.get("targetDate")) else (u.get("due") or ""),
                    "category": u.get("category") or "",
                }
                for u in (state.get("upcomingTasks") or [])
                if isinstance(u, dict) and not u.get("done")
            ]
            metrics = state.get("metrics") or {}
            compact_metrics = {k: v for k, v in metrics.items() if v not in (None, "", [], {})}

            brief["personal"] = {
                "stateUpdatedAt": state.get("updatedAt"),
                "metrics": compact_metrics,
                "activeGoals": active_goals,
                "openMilestones": open_milestones[:8],
                "moreOpenMilestones": max(0, len(open_milestones) - 8),
                "coachSource": coach_src,
                "coachRules": coach_text,
                "health": None if health_restricted else _summarize_health(hh, member, days=days),
            }

    return brief


def _render_brief_md(b: dict) -> str:
    prof = b["profile"]
    lines = [
        f"# Life OS Brief — {prof['displayName']} (`{prof['id']}`)",
        f"Date: {b['date']} ({b['weekday']}) · Mode: {prof['mode']} · Shared modules: {', '.join(prof['sharedModules'])}",
    ]
    if b.get("aiConsentRestrictedPages"):
        lines.append(
            "AI Consent Restricted (omitted; ask user before reading with `--consent`): "
            + ", ".join(b["aiConsentRestrictedPages"])
        )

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
        if p.get("stateRestricted"):
            lines.append("- Personal dashboard goals/milestones omitted (AI Consent restricted).")
        else:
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
    if "sharedPriorities" in b:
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

    sh = b.get("shopping") or {}
    if sh.get("openCount"):
        lines.append(f"- **Shopping List ({sh['openCount']} open):** {', '.join(sh.get('openSample') or [])}")

    fr = b.get("foodReviews") or {}
    if fr.get("count"):
        sample = "; ".join(
            f"{r['meal']}" + (f" @ {r['sourceName']}" if r.get("sourceName") else "") + (f" ({r['rating']}/5)" if r.get("rating") not in (None, "") else "")
            for r in (fr.get("recent") or [])
        )
        lines.append(f"- **Food Reviews ({fr['count']} logged):** {sample}")

    mh = b.get("mentalHealth") or {}
    if mh.get("count"):
        mh_parts = []
        for e in (mh.get("recent") or []):
            label = e.get("title") or (", ".join(e.get("feelings") or [])) or "Note"
            who = f" ({e['authorName']})" if e.get("authorName") else ""
            d = f" [{e['date']}]" if e.get("date") else ""
            mh_parts.append(f"{label}{who}{d}")
        lines.append(f"- **Mental Health ({mh['count']} notes):** {'; '.join(mh_parts)}")

    hm = b.get("maintenance") or {}
    if hm.get("dueSoon"):
        items = "; ".join(f"{t['title']} ({t['nextDue']})" for t in hm["dueSoon"])
        lines.append(f"- **Home Maintenance Due Soon ({hm.get('dueCount', len(hm['dueSoon']))}):** {items}")

    vh = b.get("vehicles") or {}
    if vh.get("dueSoon"):
        items = "; ".join(f"{x['vehicle']} {x['item']} ({x['due']})" for x in vh["dueSoon"])
        lines.append(f"- **Vehicles Due Soon ({len(vh['dueSoon'])}):** {items}")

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

    personal_mods = {"state", "coach", "health", "history-personal", "housing", "care-log", "romance", "private-diary"}
    if mod in personal_mods and not member:
        _die(f"Module '{mod}' is personal and forbidden in shared/family mode.")

    if srv.is_module_ai_consent_restricted(hh, mod, pid) and not getattr(args, "consent", False):
        _die(
            f"Refused: '{mod}' is AI Consent restricted for this page. Ask the user for explicit consent in this conversation before passing --consent.",
            code=2,
        )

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

    elif mod == "romance":
        assert member is not None
        default_rom = {
            "version": 1,
            "updatedAt": None,
            "partnerProfile": {"notes": "", "loveSignals": [], "frictionBlockers": []},
            "ideas": [],
            "plans": [],
        }
        rom = srv.load_json(srv.get_member_file(member, "romance.json"), default_rom)
        if not show_all:
            rom = dict(rom)
            rom["ideas"] = [i for i in (rom.get("ideas") or []) if isinstance(i, dict) and str(i.get("status") or "").lower() != "done"][:limit]
            rom["plans"] = [p for p in (rom.get("plans") or []) if isinstance(p, dict) and str(p.get("status") or "").lower() != "done"][:limit]
        result = rom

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

    elif mod == "house":
        result = srv.load_json(srv.HOUSE_FILE, srv.default_house_data())

    elif mod == "contacts":
        cd = srv.load_json(srv.CONTACTS_FILE, srv.default_contacts_data())
        contacts = [c for c in (cd.get("contacts") or []) if isinstance(c, dict)]
        contacts.sort(key=lambda c: (
            str(c.get("category") or "").strip().lower() == "archive",
            not bool(c.get("favorite")),
            str(c.get("name") or "").lower(),
        ))
        if not show_all:
            contacts = contacts[:limit]
        safe_contacts = []
        for c in contacts:
            item = {k: v for k, v in c.items() if k != "photo"}
            if c.get("photo"):
                item["hasPhoto"] = True
            safe_contacts.append(item)
        result = {"updatedAt": cd.get("updatedAt"), "count": len(cd.get("contacts") or []), "contacts": safe_contacts}

    elif mod == "family-tree":
        ft = srv.load_json(srv.FAMILY_TREE_FILE, srv.default_family_tree_data())
        people = [p for p in (ft.get("people") or []) if isinstance(p, dict)]
        people.sort(key=lambda p: (int(p.get("generation") or 0), str(p.get("name") or "").lower()))
        result = {"updatedAt": ft.get("updatedAt"), "count": len(people), "people": people}

    elif mod == "media":
        md = srv.load_json(srv.MEDIA_FILE, srv.default_media_data())
        items = [i for i in (md.get("items") or []) if isinstance(i, dict)]
        if not show_all:
            items = [i for i in items if str(i.get("status") or "") != "Dropped"]
        items.sort(key=lambda i: (str(i.get("updatedAt") or "")), reverse=True)
        if not show_all:
            items = items[:limit]
        result = {"updatedAt": md.get("updatedAt"), "count": len(md.get("items") or []), "items": items}

    elif mod == "maintenance":
        hm = srv.load_json(srv.MAINTENANCE_FILE, srv.default_maintenance_data())
        tasks = [t for t in (hm.get("tasks") or []) if isinstance(t, dict)]
        if not show_all:
            tasks = [t for t in tasks if not t.get("paused")]
        tasks.sort(key=lambda t: (bool(t.get("paused")), str(t.get("nextDue") or "9999-99-99")))
        result = {"updatedAt": hm.get("updatedAt"), "count": len(tasks), "tasks": tasks}

    elif mod == "storage":
        st = srv.load_json(srv.STORAGE_FILE, srv.default_storage_data())
        locs = [l for l in (st.get("locations") or []) if isinstance(l, dict)]
        items = [it for it in (st.get("items") or []) if isinstance(it, dict)]
        result = {
            "updatedAt": st.get("updatedAt"),
            "locationCount": len(locs),
            "itemCount": len(items),
            "locations": locs,
            "items": items,
        }

    elif mod == "pets":
        pd = srv.load_json(srv.PETS_FILE, srv.default_pets_data())
        pets = [p for p in (pd.get("pets") or []) if isinstance(p, dict)]
        if not show_all:
            pets = [p for p in pets if not p.get("archived")]
        result = {
            "updatedAt": pd.get("updatedAt"),
            "count": len(pets),
            "notes": pd.get("notes") or "",
            "pets": pets,
        }

    elif mod == "tech-notes":
        td = srv.load_json(srv.TECH_NOTES_FILE, srv.default_tech_notes_data())
        entries = [e for e in (td.get("entries") or []) if isinstance(e, dict)]
        result = {
            "updatedAt": td.get("updatedAt"),
            "count": len(entries),
            "notes": td.get("notes") or "",
            "entries": entries,
        }

    elif mod == "references":
        rd = srv.load_json(srv.REFERENCES_FILE, srv.default_references_data())
        cats = [c for c in (rd.get("categories") or []) if isinstance(c, dict)]
        items = [it for it in (rd.get("items") or []) if isinstance(it, dict)]
        result = {
            "updatedAt": rd.get("updatedAt"),
            "categoryCount": len(cats),
            "itemCount": len(items),
            "categories": cats,
            "items": items,
        }

    elif mod == "vehicles":
        vd = srv.load_json(srv.VEHICLES_FILE, srv.default_vehicles_data())
        vehs = [v for v in (vd.get("vehicles") or []) if isinstance(v, dict)]
        if not show_all:
            vehs = [v for v in vehs if str(v.get("status") or "active") == "active"]
        out_vehs = []
        for v in vehs:
            item = dict(v)
            logs = sorted(
                [le for le in (v.get("maintenanceLog") or []) if isinstance(le, dict)],
                key=lambda x: str(x.get("date") or ""),
                reverse=True,
            )
            item["maintenanceLog"] = logs if show_all else logs[:limit]
            out_vehs.append(item)
        result = {"updatedAt": vd.get("updatedAt"), "count": len(out_vehs), "vehicles": out_vehs}

    elif mod == "shopping":
        sh = srv.load_json(srv.SHOPPING_FILE, srv.default_shopping_data())
        items = [it for it in (sh.get("items") or []) if isinstance(it, dict)]
        if not show_all:
            items = [it for it in items if not it.get("checked")]
        result = {
            "updatedAt": sh.get("updatedAt"),
            "stores": sh.get("stores") or [],
            "count": len(items),
            "items": items,
            "defaults": sh.get("defaults") or [],
        }

    elif mod == "food-reviews":
        fr = srv.load_json(srv.FOOD_REVIEWS_FILE, srv.default_food_reviews_data())
        revs = [r for r in (fr.get("reviews") or []) if isinstance(r, dict)]
        revs.sort(key=lambda r: (str(r.get("date") or ""), str(r.get("createdAt") or "")), reverse=True)
        total = len(revs)
        if not show_all:
            revs = revs[:limit]
        result = {
            "updatedAt": fr.get("updatedAt"),
            "total": total,
            "count": len(revs),
            "reviews": revs,
        }

    elif mod in ("diary", "private-diary"):
        if mod == "private-diary":
            assert member is not None
            ddata = srv.load_json(srv.get_member_file(member, "diary.json"), srv.default_diary_data())
        else:
            ddata = srv.load_json(srv.DIARY_FILE, srv.default_diary_data())
        entries = [e for e in (ddata.get("entries") or []) if isinstance(e, dict)]
        entries.sort(key=lambda e: (str(e.get("date") or ""), str(e.get("createdAt") or "")), reverse=True)
        if not show_all:
            entries = entries[:limit]
        result = {"updatedAt": ddata.get("updatedAt"), "count": len(entries), "entries": entries}

    elif mod == "exercises":
        edata = srv.load_json(srv.EXERCISES_FILE, srv.default_exercises_data())
        routines = [r for r in (edata.get("routines") or []) if isinstance(r, dict)]
        logs = [l for l in (edata.get("logs") or []) if isinstance(l, dict)]
        logs.sort(key=lambda l: (str(l.get("date") or ""), str(l.get("createdAt") or "")), reverse=True)
        if not show_all:
            logs = logs[:limit]
        result = {
            "updatedAt": edata.get("updatedAt"),
            "equipment": edata.get("equipment") or [],
            "notes": edata.get("notes") or "",
            "routineCount": len(routines),
            "logCount": len(logs),
            "routines": routines,
            "logs": logs,
        }

    elif mod == "mental-health":
        mdata = srv.load_json(srv.MENTAL_HEALTH_FILE, srv.default_mental_health_data())
        entries = [e for e in (mdata.get("entries") or []) if isinstance(e, dict)]
        entries.sort(
            key=lambda e: (str(e.get("date") or ""), str(e.get("time") or ""), str(e.get("createdAt") or "")),
            reverse=True,
        )
        total = len(entries)
        if not show_all:
            entries = entries[:limit]
        result = {
            "updatedAt": mdata.get("updatedAt"),
            "total": total,
            "count": len(entries),
            "entries": entries,
        }

    elif mod == "intimacy":
        idata = srv.load_json(srv.INTIMACY_FILE, srv.default_intimacy_data())
        entries = [e for e in (idata.get("entries") or []) if isinstance(e, dict)]
        entries.sort(key=lambda e: (str(e.get("date") or ""), str(e.get("createdAt") or "")), reverse=True)
        if not show_all:
            entries = entries[:limit]
        ideas = [i for i in (idata.get("ideas") or []) if isinstance(i, dict)]
        result = {
            "updatedAt": idata.get("updatedAt"),
            "goals": idata.get("goals") or {},
            "count": len(entries),
            "entries": entries,
            "ideas": ideas,
        }

    elif mod == "activity":
        act = srv.load_activity(hh)
        entries = act.get("entries") or []
        if not show_all:
            entries = entries[:limit]
        if not getattr(args, "consent", False):
            restricted_set = set(srv.get_ai_consent_pages(hh, pid))
            if restricted_set:
                sanitized = []
                for e in entries:
                    if isinstance(e, dict) and srv.normalize_ai_consent_page_key(e.get("page") or "") in restricted_set:
                        ec = dict(e)
                        ec["summary"] = f"Updated {e.get('area') or 'page'} (AI Consent restricted)"
                        ec["details"] = []
                        sanitized.append(ec)
                    else:
                        sanitized.append(e)
                entries = sanitized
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
        consent = bool(getattr(args, "consent", False))
        restricted_set = set(srv.get_ai_consent_pages(hh, pid)) if not consent else set()
        if srv.CUSTOM_PAGES_DIR.exists():
            for pf in sorted(srv.CUSTOM_PAGES_DIR.glob("*.json")):
                try:
                    page_key = f"/goal-page.html?slug={pf.stem}"
                    if not consent and page_key in restricted_set:
                        pages.append({"slug": pf.stem, "aiConsentRestricted": True})
                        continue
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
                due_txt = _format_window_due_note(u) if (u.get("window") or u.get("targetDate")) else u.get("due")
                meta = " · ".join(str(x) for x in (u.get("category"), due_txt) if x)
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

    if mod == "house":
        basics = data.get("basics") if isinstance(data.get("basics"), dict) else {}
        systems = data.get("systems") or []
        contacts = data.get("contacts") or []
        lines.append("# House")
        fact_labels = [
            ("name", "Name"), ("address", "Address"), ("propertyType", "Type"),
            ("ownership", "Ownership"), ("yearBuilt", "Year Built"), ("sqFt", "Sq Ft"),
            ("lotSize", "Lot Size"), ("bedrooms", "Bedrooms"), ("bathrooms", "Bathrooms"),
            ("stories", "Stories"), ("garage", "Garage"), ("moveInDate", "Move-in / Purchase"),
            ("hoaName", "HOA"), ("parcelNumber", "Parcel / APN"),
            ("trashDay", "Trash Day"), ("recyclingDay", "Recycling Day"),
        ]
        shown = [f"- **{lbl}:** {basics[k]}" for k, lbl in fact_labels if str(basics.get(k) or "").strip()]
        if shown:
            lines.append("\n## Basic Facts")
            lines.extend(shown)
        if systems:
            lines.append(f"\n## Systems & Specs ({len(systems)})")
            for s in systems:
                if not isinstance(s, dict):
                    continue
                val_s = f": {s['value']}" if s.get("value") else ""
                note_s = f" — {s['notes']}" if s.get("notes") else ""
                lines.append(f"- [{s.get('category') or 'General'}] **{s.get('label') or ''}**{val_s}{note_s}")
        if contacts:
            lines.append(f"\n## Utilities & Contacts ({len(contacts)})")
            for c in contacts:
                if not isinstance(c, dict):
                    continue
                bits = [str(c.get(k) or "").strip() for k in ("phone", "account", "website", "notes") if str(c.get(k) or "").strip()]
                lines.append(f"- [{c.get('category') or 'Contact'}] **{c.get('name') or ''}**" + (f" — {' · '.join(bits)}" if bits else ""))
        if data.get("notes"):
            lines.append("\n## Notes")
            lines.append(str(data["notes"]))
        if not shown and not systems and not contacts and not data.get("notes"):
            lines.append("\nNo house facts recorded yet.")
        return "\n".join(lines) + "\n"

    if mod == "contacts":
        contacts = data.get("contacts") or []
        total = data.get("count", len(contacts))
        lines.append(f"# Contacts ({total})")
        if not contacts:
            lines.append("\nNo contacts saved yet.")
            return "\n".join(lines) + "\n"
        for c in contacts:
            if not isinstance(c, dict):
                continue
            star = "★ " if c.get("favorite") else ""
            cat = f"[{c.get('category') or 'General'}] "
            bits = []
            for k in ("relationship", "company", "role", "phone", "email", "address", "birthday"):
                val = str(c.get(k) or "").strip()
                if val:
                    bits.append(val)
            tags = [str(t).strip() for t in (c.get("tags") or []) if str(t).strip()]
            if tags:
                bits.append("tags: " + ", ".join(tags))
            lines.append(f"- {star}{cat}**{c.get('name') or 'Unnamed'}**" + (f" — {' · '.join(bits)}" if bits else ""))
            if str(c.get("notes") or "").strip():
                lines.append(f"  - Notes: {str(c.get('notes')).strip()}")
            for n in (c.get("noteLog") or [])[:3]:
                if isinstance(n, dict) and str(n.get("text") or "").strip():
                    lines.append(f"  - [{n.get('date') or ''}] {str(n.get('text')).strip()}")
        return "\n".join(lines) + "\n"

    if mod == "family-tree":
        people = data.get("people") or []
        total = data.get("count", len(people))
        lines.append(f"# Family Tree ({total})")
        if not people:
            lines.append("\nNo family tree members recorded yet.")
            return "\n".join(lines) + "\n"
        by_id = {str(p.get("id")): p.get("name") or "Unnamed" for p in people if isinstance(p, dict) and p.get("id")}
        for p in people:
            if not isinstance(p, dict):
                continue
            gen = p.get("generation", 0)
            bits = []
            if str(p.get("relationLabel") or "").strip():
                bits.append(str(p.get("relationLabel")).strip())
            if str(p.get("branch") or "").strip():
                bits.append(str(p.get("branch")).strip())
            lifespan = "-".join(str(x).strip() for x in (p.get("birthYear"), p.get("deathYear")) if str(x or "").strip())
            if lifespan:
                bits.append(lifespan)
            if str(p.get("location") or "").strip():
                bits.append(str(p.get("location")).strip())
            parents = [by_id[pid] for pid in (p.get("parentIds") or []) if pid in by_id]
            partners = [by_id[pid] for pid in (p.get("partnerIds") or []) if pid in by_id]
            if parents:
                bits.append("parents: " + ", ".join(parents))
            if partners:
                bits.append("partner: " + ", ".join(partners))
            if str(p.get("contactId") or "").strip():
                bits.append(f"contact: {p.get('contactId')}")
            lines.append(f"- [Gen {gen}] **{p.get('name') or 'Unnamed'}**" + (f" — {' · '.join(bits)}" if bits else ""))
            if str(p.get("notes") or "").strip():
                lines.append(f"  - Notes: {str(p.get('notes')).strip()}")
        return "\n".join(lines) + "\n"

    if mod == "media":
        items = data.get("items") or []
        total = data.get("count", len(items))
        lines.append(f"# Media & Books ({total})")
        if not items:
            lines.append("\nNo media or books tracked yet.")
            return "\n".join(lines) + "\n"
        for it in items:
            if not isinstance(it, dict):
                continue
            mtype = it.get("mediaType") or "Media"
            status = it.get("status") or "Queue"
            rating = f" ★{it['rating']}/5" if it.get("rating") else ""
            bits = []
            for k in ("creator", "year", "releaseDate", "progress"):
                v = str(it.get(k) or "").strip()
                if v:
                    bits.append(v)
            lines.append(f"- [{mtype} · {status}]{rating} **{it.get('title') or 'Untitled'}**" + (f" — {' · '.join(bits)}" if bits else ""))
            if str(it.get("review") or "").strip():
                lines.append(f"  - Review: {str(it.get('review')).strip()}")
        return "\n".join(lines) + "\n"

    if mod == "maintenance":
        tasks = data.get("tasks") or []
        lines.append(f"# Home Maintenance ({len(tasks)} {'all' if show_all else 'active'})")
        if not tasks:
            lines.append("\nNo maintenance tasks scheduled.")
        for t in tasks:
            if not isinstance(t, dict):
                continue
            cad = f"every {t.get('intervalValue', 1)} {t.get('intervalUnit', 'weeks')}"
            if t.get("preferredDay"):
                cad += f" ({t['preferredDay']}s)"
            elif t.get("anchorHint"):
                cad += f" ({t['anchorHint']})"
            status = " [PAUSED]" if t.get("paused") else ""
            who = f" [{t.get('owner') or t.get('assignee')}]" if (t.get("assignee") or t.get("owner")) else " [Everyone]"
            last_s = f" · last {t['lastCompleted']}" if t.get("lastCompleted") else ""
            note_s = f" — {t['notes']}" if t.get("notes") else ""
            lines.append(f"- `{t.get('id', '')}` **{t.get('title', '')}**{who}{status} — {cad} · next `{t.get('nextDue') or 'unscheduled'}`{last_s}{note_s}")
        return "\n".join(lines) + "\n"

    if mod == "pets":
        pets = [p for p in (data.get("pets") or []) if isinstance(p, dict)]
        lines.append(f"# Pets ({len(pets)})")
        if not pets:
            lines.append("\nNo animals logged.")
            return "\n".join(lines) + "\n"
        for p in pets:
            bits = [x for x in (p.get("species"), p.get("breed"), p.get("weight")) if str(x or "").strip()]
            meta_s = f" ({' · '.join(bits)})" if bits else ""
            arch_s = " [archived]" if p.get("archived") else ""
            lines.append(f"\n## {p.get('name', 'Unnamed')}{meta_s}{arch_s} (`{p.get('id', '')}`)")
            if str(p.get("foodBrand") or "").strip():
                lines.append(f"- **Diet / Food:** {p['foodBrand']}")
            slots = [s for s in (p.get("feedingSchedule") or []) if isinstance(s, dict)]
            slots.sort(key=lambda s: str(s.get("time") or "99:99"))
            if slots:
                lines.append("- **Food Schedule:**")
                for s in slots:
                    t_s = s.get("time") or "Anytime"
                    detail = " · ".join(str(x).strip() for x in (s.get("amount"), s.get("food")) if str(x or "").strip())
                    note_s = f" — {s['notes']}" if str(s.get("notes") or "").strip() else ""
                    lines.append(f"  - `{t_s}` **{s.get('label', 'Feeding')}**{': ' + detail if detail else ''}{note_s}")
            if str(p.get("vetName") or "").strip() or str(p.get("vetPhone") or "").strip():
                vet = " · ".join(str(x).strip() for x in (p.get("vetName"), p.get("vetPhone")) if str(x or "").strip())
                lines.append(f"- **Vet:** {vet}")
            if str(p.get("notes") or "").strip():
                lines.append(f"- **Notes:** {p['notes']}")
        return "\n".join(lines) + "\n"

    if mod == "tech-notes":
        entries = [e for e in (data.get("entries") or []) if isinstance(e, dict)]
        lines.append(f"# Tech Notes ({len(entries)})")
        if not entries and not str(data.get("notes") or "").strip():
            lines.append("\nNo tech notes logged.")
            return "\n".join(lines) + "\n"
        entries_sorted = sorted(
            entries,
            key=lambda e: (0 if e.get("pinned") else 1, str(e.get("category") or "Other").lower(), str(e.get("title") or "").lower()),
        )
        for e in entries_sorted:
            pin_s = " ★" if e.get("pinned") else ""
            cat_s = f" [{e.get('category')}]" if str(e.get("category") or "").strip() else ""
            lines.append(f"\n## {e.get('title', 'Untitled')}{cat_s}{pin_s} (`{e.get('id', '')}`)")
            if str(e.get("url") or "").strip():
                lines.append(f"- **URL:** {e['url']}")
            if str(e.get("ipAddress") or "").strip():
                lines.append(f"- **IP / Host:** `{e['ipAddress']}`")
            meta = " · ".join(str(x).strip() for x in (e.get("location"), e.get("deviceModel")) if str(x or "").strip())
            if meta:
                lines.append(f"- **Device / Location:** {meta}")
            tags = [str(t).strip() for t in (e.get("tags") or []) if str(t or "").strip()]
            if tags:
                lines.append(f"- **Tags:** {', '.join('#' + t for t in tags)}")
            if str(e.get("notes") or "").strip():
                lines.append(f"- **Notes:** {e['notes']}")
        if str(data.get("notes") or "").strip():
            lines.append(f"\n## General Tech Notes\n{data['notes']}")
        return "\n".join(lines) + "\n"

    if mod == "references":
        cats = [c for c in (data.get("categories") or []) if isinstance(c, dict)]
        items = [it for it in (data.get("items") or []) if isinstance(it, dict)]
        lines.append(f"# References ({len(cats)} subcategories · {len(items)} items)")
        if not cats and not items:
            lines.append("\nNo reference items yet.")
            return "\n".join(lines) + "\n"
        by_cat: dict[str, list[dict]] = {}
        for it in items:
            by_cat.setdefault(str(it.get("categoryId") or ""), []).append(it)
        for cat in cats:
            cid = str(cat.get("id") or "")
            cname = str(cat.get("name") or cid).strip()
            icon = f"{cat['icon']} " if str(cat.get("icon") or "").strip() else ""
            citems = by_cat.pop(cid, [])
            lines.append(f"\n## {icon}{cname} ({len(citems)}) (`{cid}`)")
            if str(cat.get("description") or "").strip():
                lines.append(f"*{cat['description']}*")
            for it in sorted(citems, key=lambda x: (0 if x.get("pinned") else 1)):
                pin_s = " ★" if it.get("pinned") else ""
                title = str(it.get("title") or "").strip() or "Note"
                lines.append(f"\n### {title}{pin_s} (`{it.get('id', '')}`)")
                if str(it.get("formula") or "").strip():
                    lines.append(f"- **Formula:** `{it['formula']}`")
                if str(it.get("body") or "").strip():
                    lines.append(f"- **Details:** {it['body']}")
                if str(it.get("example") or "").strip():
                    lines.append(f"- **Example:** {it['example']}")
                tags = [str(t).strip() for t in (it.get("tags") or []) if str(t or "").strip()]
                if tags:
                    lines.append(f"- **Tags:** {', '.join('#' + t for t in tags)}")
            if str(cat.get("notes") or "").strip():
                lines.append(f"\n- **Sub-page Notes:** {cat['notes']}")
        return "\n".join(lines) + "\n"

    if mod == "storage":
        locs = [l for l in (data.get("locations") or []) if isinstance(l, dict)]
        items = [it for it in (data.get("items") or []) if isinstance(it, dict)]
        lines.append(f"# Home Storage Inventory ({len(locs)} locations · {len(items)} items)")
        if not locs and not items:
            lines.append("\nNo storage locations or items logged.")
            return "\n".join(lines) + "\n"
        loc_map = {str(l.get("id") or ""): l for l in locs if l.get("id")}
        by_loc: dict[str, list[dict]] = {lid: [] for lid in loc_map}
        unassigned: list[dict] = []
        for it in items:
            lid = str(it.get("locationId") or "")
            if lid in by_loc:
                by_loc[lid].append(it)
            else:
                unassigned.append(it)
        for l in locs:
            lid = str(l.get("id") or "")
            area_s = f" [{l['area']}]" if str(l.get("area") or "").strip() else ""
            lines.append(f"\n## {l.get('name', 'Unnamed')}{area_s} (`{lid}`)")
            if str(l.get("notes") or "").strip():
                lines.append(f"_{l['notes']}_")
            litems = by_loc.get(lid) or []
            if not litems:
                lines.append("- _(empty)_")
            for it in litems:
                bits = [x for x in (f"Qty {it['quantity']}" if it.get("quantity") else "", it.get("category") or "") if x]
                meta_s = f" ({' · '.join(bits)})" if bits else ""
                note_s = f" — {it['notes']}" if str(it.get("notes") or "").strip() else ""
                lines.append(f"- `{it.get('id', '')}` **{it.get('name', '')}**{meta_s}{note_s}")
        if unassigned:
            lines.append("\n## Unassigned")
            for it in unassigned:
                bits = [x for x in (f"Qty {it['quantity']}" if it.get("quantity") else "", it.get("category") or "") if x]
                meta_s = f" ({' · '.join(bits)})" if bits else ""
                note_s = f" — {it['notes']}" if str(it.get("notes") or "").strip() else ""
                lines.append(f"- `{it.get('id', '')}` **{it.get('name', '')}**{meta_s}{note_s}")
        return "\n".join(lines) + "\n"

    if mod == "vehicles":
        vehs = data.get("vehicles") or []
        lines.append(f"# Vehicles ({len(vehs)} {'all' if show_all else 'active'})")
        if not vehs:
            lines.append("\nNo vehicles recorded.")
        for v in vehs:
            if not isinstance(v, dict):
                continue
            ymm = " ".join(str(v.get(k) or "").strip() for k in ("year", "make", "model", "trim") if str(v.get(k) or "").strip())
            title = str(v.get("nickname") or "").strip() or ymm or "Vehicle"
            sub = f" ({ymm})" if title != ymm and ymm else ""
            st = f" [{v.get('status')}]" if v.get("status") and v.get("status") != "active" else ""
            bits = []
            if v.get("licensePlate"):
                bits.append(f"Plate `{v['licensePlate']}`")
            if v.get("odometer"):
                bits.append(f"{v['odometer']} mi")
            if v.get("registrationExpires"):
                bits.append(f"Reg exp {v['registrationExpires']}")
            if v.get("inspectionExpires"):
                bits.append(f"Insp due {v['inspectionExpires']}")
            lines.append(f"\n## `{v.get('id', '')}` {title}{sub}{st}")
            if bits:
                lines.append("- " + " · ".join(bits))
            if v.get("vin"):
                lines.append(f"- VIN: `{v['vin']}`")
            logs = v.get("maintenanceLog") or []
            if logs:
                lines.append(f"- Maintenance Log ({len(logs)} shown):")
                for le in logs:
                    if not isinstance(le, dict):
                        continue
                    mbits = []
                    if le.get("category"):
                        mbits.append(le["category"])
                    if le.get("odometer"):
                        mbits.append(f"{le['odometer']} mi")
                    if str(le.get("cost") or "").strip():
                        mbits.append(f"${le['cost']}")
                    if le.get("shop"):
                        mbits.append(le["shop"])
                    tail = f" ({' · '.join(mbits)})" if mbits else ""
                    lines.append(f"  - `{le.get('date') or 'no-date'}` **{le.get('service') or 'Service'}**{tail}")
            else:
                lines.append("- Maintenance Log: none")
        return "\n".join(lines) + "\n"

    if mod == "shopping":
        items = data.get("items") or []
        defs = data.get("defaults") or []
        lines.append(f"# Shared Shopping List ({len(items)} {'all' if show_all else 'open'})")
        if not items:
            lines.append("\nNo open shopping items.")
        else:
            by_store: dict[str, list[dict]] = {}
            for it in items:
                if not isinstance(it, dict):
                    continue
                st = str(it.get("store") or "Other").strip() or "Other"
                by_store.setdefault(st, []).append(it)
            for st, st_items in by_store.items():
                lines.append(f"\n## {st}")
                for it in st_items:
                    box = "[x]" if it.get("checked") else "[ ]"
                    qty_s = f" ({it['qty']})" if it.get("qty") else ""
                    note_s = f" — {it['notes']}" if it.get("notes") else ""
                    who_s = f" [✓ {it['checkedBy']}]" if (it.get("checked") and it.get("checkedBy")) else ""
                    lines.append(f"- {box} `{it.get('id', '')}` {it.get('name', '')}{qty_s}{note_s}{who_s}")
        if defs:
            lines.append(f"\n## Quick-Add Staples ({len(defs)})")
            by_dstore: dict[str, list[str]] = {}
            for d in defs:
                if isinstance(d, dict):
                    st = str(d.get("store") or "Other").strip() or "Other"
                    by_dstore.setdefault(st, []).append(str(d.get("name") or ""))
            for st, names in by_dstore.items():
                lines.append(f"- **{st}:** {', '.join(names)}")
        return "\n".join(lines) + "\n"

    if mod == "food-reviews":
        revs = data.get("reviews") or []
        total = data.get("total", len(revs))
        lines.append(f"# Food Reviews ({len(revs)} of {total})")
        if not revs:
            lines.append("\nNo food reviews logged.")
        for r in revs:
            if not isinstance(r, dict):
                continue
            meal = r.get("meal") or "Untitled Meal"
            src = r.get("sourceName") or ""
            stype = r.get("sourceType") or ""
            rating = r.get("rating")
            rating_s = f"{rating}/5" if rating not in (None, "") else "unrated"
            src_s = f" @ {src}" if src else ""
            type_s = f" [{stype}]" if stype else ""
            date_s = f" ({r.get('date')})" if r.get("date") else ""
            lines.append(f"- `{r.get('id', '')}` **{meal}**{src_s}{type_s} — **{rating_s}**{date_s}")
            desc = str(r.get("description") or "").strip()
            if desc:
                lines.append(f"  {desc}")
        return "\n".join(lines) + "\n"

    if mod in ("diary", "private-diary"):
        entries = data.get("entries") or []
        label = "Private Diary" if mod == "private-diary" else "Family Diary"
        lines.append(f"# {label} ({len(entries)} {'all' if show_all else 'recent'})")
        if not entries:
            lines.append("\nNo diary entries.")
        for e in entries:
            if not isinstance(e, dict):
                continue
            title_s = f" — {e['title']}" if e.get("title") else ""
            author_s = f" [{e.get('authorName') or e.get('author')}]" if (mod == "diary" and (e.get("authorName") or e.get("author"))) else ""
            lines.append(f"\n## {e.get('date') or 'Undated'}{title_s}{author_s}")
            if e.get("tags"):
                lines.append("Tags: " + ", ".join(f"#{x}" for x in e["tags"] if x))
            lines.append(str(e.get("body") or ""))
        return "\n".join(lines) + "\n"

    if mod == "exercises":
        routines = [r for r in (data.get("routines") or []) if isinstance(r, dict)]
        logs = [l for l in (data.get("logs") or []) if isinstance(l, dict)]
        equip = [str(x).strip() for x in (data.get("equipment") or []) if str(x or "").strip()]
        lines.append(f"# Exercises & Routines ({len(routines)} routines · {len(logs)} {'all' if show_all else 'recent'} logs)")
        if equip:
            lines.append(f"- **Home Equipment:** {', '.join(equip)}")
        if routines:
            routines_sorted = sorted(
                routines,
                key=lambda r: (0 if r.get("pinned") else 1, str(r.get("category") or "Custom").lower(), str(r.get("title") or "").lower()),
            )
            for r in routines_sorted:
                pin_s = " ★" if r.get("pinned") else ""
                cat_s = f" [{r.get('category')}]" if str(r.get("category") or "").strip() else ""
                dur_s = f" · {r['durationMin']} min" if r.get("durationMin") else ""
                diff_s = f" · {r['difficulty']}" if str(r.get("difficulty") or "").strip() else ""
                lines.append(f"\n## {r.get('title', 'Untitled')}{cat_s}{dur_s}{diff_s}{pin_s} (`{r.get('id', '')}`)")
                r_eq = [str(x).strip() for x in (r.get("equipment") or []) if str(x or "").strip()]
                if r_eq:
                    lines.append(f"- **Equipment:** {', '.join(r_eq)}")
                if str(r.get("targetMuscles") or "").strip():
                    lines.append(f"- **Focus:** {r['targetMuscles']}")
                if r.get("doneCount"):
                    last_s = f" (last {r['lastDoneAt']})" if r.get("lastDoneAt") else ""
                    lines.append(f"- **Completed:** {r['doneCount']}×{last_s}")
                if str(r.get("body") or "").strip():
                    lines.append(str(r["body"]).strip())
        if logs:
            lines.append("\n## Recent Completed Workouts")
            for l in logs:
                dur_s = f" ({l['durationMin']} min)" if l.get("durationMin") else ""
                who_s = f" [{l['memberId']}]" if l.get("memberId") else ""
                note_s = f" — {l['notes']}" if str(l.get("notes") or "").strip() else ""
                lines.append(f"- **{l.get('date') or 'Undated'}** {l.get('routineTitle') or 'Workout'}{dur_s}{who_s}{note_s}")
        if str(data.get("notes") or "").strip():
            lines.append(f"\n## General Training Notes\n{data['notes']}")
        return "\n".join(lines) + "\n"

    if mod == "mental-health":
        entries = [e for e in (data.get("entries") or []) if isinstance(e, dict)]
        total = data.get("total", len(entries))
        lines.append(f"# Mental Health ({len(entries)} of {total} notes)")
        if not entries:
            lines.append("\nNo mental health notes logged.")
        for e in entries:
            date_s = e.get("date") or "Undated"
            time_s = f" {e['time']}" if e.get("time") else ""
            who = e.get("authorName") or e.get("author") or "Family"
            title_s = f" — {e['title']}" if str(e.get("title") or "").strip() else ""
            lines.append(f"\n## {date_s}{time_s} · {who}{title_s} (`{e.get('id', '')}`)")
            meta = []
            if e.get("mood") not in (None, ""):
                meta.append(f"Mood: {e['mood']}/5")
            feelings = [str(f).strip() for f in (e.get("feelings") or []) if str(f or "").strip()]
            if feelings:
                meta.append(f"Feelings: {', '.join(feelings)}")
            tags = [str(t).strip() for t in (e.get("tags") or []) if str(t or "").strip()]
            if tags:
                meta.append(f"Tags: {', '.join('#' + t for t in tags)}")
            if meta:
                lines.append("- " + " · ".join(meta))
            body = str(e.get("body") or "").strip()
            if body:
                lines.append(body)
        return "\n".join(lines) + "\n"

    if mod == "intimacy":
        goals = data.get("goals") or {}
        entries = data.get("entries") or []
        ideas = data.get("ideas") or []
        lines.append(f"# Intimacy ({len(entries)} {'all' if show_all else 'recent'} entries · {len(ideas)} ideas)")
        if goals.get("targetCount"):
            lines.append(f"\n## Regularity Goal\n- Target: {goals.get('targetCount')} per {goals.get('period') or 'week'}")
            if goals.get("checkInNotes"):
                lines.append(f"- Agreements / Notes: {goals['checkInNotes']}")
        if entries:
            lines.append("\n## Entries")
            for e in entries:
                if not isinstance(e, dict):
                    continue
                act = e.get("activity") or "Intimacy"
                tod = f" ({e['timeOfDay']})" if e.get("timeOfDay") else ""
                lines.append(f"- **{e.get('date') or 'Undated'}{tod}** — {act}")
                ratings = e.get("ratings") if isinstance(e.get("ratings"), dict) else {}
                for mid, rinfo in ratings.items():
                    if isinstance(rinfo, dict):
                        rv = rinfo.get("rating")
                        rn = str(rinfo.get("note") or "").strip()
                        rstr = f"{rv}/5" if rv else "unrated"
                        lines.append(f"  - {mid}: {rstr}" + (f" — {rn}" if rn else ""))
                if e.get("sharedNotes"):
                    lines.append(f"  - Shared notes: {e['sharedNotes']}")
        if ideas:
            lines.append("\n## Bedroom Ideas")
            for i in ideas:
                if not isinstance(i, dict):
                    continue
                lines.append(f"- **{i.get('title') or 'Idea'}** [{i.get('status') or 'want_to_try'} · spice {i.get('spiceLevel') or 2}/4]")
                if i.get("notes"):
                    lines.append(f"  - {i['notes']}")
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
        prof = data.get("profile") if isinstance(data.get("profile"), dict) else {}
        prof_rows = [
            (lbl, prof.get(k))
            for k, lbl in (
                ("birthDate", "Birthdate"),
                ("nickname", "Nickname"),
                ("clothingSize", "Clothing Size"),
                ("shoeSize", "Shoe Size"),
                ("diaperSize", "Diaper Size"),
                ("bloodType", "Blood Type"),
                ("allergies", "Allergies"),
                ("pediatrician", "Pediatrician"),
                ("emergencyContact", "Emergency Contact"),
                ("notes", "Notes"),
            )
            if prof.get(k)
        ]
        if prof_rows:
            lines.append("\n## Profile & Quick Facts")
            for lbl, val in prof_rows:
                lines.append(f"- **{lbl}:** {val}")
        facts = [f for f in (data.get("facts") or []) if isinstance(f, dict)]
        if facts:
            lines.append(f"\n## Other Facts ({len(facts)})")
            for f in facts:
                lines.append(f"- [{f.get('category', 'General')}] **{f.get('label', '')}:** {f.get('value', '')}")
        glog = sorted(
            [g for g in (data.get("growthLog") or []) if isinstance(g, dict)],
            key=lambda g: str(g.get("date") or ""),
            reverse=True,
        )
        if glog:
            lines.append(f"\n## Growth Log ({len(glog)})")
            for g in glog:
                parts = []
                if g.get("ageMonths") not in (None, ""):
                    parts.append(f"{g['ageMonths']} mo")
                if g.get("weightLbs") not in (None, ""):
                    parts.append(f"{g['weightLbs']} lbs")
                if g.get("heightIn") not in (None, ""):
                    parts.append(f"{g['heightIn']} in")
                if g.get("headCircumferenceIn") not in (None, ""):
                    parts.append(f"head {g['headCircumferenceIn']} in")
                if g.get("notes"):
                    parts.append(str(g["notes"]))
                lines.append(f"- {g.get('date', '')}: " + " · ".join(parts))
        cplans = data.get("carePlans") if isinstance(data.get("carePlans"), dict) else {}
        cp_rows = [
            (lbl, str(cplans.get(k) or "").strip())
            for k, lbl in (
                ("food", "Food"),
                ("bath", "Bath"),
                ("diaperChanges", "Diaper Changes"),
                ("sleep", "Sleep"),
            )
            if str(cplans.get(k) or "").strip()
        ]
        if cp_rows:
            lines.append("\n## Current Care Plans")
            for lbl, val in cp_rows:
                lines.append(f"- **{lbl}:** {val}")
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
                    age_s = f" ({m['ageMonths']}m)" if m.get("ageMonths") not in (None, "") else ""
                    note_s = f" — {m['notes']}" if m.get("notes") else ""
                    lines.append(f"- {m.get('date', '')}{age_s} [{m.get('type', 'Log')}] {m.get('entry', '')}{note_s}")
        up_list = [u for u in (data.get("upcomingMilestones") or []) if isinstance(u, dict)]
        if up_list:
            lines.append(f"\n## Upcoming Milestones & How to Encourage ({len(up_list)})")
            for u in up_list:
                meta = " · ".join(x for x in (u.get("domain"), u.get("targetAge"), u.get("status")) if x)
                lines.append(f"- **{u.get('title', '')}** ({meta})")
                if u.get("whyItMatters"):
                    lines.append(f"  - *Look for:* {u['whyItMatters']}")
                for idx, st in enumerate(u.get("encourageSteps") or [], 1):
                    if st:
                        lines.append(f"  - {idx}. {st}")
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

    if mod == "romance":
        plans = data.get("plans") or []
        ideas = data.get("ideas") or []
        prof = data.get("partnerProfile") if isinstance(data.get("partnerProfile"), dict) else {}
        lines.append(f"# Romance & Date Playbook ({len(plans)} plans · {len(ideas)} ideas)")
        if prof.get("notes"):
            lines.append(f"- Notes: {prof['notes']}")
        if prof.get("loveSignals"):
            lines.append(f"- Love signals: {', '.join(str(x) for x in prof['loveSignals'])}")
        if prof.get("frictionBlockers"):
            lines.append(f"- Friction blockers: {', '.join(str(x) for x in prof['frictionBlockers'])}")
        if plans:
            lines.append("\n## Plans")
            for pl in plans:
                if not isinstance(pl, dict):
                    continue
                chk = pl.get("checklist") or []
                done_n = sum(1 for c in chk if isinstance(c, dict) and c.get("done"))
                lines.append(f"- **{pl.get('title', '')}** ({pl.get('targetDate') or 'TBD'} · Sitter: {pl.get('sitterStatus') or 'TBD'} · {done_n}/{len(chk)} checklist) `{pl.get('id', '')}`")
                if pl.get("notes"):
                    lines.append(f"  - {pl['notes']}")
        if ideas:
            lines.append("\n## Ideas")
            for idea in ideas:
                if not isinstance(idea, dict):
                    continue
                sitter = "Sitter needed" if idea.get("sitterNeeded") else "No sitter"
                lines.append(f"- [{idea.get('category', 'General')} · {idea.get('status', 'idea')} · {sitter}] **{idea.get('title', '')}** `{idea.get('id', '')}`")
                if idea.get("notes"):
                    lines.append(f"  - {idea['notes']}")
        return "\n".join(lines) + "\n"

    # Generic compact fallback (e.g., housing)
    return json.dumps(data, ensure_ascii=False) + "\n"


def cmd_search(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, member = _resolve_profile(hh, args.profile)
    hits = srv.run_global_search(
        hh,
        pid,
        member,
        args.query,
        limit=args.limit,
        respect_ai_consent=not bool(getattr(args, "consent", False)),
    )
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


_UPCOMING_WINDOWS = {
    "next_week": ("Next week", 2),
    "next_month": ("Next month", 7),
    "next_year": ("Next year", 30),
}


def _compute_window_target(created_iso: str, window: str) -> str | None:
    try:
        base = date.fromisoformat(created_iso[:10])
    except ValueError:
        base = date.today()
    if window == "next_week":
        return (base + timedelta(days=7)).isoformat()
    if window == "next_month":
        import calendar
        tot = base.year * 12 + (base.month - 1) + 1
        y, m = tot // 12, (tot % 12) + 1
        d = min(base.day, calendar.monthrange(y, m)[1])
        return date(y, m, d).isoformat()
    if window == "next_year":
        import calendar
        y, m = base.year + 1, base.month
        d = min(base.day, calendar.monthrange(y, m)[1])
        return date(y, m, d).isoformat()
    return None


def _format_window_due_note(u: dict) -> str:
    win = str(u.get("window") or "")
    if win in _UPCOMING_WINDOWS:
        label, soon_days = _UPCOMING_WINDOWS[win]
        created_iso = str(u.get("createdAt") or date.today().isoformat())[:10]
        target_iso = str(u.get("targetDate") or _compute_window_target(created_iso, win) or "")[:10]
        try:
            days_left = (date.fromisoformat(target_iso) - date.today()).days
        except ValueError:
            return str(u.get("due") or label)
        if u.get("done"):
            return str(u.get("due") or f"{label} (by {target_iso})")
        if days_left < 0:
            return f"Window passed ({abs(days_left)}d ago, set {created_iso})"
        if days_left == 0:
            return f"Coming soon · ends today (set {created_iso})"
        if days_left <= soon_days:
            return f"Coming soon · {days_left}d left (set {created_iso})"
        return f"{label} · {days_left}d left (set {created_iso})"

    target_iso = str(u.get("targetDate") or "")[:10]
    if target_iso:
        try:
            days_left = (date.fromisoformat(target_iso) - date.today()).days
        except ValueError:
            return str(u.get("due") or "")
        due_lbl = str(u.get("due") or target_iso)
        if u.get("done"):
            return due_lbl
        if days_left < 0:
            return f"Overdue · {abs(days_left)}d ago ({due_lbl})"
        if days_left == 0:
            return f"Due today ({due_lbl})"
        if days_left <= 3:
            return f"Coming soon · {days_left}d left ({due_lbl})"
        return f"Due {due_lbl}"

    return str(u.get("due") or "")


def cmd_milestone_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, member = _require_member_profile(hh, args.profile)
    state_file = srv.get_member_file(member, "state.json")
    old_state = srv.load_json(state_file, {"goals": [], "upcomingTasks": []})
    new_state = json.loads(json.dumps(old_state))
    mid = f"ms-{datetime.now().strftime('%Y%m%d')}-{secrets.token_hex(2)}"
    today_iso = date.today().isoformat()
    win = (getattr(args, "window", "") or "").strip()
    due_val = args.due.strip()
    item = {
        "id": mid,
        "text": args.text.strip(),
        "due": due_val,
        "category": args.category.strip(),
        "done": False,
        "createdAt": today_iso,
    }
    if win in _UPCOMING_WINDOWS:
        target_iso = _compute_window_target(today_iso, win)
        item["window"] = win
        item["targetDate"] = target_iso
        if due_val in ("", "Upcoming") and target_iso:
            t_dt = date.fromisoformat(target_iso)
            fmt = "%b %-d, %Y" if t_dt.year != date.today().year else "%b %-d"
            item["due"] = f"{_UPCOMING_WINDOWS[win][0]} (by {t_dt.strftime(fmt)})"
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


def cmd_shopping_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, member = _resolve_profile(hh, args.profile)
    actor = (member or {}).get("displayName") or pid
    old_data = srv.load_json(srv.SHOPPING_FILE, srv.default_shopping_data())
    new_data = json.loads(json.dumps(old_data))
    stores = new_data.setdefault("stores", ["Grocery", "Warehouse Club", "Target", "Pharmacy", "Hardware", "Other"])
    items = new_data.setdefault("items", [])
    defs = new_data.setdefault("defaults", [])

    name = args.item.strip()
    store = args.store.strip() or (stores[0] if stores else "Other")
    qty = args.qty.strip()
    notes = args.notes.strip()
    if store and not any(str(s).lower() == store.lower() for s in stores):
        stores.append(store)

    if args.save_default:
        exists_def = any(
            isinstance(d, dict)
            and str(d.get("store") or "").strip().lower() == store.lower()
            and str(d.get("name") or "").strip().lower() == name.lower()
            for d in defs
        )
        if not exists_def:
            defs.append({"id": f"def-{secrets.token_hex(3)}", "name": name, "store": store, "qty": qty, "notes": notes})

    reopened = None
    for it in items:
        if (
            isinstance(it, dict)
            and str(it.get("store") or "").strip().lower() == store.lower()
            and str(it.get("name") or "").strip().lower() == name.lower()
        ):
            if it.get("checked"):
                it["checked"] = False
                it["checkedBy"] = ""
                it["checkedAt"] = ""
                if qty:
                    it["qty"] = qty
                if notes:
                    it["notes"] = notes
                reopened = it.get("id")
            else:
                print(f"Already on shopping list: {name} ({store})")
                return 0
            break

    if not reopened:
        sid = f"shop-{secrets.token_hex(3)}"
        items.append({
            "id": sid,
            "name": name,
            "store": store,
            "qty": qty,
            "notes": notes,
            "checked": False,
            "addedBy": actor,
            "checkedBy": "",
            "checkedAt": "",
            "createdAt": srv.now_iso(),
        })
    else:
        sid = reopened

    new_data["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(srv.SHOPPING_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "shopping", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "shopping", "/shopping.html", summary, details)
    verb = "Re-added" if reopened else "Added"
    print(f"{verb} shopping item `{sid}`: {name} ({store})")
    return 0


def cmd_shopping_check(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, member = _resolve_profile(hh, args.profile)
    actor = (member or {}).get("displayName") or pid
    old_data = srv.load_json(srv.SHOPPING_FILE, srv.default_shopping_data())
    new_data = json.loads(json.dumps(old_data))
    needle = args.match.strip().lower()
    target_checked = not bool(args.uncheck)
    found = None
    for it in new_data.get("items") or []:
        if not isinstance(it, dict):
            continue
        if needle == str(it.get("id") or "").lower() or (needle and needle in str(it.get("name") or "").lower()):
            it["checked"] = target_checked
            it["checkedBy"] = actor if target_checked else ""
            it["checkedAt"] = srv.now_iso() if target_checked else ""
            found = f"{it.get('name')} ({it.get('store') or 'Other'})"
            break
    if not found:
        _die(f"No shopping item matched '{args.match}'.", code=1)
    new_data["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(srv.SHOPPING_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "shopping", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "shopping", "/shopping.html", summary, details)
    verb = "Unchecked" if args.uncheck else "Checked off"
    print(f"{verb} shopping item: {found}")
    return 0


def cmd_shopping_default_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.SHOPPING_FILE, srv.default_shopping_data())
    new_data = json.loads(json.dumps(old_data))
    stores = new_data.setdefault("stores", ["Grocery", "Warehouse Club", "Target", "Pharmacy", "Hardware", "Other"])
    defs = new_data.setdefault("defaults", [])
    name = args.item.strip()
    store = args.store.strip() or (stores[0] if stores else "Other")
    if store and not any(str(s).lower() == store.lower() for s in stores):
        stores.append(store)
    for d in defs:
        if (
            isinstance(d, dict)
            and str(d.get("store") or "").strip().lower() == store.lower()
            and str(d.get("name") or "").strip().lower() == name.lower()
        ):
            print(f"Already a quick-add staple: {name} ({store})")
            return 0
    did = f"def-{secrets.token_hex(3)}"
    defs.append({"id": did, "name": name, "store": store, "qty": args.qty.strip(), "notes": args.notes.strip()})
    new_data["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(srv.SHOPPING_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "shopping", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "shopping", "/shopping.html", summary, details)
    print(f"Added quick-add staple `{did}`: {name} ({store})")
    return 0


def cmd_food_review_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, member = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.FOOD_REVIEWS_FILE, srv.default_food_reviews_data())
    new_data = json.loads(json.dumps(old_data))
    revs = new_data.setdefault("reviews", [])
    meal = args.meal.strip()
    if not meal:
        _die("Meal name cannot be empty.", code=2)
    try:
        rating = round(min(5.0, max(0.0, float(args.rating))) * 2) / 2
    except ValueError:
        _die("Rating must be a number between 0 and 5.", code=2)
    if rating.is_integer():
        rating = int(rating)
    rid = f"rev-{secrets.token_hex(3)}"
    now = srv.now_iso()
    logged_by = (member.get("displayName") if isinstance(member, dict) else None) or pid
    revs.insert(
        0,
        {
            "id": rid,
            "meal": meal,
            "sourceType": args.source_type,
            "sourceName": args.source_name.strip(),
            "rating": rating,
            "date": (args.date or srv.today_local()).strip(),
            "description": args.description.strip(),
            "loggedBy": logged_by,
            "createdAt": now,
            "updatedAt": now,
        },
    )
    new_data["updatedAt"] = now
    srv.atomic_write_json(srv.FOOD_REVIEWS_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "food-reviews", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "food-reviews", "/food-reviews.html", summary, details)
    src_s = f" @ {args.source_name.strip()}" if args.source_name.strip() else ""
    print(f"Logged food review `{rid}`: {meal}{src_s} ({rating}/5)")
    return 0


def cmd_maintenance_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.MAINTENANCE_FILE, srv.default_maintenance_data())
    new_data = json.loads(json.dumps(old_data))
    tid = f"hm-{secrets.token_hex(3)}"
    raw_assignee = (getattr(args, "assignee", "") or args.owner or "").strip()
    assignee_id = ""
    owner_name = ""
    if raw_assignee and raw_assignee.lower() not in ("everyone", "shared", "unassigned", "all"):
        for m in (hh.get("members") or []):
            if not isinstance(m, dict):
                continue
            mid = str(m.get("id") or "")
            mname = str(m.get("displayName") or "")
            if raw_assignee.lower() in (mid.lower(), mname.lower()):
                assignee_id = mid
                owner_name = mname or mid
                break
        if not assignee_id:
            _die(f"Unknown assignee '{raw_assignee}'. Use a member id/name or omit for unassigned.")
    rec = {
        "id": tid,
        "title": args.title.strip(),
        "category": args.category.strip() or "General",
        "intervalValue": max(1, int(args.every)),
        "intervalUnit": args.unit,
        "preferredDay": args.day.strip(),
        "scheduleMode": args.mode,
        "anchorDate": args.anchor.strip(),
        "anchorHint": args.hint.strip(),
        "assignee": assignee_id,
        "owner": owner_name,
        "estimatedMinutes": int(args.minutes) if args.minutes else None,
        "notes": args.notes.strip(),
        "lastCompleted": args.last_done.strip() or None,
        "lastCompletedBy": None,
        "nextDue": "",
        "paused": False,
        "history": [],
    }
    rec["nextDue"] = args.next_due.strip() or srv.compute_maintenance_next_due(rec, rec["lastCompleted"] or srv.today_local())
    new_data.setdefault("tasks", []).append(rec)
    new_data["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(srv.MAINTENANCE_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "maintenance", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "maintenance", "/maintenance.html", summary, details)
    print(f"Added maintenance task `{tid}`: {rec['title']} (next due: {rec['nextDue']})")
    return 0


def cmd_storage_location_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.STORAGE_FILE, srv.default_storage_data())
    new_data = json.loads(json.dumps(old_data))
    now = srv.now_iso()
    lid = f"loc-{secrets.token_hex(3)}"
    rec = {
        "id": lid,
        "name": args.name.strip(),
        "area": args.area.strip(),
        "notes": args.notes.strip(),
        "createdAt": now,
        "updatedAt": now,
    }
    new_data.setdefault("locations", []).append(rec)
    new_data["updatedAt"] = now
    srv.atomic_write_json(srv.STORAGE_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "storage", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "storage", "/storage.html", summary, details)
    print(f"Added storage location `{lid}`: {rec['name']}")
    return 0


def cmd_storage_item_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.STORAGE_FILE, srv.default_storage_data())
    new_data = json.loads(json.dumps(old_data))
    now = srv.now_iso()
    loc_id = ""
    raw_loc = (args.location or "").strip()
    if raw_loc:
        for l in (new_data.get("locations") or []):
            if not isinstance(l, dict):
                continue
            if raw_loc.lower() in (str(l.get("id") or "").lower(), str(l.get("name") or "").lower()):
                loc_id = str(l.get("id") or "")
                break
        if not loc_id:
            loc_id = f"loc-{secrets.token_hex(3)}"
            new_data.setdefault("locations", []).append({
                "id": loc_id,
                "name": raw_loc,
                "area": "",
                "notes": "",
                "createdAt": now,
                "updatedAt": now,
            })
    iid = f"itm-{secrets.token_hex(3)}"
    rec = {
        "id": iid,
        "name": args.name.strip(),
        "locationId": loc_id,
        "quantity": args.qty.strip(),
        "category": args.category.strip(),
        "notes": args.notes.strip(),
        "createdAt": now,
        "updatedAt": now,
    }
    new_data.setdefault("items", []).append(rec)
    new_data["updatedAt"] = now
    srv.atomic_write_json(srv.STORAGE_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "storage", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "storage", "/storage.html", summary, details)
    print(f"Added storage item `{iid}`: {rec['name']}")
    return 0


def cmd_pet_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.PETS_FILE, srv.default_pets_data())
    new_data = json.loads(json.dumps(old_data))
    now = srv.now_iso()
    pet_id = f"pet-{secrets.token_hex(3)}"
    rec = {
        "id": pet_id,
        "name": args.name.strip(),
        "species": args.species.strip() or "Dog",
        "breed": args.breed.strip(),
        "weight": args.weight.strip(),
        "birthDate": args.birth_date.strip(),
        "microchip": args.microchip.strip(),
        "foodBrand": args.food_brand.strip(),
        "vetName": args.vet_name.strip(),
        "vetPhone": args.vet_phone.strip(),
        "notes": args.notes.strip(),
        "archived": False,
        "feedingSchedule": [],
        "createdAt": now,
        "updatedAt": now,
    }
    new_data.setdefault("pets", []).append(rec)
    new_data["updatedAt"] = now
    srv.atomic_write_json(srv.PETS_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "pets", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "pets", "/pets.html", summary, details)
    print(f"Added pet `{pet_id}`: {rec['name']} ({rec['species']})")
    return 0


def cmd_pet_feed_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.PETS_FILE, srv.default_pets_data())
    new_data = json.loads(json.dumps(old_data))
    needle = args.pet.strip().lower()
    target = None
    for p in (new_data.get("pets") or []):
        if not isinstance(p, dict):
            continue
        if needle in (str(p.get("id") or "").lower(), str(p.get("name") or "").lower()):
            target = p
            break
    if not target:
        print(f"Error: pet not found matching '{args.pet}'", file=sys.stderr)
        return 1
    now = srv.now_iso()
    slot_id = f"feed-{secrets.token_hex(3)}"
    slot = {
        "id": slot_id,
        "label": args.label.strip(),
        "time": args.time.strip(),
        "amount": args.amount.strip(),
        "food": args.food.strip(),
        "assignee": args.assignee.strip(),
        "notes": args.notes.strip(),
        "lastFedDate": "",
        "lastFedBy": "",
        "updatedAt": now,
    }
    target.setdefault("feedingSchedule", []).append(slot)
    target["updatedAt"] = now
    new_data["updatedAt"] = now
    srv.atomic_write_json(srv.PETS_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "pets", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "pets", "/pets.html", summary, details)
    print(f"Added feeding `{slot_id}` for {target['name']}: {slot['label']} ({slot['time'] or 'Anytime'})")
    return 0


def cmd_tech_note_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.TECH_NOTES_FILE, srv.default_tech_notes_data())
    new_data = json.loads(json.dumps(old_data))
    now = srv.now_iso()
    note_id = f"tech-{secrets.token_hex(3)}"
    tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()]
    rec = {
        "id": note_id,
        "title": args.title.strip(),
        "category": args.category.strip() or "NAS & Servers",
        "url": args.url.strip(),
        "ipAddress": args.ip.strip(),
        "location": args.location.strip(),
        "deviceModel": args.model.strip(),
        "tags": tags,
        "pinned": bool(args.pinned),
        "notes": args.notes.strip(),
        "createdAt": now,
        "updatedAt": now,
    }
    new_data.setdefault("entries", []).append(rec)
    new_data["updatedAt"] = now
    srv.atomic_write_json(srv.TECH_NOTES_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "tech-notes", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "tech-notes", "/tech-notes.html", summary, details)
    print(f"Added tech note `{note_id}`: {rec['title']} ({rec['category']})")
    return 0


def cmd_reference_category_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.REFERENCES_FILE, srv.default_references_data())
    new_data = json.loads(json.dumps(old_data))
    cats = new_data.setdefault("categories", [])
    name = args.name.strip()
    if not name:
        raise SystemExit("Error: --name is required")
    raw_id = (args.id or "").strip()
    slug_req = re.sub(r"[^a-z0-9]+", "-", (raw_id or name).lower()).strip("-") or f"cat-{secrets.token_hex(2)}"

    cat_obj = None
    for c in cats:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("id") or "").lower()
        cname = str(c.get("name") or "").lower()
        if (raw_id and cid == slug_req) or cid == slug_req or cname == name.lower():
            cat_obj = c
            break

    created = False
    if cat_obj is None:
        existing_ids = {str(c.get("id") or "") for c in cats if isinstance(c, dict)}
        slug = slug_req
        base_slug = slug
        idx = 2
        while slug in existing_ids:
            slug = f"{base_slug}-{idx}"
            idx += 1
        cat_obj = {
            "id": slug,
            "name": name,
            "icon": (args.icon or "").strip(),
            "description": (args.description or "").strip(),
            "notes": (args.notes or "").strip(),
        }
        cats.append(cat_obj)
        created = True
    else:
        cat_obj["name"] = name
        if args.icon is not None:
            cat_obj["icon"] = args.icon.strip()
        if args.description is not None:
            cat_obj["description"] = args.description.strip()
        if args.notes is not None:
            cat_obj["notes"] = args.notes.strip()

    now = srv.now_iso()
    new_data["updatedAt"] = now
    srv.atomic_write_json(srv.REFERENCES_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "references", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "references", "/references.html", summary, details)
    verb = "Added" if created else "Updated"
    print(f"{verb} reference sub-page `{cat_obj['id']}`: {cat_obj['name']}")
    return 0


def cmd_reference_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.REFERENCES_FILE, srv.default_references_data())
    new_data = json.loads(json.dumps(old_data))
    cats = new_data.setdefault("categories", [])
    raw_cat = args.category.strip()
    if not raw_cat:
        raise SystemExit("Error: --category is required")
    cat_obj = None
    for c in cats:
        if not isinstance(c, dict):
            continue
        if str(c.get("id") or "").lower() == raw_cat.lower() or str(c.get("name") or "").lower() == raw_cat.lower():
            cat_obj = c
            break
    if cat_obj is None:
        slug = re.sub(r"[^a-z0-9]+", "-", raw_cat.lower()).strip("-") or f"cat-{secrets.token_hex(2)}"
        existing_ids = {str(c.get("id") or "") for c in cats if isinstance(c, dict)}
        base_slug = slug
        idx = 2
        while slug in existing_ids:
            slug = f"{base_slug}-{idx}"
            idx += 1
        cat_obj = {"id": slug, "name": raw_cat, "icon": "", "description": "", "notes": ""}
        cats.append(cat_obj)
    title = args.title.strip()
    body = args.body.strip()
    formula = args.formula.strip()
    if not title and not body and not formula:
        raise SystemExit("Error: provide at least one of --title, --body, or --formula")
    now = srv.now_iso()
    raw_item_id = (getattr(args, "id", None) or "").strip()
    if raw_item_id:
        item_id = re.sub(r"[^a-z0-9-]+", "-", raw_item_id.lower()).strip("-")
        if not item_id:
            raise SystemExit("Error: --id must contain alphanumeric characters")
        existing_item_ids = {str(it.get("id") or "") for it in (new_data.get("items") or []) if isinstance(it, dict)}
        if item_id in existing_item_ids:
            raise SystemExit(f"Error: reference item id `{item_id}` already exists")
    else:
        item_id = f"ref-{secrets.token_hex(3)}"
    tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()]
    rec = {
        "id": item_id,
        "categoryId": cat_obj["id"],
        "title": title,
        "formula": formula,
        "body": body,
        "example": args.example.strip(),
        "tags": tags,
        "pinned": bool(args.pinned),
        "createdAt": now,
        "updatedAt": now,
    }
    new_data.setdefault("items", []).append(rec)
    new_data["updatedAt"] = now
    srv.atomic_write_json(srv.REFERENCES_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "references", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "references", "/references.html", summary, details)
    label = title or (body[:50] + ("…" if len(body) > 50 else "")) or formula
    print(f"Added reference `{item_id}` to {cat_obj['name']}: {label}")
    return 0


def cmd_exercise_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.EXERCISES_FILE, srv.default_exercises_data())
    new_data = json.loads(json.dumps(old_data))
    now = srv.now_iso()
    rid = f"ex-{secrets.token_hex(3)}"
    equip = [e.strip() for e in (args.equipment or "").split(",") if e.strip()]
    tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()]
    dur = args.duration if (args.duration is not None and args.duration > 0) else None
    rec = {
        "id": rid,
        "title": args.title.strip(),
        "category": args.category.strip() or "Custom",
        "equipment": equip,
        "durationMin": dur,
        "difficulty": args.difficulty.strip(),
        "targetMuscles": args.target.strip(),
        "body": args.body.strip(),
        "tags": tags,
        "pinned": bool(args.pinned),
        "doneCount": 0,
        "lastDoneAt": None,
        "createdAt": now,
        "updatedAt": now,
    }
    new_data.setdefault("routines", []).append(rec)
    new_data["updatedAt"] = now
    srv.atomic_write_json(srv.EXERCISES_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "exercises", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "exercises", "/exercises.html", summary, details)
    print(f"Added exercise routine `{rid}`: {rec['title']} ({rec['category']})")
    return 0


def cmd_exercise_log(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.EXERCISES_FILE, srv.default_exercises_data())
    new_data = json.loads(json.dumps(old_data))
    now = srv.now_iso()
    date_str = (args.date or "").strip() or srv.today_local()
    needle = (args.routine or "").strip().lower()
    matched = None
    if needle:
        for r in new_data.get("routines") or []:
            if not isinstance(r, dict):
                continue
            if needle == str(r.get("id") or "").lower() or needle in str(r.get("title") or "").lower():
                matched = r
                break
    title = (args.title or "").strip() or (matched.get("title") if matched else "") or (args.routine or "").strip()
    if not title:
        raise SystemExit("Provide --routine or --title to log a workout.")
    dur = args.duration if (args.duration is not None and args.duration > 0) else (matched.get("durationMin") if matched else None)
    lid = f"exlog-{secrets.token_hex(3)}"
    log_rec = {
        "id": lid,
        "routineId": matched.get("id", "") if matched else "",
        "routineTitle": title,
        "category": matched.get("category", "") if matched else (args.category or "").strip(),
        "date": date_str,
        "memberId": (args.member or "").strip() or pid,
        "durationMin": dur,
        "notes": (args.notes or "").strip(),
        "createdAt": now,
    }
    new_data.setdefault("logs", []).insert(0, log_rec)
    if matched is not None:
        matched["doneCount"] = int(matched.get("doneCount") or 0) + 1
        matched["lastDoneAt"] = date_str
        matched["updatedAt"] = now
    new_data["updatedAt"] = now
    srv.atomic_write_json(srv.EXERCISES_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "exercises", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "exercises", "/exercises.html", summary, details)
    print(f"Logged workout `{lid}` on {date_str}: {title}")
    return 0


def cmd_mental_health_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, member = _resolve_profile(hh, args.profile)
    author_id = (args.author or "").strip() or pid
    author_member = next((m for m in (hh.get("members") or []) if m.get("id") == author_id), None)
    author_name = (
        (author_member.get("displayName") if author_member else None)
        or (member.get("displayName") if member and author_id == pid else None)
        or author_id
    )
    feelings = [f.strip() for f in (args.feelings or "").split(",") if f.strip()]
    tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()]
    title = (args.title or "").strip()
    body = (args.body or "").strip()
    mood = args.mood
    if mood is not None and (mood < 1 or mood > 5):
        raise SystemExit("--mood must be between 1 and 5")
    if not body and not title and not feelings and mood is None:
        raise SystemExit("Provide at least one of --body, --feelings, --title, or --mood")

    old_data = srv.load_json(srv.MENTAL_HEALTH_FILE, srv.default_mental_health_data())
    new_data = json.loads(json.dumps(old_data))
    now = srv.now_iso()
    date_str = (args.date or "").strip() or srv.today_local()
    time_str = (args.time or "").strip() or datetime.now().astimezone().strftime("%H:%M")
    eid = f"mh-{int(datetime.now().timestamp() * 1000)}"
    entry = {
        "id": eid,
        "date": date_str,
        "time": time_str,
        "author": author_id,
        "authorName": author_name,
        "mood": mood,
        "feelings": feelings,
        "title": title,
        "body": body,
        "tags": tags,
        "createdAt": now,
        "updatedAt": now,
    }
    new_data.setdefault("entries", []).insert(0, entry)
    new_data["updatedAt"] = now
    srv.atomic_write_json(srv.MENTAL_HEALTH_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "mental-health", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "mental-health", "/mental-health.html", summary, details)
    print(f"Logged mental health note `{eid}` ({author_name}, {date_str})")
    return 0


def cmd_maintenance_done(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, member = _resolve_profile(hh, args.profile)
    actor_name = (member.get("displayName") if member else None) or pid
    old_data = srv.load_json(srv.MAINTENANCE_FILE, srv.default_maintenance_data())
    new_data = json.loads(json.dumps(old_data))
    needle = args.match.strip().lower()
    done_date = args.date.strip() or srv.today_local()
    found = None
    for t in new_data.get("tasks") or []:
        if not isinstance(t, dict):
            continue
        if needle == str(t.get("id") or "").lower() or (needle and needle in str(t.get("title") or "").lower()):
            prev_due = t.get("nextDue")
            t["lastCompleted"] = done_date
            t["lastCompletedBy"] = actor_name
            t["nextDue"] = srv.compute_maintenance_next_due(t, done_date, advance_past_str=prev_due)
            hist = t.setdefault("history", [])
            if isinstance(hist, list):
                hist.insert(0, {"date": done_date, "by": actor_name, "note": args.note.strip()})
                t["history"] = hist[:25]
            found = t
            break
    if not found:
        _die(f"No maintenance task matched '{args.match}'.", code=1)
    new_data["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(srv.MAINTENANCE_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "maintenance", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "maintenance", "/maintenance.html", summary, details)
    print(f"Completed '{found['title']}' on {done_date} · next due: {found['nextDue']}")
    return 0


def cmd_vehicle_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.VEHICLES_FILE, srv.default_vehicles_data())
    new_data = json.loads(json.dumps(old_data))
    vid = f"veh-{secrets.token_hex(3)}"
    rec = {
        "id": vid,
        "nickname": args.nickname.strip(),
        "year": str(args.year or "").strip(),
        "make": args.make.strip(),
        "model": args.model.strip(),
        "trim": args.trim.strip(),
        "color": args.color.strip(),
        "licensePlate": args.plate.strip().upper(),
        "vin": args.vin.strip().upper(),
        "odometer": args.odometer if args.odometer is not None else "",
        "odometerDate": srv.today_local() if args.odometer is not None else "",
        "primaryDriver": args.driver.strip(),
        "fuelType": args.fuel.strip(),
        "tireSize": args.tire_size.strip(),
        "oilType": args.oil_type.strip(),
        "insurance": args.insurance.strip(),
        "registrationExpires": args.reg_exp.strip(),
        "inspectionExpires": args.insp_exp.strip(),
        "purchaseDate": args.purchase_date.strip(),
        "status": args.status,
        "notes": args.notes.strip(),
        "maintenanceLog": [],
    }
    new_data.setdefault("vehicles", []).append(rec)
    new_data["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(srv.VEHICLES_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "vehicles", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "vehicles", "/vehicles.html", summary, details)
    label = rec["nickname"] or " ".join(x for x in (rec["year"], rec["make"], rec["model"]) if x)
    print(f"Added vehicle `{vid}`: {label}")
    return 0


def cmd_vehicle_log(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.VEHICLES_FILE, srv.default_vehicles_data())
    new_data = json.loads(json.dumps(old_data))
    needle = args.vehicle.strip().lower()
    target = None
    for v in (new_data.get("vehicles") or []):
        if not isinstance(v, dict):
            continue
        hay = " ".join(
            str(v.get(k) or "") for k in ("id", "nickname", "year", "make", "model", "licensePlate", "vin")
        ).lower()
        if str(v.get("id") or "").lower() == needle or needle in hay:
            target = v
            break
    if not target:
        _die(f"No vehicle matched '{args.vehicle}'.", code=1)
    log_date = args.date.strip() or srv.today_local()
    entry = {
        "id": f"mlog-{secrets.token_hex(3)}",
        "date": log_date,
        "service": args.service.strip(),
        "category": args.category.strip() or "Other",
        "odometer": args.odometer if args.odometer is not None else "",
        "cost": args.cost if args.cost is not None else "",
        "shop": args.shop.strip(),
        "nextDueDate": args.next_due_date.strip(),
        "nextDueMiles": args.next_due_miles if args.next_due_miles is not None else "",
        "notes": args.notes.strip(),
    }
    target.setdefault("maintenanceLog", []).append(entry)
    if args.odometer is not None:
        try:
            cur_odo = int(float(target.get("odometer") or 0))
        except (TypeError, ValueError):
            cur_odo = 0
        if args.odometer >= cur_odo:
            target["odometer"] = args.odometer
            target["odometerDate"] = log_date
    new_data["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(srv.VEHICLES_FILE, new_data)
    summary, details = srv.summarize_shared_change(hh, "vehicles", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "vehicles", "/vehicles.html", summary, details)
    vlabel = target.get("nickname") or " ".join(str(target.get(k) or "") for k in ("year", "make", "model") if target.get(k))
    print(f"Logged '{entry['service']}' on {log_date} for {vlabel}")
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


def cmd_child_growth(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    cfile = srv.get_child_file(hh)
    old_data = srv.load_json(cfile, {"growthLog": []})
    new_data = json.loads(json.dumps(old_data))
    if args.weight is None and args.height is None and args.head is None and not args.notes.strip():
        print("Error: provide at least --weight, --height, --head, or --notes.", file=sys.stderr)
        return 2
    rec = {
        "id": f"gr-{int(time.time() * 1000)}",
        "date": (args.date or srv.today_local()).strip(),
        "ageMonths": args.age if args.age is not None else new_data.get("currentAgeMonths"),
        "weightLbs": args.weight,
        "heightIn": args.height,
        "headCircumferenceIn": args.head,
        "notes": args.notes.strip(),
    }
    new_data.setdefault("growthLog", []).append(rec)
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
    parts = []
    if rec["weightLbs"] is not None:
        parts.append(f"{rec['weightLbs']} lbs")
    if rec["heightIn"] is not None:
        parts.append(f"{rec['heightIn']} in")
    if rec["headCircumferenceIn"] is not None:
        parts.append(f"head {rec['headCircumferenceIn']} in")
    print(f"Logged growth ({rec['date']}): {', '.join(parts) or rec['notes']}")
    return 0


def cmd_child_fact(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    cfile = srv.get_child_file(hh)
    old_data = srv.load_json(cfile, {"facts": []})
    new_data = json.loads(json.dumps(old_data))
    label = args.label.strip()
    value = args.value.strip()
    cat = args.category.strip() or "General"
    facts = new_data.setdefault("facts", [])
    existing = next((f for f in facts if isinstance(f, dict) and str(f.get("label") or "").strip().lower() == label.lower()), None)
    if existing:
        existing["category"] = cat
        existing["value"] = value
        existing["updatedAt"] = srv.today_local()
        action = "Updated"
    else:
        facts.append({
            "id": f"cf-{int(time.time() * 1000)}",
            "category": cat,
            "label": label,
            "value": value,
            "updatedAt": srv.today_local(),
        })
        action = "Added"
    new_data["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(cfile, new_data)
    summary, details = srv.summarize_shared_change(hh, "child", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "child", "/child.html", summary, details)
    print(f"{action} child fact [{cat}] {label}: {value}")
    return 0


def cmd_child_upcoming_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    cfile = srv.get_child_file(hh)
    old_data = srv.load_json(cfile, {"upcomingMilestones": []})
    new_data = json.loads(json.dumps(old_data))
    steps = [s.strip() for s in (args.step or []) if s and s.strip()]
    rec = {
        "id": f"um-{int(time.time() * 1000)}",
        "title": args.title.strip(),
        "domain": args.domain.strip(),
        "targetAge": args.target_age.strip(),
        "status": args.status.strip(),
        "whyItMatters": args.why.strip(),
        "encourageSteps": steps,
        "achievedDate": "",
    }
    new_data.setdefault("upcomingMilestones", []).append(rec)
    new_data["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(cfile, new_data)
    summary, details = srv.summarize_shared_change(hh, "child", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "child", "/child.html?tab=upcoming", summary, details)
    print(f"Added upcoming milestone [{rec['domain']}] {rec['title']} ({len(steps)} encouragement step{'s' if len(steps) != 1 else ''})")
    return 0


def cmd_child_plan_set(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    cfile = srv.get_child_file(hh)
    old_data = srv.load_json(cfile, srv.default_child_data())
    new_data = json.loads(json.dumps(old_data))
    plans = new_data.get("carePlans") if isinstance(new_data.get("carePlans"), dict) else {}
    updates = {
        "food": args.food,
        "bath": args.bath,
        "diaperChanges": args.diaper_changes,
        "sleep": args.sleep,
    }
    changed = []
    for k, val in updates.items():
        if val is not None:
            plans[k] = val.strip()
            changed.append(k)
    if not changed:
        print("No care plan fields provided (use --food, --bath, --diaper-changes, or --sleep).", file=sys.stderr)
        return 1
    for k in ("food", "bath", "diaperChanges", "sleep"):
        plans.setdefault(k, "")
    new_data["carePlans"] = plans
    new_data["updatedAt"] = srv.now_iso()
    srv.atomic_write_json(cfile, new_data)
    summary, details = srv.summarize_shared_change(hh, "child", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, args.source, "child", "/child.html?tab=schedule", summary, details)
    audit = srv.build_child_audit_entries(hh, pid, old_data, new_data)
    if audit:
        for e in audit:
            e["source"] = args.source
        srv.append_history_entries(srv.SHARED_HISTORY_FILE, audit)
    print(f"Updated child care plans: {', '.join(changed)}")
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


def cmd_contact_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    profile, _ = _resolve_profile(hh, args.profile)
    data = srv.load_json(srv.CONTACTS_FILE, srv.default_contacts_data())
    old_data = json.loads(json.dumps(data))
    contacts = data.setdefault("contacts", [])
    now = srv.now_iso()
    tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()]
    item = {
        "id": f"ct_{int(time.time() * 1000)}_{len(contacts) + 1}",
        "name": args.name.strip(),
        "category": args.category or "General",
        "relationship": (args.relationship or "").strip(),
        "company": (args.company or "").strip(),
        "role": (args.role or "").strip(),
        "phone": (args.phone or "").strip(),
        "email": (args.email or "").strip(),
        "address": (args.address or "").strip(),
        "birthday": (args.birthday or "").strip(),
        "website": (args.website or "").strip(),
        "tags": tags,
        "favorite": bool(args.favorite),
        "notes": (args.notes or "").strip(),
        "noteLog": [],
        "createdAt": now,
        "updatedAt": now,
    }
    contacts.append(item)
    data["updatedAt"] = now
    srv.atomic_write_json(srv.CONTACTS_FILE, data)
    summary, details = srv.summarize_shared_change(hh, "contacts", old_data, data)
    if summary:
        srv.append_activity(hh, profile, args.source, "contacts", "/contacts.html", summary, details)
    print(f"Added contact: {item['name']} ({item['id']})")
    return 0


def cmd_family_tree_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    profile, _ = _resolve_profile(hh, args.profile)
    data = srv.load_json(srv.FAMILY_TREE_FILE, srv.default_family_tree_data())
    old_data = json.loads(json.dumps(data))
    people = data.setdefault("people", [])
    now = srv.now_iso()
    parent_ids = [x.strip() for x in (args.parent_ids or "").split(",") if x.strip()]
    partner_ids = [x.strip() for x in (args.partner_ids or "").split(",") if x.strip()]
    item = {
        "id": f"ft_{int(time.time() * 1000)}_{len(people) + 1}",
        "name": args.name.strip(),
        "relationLabel": (args.relation or "").strip(),
        "generation": int(args.generation),
        "branch": (args.branch or "").strip(),
        "birthYear": (args.birth_year or "").strip(),
        "deathYear": (args.death_year or "").strip(),
        "location": (args.location or "").strip(),
        "contactId": (args.contact_id or "").strip(),
        "parentIds": parent_ids,
        "partnerIds": partner_ids,
        "notes": (args.notes or "").strip(),
        "createdAt": now,
        "updatedAt": now,
    }
    people.append(item)
    # Keep partner links symmetric
    for pid in partner_ids:
        for other in people:
            if isinstance(other, dict) and other.get("id") == pid:
                op = other.setdefault("partnerIds", [])
                if item["id"] not in op:
                    op.append(item["id"])
    data["updatedAt"] = now
    srv.atomic_write_json(srv.FAMILY_TREE_FILE, data)
    summary, details = srv.summarize_shared_change(hh, "family-tree", old_data, data)
    if summary:
        srv.append_activity(hh, profile, args.source, "family-tree", "/family-tree.html", summary, details)
    print(f"Added family tree member: {item['name']} ({item['id']})")
    return 0


def cmd_contact_note(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    profile, _ = _resolve_profile(hh, args.profile)
    data = srv.load_json(srv.CONTACTS_FILE, srv.default_contacts_data())
    old_data = json.loads(json.dumps(data))
    contacts = data.get("contacts") or []
    needle = args.match.strip().lower()
    target = None
    for c in contacts:
        if not isinstance(c, dict):
            continue
        if str(c.get("id") or "").lower() == needle or needle in str(c.get("name") or "").lower():
            target = c
            break
    if not target:
        print(f"Error: No contact matching '{args.match}'.", file=sys.stderr)
        return 1
    now = srv.now_iso()
    note_log = target.setdefault("noteLog", [])
    note_log.insert(0, {
        "id": f"cn_{int(time.time() * 1000)}",
        "date": (args.date or datetime.now().strftime("%Y-%m-%d")).strip(),
        "text": args.text.strip(),
        "author": profile,
    })
    target["updatedAt"] = now
    data["updatedAt"] = now
    srv.atomic_write_json(srv.CONTACTS_FILE, data)
    summary, details = srv.summarize_shared_change(hh, "contacts", old_data, data)
    if summary:
        srv.append_activity(hh, profile, args.source, "contacts", "/contacts.html", summary, details)
    print(f"Added note to {target.get('name', 'contact')}.")
    return 0


def cmd_media_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    profile, _ = _resolve_profile(hh, args.profile)
    data = srv.load_json(srv.MEDIA_FILE, srv.default_media_data())
    old_data = json.loads(json.dumps(data))
    items = data.setdefault("items", [])
    now = srv.now_iso()
    rating = max(0, min(5, int(args.rating or 0)))
    tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()]
    item = {
        "id": f"med_{int(time.time() * 1000)}_{len(items) + 1}",
        "title": args.title.strip(),
        "mediaType": args.type,
        "status": args.status,
        "creator": (args.creator or "").strip(),
        "year": (args.year or "").strip(),
        "releaseDate": (args.release_date or "").strip(),
        "rating": rating,
        "review": (args.review or "").strip(),
        "progress": (args.progress or "").strip(),
        "tags": tags,
        "favorite": bool(args.favorite),
        "reviewer": profile,
        "finishedDate": (args.finished_date or (datetime.now().strftime("%Y-%m-%d") if args.status == "Finished" else "")).strip(),
        "createdAt": now,
        "updatedAt": now,
    }
    items.insert(0, item)
    data["updatedAt"] = now
    srv.atomic_write_json(srv.MEDIA_FILE, data)
    summary, details = srv.summarize_shared_change(hh, "media", old_data, data)
    if summary:
        srv.append_activity(hh, profile, args.source, "media", "/media.html", summary, details)
    print(f"Added {item['mediaType']}: {item['title']} ({item['id']})")
    return 0


CONFLICT_STATUS_CHOICES = ("Active", "Experimenting", "Needs Discussion", "Resolved")
CONFLICT_PRIORITY_CHOICES = ("High", "Medium", "Low")


def _default_conflicts_data(hh: dict) -> dict:
    members = hh.get("members") or []
    default_partners = [m.get("displayName", m.get("id", "Partner")) for m in members[:2]] or ["Partner A", "Partner B"]
    return {
        "version": 1,
        "updatedAt": None,
        "partners": default_partners,
        "guide": "",
        "conflicts": [],
    }


def _next_conflict_id(conflicts: list[dict]) -> str:
    max_num = 0
    for c in conflicts:
        if not isinstance(c, dict):
            continue
        m = re.fullmatch(r"cf-(\d+)", str(c.get("id") or "").strip())
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"cf-{max_num + 1}"


def _log_conflicts_change(hh: dict, pid: str, source: str, old_data: dict, new_data: dict) -> None:
    summary, details = srv.summarize_shared_change(hh, "conflicts", old_data, new_data)
    if summary:
        srv.append_activity(hh, pid, source, "conflicts", "/conflicts.html", summary, details)
        srv.append_history_entries(
            srv.SHARED_HISTORY_FILE,
            [{
                "scope": "shared",
                "area": "conflicts",
                "category": "Conflicts",
                "subjectId": "shared-conflicts",
                "subjectTitle": "Shared — Conflicts",
                "actor": pid,
                "source": source,
                "summary": summary,
                "details": details,
            }],
        )


def cmd_conflict_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.CONFLICTS_FILE, _default_conflicts_data(hh))
    new_data = json.loads(json.dumps(old_data))
    conflicts = new_data.setdefault("conflicts", [])
    cid = (args.id or "").strip() or _next_conflict_id(conflicts)
    if any(isinstance(c, dict) and str(c.get("id") or "").lower() == cid.lower() for c in conflicts):
        _die(f"Conflict ID '{cid}' already exists. Use `conflict-update --match {cid}` to modify it.")
    now = srv.now_iso()
    rec = {
        "id": cid,
        "title": args.title.strip(),
        "category": (args.category or "").strip() or "General",
        "status": args.status,
        "priority": args.priority,
        "createdAt": srv.today_local(),
        "updatedAt": now,
        "partnerAPerspective": (args.partner_a or "").strip(),
        "partnerBPerspective": (args.partner_b or "").strip(),
        "translation": (args.translation or "").strip(),
        "sharedGround": (args.shared_ground or "").strip(),
        "currentPlan": (args.current_plan or "").strip(),
        "openQuestions": (args.open_questions or "").strip(),
    }
    conflicts.append(rec)
    new_data["updatedAt"] = now
    srv.atomic_write_json(srv.CONFLICTS_FILE, new_data)
    _log_conflicts_change(hh, pid, args.source, old_data, new_data)
    print(f"Added conflict `{cid}` [{rec['status']} · {rec['priority']}]: {rec['title']}")
    return 0


def cmd_conflict_update(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, _ = _resolve_profile(hh, args.profile)
    old_data = srv.load_json(srv.CONFLICTS_FILE, _default_conflicts_data(hh))
    new_data = json.loads(json.dumps(old_data))
    conflicts = new_data.setdefault("conflicts", [])
    needle = args.match.strip().lower()
    if not needle:
        _die("Provide --match with a conflict ID or title substring.")

    target = None
    for c in conflicts:
        if isinstance(c, dict) and str(c.get("id") or "").strip().lower() == needle:
            target = c
            break
    if target is None:
        matches = [
            c for c in conflicts
            if isinstance(c, dict) and needle in str(c.get("title") or "").lower()
        ]
        if len(matches) == 1:
            target = matches[0]
        elif len(matches) > 1:
            listing = ", ".join(f"{c.get('id')} ({c.get('title')})" for c in matches[:6])
            _die(f"Multiple conflicts matched '{args.match}': {listing}. Specify the exact ID.", code=1)
        else:
            _die(f"No conflict matched '{args.match}'.", code=1)

    text_field_map = [
        ("partner_a", "append_partner_a", "partnerAPerspective"),
        ("partner_b", "append_partner_b", "partnerBPerspective"),
        ("translation", "append_translation", "translation"),
        ("shared_ground", "append_shared_ground", "sharedGround"),
        ("current_plan", "append_current_plan", "currentPlan"),
        ("open_questions", "append_open_questions", "openQuestions"),
    ]
    changed: list[str] = []

    for attr, key in (("title", "title"), ("category", "category"), ("status", "status"), ("priority", "priority")):
        val = getattr(args, attr, None)
        if val is not None:
            clean = val.strip() if isinstance(val, str) else val
            if target.get(key) != clean:
                target[key] = clean
                changed.append(key)

    for replace_attr, append_attr, key in text_field_map:
        rep_val = getattr(args, replace_attr, None)
        app_val = getattr(args, append_attr, None)
        if rep_val is not None and app_val is not None:
            _die(f"Cannot pass both --{replace_attr.replace('_', '-')} and --{append_attr.replace('_', '-')}.")
        if rep_val is not None:
            clean = rep_val.strip()
            if target.get(key) != clean:
                target[key] = clean
                changed.append(key)
        elif app_val is not None:
            addition = app_val.strip()
            if addition:
                existing = str(target.get(key) or "").strip()
                target[key] = f"{existing} {addition}" if existing else addition
                changed.append(key)

    if not changed:
        _die("No changes applied (provide at least one field flag with a new value).", code=1)

    now = srv.now_iso()
    target["updatedAt"] = now
    new_data["updatedAt"] = now
    srv.atomic_write_json(srv.CONFLICTS_FILE, new_data)
    _log_conflicts_change(hh, pid, args.source, old_data, new_data)
    print(f"Updated conflict `{target['id']}` ({', '.join(changed)}): {target['title']}")
    return 0


def _load_member_romance(member: dict) -> tuple[Path, dict]:
    fp = srv.get_member_file(member, "romance.json")
    default_rom = {
        "version": 1,
        "updatedAt": None,
        "partnerProfile": {"notes": "", "loveSignals": [], "frictionBlockers": []},
        "ideas": [],
        "plans": [],
    }
    data = srv.load_json(fp, default_rom)
    if not isinstance(data, dict):
        data = default_rom
    data.setdefault("version", 1)
    data.setdefault("partnerProfile", {"notes": "", "loveSignals": [], "frictionBlockers": []})
    data.setdefault("ideas", [])
    data.setdefault("plans", [])
    return fp, data


def cmd_romance_idea_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, member = _resolve_profile(hh, args.profile)
    if not member:
        _die("romance-idea-add requires an individual member --profile.")
    fp, data = _load_member_romance(member)
    now = srv.now_iso()
    item = {
        "id": f"rom-{secrets.token_hex(4)}",
        "title": args.title.strip(),
        "category": args.category.strip() or "Date Night",
        "effort": args.effort.strip() or "Medium (1-2h)",
        "sitterNeeded": bool(args.sitter_needed),
        "status": args.status,
        "when": args.when.strip(),
        "notes": args.notes.strip(),
        "createdAt": now,
    }
    data["ideas"].insert(0, item)
    data["updatedAt"] = now
    srv.atomic_write_json(fp, data)
    print(f"Added romance idea `{item['id']}` ({item['category']}): {item['title']}")
    return 0


def cmd_romance_plan_add(args: argparse.Namespace) -> int:
    hh = _require_enrolled()
    pid, member = _resolve_profile(hh, args.profile)
    if not member:
        _die("romance-plan-add requires an individual member --profile.")
    fp, data = _load_member_romance(member)
    now = srv.now_iso()
    checklist = [
        {"id": f"chk-{secrets.token_hex(3)}", "text": str(c).strip(), "done": False}
        for c in (args.checklist or [])
        if str(c).strip()
    ]
    plan = {
        "id": f"plan-{secrets.token_hex(4)}",
        "title": args.title.strip(),
        "targetDate": args.target_date.strip(),
        "sitterStatus": args.sitter_status.strip() or "Not needed",
        "status": args.status,
        "notes": args.notes.strip(),
        "checklist": checklist,
        "createdAt": now,
    }
    data["plans"].insert(0, plan)
    data["updatedAt"] = now
    srv.atomic_write_json(fp, data)
    print(f"Added romance plan `{plan['id']}` ({len(checklist)} checklist items): {plan['title']}")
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
            "shopping",
            "food-reviews",
            "house",
            "maintenance",
            "storage",
            "pets",
            "vehicles",
            "tech-notes",
            "contacts",
            "family-tree",
            "media",
            "references",
            "diary",
            "exercises",
            "mental-health",
            "intimacy",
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
            "romance",
            "private-diary",
        ),
    )
    sr.add_argument("--consent", action="store_true", help="Required for pages with AI Consent restriction enabled; pass only after explicit user consent.")
    sr.add_argument("--all", action="store_true", help="Include completed/archived/full history.")
    sr.add_argument("--days", type=int, default=14, help="Lookback window for windowed modules (default: 14).")
    sr.add_argument("--limit", type=int, default=20, help="Max entries for log modules (default: 20).")
    sr.add_argument("--format", choices=("md", "json"), default="md")
    sr.set_defaults(func=cmd_read)

    ss = sub.add_parser("search", help="Privacy-scoped search across permitted Life OS data.")
    ss.add_argument("--profile", required=True)
    ss.add_argument("--query", required=True)
    ss.add_argument("--consent", action="store_true", help="Include pages with AI Consent restriction enabled; pass only after explicit user consent.")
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
    sma.add_argument("--window", choices=["", "next_week", "next_month", "next_year"], default="", help="Generic timeframe window (next_week, next_month, next_year).")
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

    ssha = sub.add_parser("shopping-add", help="Add an item to shared/shopping.json + log activity.")
    ssha.add_argument("--profile", required=True)
    ssha.add_argument("--item", required=True)
    ssha.add_argument("--store", default="")
    ssha.add_argument("--qty", default="")
    ssha.add_argument("--notes", default="")
    ssha.add_argument("--default", dest="save_default", action="store_true", help="Also save as a quick-add staple.")
    ssha.add_argument("--source", default="chat")
    ssha.set_defaults(func=cmd_shopping_add)

    sshc = sub.add_parser("shopping-check", help="Check/uncheck an item in shared/shopping.json + log activity.")
    sshc.add_argument("--profile", required=True)
    sshc.add_argument("--match", required=True)
    sshc.add_argument("--uncheck", action="store_true")
    sshc.add_argument("--source", default="chat")
    sshc.set_defaults(func=cmd_shopping_check)

    sshd = sub.add_parser("shopping-default-add", help="Add a quick-add staple to shared/shopping.json + log activity.")
    sshd.add_argument("--profile", required=True)
    sshd.add_argument("--item", required=True)
    sshd.add_argument("--store", required=True)
    sshd.add_argument("--qty", default="")
    sshd.add_argument("--notes", default="")
    sshd.add_argument("--source", default="chat")
    sshd.set_defaults(func=cmd_shopping_default_add)

    sfra = sub.add_parser("food-review-add", help="Log a meal review to shared/food_reviews.json + log activity.")
    sfra.add_argument("--profile", required=True)
    sfra.add_argument("--meal", required=True, help="Meal or dish name.")
    sfra.add_argument("--rating", required=True, type=float, help="Rating out of 5 (e.g. 4 or 4.5).")
    sfra.add_argument("--source-type", choices=("restaurant", "chef", "homemade", "other"), default="restaurant")
    sfra.add_argument("--source-name", default="", help="Restaurant or chef name.")
    sfra.add_argument("--description", default="", help="Free-form tasting notes / description.")
    sfra.add_argument("--date", default="", help="YYYY-MM-DD date (default: today).")
    sfra.add_argument("--source", default="chat")
    sfra.set_defaults(func=cmd_food_review_add)

    shma = sub.add_parser("maintenance-add", help="Add a Home Maintenance task to shared/maintenance.json + log activity.")
    shma.add_argument("--profile", required=True)
    shma.add_argument("--title", required=True)
    shma.add_argument("--every", type=int, default=2, help="Interval count (default: 2).")
    shma.add_argument("--unit", choices=("days", "weeks", "months", "years"), default="weeks")
    shma.add_argument("--day", default="", help="Optional preferred weekday (e.g. Sunday).")
    shma.add_argument("--mode", choices=("floating", "anchored"), default="floating")
    shma.add_argument("--anchor", default="", help="Optional YYYY-MM-DD anchor date.")
    shma.add_argument("--hint", default="", help="Optional rhythm hint (e.g. Around New Year's).")
    shma.add_argument("--category", default="General")
    shma.add_argument("--assignee", default="", help="Optional member id or name (omit for everyone).")
    shma.add_argument("--owner", default="")
    shma.add_argument("--minutes", type=int, default=0)
    shma.add_argument("--notes", default="")
    shma.add_argument("--last-done", default="")
    shma.add_argument("--next-due", default="")
    shma.add_argument("--source", default="chat")
    shma.set_defaults(func=cmd_maintenance_add)

    shmd = sub.add_parser("maintenance-done", help="Mark a Home Maintenance task completed and advance nextDue.")
    shmd.add_argument("--profile", required=True)
    shmd.add_argument("--match", required=True, help="Task id or case-insensitive title substring.")
    shmd.add_argument("--date", default="", help="Completion date YYYY-MM-DD (default: today).")
    shmd.add_argument("--note", default="", help="Optional completion note.")
    shmd.add_argument("--source", default="chat")
    shmd.set_defaults(func=cmd_maintenance_done)

    ssla = sub.add_parser("storage-location-add", help="Add a storage location to shared/storage.json + log activity.")
    ssla.add_argument("--profile", required=True)
    ssla.add_argument("--name", required=True)
    ssla.add_argument("--area", default="")
    ssla.add_argument("--notes", default="")
    ssla.add_argument("--source", default="chat")
    ssla.set_defaults(func=cmd_storage_location_add)

    ssia = sub.add_parser("storage-item-add", help="Add a storage item to shared/storage.json + log activity.")
    ssia.add_argument("--profile", required=True)
    ssia.add_argument("--name", required=True)
    ssia.add_argument("--location", default="", help="Location id or name (created automatically if new).")
    ssia.add_argument("--qty", default="")
    ssia.add_argument("--category", default="")
    ssia.add_argument("--notes", default="")
    ssia.add_argument("--source", default="chat")
    ssia.set_defaults(func=cmd_storage_item_add)

    spa = sub.add_parser("pet-add", help="Add an animal to shared/pets.json + log activity.")
    spa.add_argument("--profile", required=True)
    spa.add_argument("--name", required=True)
    spa.add_argument("--species", default="Dog")
    spa.add_argument("--breed", default="")
    spa.add_argument("--weight", default="")
    spa.add_argument("--birth-date", default="")
    spa.add_argument("--microchip", default="")
    spa.add_argument("--food-brand", default="")
    spa.add_argument("--vet-name", default="")
    spa.add_argument("--vet-phone", default="")
    spa.add_argument("--notes", default="")
    spa.add_argument("--source", default="chat")
    spa.set_defaults(func=cmd_pet_add)

    spfa = sub.add_parser("pet-feed-add", help="Add a feeding schedule slot to a pet in shared/pets.json + log activity.")
    spfa.add_argument("--profile", required=True)
    spfa.add_argument("--pet", required=True, help="Pet id or name.")
    spfa.add_argument("--label", required=True, help="Meal label (e.g., Morning, Evening).")
    spfa.add_argument("--time", default="", help="24h HH:MM time (e.g., 07:30).")
    spfa.add_argument("--amount", default="", help="Portion/amount (e.g., 1 cup).")
    spfa.add_argument("--food", default="", help="Food description.")
    spfa.add_argument("--assignee", default="", help="Optional member id.")
    spfa.add_argument("--notes", default="")
    spfa.add_argument("--source", default="chat")
    spfa.set_defaults(func=cmd_pet_feed_add)

    stna = sub.add_parser("tech-note-add", help="Add a device or NAS/smart-home note to shared/tech_notes.json + log activity.")
    stna.add_argument("--profile", required=True)
    stna.add_argument("--title", required=True, help="Device or service name.")
    stna.add_argument("--category", default="NAS & Servers")
    stna.add_argument("--url", default="", help="Setup or admin URL.")
    stna.add_argument("--ip", default="", help="Local IP or hostname.")
    stna.add_argument("--location", default="", help="Physical room/location.")
    stna.add_argument("--model", default="", help="Device model or hardware.")
    stna.add_argument("--tags", default="", help="Comma-separated tags.")
    stna.add_argument("--pinned", action="store_true", help="Pin to top for quick access.")
    stna.add_argument("--notes", default="")
    stna.add_argument("--source", default="chat")
    stna.set_defaults(func=cmd_tech_note_add)

    srefc = sub.add_parser("reference-category-add", help="Add or update a References sub-page/category in shared/references.json + log activity.")
    srefc.add_argument("--profile", required=True)
    srefc.add_argument("--name", required=True, help="Display name for the sub-page (e.g., 'Home Improvement').")
    srefc.add_argument("--id", default="", help="Optional custom slug id (defaults to slugified name).")
    srefc.add_argument("--icon", default=None, help="Optional emoji or short symbol icon.")
    srefc.add_argument("--description", default=None, help="Optional concise description shown on the sub-page banner.")
    srefc.add_argument("--notes", default=None, help="Optional free-form scratchpad notes for the sub-page.")
    srefc.add_argument("--source", default="chat")
    srefc.set_defaults(func=cmd_reference_category_add)

    sref = sub.add_parser("reference-add", help="Add a formula or free-form reference item to shared/references.json + log activity.")
    sref.add_argument("--profile", required=True)
    sref.add_argument("--category", required=True, help="Subcategory id or name (e.g., electricity, physics, unit-conversion, math, or a new name).")
    sref.add_argument("--id", default="", help="Optional custom slug id (defaults to random ref-<hex>).")
    sref.add_argument("--title", default="", help="Optional item title.")
    sref.add_argument("--body", default="", help="Free-form text / explanation.")
    sref.add_argument("--formula", default="", help="Optional formula or equation.")
    sref.add_argument("--example", default="", help="Optional worked example.")
    sref.add_argument("--tags", default="", help="Optional comma-separated tags.")
    sref.add_argument("--pinned", action="store_true", help="Pin item to top of subcategory.")
    sref.add_argument("--source", default="chat")
    sref.set_defaults(func=cmd_reference_add)

    sexa = sub.add_parser("exercise-add", help="Add a free-form exercise routine to shared/exercises.json + log activity.")
    sexa.add_argument("--profile", required=True)
    sexa.add_argument("--title", required=True, help="Routine name.")
    sexa.add_argument("--category", default="Strength (Dumbbells)", help="Category (e.g., Running, Indoor Cycle, Strength (Dumbbells), Pull-Up Bar & Calisthenics, Hybrid / Full Body, Core & Mobility, Custom).")
    sexa.add_argument("--equipment", default="", help="Comma-separated equipment list.")
    sexa.add_argument("--duration", type=int, default=None, help="Estimated duration in minutes.")
    sexa.add_argument("--difficulty", default="", help="Easy, Moderate, Hard, or blank.")
    sexa.add_argument("--target", default="", help="Target muscles or training focus.")
    sexa.add_argument("--body", default="", help="Free-form workout steps, sets, reps, weights, or cues.")
    sexa.add_argument("--tags", default="", help="Comma-separated tags.")
    sexa.add_argument("--pinned", action="store_true", help="Pin as a go-to routine.")
    sexa.add_argument("--source", default="chat")
    sexa.set_defaults(func=cmd_exercise_add)

    sexl = sub.add_parser("exercise-log", help="Log a completed workout to shared/exercises.json + log activity.")
    sexl.add_argument("--profile", required=True)
    sexl.add_argument("--routine", default="", help="Optional routine id or title substring to match.")
    sexl.add_argument("--title", default="", help="Workout title (optional if --routine matches).")
    sexl.add_argument("--category", default="", help="Category (used if not matching an existing routine).")
    sexl.add_argument("--date", default="", help="YYYY-MM-DD (defaults to today).")
    sexl.add_argument("--duration", type=int, default=None, help="Duration in minutes.")
    sexl.add_argument("--member", default="", help="Member id (defaults to --profile).")
    sexl.add_argument("--notes", default="", help="Session notes (weights, reps, pace, distance).")
    sexl.add_argument("--source", default="chat")
    sexl.set_defaults(func=cmd_exercise_log)

    smha = sub.add_parser("mental-health-add", help="Log a free-form mental health note and feelings to shared/mental_health.json + log activity.")
    smha.add_argument("--profile", required=True)
    smha.add_argument("--body", default="", help="Free-form notes and reflections.")
    smha.add_argument("--feelings", default="", help="Comma-separated feelings (e.g., 'Calm, Tired').")
    smha.add_argument("--mood", type=int, default=None, help="Optional mood check 1-5.")
    smha.add_argument("--title", default="", help="Optional short title.")
    smha.add_argument("--tags", default="", help="Optional comma-separated tags.")
    smha.add_argument("--date", default="", help="YYYY-MM-DD (defaults to today).")
    smha.add_argument("--time", default="", help="HH:MM (defaults to current time).")
    smha.add_argument("--author", default="", help="Optional member id (defaults to --profile).")
    smha.add_argument("--source", default="chat")
    smha.set_defaults(func=cmd_mental_health_add)

    sva = sub.add_parser("vehicle-add", help="Add a vehicle to shared/vehicles.json + log activity.")
    sva.add_argument("--profile", required=True)
    sva.add_argument("--make", required=True)
    sva.add_argument("--model", required=True)
    sva.add_argument("--year", default="")
    sva.add_argument("--trim", default="")
    sva.add_argument("--nickname", default="")
    sva.add_argument("--color", default="")
    sva.add_argument("--plate", default="")
    sva.add_argument("--vin", default="")
    sva.add_argument("--odometer", type=int, default=None)
    sva.add_argument("--driver", default="")
    sva.add_argument("--fuel", default="")
    sva.add_argument("--tire-size", default="")
    sva.add_argument("--oil-type", default="")
    sva.add_argument("--insurance", default="")
    sva.add_argument("--reg-exp", default="")
    sva.add_argument("--insp-exp", default="")
    sva.add_argument("--purchase-date", default="")
    sva.add_argument("--status", choices=("active", "sold", "archived"), default="active")
    sva.add_argument("--notes", default="")
    sva.add_argument("--source", default="chat")
    sva.set_defaults(func=cmd_vehicle_add)

    svl = sub.add_parser("vehicle-log", help="Log a maintenance entry for a vehicle in shared/vehicles.json + log activity.")
    svl.add_argument("--profile", required=True)
    svl.add_argument("--vehicle", required=True, help="Vehicle id, nickname, make/model, plate, or VIN substring.")
    svl.add_argument("--service", required=True, help="Service performed (e.g. Oil & Filter Change).")
    svl.add_argument("--date", default="", help="Service date YYYY-MM-DD (default: today).")
    svl.add_argument("--category", default="Oil & Fluids")
    svl.add_argument("--odometer", type=int, default=None)
    svl.add_argument("--cost", type=float, default=None)
    svl.add_argument("--shop", default="")
    svl.add_argument("--next-due-date", default="")
    svl.add_argument("--next-due-miles", type=int, default=None)
    svl.add_argument("--notes", default="")
    svl.add_argument("--source", default="chat")
    svl.set_defaults(func=cmd_vehicle_log)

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

    scg = sub.add_parser("child-growth", help="Log a dependent weight/length/height/head growth reading + activity & history.")
    scg.add_argument("--profile", required=True)
    scg.add_argument("--weight", type=float, default=None, help="Weight in lbs.")
    scg.add_argument("--height", type=float, default=None, help="Length / height in inches.")
    scg.add_argument("--head", type=float, default=None, help="Head circumference in inches (optional).")
    scg.add_argument("--age", type=float, default=None, help="Age in months (optional; defaults to currentAgeMonths).")
    scg.add_argument("--date", default="")
    scg.add_argument("--notes", default="")
    scg.add_argument("--source", default="chat")
    scg.set_defaults(func=cmd_child_growth)

    scf = sub.add_parser("child-fact", help="Add or update a generic fact on the dependent profile.")
    scf.add_argument("--profile", required=True)
    scf.add_argument("--label", required=True)
    scf.add_argument("--value", required=True)
    scf.add_argument("--category", default="General", choices=("General", "Sizes", "Medical", "Favorites", "Care"))
    scf.add_argument("--source", default="chat")
    scf.set_defaults(func=cmd_child_fact)

    scu = sub.add_parser("child-upcoming-add", help="Add an expected / upcoming milestone with steps on how to encourage it.")
    scu.add_argument("--profile", required=True)
    scu.add_argument("--title", required=True)
    scu.add_argument("--domain", default="Language", choices=("Language", "Motor", "Cognitive", "Social", "Self-Care", "Sleep"))
    scu.add_argument("--target-age", default="")
    scu.add_argument("--status", default="Coming Up", choices=("Coming Up", "Practicing", "Emerging"))
    scu.add_argument("--why", default="", help="Optional what to look for / context.")
    scu.add_argument("--step", action="append", default=[], help="Encouragement step (repeatable).")
    scu.add_argument("--source", default="chat")
    scu.set_defaults(func=cmd_child_upcoming_add)

    scp = sub.add_parser("child-plan-set", help="Update free-form current care plans (food, bath, diaper changes, sleep).")
    scp.add_argument("--profile", required=True)
    scp.add_argument("--food", default=None, help="Current food plan text.")
    scp.add_argument("--bath", default=None, help="Current bath plan text.")
    scp.add_argument("--diaper-changes", dest="diaper_changes", default=None, help="Current diaper changes plan text.")
    scp.add_argument("--sleep", default=None, help="Current sleep plan text.")
    scp.add_argument("--source", default="chat")
    scp.set_defaults(func=cmd_child_plan_set)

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

    scta = sub.add_parser("contact-add", help="Add a shared contact to Contacts.")
    scta.add_argument("--profile", required=True)
    scta.add_argument("--name", required=True)
    scta.add_argument("--category", default="General")
    scta.add_argument("--relationship", default="")
    scta.add_argument("--company", default="")
    scta.add_argument("--role", default="")
    scta.add_argument("--phone", default="")
    scta.add_argument("--email", default="")
    scta.add_argument("--address", default="")
    scta.add_argument("--birthday", default="")
    scta.add_argument("--website", default="")
    scta.add_argument("--tags", default="", help="Comma-separated tags.")
    scta.add_argument("--notes", default="")
    scta.add_argument("--favorite", action="store_true")
    scta.add_argument("--source", default="chat")
    scta.set_defaults(func=cmd_contact_add)

    sctn = sub.add_parser("contact-note", help="Append a dated note to a contact.")
    sctn.add_argument("--profile", required=True)
    sctn.add_argument("--match", required=True, help="Contact ID or name substring.")
    sctn.add_argument("--text", required=True)
    sctn.add_argument("--date", default="")
    sctn.add_argument("--source", default="chat")
    sctn.set_defaults(func=cmd_contact_note)

    sft = sub.add_parser("family-tree-add", help="Add a person to the shared Family Tree.")
    sft.add_argument("--profile", required=True)
    sft.add_argument("--name", required=True)
    sft.add_argument("--relation", default="", help="Relationship label (e.g. Grandmother, Uncle, Child).")
    sft.add_argument("--generation", type=int, default=0, help="Generation offset (e.g. -2, -1, 0, 1, 2).")
    sft.add_argument("--branch", default="", help="Optional family branch/side label.")
    sft.add_argument("--birth-year", default="")
    sft.add_argument("--death-year", default="")
    sft.add_argument("--location", default="")
    sft.add_argument("--contact-id", default="", help="Optional linked contact ID from Contacts.")
    sft.add_argument("--parent-ids", default="", help="Comma-separated parent person IDs.")
    sft.add_argument("--partner-ids", default="", help="Comma-separated partner/spouse person IDs.")
    sft.add_argument("--notes", default="")
    sft.add_argument("--source", default="chat")
    sft.set_defaults(func=cmd_family_tree_add)

    smed = sub.add_parser("media-add", help="Add a movie, show, book, music album, or game to Media & Books.")
    smed.add_argument("--profile", required=True)
    smed.add_argument("--title", required=True)
    smed.add_argument("--type", default="Movie", choices=("Movie", "Show", "Book", "Music", "Game"))
    smed.add_argument("--status", default="Queue", choices=("Upcoming", "Queue", "In Progress", "Finished", "Dropped"))
    smed.add_argument("--creator", default="", help="Director, author, artist, or studio.")
    smed.add_argument("--year", default="")
    smed.add_argument("--release-date", default="", help="Upcoming release date (YYYY-MM-DD).")
    smed.add_argument("--rating", type=int, default=0, help="Rating 0-5 (0 = unrated).")
    smed.add_argument("--review", default="")
    smed.add_argument("--progress", default="", help="Optional progress (e.g. S2E4, p. 120/300).")
    smed.add_argument("--tags", default="", help="Comma-separated tags.")
    smed.add_argument("--finished-date", default="")
    smed.add_argument("--favorite", action="store_true")
    smed.add_argument("--source", default="chat")
    smed.set_defaults(func=cmd_media_add)

    scfa = sub.add_parser("conflict-add", help="Add a partner conflict to shared/conflicts.json + log activity & history.")
    scfa.add_argument("--profile", required=True)
    scfa.add_argument("--title", required=True)
    scfa.add_argument("--id", default="", help="Optional conflict ID (defaults to next sequential cf-<n>).")
    scfa.add_argument("--category", default="General")
    scfa.add_argument("--status", default="Needs Discussion", choices=CONFLICT_STATUS_CHOICES)
    scfa.add_argument("--priority", default="Medium", choices=CONFLICT_PRIORITY_CHOICES)
    scfa.add_argument("--partner-a", dest="partner_a", default="", help="Partner A perspective text.")
    scfa.add_argument("--partner-b", dest="partner_b", default="", help="Partner B perspective text.")
    scfa.add_argument("--translation", default="", help="Neutral underlying-needs translation.")
    scfa.add_argument("--shared-ground", dest="shared_ground", default="", help="Shared values or agreements.")
    scfa.add_argument("--current-plan", dest="current_plan", default="", help="Current experiment or written agreement.")
    scfa.add_argument("--open-questions", dest="open_questions", default="", help="Open questions for next sync.")
    scfa.add_argument("--source", default="chat")
    scfa.set_defaults(func=cmd_conflict_add)

    scfu = sub.add_parser("conflict-update", help="Update an existing partner conflict in shared/conflicts.json + log activity & history.")
    scfu.add_argument("--profile", required=True)
    scfu.add_argument("--match", required=True, help="Conflict ID (e.g. cf-3) or unique title substring.")
    scfu.add_argument("--title", default=None)
    scfu.add_argument("--category", default=None)
    scfu.add_argument("--status", default=None, choices=CONFLICT_STATUS_CHOICES)
    scfu.add_argument("--priority", default=None, choices=CONFLICT_PRIORITY_CHOICES)
    scfu.add_argument("--partner-a", dest="partner_a", default=None, help="Replace Partner A perspective.")
    scfu.add_argument("--partner-b", dest="partner_b", default=None, help="Replace Partner B perspective.")
    scfu.add_argument("--translation", default=None, help="Replace neutral translation.")
    scfu.add_argument("--shared-ground", dest="shared_ground", default=None, help="Replace shared ground.")
    scfu.add_argument("--current-plan", dest="current_plan", default=None, help="Replace current plan.")
    scfu.add_argument("--open-questions", dest="open_questions", default=None, help="Replace open questions.")
    scfu.add_argument("--append-partner-a", dest="append_partner_a", default=None, help="Append text to Partner A perspective.")
    scfu.add_argument("--append-partner-b", dest="append_partner_b", default=None, help="Append text to Partner B perspective.")
    scfu.add_argument("--append-translation", dest="append_translation", default=None, help="Append text to translation.")
    scfu.add_argument("--append-shared-ground", dest="append_shared_ground", default=None, help="Append text to shared ground.")
    scfu.add_argument("--append-current-plan", dest="append_current_plan", default=None, help="Append text to current plan.")
    scfu.add_argument("--append-open-questions", dest="append_open_questions", default=None, help="Append text to open questions.")
    scfu.add_argument("--source", default="chat")
    scfu.set_defaults(func=cmd_conflict_update)

    sria = sub.add_parser("romance-idea-add", help="Add an idea to a member's private Romance & Date Playbook.")
    sria.add_argument("--profile", required=True)
    sria.add_argument("--title", required=True)
    sria.add_argument("--category", default="Date Night")
    sria.add_argument("--effort", default="Medium (1-2h)")
    sria.add_argument("--sitter-needed", action="store_true")
    sria.add_argument("--status", default="idea", choices=("idea", "planned", "favorite", "done"))
    sria.add_argument("--when", default="")
    sria.add_argument("--notes", default="")
    sria.set_defaults(func=cmd_romance_idea_add)

    srpa = sub.add_parser("romance-plan-add", help="Add a date or trip plan to a member's private Romance & Date Playbook.")
    srpa.add_argument("--profile", required=True)
    srpa.add_argument("--title", required=True)
    srpa.add_argument("--target-date", default="")
    srpa.add_argument("--sitter-status", default="Not needed")
    srpa.add_argument("--status", default="planning", choices=("planning", "ready", "done"))
    srpa.add_argument("--notes", default="")
    srpa.add_argument("--checklist", action="append", default=[], help="Checklist item (repeatable).")
    srpa.set_defaults(func=cmd_romance_plan_add)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
