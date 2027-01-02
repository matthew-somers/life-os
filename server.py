#!/usr/bin/env python3
"""Local server for Family Life OS Dashboard + Multi-User Health Sync.
Serves static views from ./web and persists personal & shared family data
atomically to an external LIFE_OS_DATA_DIR outside version control.
"""

import base64
import csv
import hashlib
import hmac
import io
import ipaddress
import json
import os
import re
import secrets
import socket
import stat
import struct
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from datetime import date, datetime, timedelta
from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
LOCAL_SETTINGS_FILE = BASE_DIR / ".lifeos.local.json"
HOUSEHOLD_EXAMPLE_FILE = BASE_DIR / "household.example.json"


def _load_local_settings() -> dict:
    if LOCAL_SETTINGS_FILE.exists():
        try:
            return json.loads(LOCAL_SETTINGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


_LOCAL_SETTINGS = _load_local_settings()
DATA_DIR = Path(
    os.environ.get("LIFE_OS_DATA_DIR")
    or _LOCAL_SETTINGS.get("dataDir")
    or str(Path.home() / "life-os-data")
).expanduser().resolve()

MEALS_FILE = DATA_DIR / "shared" / "meals.json"
SHOPPING_FILE = DATA_DIR / "shared" / "shopping.json"
FOOD_REVIEWS_FILE = DATA_DIR / "shared" / "food_reviews.json"
SYNC_FILE = DATA_DIR / "shared" / "sync.json"
CONFLICTS_FILE = DATA_DIR / "shared" / "conflicts.json"
PRIORITIES_FILE = DATA_DIR / "shared" / "priorities.json"
INTERSTITIAL_FILE = DATA_DIR / "shared" / "interstitial.json"
FINANCES_FILE = DATA_DIR / "shared" / "finances.json"
HOUSE_FILE = DATA_DIR / "shared" / "house.json"
MAINTENANCE_FILE = DATA_DIR / "shared" / "maintenance.json"
STORAGE_FILE = DATA_DIR / "shared" / "storage.json"
PETS_FILE = DATA_DIR / "shared" / "pets.json"
VEHICLES_FILE = DATA_DIR / "shared" / "vehicles.json"
TECH_NOTES_FILE = DATA_DIR / "shared" / "tech_notes.json"
REFERENCES_FILE = DATA_DIR / "shared" / "references.json"
CONTACTS_FILE = DATA_DIR / "shared" / "contacts.json"
FAMILY_TREE_FILE = DATA_DIR / "shared" / "family_tree.json"
MEDIA_FILE = DATA_DIR / "shared" / "media.json"
DIARY_FILE = DATA_DIR / "shared" / "diary.json"
EXERCISES_FILE = DATA_DIR / "shared" / "exercises.json"
MENTAL_HEALTH_FILE = DATA_DIR / "shared" / "mental_health.json"
INTIMACY_FILE = DATA_DIR / "shared" / "intimacy.json"
CUSTOM_PAGES_DIR = DATA_DIR / "shared" / "custom_pages"
ACTIVITY_FILE = DATA_DIR / "shared" / "activity.json"
SHARED_HISTORY_FILE = DATA_DIR / "shared" / "history.json"
REMINDER_IMG = DATA_DIR / "shared" / "assets" / "reminder.png"

HOUSEHOLD_FILE = DATA_DIR / "system" / "household.json"
HEALTH_FILE = DATA_DIR / "system" / "health_data.json"
CONFIG_FILE = DATA_DIR / "system" / "sync_config.json"
AUTH_CONFIG_FILE = DATA_DIR / "system" / "auth_config.json"
LAST_WEBHOOK_FILE = DATA_DIR / "system" / "last_webhook_payload.json"

SESSION_COOKIE_NAME = "lifeos_session"
SESSION_MAX_AGE = 60 * 60 * 24 * 365  # 1 year per browser profile / device
ADMIN_COOKIE_NAME = "lifeos_admin"
ADMIN_SESSION_MAX_AGE = 60 * 60  # 1 hour per unlocked admin session

PIN_HASH_PREFIX = "scrypt$"
PIN_SCRYPT_N = 16384
PIN_SCRYPT_R = 8
PIN_SCRYPT_P = 1
PIN_SCRYPT_DKLEN = 32

PIN_RATE_LIMIT_MAX_ATTEMPTS = 5
PIN_RATE_LIMIT_WINDOW_SECONDS = 300
PIN_RATE_LIMIT_BASE_LOCKOUT_SECONDS = 60
PIN_RATE_LIMIT_MAX_LOCKOUT_SECONDS = 900
_PIN_RATE_LIMIT_LOCK = threading.Lock()
_PIN_RATE_LIMIT_STATE: dict[tuple[str, str, str], dict] = {}

SHARED_PAGES = {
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
    "/dashboard-settings.html",
}

CHILD_SELECTABLE_PAGES = (
    {"path": "/child.html", "label": "Child Profile"},
    {"path": "/family.html", "label": "Family Today"},
    {"path": "/meals.html", "label": "Weekly Meals"},
    {"path": "/shopping.html", "label": "Shopping List"},
    {"path": "/food-reviews.html", "label": "Food Reviews"},
    {"path": "/media.html", "label": "Media & Books"},
    {"path": "/references.html", "label": "References"},
    {"path": "/priorities.html", "label": "Priority Goals"},
    {"path": "/contacts.html", "label": "Contacts"},
    {"path": "/family-tree.html", "label": "Family Tree"},
)
CHILD_SELECTABLE_PAGE_SET = {p["path"] for p in CHILD_SELECTABLE_PAGES}
DEFAULT_CHILD_ALLOWED_PAGES = ["/child.html", "/meals.html", "/media.html"]
SHARED_API_PAGE_MAP = {
    "/api/shared/child": "/child.html",
    "/api/shared/meals": "/meals.html",
    "/api/shared/shopping": "/shopping.html",
    "/api/shared/food-reviews": "/food-reviews.html",
    "/api/shared/sync": "/sync.html",
    "/api/shared/conflicts": "/conflicts.html",
    "/api/shared/priorities": "/priorities.html",
    "/api/shared/finances": "/finances.html",
    "/api/shared/house": "/house.html",
    "/api/shared/maintenance": "/maintenance.html",
    "/api/shared/storage": "/storage.html",
    "/api/shared/pets": "/pets.html",
    "/api/shared/vehicles": "/vehicles.html",
    "/api/shared/tech-notes": "/tech-notes.html",
    "/api/shared/contacts": "/contacts.html",
    "/api/shared/family-tree": "/family-tree.html",
    "/api/shared/media": "/media.html",
    "/api/shared/references": "/references.html",
    "/api/shared/diary": "/diary.html",
    "/api/shared/exercises": "/exercises.html",
    "/api/shared/mental-health": "/mental-health.html",
    "/api/shared/intimacy": "/intimacy.html",
}
PUBLIC_STATIC = {
    "/login.html",
    "/interstitial.html",
    "/lifeos-local.js",
    "/lifeos-session.js",
    "/manifest.json",
    "/sw.js",
    "/icon.svg",
    "/apple-touch-icon.png",
    "/icon-192.png",
    "/icon-512.png",
    "/icon-maskable-512.png",
    "/reminder.png",
    "/favicon.ico",
}

_STEAM_CACHE: dict[str, dict] = {}

LIFEOS_THEME_TOKENS = {
    "dark": {
        "bg": "#0d1117",
        "surface": "#161b22",
        "surface2": "#1f2630",
        "border": "#2d3540",
        "text": "#e6edf3",
        "textMuted": "#8b949e",
        "accent": "#58a6ff",
        "green": "#3fb950",
        "yellow": "#d29922",
        "red": "#f85149",
        "purple": "#a371f7",
    },
    "light": {
        "bg": "#f6f8fa",
        "surface": "#ffffff",
        "surface2": "#f0f3f6",
        "border": "#d0d7de",
        "text": "#1f2328",
        "textMuted": "#57606a",
        "accent": "#0969da",
        "green": "#1a7f37",
        "yellow": "#9a6700",
        "red": "#cf222e",
        "purple": "#8250df",
    },
}


INTERSTITIAL_GENERIC_MESSAGES: list[dict] = [
    {
        "id": "generic-good-decisions",
        "category": "Mindset",
        "title": "Make good decisions",
        "body": "Pause for two seconds before reacting or saying yes. Future you is watching.",
        "source": "generic",
        "color": "accent",
    },
    {
        "id": "generic-stick-to-plan",
        "category": "Execution",
        "title": "Stick to your plan",
        "body": "You already decided what matters today. Don't renegotiate with yourself mid-scroll.",
        "source": "generic",
        "color": "green",
    },
    {
        "id": "generic-hydrate-posture",
        "category": "Reset",
        "title": "Drink water & unclench",
        "body": "Drop your shoulders, relax your jaw, and take a sip of water before the next thing.",
        "source": "generic",
        "color": "green",
    },
    {
        "id": "generic-next-right-thing",
        "category": "Focus",
        "title": "Do the next right thing",
        "body": "You don't need to solve the whole week right now—just handle the next small step.",
        "source": "generic",
        "color": "accent",
    },
    {
        "id": "generic-close-loop",
        "category": "Momentum",
        "title": "Finish one open loop",
        "body": "Closing one lingering 2-minute task frees more mental RAM than starting three new ones.",
        "source": "generic",
        "color": "purple",
    },
    {
        "id": "generic-protect-sleep",
        "category": "Pacing",
        "title": "Protect tonight's energy",
        "body": "Tomorrow's mood starts with the boundaries you hold today.",
        "source": "generic",
        "color": "purple",
    },
]

INTERSTITIAL_FUNNY_MESSAGES: list[dict] = [
    {
        "id": "funny-hydration-buff",
        "category": "Loading Tip",
        "title": "Hydration buff expired",
        "body": "Drinking coffee does not count as water. Your character is currently taking mild dehydration damage.",
        "source": "funny",
        "color": "yellow",
    },
    {
        "id": "funny-side-quest",
        "category": "Side Quest",
        "title": "Was this a planned quest?",
        "body": "If you opened your phone for one thing and forgot what it was, congratulations—you wandered into a side quest.",
        "source": "funny",
        "color": "yellow",
    },
    {
        "id": "funny-shrimp-posture",
        "category": "Posture Check",
        "title": "De-shrimp your spine",
        "body": "Uncurl from the shrimp position immediately. Your future chiropractor will be disappointed.",
        "source": "funny",
        "color": "red",
    },
    {
        "id": "funny-mental-tabs",
        "category": "System Alert",
        "title": "Too many mental tabs open",
        "body": "Your brain is running at 94% RAM and nobody knows where the music is coming from. Pick one tab.",
        "source": "funny",
        "color": "purple",
    },
    {
        "id": "funny-raid-boss",
        "category": "Boss Fight",
        "title": "That 5-minute task isn't a raid boss",
        "body": "You've been gearing up to answer that one message for three days. Just send it.",
        "source": "funny",
        "color": "red",
    },
    {
        "id": "funny-future-you",
        "category": "Co-op Mode",
        "title": "Stop sabotaging Future You",
        "body": "Future You is tired of cleaning up Past You's \"I'll do it in the morning\" promises.",
        "source": "funny",
        "color": "accent",
    },
]


def default_interstitial_config() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "enabled": True,
        "themeMode": "dark",
        "durationSeconds": 8,
        "includeActiveGoals": True,
        "includeMaintenanceGoals": True,
        "includeGenericTips": True,
        "includeFunnyTips": True,
        "includeContextBanner": True,
        "touchGrassButton": False,
        "schedule": {
            "countPerDay": 4,
            "startHour": 7,
            "endHour": 21,
            "randomize": True,
        },
        "messages": [
            {
                "id": "default-focus",
                "category": "Focus",
                "title": "Protect your top priorities",
                "body": "One meaningful step on what matters today beats ten half-finished distractions.",
                "color": "accent",
                "enabled": True,
            },
            {
                "id": "default-breath",
                "category": "Reset",
                "title": "Take one slow breath",
                "body": "Drop your shoulders, unclench your jaw, and check in with your actual energy right now.",
                "color": "green",
                "enabled": True,
            },
            {
                "id": "default-realistic",
                "category": "Pacing",
                "title": "Be realistic with today's bandwidth",
                "body": "Small sustainable progress compounds. Park what doesn't belong to today.",
                "color": "purple",
                "enabled": True,
            },
        ],
    }


def _normalize_interstitial_config(raw: dict | None) -> dict:
    base = default_interstitial_config()
    if not isinstance(raw, dict):
        return base
    out = dict(base)
    out["version"] = 1
    out["updatedAt"] = raw.get("updatedAt")
    out["enabled"] = bool(raw.get("enabled", base["enabled"]))
    theme_mode = str(raw.get("themeMode", base["themeMode"]) or "dark").strip().lower()
    out["themeMode"] = theme_mode if theme_mode in ("dark", "light", "auto") else "dark"
    try:
        dur = int(raw.get("durationSeconds", base["durationSeconds"]))
    except (TypeError, ValueError):
        dur = base["durationSeconds"]
    out["durationSeconds"] = max(3, min(60, dur))
    out["includeActiveGoals"] = bool(raw.get("includeActiveGoals", True))
    out["includeMaintenanceGoals"] = bool(raw.get("includeMaintenanceGoals", True))
    out["includeGenericTips"] = bool(raw.get("includeGenericTips", True))
    out["includeFunnyTips"] = bool(raw.get("includeFunnyTips", True))
    out["includeContextBanner"] = bool(raw.get("includeContextBanner", True))
    out["touchGrassButton"] = bool(raw.get("touchGrassButton", False))

    sched_in = raw.get("schedule") if isinstance(raw.get("schedule"), dict) else {}
    sched = dict(base["schedule"])
    try:
        sched["countPerDay"] = max(1, min(24, int(sched_in.get("countPerDay", sched["countPerDay"]))))
    except (TypeError, ValueError):
        pass
    try:
        sched["startHour"] = max(0, min(23, int(sched_in.get("startHour", sched["startHour"]))))
    except (TypeError, ValueError):
        pass
    try:
        sched["endHour"] = max(1, min(24, int(sched_in.get("endHour", sched["endHour"]))))
    except (TypeError, ValueError):
        pass
    if sched["endHour"] <= sched["startHour"]:
        sched["endHour"] = min(24, sched["startHour"] + 1)
    sched["randomize"] = bool(sched_in.get("randomize", sched["randomize"]))
    out["schedule"] = sched

    raw_msgs = raw.get("messages")
    if isinstance(raw_msgs, list):
        cleaned = []
        valid_colors = {"accent", "green", "yellow", "purple", "red"}
        for idx, item in enumerate(raw_msgs):
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            body = str(item.get("body") or "").strip()
            if not title and not body:
                continue
            color = str(item.get("color") or "accent").strip().lower()
            if color not in valid_colors:
                color = "accent"
            cleaned.append({
                "id": str(item.get("id") or f"msg-{idx + 1}-{secrets.token_hex(3)}").strip(),
                "category": str(item.get("category") or "Reminder").strip()[:32] or "Reminder",
                "title": title[:140],
                "body": body[:400],
                "color": color,
                "enabled": bool(item.get("enabled", True)),
            })
        out["messages"] = cleaned
    return out


def load_interstitial_config() -> dict:
    return _normalize_interstitial_config(load_json(INTERSTITIAL_FILE, None))


def build_interstitial_payload(hh: dict, user: str | None = None, include_personal: bool = False) -> dict:
    cfg = load_interstitial_config()
    priorities = load_json(
        PRIORITIES_FILE,
        {"version": 1, "updatedAt": None, "maxActive": 3, "currentContext": "", "goals": []},
    )
    goals = priorities.get("goals") if isinstance(priorities.get("goals"), list) else []

    messages: list[dict] = []
    if cfg.get("includeActiveGoals", True):
        for g in goals:
            if not isinstance(g, dict) or g.get("bucket") != "active":
                continue
            title = str(g.get("title") or "").strip()
            if not title:
                continue
            why = str(g.get("why") or "").strip()
            messages.append({
                "id": f"goal-{g.get('id') or secrets.token_hex(3)}",
                "category": "Active Priority",
                "title": title,
                "body": why or "One of your current Life OS top priorities.",
                "source": "priorities",
                "color": "accent",
            })

    if cfg.get("includeMaintenanceGoals", True):
        for g in goals:
            if not isinstance(g, dict) or g.get("bucket") != "maintenance":
                continue
            title = str(g.get("title") or "").strip()
            if not title:
                continue
            why = str(g.get("why") or "").strip()
            messages.append({
                "id": f"maint-{g.get('id') or secrets.token_hex(3)}",
                "category": "Steady Habit",
                "title": title,
                "body": why or "Keep this steady without burning out.",
                "source": "priorities",
                "color": "green",
            })

    if include_personal and user:
        member = get_member(hh, user)
        if member:
            state = load_json(get_member_state_file(member), {})
            p_goals = state.get("goals") if isinstance(state.get("goals"), list) else []
            for g in p_goals:
                if not isinstance(g, dict):
                    continue
                status = str(g.get("status") or "").lower()
                if status in ("done", "completed", "archived", "paused"):
                    continue
                title = str(g.get("title") or g.get("name") or "").strip()
                if not title:
                    continue
                body = str(g.get("nextAction") or g.get("notes") or g.get("why") or "").strip()
                messages.append({
                    "id": f"personal-{g.get('id') or secrets.token_hex(3)}",
                    "category": "Personal Goal",
                    "title": title,
                    "body": body or "Keep moving forward at a realistic pace.",
                    "source": "personal",
                    "color": "purple",
                })

    for m in cfg.get("messages", []):
        if not m.get("enabled", True):
            continue
        messages.append({
            "id": m["id"],
            "category": m.get("category") or "Reminder",
            "title": m.get("title") or "",
            "body": m.get("body") or "",
            "source": "custom",
            "color": m.get("color") or "accent",
        })

    seen_ids = {m["id"] for m in messages}
    seen_titles = {str(m.get("title") or "").strip().lower() for m in messages if m.get("title")}

    if cfg.get("includeGenericTips", True):
        for m in INTERSTITIAL_GENERIC_MESSAGES:
            title_key = m["title"].strip().lower()
            if m["id"] in seen_ids or title_key in seen_titles:
                continue
            seen_ids.add(m["id"])
            seen_titles.add(title_key)
            messages.append(dict(m))

    if cfg.get("includeFunnyTips", True):
        for m in INTERSTITIAL_FUNNY_MESSAGES:
            title_key = m["title"].strip().lower()
            if m["id"] in seen_ids or title_key in seen_titles:
                continue
            seen_ids.add(m["id"])
            seen_titles.add(title_key)
            messages.append(dict(m))

    if not messages:
        messages.append({
            "id": "fallback-1",
            "category": "Life OS",
            "title": "Stay grounded in what matters today",
            "body": "Add goals in Priority Goals or custom messages in Interstitial Settings.",
            "source": "fallback",
            "color": "accent",
        })

    chosen = secrets.choice(messages)
    return {
        "version": 1,
        "householdName": str(hh.get("name") or "Life OS"),
        "updatedAt": cfg.get("updatedAt") or priorities.get("updatedAt") or now_iso(),
        "enabled": cfg.get("enabled", True),
        "currentContext": str(priorities.get("currentContext") or "") if cfg.get("includeContextBanner", True) else "",
        "theme": {
            "mode": cfg.get("themeMode", "dark"),
            "palettes": LIFEOS_THEME_TOKENS,
        },
        "durationSeconds": cfg.get("durationSeconds", 8),
        "touchGrassButton": bool(cfg.get("touchGrassButton", False)),
        "schedule": cfg.get("schedule", {}),
        "count": len(messages),
        "messages": messages,
        "next": chosen,
    }


WIDGET_UPCOMING_WINDOWS = {
    "next_week": ("Next week", 2, 7),
    "next_month": ("Next month", 7, 30),
    "next_year": ("Next year", 30, 365),
}


def _parse_iso_date(val: str | None) -> date | None:
    if not val:
        return None
    raw = str(val).strip()[:10]
    try:
        return date.fromisoformat(raw)
    except Exception:
        return None


def _format_short_date(d: date, today_d: date) -> str:
    if d.year != today_d.year:
        return d.strftime("%b %-d, %Y") if os.name != "nt" else d.strftime("%b %d, %Y").replace(" 0", " ")
    return d.strftime("%b %-d") if os.name != "nt" else d.strftime("%b %d").replace(" 0", " ")


def _resolve_widget_theme(hh: dict, user: str | None = None) -> dict:
    mode = ""
    if user:
        member = get_member(hh, user)
        if member:
            state = load_json(get_member_file(member, "state.json"), {})
            raw_theme = str(state.get("theme") or "").strip().lower()
            if raw_theme in ("dark", "light", "auto"):
                mode = raw_theme
    if not mode:
        cfg = load_interstitial_config()
        raw_theme = str(cfg.get("themeMode") or "dark").strip().lower()
        mode = raw_theme if raw_theme in ("dark", "light", "auto") else "dark"
    return {
        "mode": mode,
        "palettes": LIFEOS_THEME_TOKENS,
    }


def _upcoming_task_widget_meta(item: dict, today_d: date) -> tuple[int, str, str]:
    """Return (sort_rank, meta_label, accent_color) for a personal upcoming task."""
    done = bool(item.get("done"))
    win = str(item.get("window") or "").strip()
    target_d = _parse_iso_date(item.get("targetDate"))
    if win in WIDGET_UPCOMING_WINDOWS:
        win_label, soon_days, fallback_days = WIDGET_UPCOMING_WINDOWS[win]
        if target_d is None:
            created_d = _parse_iso_date(item.get("createdAt")) or today_d
            target_d = created_d + timedelta(days=fallback_days)
        days_left = (target_d - today_d).days
        by_label = _format_short_date(target_d, today_d)
        if done:
            return (90, f"{win_label} (by {by_label})", "muted")
        if days_left < 0:
            return (0, f"{abs(days_left)}d past", "red")
        if days_left == 0:
            return (1, "Ends today", "yellow")
        if days_left <= soon_days:
            return (2, f"{days_left}d left", "yellow")
        rem = f"~{round(days_left / 30)} mo" if days_left > 60 else f"{days_left}d left"
        return (10 + min(days_left, 70), f"{win_label} · {rem}", "accent")

    if target_d is not None:
        days_left = (target_d - today_d).days
        by_label = _format_short_date(target_d, today_d)
        if done:
            return (90, by_label, "muted")
        if days_left < 0:
            return (0, f"Overdue · {by_label}", "red")
        if days_left == 0:
            return (1, "Due today", "yellow")
        if days_left <= 3:
            return (2, f"Due {by_label}", "yellow")
        return (10 + min(days_left, 70), f"Due {by_label}", "accent")

    due_text = str(item.get("due") or "").strip()
    if done:
        return (95, due_text or "Done", "muted")
    return (85, due_text, "accent")


def build_widget_catalog(hh: dict, user: str) -> dict:
    auth_cfg = load_auth_config(hh)
    info = auth_cfg.get("profiles", {}).get(user, {})
    members = get_members_map(hh)
    pages: list[dict] = []

    if user in get_allowed_profiles_for_shared_page(hh, "/shopping.html"):
        pages.append({
            "id": "shopping",
            "title": "Shopping List",
            "description": "Unchecked household shopping items grouped by store",
            "url": "/shopping.html",
            "scope": "shared",
            "accent": "green",
        })

    if user in members:
        pages.append({
            "id": "personal-tasks",
            "title": "Personal Tasks",
            "description": "Open upcoming tasks and active goal action items",
            "url": "/personal.html",
            "scope": "personal",
            "accent": "accent",
        })

    return {
        "version": 1,
        "user": user,
        "displayName": str(info.get("displayName") or user.title()),
        "householdName": str(hh.get("householdName") or hh.get("name") or "Life OS"),
        "theme": _resolve_widget_theme(hh, user),
        "pages": pages,
    }


def build_shopping_widget_payload(hh: dict, user: str, include_done: bool = False) -> dict:
    data = load_json(SHOPPING_FILE, default_shopping_data())
    raw_stores = data.get("stores") if isinstance(data.get("stores"), list) else []
    stores: list[str] = [str(s).strip() for s in raw_stores if str(s or "").strip()]
    seen_stores = {s.lower() for s in stores}
    items = data.get("items") if isinstance(data.get("items"), list) else []

    for it in items:
        if not isinstance(it, dict):
            continue
        st = str(it.get("store") or "Other").strip() or "Other"
        if st.lower() not in seen_stores:
            stores.append(st)
            seen_stores.add(st.lower())
    if not stores:
        stores = ["Other"]

    canonical_by_lower = {s.lower(): s for s in stores}
    grouped: dict[str, list[dict]] = {s: [] for s in stores}
    open_count = 0
    checked_count = 0

    for idx, it in enumerate(items):
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or "").strip()
        if not name:
            continue
        checked = bool(it.get("checked"))
        if checked:
            checked_count += 1
            if not include_done:
                continue
        else:
            open_count += 1

        raw_st = str(it.get("store") or "Other").strip() or "Other"
        st_key = canonical_by_lower.get(raw_st.lower(), raw_st)
        grouped.setdefault(st_key, [])

        qty = str(it.get("qty") or "").strip()
        notes = str(it.get("notes") or "").strip()
        grouped[st_key].append({
            "id": str(it.get("id") or f"shop-{idx}"),
            "text": name,
            "meta": qty if qty else ("Done" if checked else ""),
            "note": notes,
            "checked": checked,
            "accent": "muted" if checked else "green",
        })

    sections: list[dict] = []
    for st in stores:
        bucket = grouped.get(st) or []
        if not bucket:
            continue
        # Open items first, checked items after
        bucket.sort(key=lambda x: (1 if x["checked"] else 0))
        open_in_store = sum(1 for x in bucket if not x["checked"])
        header = f"{st} ({open_in_store})" if not include_done else f"{st} ({open_in_store}/{len(bucket)})"
        sections.append({
            "header": header,
            "accent": "green",
            "items": bucket,
        })

    if open_count == 0 and checked_count == 0:
        subtitle = "List is empty"
    elif open_count == 0:
        subtitle = f"All clear · {checked_count} checked"
    else:
        store_word = "store" if len(sections) == 1 else "stores"
        subtitle = f"{open_count} open · {len(sections)} {store_word}"

    return {
        "version": 1,
        "pageId": "shopping",
        "title": "Shopping List",
        "subtitle": subtitle,
        "url": "/shopping.html",
        "accent": "green",
        "emptyText": "Shopping list is clear.",
        "updatedAt": str(data.get("updatedAt") or now_iso()),
        "theme": _resolve_widget_theme(hh, user),
        "sections": sections,
    }


def build_personal_tasks_widget_payload(hh: dict, user: str, member: dict, include_done: bool = False) -> dict:
    state = load_json(get_member_file(member, "state.json"), default_member_state(member))
    today_d = datetime.now().astimezone().date()

    upcoming_raw = state.get("upcomingTasks") if isinstance(state.get("upcomingTasks"), list) else []
    upcoming_entries: list[tuple[int, int, dict]] = []
    open_upcoming = 0

    for idx, t in enumerate(upcoming_raw):
        if not isinstance(t, dict):
            continue
        text = str(t.get("text") or t.get("title") or "").strip()
        if not text:
            continue
        done = bool(t.get("done"))
        if done and not include_done:
            continue
        if not done:
            open_upcoming += 1
        rank, meta, accent = _upcoming_task_widget_meta(t, today_d)
        cat = str(t.get("category") or "").strip()
        upcoming_entries.append((
            rank,
            idx,
            {
                "id": str(t.get("id") or f"up-{idx}"),
                "text": text,
                "meta": meta,
                "note": cat,
                "checked": done,
                "accent": accent,
            },
        ))

    upcoming_entries.sort(key=lambda pair: (pair[0], pair[1]))

    sections: list[dict] = []
    if upcoming_entries:
        sections.append({
            "header": f"Upcoming ({open_upcoming})",
            "accent": "accent",
            "items": [entry[2] for entry in upcoming_entries],
        })

    goals_raw = state.get("goals") if isinstance(state.get("goals"), list) else []
    open_goal_tasks = 0
    for g_idx, g in enumerate(goals_raw):
        if not isinstance(g, dict):
            continue
        status = str(g.get("status") or "").strip().lower()
        if status in ("done", "completed", "archived", "paused", "parked"):
            continue
        g_title = str(g.get("title") or g.get("name") or "").strip()
        if not g_title:
            continue
        g_tasks = g.get("tasks") if isinstance(g.get("tasks"), list) else []
        task_items: list[dict] = []
        open_in_goal = 0
        for t_idx, t in enumerate(g_tasks):
            if not isinstance(t, dict):
                continue
            text = str(t.get("text") or t.get("title") or "").strip()
            if not text:
                continue
            done = bool(t.get("done"))
            if done and not include_done:
                continue
            if not done:
                open_in_goal += 1
                open_goal_tasks += 1
            task_items.append({
                "id": str(t.get("id") or f"gt-{g_idx}-{t_idx}"),
                "text": text,
                "meta": "Done" if done else "",
                "note": "",
                "checked": done,
                "accent": "muted" if done else "purple",
            })
        if task_items:
            task_items.sort(key=lambda x: (1 if x["checked"] else 0))
            sections.append({
                "header": f"{g_title} ({open_in_goal})",
                "accent": "purple",
                "items": task_items,
            })

    total_open = open_upcoming + open_goal_tasks
    if total_open == 0:
        subtitle = "All open tasks complete"
    elif open_goal_tasks == 0:
        subtitle = f"{open_upcoming} upcoming"
    elif open_upcoming == 0:
        subtitle = f"{open_goal_tasks} goal task{'s' if open_goal_tasks != 1 else ''}"
    else:
        subtitle = f"{open_upcoming} upcoming · {open_goal_tasks} goal"

    return {
        "version": 1,
        "pageId": "personal-tasks",
        "title": "Personal Tasks",
        "subtitle": subtitle,
        "url": "/personal.html",
        "accent": "accent",
        "emptyText": "No open personal tasks.",
        "updatedAt": str(state.get("updatedAt") or now_iso()),
        "theme": _resolve_widget_theme(hh, user),
        "sections": sections,
    }

HOST = os.environ.get("DASHBOARD_HOST", "0.0.0.0")
PORT = int(os.environ.get("DASHBOARD_PORT", "8765"))


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def today_local() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d")


def atomic_write_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    existing_mode = None
    try:
        existing_mode = stat.S_IMODE(path.stat().st_mode)
    except OSError:
        pass
    parent_mode = None
    try:
        parent_mode = path.parent.stat().st_mode
    except OSError:
        pass
    fd, tmp_path = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp:
            json.dump(data, tmp, indent=2, ensure_ascii=False)
            tmp.write("\n")
        target_mode = existing_mode
        if parent_mode is not None and (parent_mode & stat.S_ISGID):
            # In setgid shared dirs (e.g. shared/ with group rws), keep files group-rw
            # so multi-user CLI/server writes never lock out other household accounts.
            target_mode = (existing_mode if existing_mode is not None else 0o660) | 0o660
        if target_mode is not None:
            try:
                os.chmod(tmp_path, target_mode)
            except OSError:
                pass
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def atomic_write_text(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    existing_mode = None
    try:
        existing_mode = stat.S_IMODE(path.stat().st_mode)
    except OSError:
        pass
    parent_mode = None
    try:
        parent_mode = path.parent.stat().st_mode
    except OSError:
        pass
    fd, tmp_path = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp:
            tmp.write(text)
            if text and not text.endswith("\n"):
                tmp.write("\n")
        target_mode = existing_mode
        if parent_mode is not None and (parent_mode & stat.S_ISGID):
            target_mode = (existing_mode if existing_mode is not None else 0o660) | 0o660
        if target_mode is not None:
            try:
                os.chmod(tmp_path, target_mode)
            except OSError:
                pass
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def load_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    raw = path.read_text(encoding="utf-8")
    if not raw.strip():
        return default
    return json.loads(raw)


def _default_household() -> dict:
    if HOUSEHOLD_EXAMPLE_FILE.exists():
        try:
            return json.loads(HOUSEHOLD_EXAMPLE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "version": 1,
        "householdName": "Family Life OS",
        "timezone": "America/Los_Angeles",
        "members": [
            {
                "id": "member_a",
                "displayName": "Member A",
                "role": "adult",
                "accent": "accent",
                "dashboard": "/index.html",
                "dataDir": "member_a",
                "careLogFile": "care_log.json",
                "playnite": False,
                "pages": ["/index.html", "/stats.html", "/housing.html", "/care-log.html", "/romance.html"],
                "nav": [
                    {"href": "index.html", "label": "Dashboard"},
                    {"href": "stats.html", "label": "Stats"},
                    {"href": "care-log.html", "label": "Care Log"},
                    {"href": "romance.html", "label": "Romance"},
                ],
                "health": {"enabled": True, "syncWeightToState": True, "trackCycle": False},
            }
        ],
        "dependents": [
            {
                "id": "child",
                "displayName": "Child",
                "dataFile": "shared/child.json",
                "mealsField": "child",
                "page": "/child.html",
            }
        ],
        "shared": {
            "wallboard": {
                "enabled": True,
                "id": "family",
                "displayName": "Family Wallboard",
                "home": "/family.html",
            },
            "modules": [
                {"id": "family", "label": "Family", "href": "/family.html", "enabled": True, "status": "active"},
                {"id": "priorities", "label": "Priorities", "href": "/priorities.html", "enabled": True, "status": "active"},
                {"id": "child", "label": "Child", "href": "/child.html", "enabled": True, "status": "active"},
                {"id": "meals", "label": "Meals", "href": "/meals.html", "enabled": True, "status": "active"},
                {"id": "shopping", "label": "Shopping List", "href": "/shopping.html", "enabled": True, "status": "active"},
                {"id": "food-reviews", "label": "Food Reviews", "href": "/food-reviews.html", "enabled": True, "status": "active"},
                {"id": "house", "label": "Home", "href": "/house.html", "enabled": True, "status": "active"},
                {"id": "sync", "label": "Partner Sync", "href": "/sync.html", "enabled": True, "status": "active"},
                {"id": "conflicts", "label": "Conflicts", "href": "/conflicts.html", "enabled": True, "status": "active"},
                {"id": "finances", "label": "Finance", "href": "/finances.html", "enabled": True, "status": "active"},
                {"id": "health", "label": "Health", "href": "/health.html", "enabled": True, "status": "active"},
                {"id": "contacts", "label": "People", "href": "/contacts.html", "enabled": True, "status": "active"},
                {"id": "family-tree", "label": "Family Tree", "href": "/family-tree.html", "enabled": True, "status": "active"},
                {"id": "media", "label": "Media", "href": "/media.html", "enabled": True, "status": "active"},
                {"id": "references", "label": "References", "href": "/references.html", "enabled": True, "status": "active"},
                {"id": "diary", "label": "Diary", "href": "/diary.html", "enabled": True, "status": "active"},
            ],
        },
        "ui": {
            "maxNavCategories": 6,
            "aiConsentPages": ["/diary.html", "/intimacy.html"],
        },
        "legacyRedirects": {},
    }


def is_household_initialized() -> bool:
    return HOUSEHOLD_FILE.exists()


def _setup_slug(raw: str, fallback: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", str(raw or "").strip().lower()).strip("_")
    return slug[:32] or fallback


def _build_household_from_setup(opts: dict) -> dict:
    mode = "household" if str(opts.get("mode") or "").strip().lower() == "household" else "solo"
    tz = str(opts.get("timezone") or "").strip() or "America/Los_Angeles"
    primary_name = str(opts.get("primaryName") or "").strip() or "Me"
    primary_id = _setup_slug(primary_name, "me")
    partner_name = str(opts.get("partnerName") or "").strip() if mode == "household" else ""
    child_name = str(opts.get("childName") or "").strip()
    household_name = str(opts.get("householdName") or "").strip() or (
        f"{primary_name}'s Life OS" if mode == "solo" else "Family Life OS"
    )

    members = [
        {
            "id": primary_id,
            "displayName": primary_name,
            "role": "adult",
            "accent": "accent",
            "dashboard": "/index.html",
            "dataDir": primary_id,
            "careLogFile": "care_log.json",
            "playnite": False,
            "pages": ["/index.html", "/stats.html", "/housing.html", "/care-log.html", "/romance.html"],
            "nav": [
                {"href": "index.html", "label": "Dashboard"},
                {"href": "stats.html", "label": "Stats"},
                {"href": "care-log.html", "label": "Care Log"},
                {"href": "romance.html", "label": "Romance"},
            ],
            "health": {"enabled": True, "syncWeightToState": True, "trackCycle": False},
        }
    ]
    if partner_name:
        partner_id = _setup_slug(partner_name, "partner")
        if partner_id == primary_id:
            partner_id = f"{partner_id}_2"
        members.append(
            {
                "id": partner_id,
                "displayName": partner_name,
                "role": "adult",
                "accent": "purple",
                "dashboard": "/personal.html",
                "dataDir": partner_id,
                "careLogFile": "care_log.json",
                "playnite": False,
                "pages": ["/personal.html"],
                "nav": [{"href": "personal.html", "label": "Dashboard"}],
                "health": {"enabled": True, "syncWeightToState": False, "trackCycle": False},
            }
        )

    dependents = (
        [
            {
                "id": "child",
                "displayName": child_name,
                "dataFile": "shared/child.json",
                "mealsField": "child",
                "page": "/child.html",
            }
        ]
        if child_name
        else []
    )

    base_hh = _default_household()
    raw_modules = (base_hh.get("shared") or {}).get("modules") or []
    modules = []
    for mod in raw_modules:
        if not isinstance(mod, dict):
            continue
        m = dict(mod)
        mid = str(m.get("id") or "")
        if mid == "child" and not child_name:
            m["enabled"] = False
            m["status"] = "archived"
        if mode == "solo":
            if mid == "family":
                m["label"] = "Today"
            if mid in ("conflicts", "sync"):
                m["enabled"] = False
                m["status"] = "archived"
        modules.append(m)

    return {
        "version": 1,
        "householdName": household_name,
        "timezone": tz,
        "members": members,
        "dependents": dependents,
        "shared": {
            "wallboard": {
                "enabled": mode == "household",
                "id": "family",
                "displayName": "Family Wallboard",
                "home": "/family.html",
            },
            "modules": modules,
        },
        "ui": {
            "maxNavCategories": 6,
            "aiConsentPages": ["/diary.html", "/intimacy.html"],
        },
        "legacyRedirects": {},
    }


def load_household() -> dict:
    if not HOUSEHOLD_FILE.exists():
        return _default_household()
    hh = load_json(HOUSEHOLD_FILE, {})
    hh.setdefault("householdName", "Family Life OS")
    hh.setdefault("timezone", "America/Los_Angeles")
    hh.setdefault("members", [])
    hh.setdefault("dependents", [])
    hh.setdefault("shared", {})
    hh["shared"].setdefault("wallboard", {"enabled": True, "id": "family", "displayName": "Family Wallboard", "home": "/family.html"})
    hh["shared"].setdefault("modules", [])
    ui = hh.get("ui")
    if not isinstance(ui, dict):
        ui = {}
        hh["ui"] = ui
    ui.setdefault("maxNavCategories", 6)
    hh.setdefault("legacyRedirects", {})
    return hh


def get_members_map(hh: dict) -> dict[str, dict]:
    return {str(m["id"]): m for m in (hh.get("members") or []) if isinstance(m, dict) and m.get("id")}


def get_member(hh: dict, member_id: str | None) -> dict | None:
    if not member_id:
        return None
    return get_members_map(hh).get(str(member_id))


def get_wallboard_id(hh: dict) -> str | None:
    wb = (hh.get("shared") or {}).get("wallboard") or {}
    if wb.get("enabled", True):
        return str(wb.get("id") or "family")
    return None


def sanitize_child_allowed_pages(raw_pages) -> list[str]:
    if raw_pages is None:
        return list(DEFAULT_CHILD_ALLOWED_PAGES)
    out: list[str] = []
    seen: set[str] = set()
    if isinstance(raw_pages, list):
        for p in raw_pages:
            ps = str(p or "").strip()
            if not ps:
                continue
            if not ps.startswith("/"):
                ps = "/" + ps
            if ps in CHILD_SELECTABLE_PAGE_SET and ps not in seen:
                seen.add(ps)
                out.append(ps)
    return out or ["/child.html"]


def get_child_login_profiles(hh: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}
    member_ids = set(get_members_map(hh).keys())
    wb_id = get_wallboard_id(hh)
    for d in (hh.get("dependents") or []):
        if not isinstance(d, dict):
            continue
        did = str(d.get("id") or "").strip().lower()
        if not did or did in member_ids or (wb_id and did == wb_id):
            continue
        if bool(d.get("loginEnabled", False)):
            out[did] = d
    return out


def is_child_profile(hh: dict, user_id: str | None) -> bool:
    if not user_id:
        return False
    return str(user_id) in get_child_login_profiles(hh)


def get_child_allowed_pages(hh: dict, user_id: str | None) -> set[str]:
    dep = get_child_login_profiles(hh).get(str(user_id or ""))
    if not dep:
        return set()
    return set(sanitize_child_allowed_pages(dep.get("allowedPages")))


def get_adult_and_wallboard_profile_ids(hh: dict) -> set[str]:
    ids = set(get_members_map(hh).keys())
    wb_id = get_wallboard_id(hh)
    if wb_id:
        ids.add(wb_id)
    return ids


def get_all_profile_ids(hh: dict) -> set[str]:
    ids = get_adult_and_wallboard_profile_ids(hh)
    ids |= set(get_child_login_profiles(hh).keys())
    return ids


def get_allowed_profiles_for_shared_page(hh: dict, page_path: str) -> set[str]:
    allowed = get_adult_and_wallboard_profile_ids(hh)
    for cid, dep in get_child_login_profiles(hh).items():
        if page_path in set(sanitize_child_allowed_pages(dep.get("allowedPages"))):
            allowed.add(cid)
    return allowed


def get_member_file(member: dict, filename: str) -> Path:
    sub = str(member.get("dataDir") or member["id"]).strip("/")
    target = (DATA_DIR / sub / filename).resolve()
    if DATA_DIR not in target.parents:
        raise ValueError("Invalid member data path")
    return target


def default_child_data(display_name: str = "Child") -> dict:
    return {
        "version": 1,
        "childName": display_name,
        "profile": {},
        "facts": [],
        "growthLog": [],
        "upcomingMilestones": [],
        "carePlans": {
            "food": "",
            "bath": "",
            "diaperChanges": "",
            "sleep": "",
        },
        "dailyRhythm": [],
        "monthlyExpectations": [],
        "games": [],
        "wordAndMilestoneLog": [],
        "caregiverNotes": [],
    }


def slugify_child_id(name: str, existing_ids: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", str(name or "").strip().lower()).strip("_")[:24] or "child"
    if base in ("family", "admin", "shared", "system"):
        base = f"child_{base}"
    cid = base
    n = 2
    while cid in existing_ids:
        cid = f"{base}_{n}"
        n += 1
    return cid


def get_dependent(hh: dict, dep_id: str | None = None) -> dict:
    deps = [d for d in (hh.get("dependents") or []) if isinstance(d, dict)]
    if dep_id:
        want = str(dep_id).strip().lower()
        for d in deps:
            if str(d.get("id") or "").strip().lower() == want:
                return d
    if deps:
        return deps[0]
    return {"id": "child", "displayName": "Child", "dataFile": "shared/child.json", "mealsField": "child", "page": "/child.html"}


def get_child_file(hh: dict, dep_id: str | None = None) -> Path:
    dep = get_dependent(hh, dep_id)
    rel = str(dep.get("dataFile") or "shared/child.json").lstrip("/")
    target = (DATA_DIR / rel).resolve()
    if DATA_DIR not in target.parents:
        raise ValueError("Invalid dependent data path")
    return target


def get_member_pages(member: dict) -> set[str]:
    pages = set()
    dash = str(member.get("dashboard") or "").strip()
    if dash:
        pages.add(dash if dash.startswith("/") else "/" + dash)
    for p in (member.get("pages") or []):
        ps = str(p or "").strip()
        if ps:
            pages.add(ps if ps.startswith("/") else "/" + ps)
    return pages


def get_allowed_users_for_page(hh: dict, path: str) -> set[str] | None:
    """Returns allowed profile IDs for a private HTML page, or None if not a private page."""
    members = get_members_map(hh)
    all_private = set()
    for m in members.values():
        all_private |= (get_member_pages(m) - SHARED_PAGES)
    if path not in all_private:
        return None
    return {mid for mid, m in members.items() if path in get_member_pages(m)}


PERSONAL_AI_CONSENT_PATHS = {
    "/index.html",
    "/personal.html",
    "/health.html",
    "/intimacy.html",
    "/housing.html",
    "/care-log.html",
    "/romance.html",
    "/stats.html",
}

MODULE_AI_CONSENT_PAGES: dict[str, tuple[str, ...]] = {
    "state": ("/index.html", "/personal.html"),
    "health": ("/health.html",),
    "housing": ("/housing.html",),
    "care-log": ("/care-log.html",),
    "romance": ("/romance.html",),
    "priorities": ("/priorities.html",),
    "meals": ("/meals.html",),
    "shopping": ("/shopping.html",),
    "food-reviews": ("/food-reviews.html",),
    "sync": ("/sync.html",),
    "conflicts": ("/conflicts.html",),
    "child": ("/child.html",),
    "finances": ("/finances.html",),
    "house": ("/house.html",),
    "maintenance": ("/maintenance.html",),
    "storage": ("/storage.html",),
    "pets": ("/pets.html",),
    "vehicles": ("/vehicles.html",),
    "tech-notes": ("/tech-notes.html",),
    "contacts": ("/contacts.html",),
    "family-tree": ("/family-tree.html",),
    "media": ("/media.html",),
    "references": ("/references.html",),
    "diary": ("/diary.html",),
    "private-diary": ("/diary.html",),
    "exercises": ("/exercises.html",),
    "mental-health": ("/mental-health.html",),
    "intimacy": ("/intimacy.html",),
    "history": ("/history.html",),
    "family-context": ("/family.html",),
}


def normalize_ai_consent_page_key(raw: str) -> str:
    s = str(raw or "").strip().split("#", 1)[0].strip()
    if not s or len(s) > 200 or s.startswith("http://") or s.startswith("https://") or ".." in s:
        return ""
    if "?" in s:
        path_part, query_part = s.split("?", 1)
    else:
        path_part, query_part = s, ""
    path_part = path_part.strip()
    if not path_part:
        return ""
    if not path_part.startswith("/"):
        path_part = "/" + path_part
    if path_part == "/":
        path_part = "/index.html"
    if path_part == "/goal-page.html" and query_part:
        qs = parse_qs(query_part)
        slug = str((qs.get("slug") or [""])[0] or "").strip()
        if slug:
            return f"/goal-page.html?slug={slug}"
    return path_part


def get_ai_consent_pages(hh: dict, current_user: str | None = None) -> list[str]:
    ui = hh.get("ui") if isinstance(hh.get("ui"), dict) else {}
    out: list[str] = []
    seen: set[str] = set()
    for raw in (ui.get("aiConsentPages") or []):
        k = normalize_ai_consent_page_key(raw)
        if k and k not in seen:
            seen.add(k)
            out.append(k)
    if current_user:
        by_prof = ui.get("aiConsentPagesByProfile") if isinstance(ui.get("aiConsentPagesByProfile"), dict) else {}
        for raw in (by_prof.get(current_user) or []):
            k = normalize_ai_consent_page_key(raw)
            if k and k not in seen:
                seen.add(k)
                out.append(k)
    return out


def is_page_ai_consent_restricted(hh: dict, page: str, current_user: str | None = None) -> bool:
    key = normalize_ai_consent_page_key(page)
    if not key:
        return False
    return key in set(get_ai_consent_pages(hh, current_user))


def is_module_ai_consent_restricted(hh: dict, mod: str, current_user: str | None = None) -> bool:
    pages = MODULE_AI_CONSENT_PAGES.get(str(mod or "").strip().lower(), ())
    if not pages:
        return False
    restricted = set(get_ai_consent_pages(hh, current_user))
    return any(p in restricted for p in pages)


DEFAULT_THEMES = {
    "dark": {"primary": "#58a6ff", "secondary": "#a371f7"},
    "light": {"primary": "#0969da", "secondary": "#8250df"},
    "colorful": {"primary": "#6366f1", "secondary": "#ec4899"},
}
DEFAULT_COLORFUL_THEME = dict(DEFAULT_THEMES["colorful"])
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def sanitize_theme_pair(raw: object, defaults: dict[str, str]) -> dict[str, str]:
    base = dict(defaults)
    if not isinstance(raw, dict):
        return base
    p = str(raw.get("primary") or "").strip()
    s = str(raw.get("secondary") or "").strip()
    if _HEX_COLOR_RE.match(p):
        base["primary"] = p.lower()
    if _HEX_COLOR_RE.match(s):
        base["secondary"] = s.lower()
    return base


def sanitize_colorful_theme(raw: object) -> dict[str, str]:
    return sanitize_theme_pair(raw, DEFAULT_THEMES["colorful"])


def sanitize_themes(ui: object) -> dict[str, dict[str, str]]:
    ui_dict = ui if isinstance(ui, dict) else {}
    raw_themes = ui_dict.get("themes") if isinstance(ui_dict.get("themes"), dict) else {}
    colorful_fallback = sanitize_colorful_theme(ui_dict.get("colorfulTheme"))
    return {
        "dark": sanitize_theme_pair(raw_themes.get("dark"), DEFAULT_THEMES["dark"]),
        "light": sanitize_theme_pair(raw_themes.get("light"), DEFAULT_THEMES["light"]),
        "colorful": sanitize_theme_pair(raw_themes.get("colorful"), colorful_fallback),
    }


def build_public_household(hh: dict, current_user: str | None = None) -> dict:
    members = []
    for m in (hh.get("members") or []):
        if not isinstance(m, dict) or not m.get("id"):
            continue
        members.append(
            {
                "id": m["id"],
                "displayName": m.get("displayName", str(m["id"]).title()),
                "role": m.get("role", "adult"),
                "accent": m.get("accent", "accent"),
                "dashboard": m.get("dashboard", "/personal.html"),
                "pages": sorted(get_member_pages(m)),
                "nav": m.get("nav") or [],
                "health": m.get("health") or {},
            }
        )
    auth_profiles = (load_auth_config(hh).get("profiles") or {}) if current_user and not is_child_profile(hh, current_user) else {}
    deps = []
    for d in (hh.get("dependents") or []):
        if isinstance(d, dict):
            did = str(d.get("id") or "child")
            pinfo = auth_profiles.get(did) or {}
            deps.append(
                {
                    "id": did,
                    "displayName": d.get("displayName", "Child"),
                    "mealsField": d.get("mealsField", did),
                    "page": d.get("page", "/child.html"),
                    "accent": d.get("accent", "yellow"),
                    "loginEnabled": bool(d.get("loginEnabled", False)),
                    "allowedPages": sanitize_child_allowed_pages(d.get("allowedPages")),
                    "hasPin": bool(str(pinfo.get("pin") or "").strip()),
                }
            )
    ui = hh.get("ui") if isinstance(hh.get("ui"), dict) else {}
    nav_order_map = ui.get("navOrderByProfile") if isinstance(ui.get("navOrderByProfile"), dict) else {}
    user_nav_order = nav_order_map.get(current_user) if current_user else None
    if not isinstance(user_nav_order, list):
        user_nav_order = []
    nav_labels_map = ui.get("navLabelsByProfile") if isinstance(ui.get("navLabelsByProfile"), dict) else {}
    raw_user_nav_labels = nav_labels_map.get(current_user) if current_user else None
    user_nav_labels = {}
    if isinstance(raw_user_nav_labels, dict):
        for k, v in raw_user_nav_labels.items():
            ks = str(k or "").strip()
            vs = str(v or "").strip()
            if ks and vs:
                user_nav_labels[ks] = vs
    return {
        "version": hh.get("version", 1),
        "householdName": hh.get("householdName", "Family Life OS"),
        "timezone": hh.get("timezone", "America/Los_Angeles"),
        "members": members,
        "dependents": deps,
        "shared": hh.get("shared") or {},
        "ui": {
            "maxNavCategories": ui.get("maxNavCategories", 6),
            "navOrder": [str(x) for x in user_nav_order if isinstance(x, str) and x.strip()],
            "navLabels": user_nav_labels,
            "aiConsentPages": get_ai_consent_pages(hh, current_user),
            "childSelectablePages": list(CHILD_SELECTABLE_PAGES),
            "colorfulTheme": sanitize_themes(ui)["colorful"],
            "themes": sanitize_themes(ui),
        },
    }


def load_config(hh: dict | None = None) -> dict:
    hh = hh or load_household()
    cfg = load_json(CONFIG_FILE, {"users": {}})
    users = cfg.setdefault("users", {})
    changed = False
    for m in (hh.get("members") or []):
        if not isinstance(m, dict) or not m.get("id"):
            continue
        if not (m.get("health") or {}).get("enabled", True):
            continue
        mid = str(m["id"])
        if mid not in users:
            sharing = {"steps": True, "workouts": True, "sleep": False, "weight": False}
            if (m.get("health") or {}).get("trackCycle"):
                sharing["cycle"] = False
                sharing["cycleEdit"] = False
            users[mid] = {
                "displayName": m.get("displayName", mid.title()),
                "token": secrets.token_urlsafe(24),
                "sharing": sharing,
            }
            changed = True
    if changed:
        atomic_write_json(CONFIG_FILE, cfg)
    return cfg


def is_hashed_pin(stored: str) -> bool:
    if not isinstance(stored, str) or not stored.startswith(PIN_HASH_PREFIX):
        return False
    parts = stored.split("$")
    return len(parts) == 6 and parts[0] == "scrypt" and bool(parts[4]) and bool(parts[5])


def hash_pin(pin: str) -> str:
    clean = str(pin or "").strip()
    if not clean:
        return ""
    if is_hashed_pin(clean):
        return clean
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        clean.encode("utf-8"),
        salt=salt,
        n=PIN_SCRYPT_N,
        r=PIN_SCRYPT_R,
        p=PIN_SCRYPT_P,
        dklen=PIN_SCRYPT_DKLEN,
    )
    return f"scrypt${PIN_SCRYPT_N}${PIN_SCRYPT_R}${PIN_SCRYPT_P}${salt.hex()}${dk.hex()}"


def verify_pin(pin_input: str, stored: str) -> bool:
    stored_clean = str(stored or "").strip()
    if not stored_clean:
        return True
    candidate = str(pin_input or "").strip()
    if not candidate:
        return False
    if is_hashed_pin(stored_clean):
        try:
            _, n_s, r_s, p_s, salt_hex, dk_hex = stored_clean.split("$")
            salt = bytes.fromhex(salt_hex)
            expected = bytes.fromhex(dk_hex)
            derived = hashlib.scrypt(
                candidate.encode("utf-8"),
                salt=salt,
                n=int(n_s),
                r=int(r_s),
                p=int(p_s),
                dklen=len(expected),
            )
            return hmac.compare_digest(derived, expected)
        except Exception:
            return False
    return hmac.compare_digest(candidate, stored_clean)


def _prune_pin_rate_limits(now: float) -> None:
    if len(_PIN_RATE_LIMIT_STATE) <= 500:
        return
    expired = [
        k for k, v in _PIN_RATE_LIMIT_STATE.items()
        if v.get("locked_until", 0.0) <= now
        and not any(now - ts < PIN_RATE_LIMIT_WINDOW_SECONDS for ts in v.get("failures", []))
    ]
    for k in expired:
        _PIN_RATE_LIMIT_STATE.pop(k, None)


def pin_rate_limit_check(scope: str, client_ip: str, target: str) -> int:
    """Return remaining lockout seconds (0 if allowed)."""
    key = (scope, client_ip or "unknown", target or "")
    now = time.monotonic()
    with _PIN_RATE_LIMIT_LOCK:
        entry = _PIN_RATE_LIMIT_STATE.get(key)
        if not entry:
            return 0
        locked_until = float(entry.get("locked_until") or 0.0)
        if locked_until > now:
            return max(1, int(locked_until - now + 0.999))
        return 0


def pin_rate_limit_record_failure(scope: str, client_ip: str, target: str) -> int:
    """Record a failed PIN attempt; return lockout seconds if this triggered a lockout, else 0."""
    key = (scope, client_ip or "unknown", target or "")
    now = time.monotonic()
    with _PIN_RATE_LIMIT_LOCK:
        _prune_pin_rate_limits(now)
        entry = _PIN_RATE_LIMIT_STATE.setdefault(key, {"failures": [], "strikes": 0, "locked_until": 0.0})
        failures = [ts for ts in entry["failures"] if now - ts < PIN_RATE_LIMIT_WINDOW_SECONDS]
        failures.append(now)
        entry["failures"] = failures
        if len(failures) >= PIN_RATE_LIMIT_MAX_ATTEMPTS:
            strikes = int(entry.get("strikes") or 0)
            lockout = min(
                PIN_RATE_LIMIT_BASE_LOCKOUT_SECONDS * (2 ** strikes),
                PIN_RATE_LIMIT_MAX_LOCKOUT_SECONDS,
            )
            entry["strikes"] = strikes + 1
            entry["locked_until"] = now + lockout
            entry["failures"] = []
            return int(lockout)
        return 0


def pin_rate_limit_reset(scope: str, client_ip: str, target: str) -> None:
    key = (scope, client_ip or "unknown", target or "")
    with _PIN_RATE_LIMIT_LOCK:
        _PIN_RATE_LIMIT_STATE.pop(key, None)


def load_auth_config(hh: dict | None = None) -> dict:
    hh = hh or load_household()
    desired: dict[str, dict] = {}
    for m in (hh.get("members") or []):
        if not isinstance(m, dict) or not m.get("id"):
            continue
        mid = str(m["id"])
        desired[mid] = {
            "displayName": m.get("displayName", mid.title()),
            "home": m.get("dashboard", "/personal.html"),
            "accent": m.get("accent", "accent"),
            "role": m.get("role", "adult"),
            "pin": "",
        }
    for cid, dep in get_child_login_profiles(hh).items():
        allowed_pages = sanitize_child_allowed_pages(dep.get("allowedPages"))
        desired[cid] = {
            "displayName": dep.get("displayName", cid.title()),
            "home": allowed_pages[0],
            "accent": dep.get("accent", "yellow"),
            "role": "child",
            "pin": "",
        }
    wb = (hh.get("shared") or {}).get("wallboard") or {}
    if wb.get("enabled", True):
        wb_id = str(wb.get("id") or "family")
        desired[wb_id] = {
            "displayName": wb.get("displayName", "Family Wallboard"),
            "home": wb.get("home", "/family.html"),
            "accent": "green",
            "role": "wallboard",
            "pin": "",
        }

    if not AUTH_CONFIG_FILE.exists():
        cfg = {"version": 1, "secret": secrets.token_hex(32), "admin": {"pin": ""}, "profiles": desired}
        atomic_write_json(AUTH_CONFIG_FILE, cfg)
        return cfg

    cfg = load_json(AUTH_CONFIG_FILE, {})
    changed = False
    if not cfg.get("secret"):
        cfg["secret"] = secrets.token_hex(32)
        changed = True
    if not isinstance(cfg.get("admin"), dict):
        cfg["admin"] = {"pin": ""}
        changed = True
    elif "pin" not in cfg["admin"]:
        cfg["admin"]["pin"] = ""
        changed = True
    else:
        raw_admin_pin = str(cfg["admin"].get("pin") or "").strip()
        if raw_admin_pin and not is_hashed_pin(raw_admin_pin):
            cfg["admin"]["pin"] = hash_pin(raw_admin_pin)
            changed = True
    profiles = cfg.setdefault("profiles", {})
    for pid, pdef in desired.items():
        if pid not in profiles:
            profiles[pid] = dict(pdef)
            changed = True
        else:
            for k in ("displayName", "home", "accent", "role"):
                if profiles[pid].get(k) != pdef[k]:
                    profiles[pid][k] = pdef[k]
                    changed = True
    for pid, pinfo in profiles.items():
        if isinstance(pinfo, dict):
            raw_pin = str(pinfo.get("pin") or "").strip()
            if raw_pin and not is_hashed_pin(raw_pin):
                pinfo["pin"] = hash_pin(raw_pin)
                changed = True
    if changed:
        atomic_write_json(AUTH_CONFIG_FILE, cfg)
    return cfg


def sign_session(profile_id: str, secret: str) -> str:
    sig = hmac.new(secret.encode("utf-8"), profile_id.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{profile_id}.{sig}"


def verify_session(token: str, auth_cfg: dict) -> str | None:
    if not token or "." not in token:
        return None
    profile_id, sig = token.split(".", 1)
    if profile_id not in auth_cfg.get("profiles", {}):
        return None
    expected = hmac.new(
        str(auth_cfg.get("secret") or "").encode("utf-8"),
        profile_id.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if hmac.compare_digest(sig, expected):
        return profile_id
    return None


def sign_admin_session(profile_id: str, secret: str, pin: str) -> str:
    pin_fp = hashlib.sha256(pin.encode("utf-8")).hexdigest()[:16]
    msg = f"admin:{profile_id}:{pin_fp}"
    sig = hmac.new(secret.encode("utf-8"), msg.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{profile_id}.{sig}"


def verify_admin_session(token: str, profile_id: str, auth_cfg: dict) -> bool:
    if not token or "." not in token or not profile_id:
        return False
    admin_pin = str((auth_cfg.get("admin") or {}).get("pin") or "").strip()
    if not admin_pin:
        return True
    tok_user, sig = token.split(".", 1)
    if tok_user != profile_id:
        return False
    expected = sign_admin_session(profile_id, str(auth_cfg.get("secret") or ""), admin_pin).split(".", 1)[1]
    return hmac.compare_digest(sig, expected)


def default_member_state(member: dict) -> dict:
    return {
        "version": 2,
        "owner": str(member.get("displayName") or member.get("id") or "Member"),
        "updatedAt": now_iso(),
        "theme": "dark",
        "metrics": {
            "weightStart": 180.0,
            "weightCurrent": 180.0,
            "weightGoal": 170.0,
            "capLabel": "Annual Habit Cap",
            "capUnit": "unit",
            "capYear": datetime.now().year,
            "capCount": 0,
            "capMax": 12,
            "capPaceDays": 30,
            "capLastLogged": None,
            "capTargetFinish": None,
        },
        "weeklyHabits": [],
        "weeklySchedule": [],
        "upcomingTasks": [],
        "goals": [],
    }


def now_iso_ms() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def load_activity(hh: dict | None = None) -> dict:
    hh = hh or load_household()
    member_ids = list(get_members_map(hh).keys())
    ts = now_iso_ms()
    if not ACTIVITY_FILE.exists():
        data = {
            "version": 1,
            "updatedAt": ts,
            "lastSeen": {mid: "" for mid in member_ids},
            "entries": [],
        }
        atomic_write_json(ACTIVITY_FILE, data)
        return data
    data = load_json(ACTIVITY_FILE, {})
    data.setdefault("version", 1)
    ls = data.setdefault("lastSeen", {})
    for mid in member_ids:
        ls.setdefault(mid, "")
    data.setdefault("entries", [])
    return data


def append_activity(
    hh: dict,
    actor: str,
    source: str,
    area: str,
    page: str,
    summary: str,
    details: list[str] | None = None,
) -> dict:
    act = load_activity(hh)
    ts = now_iso_ms()
    entry = {
        "id": f"act-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}",
        "timestamp": ts,
        "actor": actor,
        "source": source,
        "area": area,
        "page": page,
        "summary": summary,
        "details": [str(d) for d in (details or [])[:6]],
    }
    entries = act.setdefault("entries", [])
    entries.insert(0, entry)
    del entries[200:]
    act["updatedAt"] = ts
    atomic_write_json(ACTIVITY_FILE, act)
    return entry


def _strip_meta(obj):
    if isinstance(obj, dict):
        return {k: _strip_meta(v) for k, v in obj.items() if k != "updatedAt"}
    if isinstance(obj, list):
        return [_strip_meta(v) for v in obj]
    return obj


def _trunc(text: str, limit: int = 72) -> str:
    s = str(text or "").strip().replace("\n", " ")
    return s if len(s) <= limit else s[: limit - 1] + "…"


def summarize_shared_change(hh: dict, area: str, old_data: dict, new_data: dict) -> tuple[str | None, list[str]]:
    if _strip_meta(old_data) == _strip_meta(new_data):
        return None, []

    details: list[str] = []

    if area == "child":
        dep_name = get_dependent(hh).get("displayName", "Child")
        old_log = old_data.get("wordAndMilestoneLog") or []
        new_log = new_data.get("wordAndMilestoneLog") or []
        if len(new_log) > len(old_log):
            old_keys = {(x.get("date"), x.get("type"), x.get("entry")) for x in old_log if isinstance(x, dict)}
            added = [x for x in new_log if isinstance(x, dict) and (x.get("date"), x.get("type"), x.get("entry")) not in old_keys]
            for item in added[:3]:
                details.append(f"Milestone/word ({item.get('type', 'Log')}): {_trunc(item.get('entry'))}")
        elif _strip_meta(old_log) != _strip_meta(new_log):
            details.append("Updated word & milestone log")

        if _strip_meta(old_data.get("profile")) != _strip_meta(new_data.get("profile")):
            details.append("Updated child profile & quick facts")
        old_facts = [f for f in (old_data.get("facts") or []) if isinstance(f, dict)]
        new_facts = [f for f in (new_data.get("facts") or []) if isinstance(f, dict)]
        if len(new_facts) > len(old_facts):
            old_fids = {str(f.get("id") or (f.get("label"), f.get("value"))) for f in old_facts}
            for item in new_facts:
                fk = str(item.get("id") or (item.get("label"), item.get("value")))
                if fk not in old_fids:
                    details.append(f"Fact ({item.get('category', 'General')}): {_trunc(item.get('label'))} — {_trunc(item.get('value'), 40)}")
        elif _strip_meta(old_facts) != _strip_meta(new_facts):
            details.append("Updated child facts")
        if _strip_meta(old_data.get("carePlans")) != _strip_meta(new_data.get("carePlans")):
            old_cp = old_data.get("carePlans") if isinstance(old_data.get("carePlans"), dict) else {}
            new_cp = new_data.get("carePlans") if isinstance(new_data.get("carePlans"), dict) else {}
            changed_cp = [
                lbl for k, lbl in (
                    ("food", "Food"),
                    ("bath", "Bath"),
                    ("diaperChanges", "Diaper Changes"),
                    ("sleep", "Sleep"),
                )
                if str(old_cp.get(k) or "").strip() != str(new_cp.get(k) or "").strip()
            ]
            details.append(
                f"Updated care plans ({', '.join(changed_cp)})" if changed_cp else "Updated current care plans"
            )
        if _strip_meta(old_data.get("monthlyExpectations")) != _strip_meta(new_data.get("monthlyExpectations")):
            details.append("Updated 30-day expectations")
        if _strip_meta(old_data.get("dailyRhythm")) != _strip_meta(new_data.get("dailyRhythm")):
            details.append("Updated daily rhythm")
        if _strip_meta(old_data.get("games")) != _strip_meta(new_data.get("games")):
            details.append("Updated play & learning games")
        if _strip_meta(old_data.get("caregiverNotes")) != _strip_meta(new_data.get("caregiverNotes")):
            details.append("Updated caregiver notes")
        old_up = [u for u in (old_data.get("upcomingMilestones") or []) if isinstance(u, dict)]
        new_up = [u for u in (new_data.get("upcomingMilestones") or []) if isinstance(u, dict)]
        if len(new_up) > len(old_up):
            old_uids = {str(u.get("id") or u.get("title")) for u in old_up}
            for item in new_up:
                uk = str(item.get("id") or item.get("title"))
                if uk not in old_uids:
                    details.append(f"Upcoming ({item.get('domain', 'Development')}): {_trunc(item.get('title'))}")
        elif _strip_meta(old_up) != _strip_meta(new_up):
            details.append("Updated upcoming milestones & encouragement steps")
        old_gr = [g for g in (old_data.get("growthLog") or []) if isinstance(g, dict)]
        new_gr = [g for g in (new_data.get("growthLog") or []) if isinstance(g, dict)]
        old_gr_map = {str(g.get("id") or (g.get("date"), g.get("weightLbs"), g.get("heightIn"))): g for g in old_gr}
        if len(new_gr) > len(old_gr):
            for item in new_gr:
                gk = str(item.get("id") or (item.get("date"), item.get("weightLbs"), item.get("heightIn")))
                if gk not in old_gr_map:
                    parts = []
                    if item.get("weightLbs") not in (None, ""):
                        parts.append(f"{item['weightLbs']} lbs")
                    if item.get("heightIn") not in (None, ""):
                        parts.append(f"{item['heightIn']} in")
                    details.append(f"Growth check ({item.get('date', '')}): {', '.join(parts) or 'logged'}")
        elif _strip_meta(old_gr) != _strip_meta(new_gr):
            edited_gr = []
            for item in new_gr:
                gk = str(item.get("id") or (item.get("date"), item.get("weightLbs"), item.get("heightIn")))
                if gk in old_gr_map and _strip_meta(old_gr_map[gk]) != _strip_meta(item):
                    parts = []
                    if item.get("weightLbs") not in (None, ""):
                        parts.append(f"{item['weightLbs']} lbs")
                    if item.get("heightIn") not in (None, ""):
                        parts.append(f"{item['heightIn']} in")
                    edited_gr.append(f"Updated growth check ({item.get('date', '')}): {', '.join(parts) or 'updated'}")
            if edited_gr:
                details.extend(edited_gr)
            else:
                details.append("Updated growth & health log")
        if old_data.get("windowLabel") != new_data.get("windowLabel"):
            details.append(f"Window: {_trunc(new_data.get('windowLabel'))}")

        summary = details[0] if len(details) == 1 else f"Updated {dep_name} ({len(details) or 1} change{'s' if len(details) != 1 else ''})"
        return summary, details

    if area == "meals":
        old_g = [g for g in (old_data.get("groceryList") or []) if isinstance(g, dict)]
        new_g = [g for g in (new_data.get("groceryList") or []) if isinstance(g, dict)]
        old_g_map = {str(g.get("id") or g.get("item") or i): g for i, g in enumerate(old_g)}
        new_g_map = {str(g.get("id") or g.get("item") or i): g for i, g in enumerate(new_g)}

        added_g = [g.get("item") for k, g in new_g_map.items() if k not in old_g_map and g.get("item")]
        removed_g = [g.get("item") for k, g in old_g_map.items() if k not in new_g_map and g.get("item")]
        checked_g = [
            g.get("item")
            for k, g in new_g_map.items()
            if k in old_g_map and bool(g.get("checked")) and not bool(old_g_map[k].get("checked"))
        ]
        unchecked_g = [
            g.get("item")
            for k, g in new_g_map.items()
            if k in old_g_map and not bool(g.get("checked")) and bool(old_g_map[k].get("checked"))
        ]
        if added_g:
            details.append(f"Added to groceries: {', '.join(_trunc(x, 30) for x in added_g[:4])}")
        if checked_g:
            details.append(f"Checked off {len(checked_g)} grocery item{'s' if len(checked_g) != 1 else ''}")
        if unchecked_g:
            details.append(f"Re-opened {len(unchecked_g)} grocery item{'s' if len(unchecked_g) != 1 else ''}")
        if removed_g:
            details.append(f"Removed {len(removed_g)} grocery item{'s' if len(removed_g) != 1 else ''}")

        old_days = {d.get("day"): d for d in (old_data.get("days") or []) if isinstance(d, dict)}
        new_days = {d.get("day"): d for d in (new_data.get("days") or []) if isinstance(d, dict)}
        changed_days = [day for day, dval in new_days.items() if _strip_meta(old_days.get(day)) != _strip_meta(dval)]
        if changed_days:
            details.append(f"Updated meal plan: {', '.join(str(d) for d in changed_days[:4])}")

        if _strip_meta(old_data.get("recipes")) != _strip_meta(new_data.get("recipes")):
            details.append("Updated batch recipes")

        summary = details[0] if len(details) == 1 else f"Updated weekly meals & groceries ({len(details) or 1} changes)"
        return summary, details

    if area == "sync":
        old_ag = {a.get("id"): a for a in (old_data.get("nextAgenda") or []) if isinstance(a, dict)}
        new_ag = {a.get("id"): a for a in (new_data.get("nextAgenda") or []) if isinstance(a, dict)}
        for aid, item in new_ag.items():
            if aid not in old_ag:
                details.append(f"Added agenda item: {_trunc(item.get('text'))}")
            elif bool(item.get("done")) != bool(old_ag[aid].get("done")):
                verb = "Completed" if item.get("done") else "Reopened"
                details.append(f"{verb} agenda item: {_trunc(item.get('text'))}")
            elif item.get("text") != old_ag[aid].get("text"):
                details.append(f"Edited agenda item: {_trunc(item.get('text'))}")
        for aid, item in old_ag.items():
            if aid not in new_ag:
                details.append(f"Removed agenda item: {_trunc(item.get('text'))}")

        old_agr = {a.get("id"): a for a in (old_data.get("activeAgreements") or []) if isinstance(a, dict)}
        new_agr = {a.get("id"): a for a in (new_data.get("activeAgreements") or []) if isinstance(a, dict)}
        for aid, item in new_agr.items():
            if aid not in old_agr:
                details.append(f"Added agreement: {_trunc(item.get('title'))}")
            elif _strip_meta(item) != _strip_meta(old_agr[aid]):
                details.append(f"Updated agreement: {_trunc(item.get('title'))}")
        for aid, item in old_agr.items():
            if aid not in new_agr:
                details.append(f"Removed agreement: {_trunc(item.get('title'))}")

        if old_data.get("cadence") != new_data.get("cadence"):
            details.append("Updated sync cadence")

        summary = details[0] if len(details) == 1 else f"Updated Weekly Sync ({len(details) or 1} changes)"
        return summary, details

    if area == "conflicts":
        members = hh.get("members") or []
        p_a = (members[0].get("displayName") if len(members) > 0 else "Partner A")
        p_b = (members[1].get("displayName") if len(members) > 1 else "Partner B")
        field_labels = {
            "title": "title",
            "status": "status",
            "priority": "priority",
            "partnerAPerspective": f"{p_a} perspective",
            "partnerBPerspective": f"{p_b} perspective",
            "translation": "translation",
            "sharedGround": "shared ground",
            "currentPlan": "current plan",
            "openQuestions": "open questions",
        }
        old_c = {c.get("id"): c for c in (old_data.get("conflicts") or []) if isinstance(c, dict)}
        new_c = {c.get("id"): c for c in (new_data.get("conflicts") or []) if isinstance(c, dict)}
        for cid, item in new_c.items():
            if cid not in old_c:
                details.append(f"Added conflict: {_trunc(item.get('title'))}")
            else:
                changed_fields = [
                    lbl for fk, lbl in field_labels.items() if item.get(fk) != old_c[cid].get(fk)
                ]
                if changed_fields:
                    details.append(f"Updated '{_trunc(item.get('title'), 42)}' ({', '.join(changed_fields[:3])})")
        for cid, item in old_c.items():
            if cid not in new_c:
                details.append(f"Removed conflict: {_trunc(item.get('title'))}")

        summary = details[0] if len(details) == 1 else f"Updated Conflicts log ({len(details) or 1} changes)"
        return summary, details

    if area == "priorities":
        old_g = {str(g.get("id")): g for g in (old_data.get("goals") or []) if isinstance(g, dict) and g.get("id")}
        new_g = {str(g.get("id")): g for g in (new_data.get("goals") or []) if isinstance(g, dict) and g.get("id")}
        for gid, item in new_g.items():
            title = _trunc(item.get("title"), 55)
            if gid not in old_g:
                details.append(f"Added priority ({item.get('bucket', 'parked')}): {title}")
            else:
                og = old_g[gid]
                if og.get("bucket") != item.get("bucket"):
                    details.append(f"Moved '{title}': {og.get('bucket', '—')} → {item.get('bucket', '—')}")
                elif _strip_meta(og) != _strip_meta(item):
                    details.append(f"Updated priority: {title}")
        for gid, item in old_g.items():
            if gid not in new_g:
                details.append(f"Removed priority: {_trunc(item.get('title'), 55)}")
        if old_data.get("maxActive") != new_data.get("maxActive"):
            details.append(f"Active WIP cap: {old_data.get('maxActive', 3)} → {new_data.get('maxActive', 3)}")
        if old_data.get("currentContext") != new_data.get("currentContext"):
            details.append("Updated realistic context note")
        summary = details[0] if len(details) == 1 else f"Updated Priority Goals ({len(details) or 1} changes)"
        return summary, details

    if area == "finances":
        if _strip_meta(old_data.get("overview")) != _strip_meta(new_data.get("overview")):
            details.append("Updated monthly income/expenses/savings overview")
        if _strip_meta(old_data.get("buckets")) != _strip_meta(new_data.get("buckets")):
            details.append("Updated monthly budget buckets")
        if _strip_meta(old_data.get("goals")) != _strip_meta(new_data.get("goals")):
            details.append("Updated financial health checkpoints")
        old_s = old_data.get("snapshots") or []
        new_s = new_data.get("snapshots") or []
        if len(new_s) > len(old_s):
            details.append(f"Logged monthly financial snapshot ({new_s[0].get('date', today_local())})")
        elif _strip_meta(old_s) != _strip_meta(new_s):
            details.append("Updated financial snapshot history")
        summary = details[0] if len(details) == 1 else f"Updated Financial Health ({len(details) or 1} changes)"
        return summary, details

    if area == "house":
        old_b = old_data.get("basics") if isinstance(old_data.get("basics"), dict) else {}
        new_b = new_data.get("basics") if isinstance(new_data.get("basics"), dict) else {}
        if old_b != new_b:
            details.append("Updated basic house facts")
        old_s = {str(x.get("id")): x for x in (old_data.get("systems") or []) if isinstance(x, dict) and x.get("id")}
        new_s = {str(x.get("id")): x for x in (new_data.get("systems") or []) if isinstance(x, dict) and x.get("id")}
        for sid, item in new_s.items():
            lbl = _trunc(item.get("label") or item.get("category") or "spec", 55)
            if sid not in old_s:
                details.append(f"Added house spec: {lbl}")
            elif _strip_meta(old_s[sid]) != _strip_meta(item):
                details.append(f"Updated house spec: {lbl}")
        for sid, item in old_s.items():
            if sid not in new_s:
                details.append(f"Removed house spec: {_trunc(item.get('label') or 'spec', 55)}")
        old_c = {str(x.get("id")): x for x in (old_data.get("contacts") or []) if isinstance(x, dict) and x.get("id")}
        new_c = {str(x.get("id")): x for x in (new_data.get("contacts") or []) if isinstance(x, dict) and x.get("id")}
        for cid, item in new_c.items():
            lbl = _trunc(item.get("name") or item.get("category") or "contact", 55)
            if cid not in old_c:
                details.append(f"Added house contact: {lbl}")
            elif _strip_meta(old_c[cid]) != _strip_meta(item):
                details.append(f"Updated house contact: {lbl}")
        for cid, item in old_c.items():
            if cid not in new_c:
                details.append(f"Removed house contact: {_trunc(item.get('name') or 'contact', 55)}")
        if str(old_data.get("notes") or "") != str(new_data.get("notes") or ""):
            details.append("Updated house notes")
        summary = details[0] if len(details) == 1 else f"Updated Household ({len(details) or 1} changes)"
        return summary, details

    if area == "contacts":
        old_c = {str(x.get("id")): x for x in (old_data.get("contacts") or []) if isinstance(x, dict) and x.get("id")}
        new_c = {str(x.get("id")): x for x in (new_data.get("contacts") or []) if isinstance(x, dict) and x.get("id")}
        for cid, item in new_c.items():
            lbl = _trunc(item.get("name") or item.get("company") or "contact", 55)
            if cid not in old_c:
                details.append(f"Added contact: {lbl}")
            elif _strip_meta(old_c[cid]) != _strip_meta(item):
                old_notes = len(old_c[cid].get("noteLog") or [])
                new_notes = len(item.get("noteLog") or [])
                if new_notes > old_notes:
                    details.append(f"Added note on contact: {lbl}")
                elif old_c[cid].get("photo") != item.get("photo") and {
                    k: v for k, v in _strip_meta(old_c[cid]).items() if k != "photo"
                } == {
                    k: v for k, v in _strip_meta(item).items() if k != "photo"
                }:
                    details.append(f"Updated photo on contact: {lbl}")
                else:
                    details.append(f"Updated contact: {lbl}")
        for cid, item in old_c.items():
            if cid not in new_c:
                details.append(f"Removed contact: {_trunc(item.get('name') or 'contact', 55)}")
        summary = details[0] if len(details) == 1 else f"Updated Contacts ({len(details) or 1} changes)"
        return summary, details

    if area == "family-tree":
        old_p = {str(x.get("id")): x for x in (old_data.get("people") or []) if isinstance(x, dict) and x.get("id")}
        new_p = {str(x.get("id")): x for x in (new_data.get("people") or []) if isinstance(x, dict) and x.get("id")}
        for pid, item in new_p.items():
            lbl = _trunc(item.get("name") or "person", 55)
            if pid not in old_p:
                details.append(f"Added to family tree: {lbl}")
            elif _strip_meta(old_p[pid]) != _strip_meta(item):
                if old_p[pid].get("photo") != item.get("photo") and {
                    k: v for k, v in _strip_meta(old_p[pid]).items() if k != "photo"
                } == {
                    k: v for k, v in _strip_meta(item).items() if k != "photo"
                }:
                    details.append(f"Updated photo on family tree member: {lbl}")
                else:
                    details.append(f"Updated family tree member: {lbl}")
        for pid, item in old_p.items():
            if pid not in new_p:
                details.append(f"Removed from family tree: {_trunc(item.get('name') or 'person', 55)}")
        summary = details[0] if len(details) == 1 else f"Updated Family Tree ({len(details) or 1} changes)"
        return summary, details

    if area == "media":
        old_m = {str(x.get("id")): x for x in (old_data.get("items") or []) if isinstance(x, dict) and x.get("id")}
        new_m = {str(x.get("id")): x for x in (new_data.get("items") or []) if isinstance(x, dict) and x.get("id")}
        for mid, item in new_m.items():
            lbl = _trunc(item.get("title") or "item", 55)
            mtype = str(item.get("mediaType") or "Media")
            if mid not in old_m:
                details.append(f"Added {mtype}: {lbl}")
            elif _strip_meta(old_m[mid]) != _strip_meta(item):
                if old_m[mid].get("status") != item.get("status"):
                    details.append(f"{lbl} → {item.get('status') or 'Updated'}")
                elif old_m[mid].get("rating") != item.get("rating") and item.get("rating"):
                    details.append(f"Rated {lbl}: {item.get('rating')}/5")
                else:
                    details.append(f"Updated {mtype}: {lbl}")
        for mid, item in old_m.items():
            if mid not in new_m:
                details.append(f"Removed media: {_trunc(item.get('title') or 'item', 55)}")
        summary = details[0] if len(details) == 1 else f"Updated Media & Books ({len(details) or 1} changes)"
        return summary, details

    if area == "maintenance":
        old_t = {str(t.get("id")): t for t in (old_data.get("tasks") or []) if isinstance(t, dict) and t.get("id")}
        new_t = {str(t.get("id")): t for t in (new_data.get("tasks") or []) if isinstance(t, dict) and t.get("id")}
        for tid, item in new_t.items():
            title = _trunc(item.get("title"), 55)
            if tid not in old_t:
                details.append(f"Added maintenance task: {title}")
            else:
                ot = old_t[tid]
                if item.get("lastCompleted") and item.get("lastCompleted") != ot.get("lastCompleted"):
                    details.append(f"Completed '{title}' ({item.get('lastCompleted')})")
                elif bool(item.get("paused")) != bool(ot.get("paused")):
                    verb = "Paused" if item.get("paused") else "Resumed"
                    details.append(f"{verb} maintenance task: {title}")
                elif _strip_meta(ot) != _strip_meta(item):
                    details.append(f"Updated maintenance task: {title}")
        for tid, item in old_t.items():
            if tid not in new_t:
                details.append(f"Removed maintenance task: {_trunc(item.get('title'), 55)}")
        summary = details[0] if len(details) == 1 else f"Updated Home Maintenance ({len(details) or 1} changes)"
        return summary, details

    if area == "storage":
        old_locs = {str(l.get("id")): l for l in (old_data.get("locations") or []) if isinstance(l, dict) and l.get("id")}
        new_locs = {str(l.get("id")): l for l in (new_data.get("locations") or []) if isinstance(l, dict) and l.get("id")}
        loc_names = {lid: _trunc(loc.get("name") or "Location", 40) for lid, loc in new_locs.items()}
        for lid, loc in new_locs.items():
            lname = _trunc(loc.get("name"), 45)
            if lid not in old_locs:
                details.append(f"Added storage location: {lname}")
            elif _strip_meta(old_locs[lid]) != _strip_meta(loc):
                details.append(f"Updated storage location: {lname}")
        for lid, loc in old_locs.items():
            if lid not in new_locs:
                details.append(f"Removed storage location: {_trunc(loc.get('name'), 45)}")

        old_items = {str(it.get("id")): it for it in (old_data.get("items") or []) if isinstance(it, dict) and it.get("id")}
        new_items = {str(it.get("id")): it for it in (new_data.get("items") or []) if isinstance(it, dict) and it.get("id")}
        for iid, item in new_items.items():
            iname = _trunc(item.get("name"), 50)
            loc_label = loc_names.get(str(item.get("locationId") or ""), "")
            loc_suffix = f" ({loc_label})" if loc_label else ""
            if iid not in old_items:
                details.append(f"Added storage item: {iname}{loc_suffix}")
            elif _strip_meta(old_items[iid]) != _strip_meta(item):
                if str(old_items[iid].get("locationId") or "") != str(item.get("locationId") or "") and loc_label:
                    details.append(f"Moved storage item '{iname}' to {loc_label}")
                else:
                    details.append(f"Updated storage item: {iname}")
        for iid, item in old_items.items():
            if iid not in new_items:
                details.append(f"Removed storage item: {_trunc(item.get('name'), 50)}")
        summary = details[0] if len(details) == 1 else f"Updated Home Storage ({len(details) or 1} changes)"
        return summary, details

    if area == "pets":
        old_p = {str(p.get("id")): p for p in (old_data.get("pets") or []) if isinstance(p, dict) and p.get("id")}
        new_p = {str(p.get("id")): p for p in (new_data.get("pets") or []) if isinstance(p, dict) and p.get("id")}
        for pid_k, pet in new_p.items():
            pname = _trunc(pet.get("name") or "Pet", 45)
            if pid_k not in old_p:
                sp = str(pet.get("species") or "").strip()
                sp_s = f" ({sp})" if sp else ""
                details.append(f"Added pet: {pname}{sp_s}")
            else:
                op = old_p[pid_k]
                old_sched = {str(s.get("id")): s for s in (op.get("feedingSchedule") or []) if isinstance(s, dict) and s.get("id")}
                new_sched = {str(s.get("id")): s for s in (pet.get("feedingSchedule") or []) if isinstance(s, dict) and s.get("id")}
                sched_changes = []
                for sid, slot in new_sched.items():
                    slabel = _trunc(slot.get("label") or slot.get("time") or "Feeding", 30)
                    if sid not in old_sched:
                        sched_changes.append(f"Added {pname} feeding: {slabel}")
                    elif _strip_meta(old_sched[sid]) != _strip_meta(slot):
                        if str(old_sched[sid].get("lastFedDate") or "") != str(slot.get("lastFedDate") or "") and slot.get("lastFedDate"):
                            sched_changes.append(f"Fed {pname} ({slabel})")
                        else:
                            sched_changes.append(f"Updated {pname} feeding: {slabel}")
                for sid, slot in old_sched.items():
                    if sid not in new_sched:
                        slabel = _trunc(slot.get("label") or slot.get("time") or "Feeding", 30)
                        sched_changes.append(f"Removed {pname} feeding: {slabel}")
                op_core = {k: v for k, v in _strip_meta(op).items() if k != "feedingSchedule"}
                np_core = {k: v for k, v in _strip_meta(pet).items() if k != "feedingSchedule"}
                if op_core != np_core:
                    details.append(f"Updated pet: {pname}")
                details.extend(sched_changes)
        for pid_k, pet in old_p.items():
            if pid_k not in new_p:
                details.append(f"Removed pet: {_trunc(pet.get('name') or 'Pet', 45)}")
        if not details and str(old_data.get("notes") or "") != str(new_data.get("notes") or ""):
            details.append("Updated pet notes")
        summary = details[0] if len(details) == 1 else f"Updated Pets ({len(details) or 1} changes)"
        return summary, details

    if area == "tech-notes":
        old_e = {str(e.get("id")): e for e in (old_data.get("entries") or []) if isinstance(e, dict) and e.get("id")}
        new_e = {str(e.get("id")): e for e in (new_data.get("entries") or []) if isinstance(e, dict) and e.get("id")}
        for eid, entry in new_e.items():
            etitle = _trunc(entry.get("title") or "Tech Note", 50)
            if eid not in old_e:
                cat = str(entry.get("category") or "").strip()
                cat_s = f" ({cat})" if cat else ""
                details.append(f"Added tech note: {etitle}{cat_s}")
            elif _strip_meta(old_e[eid]) != _strip_meta(entry):
                details.append(f"Updated tech note: {etitle}")
        for eid, entry in old_e.items():
            if eid not in new_e:
                details.append(f"Removed tech note: {_trunc(entry.get('title') or 'Tech Note', 50)}")
        if not details and str(old_data.get("notes") or "") != str(new_data.get("notes") or ""):
            details.append("Updated general tech notes")
        summary = details[0] if len(details) == 1 else f"Updated Tech Notes ({len(details) or 1} changes)"
        return summary, details

    if area == "references":
        if not old_data:
            old_data = default_references_data()
        old_cats = {str(c.get("id")): c for c in (old_data.get("categories") or []) if isinstance(c, dict) and c.get("id")}
        new_cats = {str(c.get("id")): c for c in (new_data.get("categories") or []) if isinstance(c, dict) and c.get("id")}
        cat_names = {cid: str(c.get("name") or cid).strip() for cid, c in new_cats.items()}
        for cid, cat in new_cats.items():
            cname = _trunc(cat.get("name") or cid, 45)
            if cid not in old_cats:
                details.append(f"Added reference category: {cname}")
            elif _strip_meta(old_cats[cid]) != _strip_meta(cat):
                if str(old_cats[cid].get("notes") or "") != str(cat.get("notes") or "") and str(old_cats[cid].get("name") or "") == str(cat.get("name") or ""):
                    details.append(f"Updated {cname} notes")
                else:
                    details.append(f"Updated reference category: {cname}")
        for cid, cat in old_cats.items():
            if cid not in new_cats:
                details.append(f"Removed reference category: {_trunc(cat.get('name') or cid, 45)}")

        old_items = {str(it.get("id")): it for it in (old_data.get("items") or []) if isinstance(it, dict) and it.get("id")}
        new_items = {str(it.get("id")): it for it in (new_data.get("items") or []) if isinstance(it, dict) and it.get("id")}
        for iid, item in new_items.items():
            ititle = _trunc(item.get("title") or item.get("body") or "Reference item", 50)
            cname = cat_names.get(str(item.get("categoryId") or ""), str(item.get("categoryId") or ""))
            cat_s = f" ({cname})" if cname else ""
            if iid not in old_items:
                details.append(f"Added reference: {ititle}{cat_s}")
            elif _strip_meta(old_items[iid]) != _strip_meta(item):
                details.append(f"Updated reference: {ititle}{cat_s}")
        for iid, item in old_items.items():
            if iid not in new_items:
                details.append(f"Removed reference: {_trunc(item.get('title') or item.get('body') or 'Reference item', 50)}")
        summary = details[0] if len(details) == 1 else f"Updated References ({len(details) or 1} changes)"
        return summary, details

    if area == "vehicles":
        def _veh_label(v: dict) -> str:
            nick = str(v.get("nickname") or "").strip()
            ymm = " ".join(str(v.get(k) or "").strip() for k in ("year", "make", "model") if str(v.get(k) or "").strip())
            return _trunc(nick or ymm or "Vehicle", 50)

        old_v = {str(v.get("id")): v for v in (old_data.get("vehicles") or []) if isinstance(v, dict) and v.get("id")}
        new_v = {str(v.get("id")): v for v in (new_data.get("vehicles") or []) if isinstance(v, dict) and v.get("id")}
        for vid, item in new_v.items():
            label = _veh_label(item)
            if vid not in old_v:
                details.append(f"Added vehicle: {label}")
            else:
                ov = old_v[vid]
                old_logs = {str(e.get("id")): e for e in (ov.get("maintenanceLog") or []) if isinstance(e, dict) and e.get("id")}
                new_logs = {str(e.get("id")): e for e in (item.get("maintenanceLog") or []) if isinstance(e, dict) and e.get("id")}
                log_changed = False
                for lid, le in new_logs.items():
                    svc = _trunc(le.get("service") or "service", 45)
                    if lid not in old_logs:
                        details.append(f"{label}: logged {svc} ({le.get('date') or 'no date'})")
                        log_changed = True
                    elif _strip_meta(old_logs[lid]) != _strip_meta(le):
                        details.append(f"{label}: updated log '{svc}'")
                        log_changed = True
                for lid, le in old_logs.items():
                    if lid not in new_logs:
                        details.append(f"{label}: removed log '{_trunc(le.get('service') or 'service', 45)}'")
                        log_changed = True
                ov_no_logs = {k: v for k, v in _strip_meta(ov).items() if k != "maintenanceLog"}
                nv_no_logs = {k: v for k, v in _strip_meta(item).items() if k != "maintenanceLog"}
                if ov_no_logs != nv_no_logs:
                    if str(ov.get("odometer") or "") != str(item.get("odometer") or "") and not log_changed and len(
                        [k for k in nv_no_logs if nv_no_logs.get(k) != ov_no_logs.get(k) and k != "odometerDate"]
                    ) == 1:
                        details.append(f"{label}: updated odometer to {item.get('odometer')}")
                    else:
                        details.append(f"Updated vehicle info: {label}")
        for vid, item in old_v.items():
            if vid not in new_v:
                details.append(f"Removed vehicle: {_veh_label(item)}")
        summary = details[0] if len(details) == 1 else f"Updated Vehicles ({len(details) or 1} changes)"
        return summary, details

    if area == "shopping":
        old_items = {str(it.get("id")): it for it in (old_data.get("items") or []) if isinstance(it, dict) and it.get("id")}
        new_items = {str(it.get("id")): it for it in (new_data.get("items") or []) if isinstance(it, dict) and it.get("id")}
        for iid, item in new_items.items():
            name = _trunc(item.get("name"), 50)
            store = str(item.get("store") or "").strip()
            store_s = f" ({store})" if store else ""
            if iid not in old_items:
                details.append(f"Added to shopping list: {name}{store_s}")
            else:
                oi = old_items[iid]
                if bool(item.get("checked")) != bool(oi.get("checked")):
                    verb = "Checked off" if item.get("checked") else "Unchecked"
                    details.append(f"{verb} shopping item: {name}{store_s}")
                elif _strip_meta(oi) != _strip_meta(item):
                    details.append(f"Updated shopping item: {name}{store_s}")
        for iid, item in old_items.items():
            if iid not in new_items:
                details.append(f"Removed shopping item: {_trunc(item.get('name'), 50)}")
        old_defs = {str(d.get("id")): d for d in (old_data.get("defaults") or []) if isinstance(d, dict) and d.get("id")}
        new_defs = {str(d.get("id")): d for d in (new_data.get("defaults") or []) if isinstance(d, dict) and d.get("id")}
        for did, d in new_defs.items():
            if did not in old_defs:
                store = str(d.get("store") or "").strip()
                details.append(f"Added quick-add staple: {_trunc(d.get('name'), 45)}" + (f" ({store})" if store else ""))
        for did, d in old_defs.items():
            if did not in new_defs:
                details.append(f"Removed quick-add staple: {_trunc(d.get('name'), 45)}")
        summary = details[0] if len(details) == 1 else f"Updated Shopping List ({len(details) or 1} changes)"
        return summary, details

    if area == "food-reviews":
        old_revs = {str(r.get("id")): r for r in (old_data.get("reviews") or []) if isinstance(r, dict) and r.get("id")}
        new_revs = {str(r.get("id")): r for r in (new_data.get("reviews") or []) if isinstance(r, dict) and r.get("id")}
        for rid, rev in new_revs.items():
            meal = _trunc(rev.get("meal"), 45)
            src = _trunc(rev.get("sourceName"), 35)
            rating = rev.get("rating")
            rating_s = f" ({rating}/5)" if rating not in (None, "") else ""
            src_s = f" @ {src}" if src else ""
            if rid not in old_revs:
                details.append(f"Logged food review: {meal}{src_s}{rating_s}")
            elif _strip_meta(old_revs[rid]) != _strip_meta(rev):
                details.append(f"Updated food review: {meal}{src_s}{rating_s}")
        for rid, rev in old_revs.items():
            if rid not in new_revs:
                details.append(f"Removed food review: {_trunc(rev.get('meal'), 45)}")
        summary = details[0] if len(details) == 1 else f"Updated Food Reviews ({len(details) or 1} changes)"
        return summary, details

    if area == "diary":
        # Never quote diary titles or body text in activity/history so AI briefs cannot read diary content without consent.
        old_e = {str(e.get("id")): e for e in (old_data.get("entries") or []) if isinstance(e, dict) and e.get("id")}
        new_e = {str(e.get("id")): e for e in (new_data.get("entries") or []) if isinstance(e, dict) and e.get("id")}
        for eid, item in new_e.items():
            d = str(item.get("date") or "").strip()
            d_label = f" ({d})" if d else ""
            if eid not in old_e:
                details.append(f"Added a Family Diary entry{d_label}")
            elif _strip_meta(old_e[eid]) != _strip_meta(item):
                details.append(f"Updated a Family Diary entry{d_label}")
        for eid, item in old_e.items():
            if eid not in new_e:
                d = str(item.get("date") or "").strip()
                d_label = f" ({d})" if d else ""
                details.append(f"Removed a Family Diary entry{d_label}")
        summary = details[0] if len(details) == 1 else f"Updated Family Diary ({len(details) or 1} changes)"
        return summary, details

    if area == "exercises":
        if not old_data:
            old_data = default_exercises_data()
        old_r = {str(r.get("id")): r for r in (old_data.get("routines") or []) if isinstance(r, dict) and r.get("id")}
        new_r = {str(r.get("id")): r for r in (new_data.get("routines") or []) if isinstance(r, dict) and r.get("id")}
        for rid, r in new_r.items():
            rtitle = _trunc(r.get("title") or "Routine", 50)
            cat = str(r.get("category") or "").strip()
            cat_s = f" ({cat})" if cat else ""
            if rid not in old_r:
                details.append(f"Added exercise routine: {rtitle}{cat_s}")
            elif _strip_meta(old_r[rid]) != _strip_meta(r):
                old_cnt = int(old_r[rid].get("doneCount") or 0)
                new_cnt = int(r.get("doneCount") or 0)
                if new_cnt == old_cnt + 1 and str(old_r[rid].get("body") or "") == str(r.get("body") or "") and str(old_r[rid].get("title") or "") == str(r.get("title") or ""):
                    pass
                else:
                    details.append(f"Updated exercise routine: {rtitle}{cat_s}")
        for rid, r in old_r.items():
            if rid not in new_r:
                details.append(f"Removed exercise routine: {_trunc(r.get('title') or 'Routine', 50)}")
        old_l = {str(l.get("id")): l for l in (old_data.get("logs") or []) if isinstance(l, dict) and l.get("id")}
        new_l = {str(l.get("id")): l for l in (new_data.get("logs") or []) if isinstance(l, dict) and l.get("id")}
        for lid, log in new_l.items():
            ltitle = _trunc(log.get("routineTitle") or "Workout", 50)
            if lid not in old_l:
                dur = log.get("durationMin")
                dur_s = f" ({dur} min)" if dur else ""
                details.append(f"Logged workout: {ltitle}{dur_s}")
            elif _strip_meta(old_l[lid]) != _strip_meta(log):
                details.append(f"Updated workout log: {ltitle}")
        for lid, log in old_l.items():
            if lid not in new_l:
                details.append(f"Removed workout log: {_trunc(log.get('routineTitle') or 'Workout', 50)}")
        if not details and (old_data.get("equipment") or []) != (new_data.get("equipment") or []):
            details.append("Updated home gym equipment list")
        if not details and str(old_data.get("notes") or "") != str(new_data.get("notes") or ""):
            details.append("Updated general exercise notes")
        summary = details[0] if len(details) == 1 else f"Updated Exercises ({len(details) or 1} changes)"
        return summary, details

    if area == "mental-health":
        old_e = {str(e.get("id")): e for e in (old_data.get("entries") or []) if isinstance(e, dict) and e.get("id")}
        new_e = {str(e.get("id")): e for e in (new_data.get("entries") or []) if isinstance(e, dict) and e.get("id")}
        for eid, item in new_e.items():
            d = str(item.get("date") or "").strip()
            author = _trunc(item.get("authorName") or item.get("author") or "", 30)
            feelings = [str(f).strip() for f in (item.get("feelings") or []) if str(f or "").strip()]
            f_str = ", ".join(feelings[:3])
            meta_parts = [p for p in (author, f_str, d) if p]
            meta_s = f" ({' · '.join(meta_parts)})" if meta_parts else ""
            if eid not in old_e:
                details.append(f"Logged mental health note{meta_s}")
            elif _strip_meta(old_e[eid]) != _strip_meta(item):
                details.append(f"Updated mental health note{meta_s}")
        for eid, item in old_e.items():
            if eid not in new_e:
                d = str(item.get("date") or "").strip()
                d_label = f" ({d})" if d else ""
                details.append(f"Removed mental health note{d_label}")
        old_s = {str(s.get("id")): s for s in (old_data.get("spirals") or []) if isinstance(s, dict) and s.get("id")}
        new_s = {str(s.get("id")): s for s in (new_data.get("spirals") or []) if isinstance(s, dict) and s.get("id")}
        for sid, item in new_s.items():
            d = str(item.get("date") or "").strip()
            author = _trunc(item.get("authorName") or item.get("author") or "", 30)
            status = str(item.get("status") or "").strip()
            meta_parts = [p for p in (author, status, d) if p]
            meta_s = f" ({' · '.join(meta_parts)})" if meta_parts else ""
            if sid not in old_s:
                details.append(f"Logged thought spiral{meta_s}")
            elif _strip_meta(old_s[sid]) != _strip_meta(item):
                details.append(f"Updated thought spiral{meta_s}")
        for sid, item in old_s.items():
            if sid not in new_s:
                d = str(item.get("date") or "").strip()
                d_label = f" ({d})" if d else ""
                details.append(f"Removed thought spiral{d_label}")
        summary = details[0] if len(details) == 1 else f"Updated Mental Health ({len(details) or 1} changes)"
        return summary, details

    if area == "intimacy":
        # Never quote intimate notes, ratings, goals, or bedroom ideas in activity/history so AI briefs cannot read content without consent.
        if _strip_meta(old_data.get("goals") or {}) != _strip_meta(new_data.get("goals") or {}):
            details.append("Updated Intimacy regularity goals")
        old_e = {str(e.get("id")): e for e in (old_data.get("entries") or []) if isinstance(e, dict) and e.get("id")}
        new_e = {str(e.get("id")): e for e in (new_data.get("entries") or []) if isinstance(e, dict) and e.get("id")}
        for eid, item in new_e.items():
            d = str(item.get("date") or "").strip()
            d_label = f" ({d})" if d else ""
            if eid not in old_e:
                details.append(f"Logged an Intimacy entry{d_label}")
            elif _strip_meta(old_e[eid]) != _strip_meta(item):
                details.append(f"Updated an Intimacy entry{d_label}")
        for eid, item in old_e.items():
            if eid not in new_e:
                d = str(item.get("date") or "").strip()
                d_label = f" ({d})" if d else ""
                details.append(f"Removed an Intimacy entry{d_label}")
        old_i = {str(i.get("id")): i for i in (old_data.get("ideas") or []) if isinstance(i, dict) and i.get("id")}
        new_i = {str(i.get("id")): i for i in (new_data.get("ideas") or []) if isinstance(i, dict) and i.get("id")}
        for iid, item in new_i.items():
            if iid not in old_i:
                details.append("Added an Intimacy idea")
            elif _strip_meta(old_i[iid]) != _strip_meta(item):
                details.append("Updated an Intimacy idea")
        for iid in old_i:
            if iid not in new_i:
                details.append("Removed an Intimacy idea")
        summary = details[0] if len(details) == 1 else f"Updated Intimacy ({len(details) or 1} changes)"
        return summary, details

    return f"Updated {area}", []


def build_priorities_audit_entries(actor: str, old_data: dict, new_data: dict) -> list[dict]:
    if _strip_meta(old_data) == _strip_meta(new_data):
        return []
    ts = now_iso_ms()
    out: list[dict] = []
    old_g = {str(g.get("id")): g for g in (old_data.get("goals") or []) if isinstance(g, dict) and g.get("id")}
    new_g = {str(g.get("id")): g for g in (new_data.get("goals") or []) if isinstance(g, dict) and g.get("id")}

    for gid, item in new_g.items():
        title = str(item.get("title") or "Untitled Priority")
        bucket = str(item.get("bucket") or "parked")
        if gid not in old_g:
            out.append({
                "timestamp": ts,
                "scope": "shared",
                "area": "priorities",
                "category": f"Priority ({bucket.title()})",
                "subjectId": gid,
                "subjectTitle": title,
                "actor": actor,
                "source": "web",
                "summary": f"Added shared priority ({bucket}): {_trunc(title, 72)}",
                "details": [d for d in [item.get("why"), item.get("nextAction")] if d],
            })
        elif _strip_meta(old_g[gid]) != _strip_meta(item):
            og = old_g[gid]
            changes = []
            if og.get("bucket") != bucket:
                changes.append(f"Bucket: {og.get('bucket', '—')} → {bucket}")
            if og.get("nextAction") != item.get("nextAction") and item.get("nextAction"):
                changes.append(f"Next action: {_trunc(item.get('nextAction'), 80)}")
            if og.get("outcomeNote") != item.get("outcomeNote") and item.get("outcomeNote"):
                changes.append(f"Outcome: {_trunc(item.get('outcomeNote'), 90)}")
            is_arch = bucket == "archived" and og.get("bucket") != "archived"
            rec = {
                "timestamp": ts,
                "scope": "shared",
                "area": "priorities",
                "category": "Snapshot" if is_arch else f"Priority ({bucket.title()})",
                "subjectId": gid,
                "subjectTitle": title,
                "actor": actor,
                "source": "snapshot" if is_arch else "web",
                "summary": f"Archived completed priority: {_trunc(title, 70)}" if is_arch else (changes[0] if changes else f"Updated priority: {_trunc(title, 70)}"),
                "details": changes,
            }
            if is_arch:
                rec["snapshot"] = item
            out.append(rec)

    for gid, og in old_g.items():
        if gid not in new_g:
            title = str(og.get("title") or "Priority")
            out.append({
                "timestamp": ts,
                "scope": "shared",
                "area": "priorities",
                "category": "Priority",
                "subjectId": gid,
                "subjectTitle": title,
                "actor": actor,
                "source": "web",
                "summary": f"Removed shared priority: {_trunc(title, 72)}",
                "details": [],
            })

    if not out and (old_data.get("maxActive") != new_data.get("maxActive") or old_data.get("currentContext") != new_data.get("currentContext")):
        out.append({
            "timestamp": ts,
            "scope": "shared",
            "area": "priorities",
            "category": "Capacity Budget",
            "subjectId": "shared-priorities-budget",
            "subjectTitle": "Household Capacity Budget",
            "actor": actor,
            "source": "web",
            "summary": f"Updated capacity budget (max active: {new_data.get('maxActive', 3)})",
            "details": [str(new_data.get("currentContext") or "")] if new_data.get("currentContext") else [],
        })
    return out


def load_history_file(path: Path) -> dict:
    if not path.exists():
        return {"version": 1, "updatedAt": None, "entries": []}
    data = load_json(path, {})
    data.setdefault("version", 1)
    data.setdefault("entries", [])
    return data


def append_history_entries(path: Path, new_entries: list[dict]) -> list[dict]:
    if not new_entries:
        return []
    hist = load_history_file(path)
    ts = now_iso_ms()
    entries = hist.setdefault("entries", [])
    for item in reversed(new_entries):
        rec = {
            "id": item.get("id") or f"his-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}",
            "timestamp": item.get("timestamp") or ts,
            "scope": item.get("scope", "shared"),
            "area": item.get("area", "family"),
            "category": item.get("category", "General"),
            "subjectId": item.get("subjectId", ""),
            "subjectTitle": item.get("subjectTitle", ""),
            "actor": item.get("actor", "system"),
            "source": item.get("source", "web"),
            "summary": item.get("summary", ""),
            "details": [str(d) for d in (item.get("details") or [])[:12]],
        }
        if item.get("snapshot"):
            rec["snapshot"] = item["snapshot"]
        entries.insert(0, rec)
    del entries[2000:]
    hist["updatedAt"] = ts
    atomic_write_json(path, hist)
    return entries[: len(new_entries)]


def build_member_state_audit_entries(actor: str, old_state: dict, new_state: dict) -> list[dict]:
    if _strip_meta(old_state) == _strip_meta(new_state):
        return []
    ts = now_iso_ms()
    out: list[dict] = []

    old_goals = {str(g.get("id")): g for g in (old_state.get("goals") or []) if isinstance(g, dict) and g.get("id")}
    new_goals = {str(g.get("id")): g for g in (new_state.get("goals") or []) if isinstance(g, dict) and g.get("id")}

    for gid, g in new_goals.items():
        title = str(g.get("title") or "Untitled Goal")
        cat = str(g.get("lane") or g.get("tier") or "Goals")
        if gid not in old_goals:
            out.append({
                "timestamp": ts,
                "scope": "personal",
                "area": "goals",
                "category": cat,
                "subjectId": gid,
                "subjectTitle": title,
                "actor": actor,
                "source": "web",
                "summary": f"Created goal: {_trunc(title, 80)}",
                "details": [f"Tier: {g.get('tier', '—')} · Status: {g.get('status', 'Not Started')}"],
            })
            continue

        og = old_goals[gid]
        changes = []
        if og.get("status") != g.get("status"):
            changes.append(f"Status: {og.get('status', '—')} → {g.get('status', '—')}")
        if og.get("tier") != g.get("tier"):
            changes.append(f"Tier: {og.get('tier', '—')} → {g.get('tier', '—')}")
        if og.get("title") != g.get("title"):
            changes.append(f"Renamed: {_trunc(og.get('title'))} → {_trunc(title)}")
        if og.get("notes") != g.get("notes"):
            changes.append("Updated goal notes")
        if og.get("slot") != g.get("slot"):
            changes.append(f"Schedule slot: {g.get('slot') or 'cleared'}")

        old_tasks = {str(t.get("id") or t.get("text")): t for t in (og.get("tasks") or []) if isinstance(t, dict)}
        new_tasks = {str(t.get("id") or t.get("text")): t for t in (g.get("tasks") or []) if isinstance(t, dict)}
        for tid, t in new_tasks.items():
            if tid not in old_tasks:
                changes.append(f"Added task: {_trunc(t.get('text'))}")
            elif bool(t.get("done")) != bool(old_tasks[tid].get("done")):
                verb = "Completed task" if t.get("done") else "Reopened task"
                changes.append(f"{verb}: {_trunc(t.get('text'))}")
        for tid, t in old_tasks.items():
            if tid not in new_tasks:
                changes.append(f"Removed task: {_trunc(t.get('text'))}")

        if changes:
            headline = changes[0] if len(changes) == 1 else f"Updated '{_trunc(title, 48)}' ({len(changes)} changes)"
            out.append({
                "timestamp": ts,
                "scope": "personal",
                "area": "goals",
                "category": cat,
                "subjectId": gid,
                "subjectTitle": title,
                "actor": actor,
                "source": "web",
                "summary": headline,
                "details": changes[:10],
            })

    for gid, og in old_goals.items():
        if gid not in new_goals:
            title = str(og.get("title") or "Goal")
            out.append({
                "timestamp": ts,
                "scope": "personal",
                "area": "goals",
                "category": str(og.get("lane") or og.get("tier") or "Goals"),
                "subjectId": gid,
                "subjectTitle": title,
                "actor": actor,
                "source": "web",
                "summary": f"Removed goal: {_trunc(title, 80)}",
                "details": [f"Last status: {og.get('status', '—')}"],
            })

    old_up = {str(u.get("id")): u for u in (old_state.get("upcomingTasks") or []) if isinstance(u, dict) and u.get("id")}
    new_up = {str(u.get("id")): u for u in (new_state.get("upcomingTasks") or []) if isinstance(u, dict) and u.get("id")}
    for uid, u in new_up.items():
        cat = str(u.get("category") or "Milestones")
        txt = str(u.get("text") or "Milestone")
        if uid not in old_up:
            out.append({
                "timestamp": ts,
                "scope": "personal",
                "area": "goals",
                "category": cat,
                "subjectId": uid,
                "subjectTitle": _trunc(txt, 60),
                "actor": actor,
                "source": "web",
                "summary": f"Added milestone: {_trunc(txt, 80)}",
                "details": [f"Due: {u.get('due', 'Upcoming')}"],
            })
        elif bool(u.get("done")) != bool(old_up[uid].get("done")):
            verb = "Completed milestone" if u.get("done") else "Reopened milestone"
            out.append({
                "timestamp": ts,
                "scope": "personal",
                "area": "goals",
                "category": cat,
                "subjectId": uid,
                "subjectTitle": _trunc(txt, 60),
                "actor": actor,
                "source": "web",
                "summary": f"{verb}: {_trunc(txt, 80)}",
                "details": [f"Category: {cat}"],
            })

    old_m = old_state.get("metrics") or {}
    new_m = new_state.get("metrics") or {}
    if old_m.get("weightCurrent") != new_m.get("weightCurrent") and new_m.get("weightCurrent") is not None:
        out.append({
            "timestamp": ts,
            "scope": "personal",
            "area": "metrics",
            "category": "Weight",
            "subjectId": "metric-weight",
            "subjectTitle": "Weight Tracking",
            "actor": actor,
            "source": "web",
            "summary": f"Weight updated: {old_m.get('weightCurrent', '—')} → {new_m.get('weightCurrent')} lbs",
            "details": [],
        })

    return out


def build_child_audit_entries(hh: dict, actor: str, old_data: dict, new_data: dict) -> list[dict]:
    if _strip_meta(old_data) == _strip_meta(new_data):
        return []
    ts = now_iso_ms()
    dep_name = str(new_data.get("childName") or get_dependent(hh).get("displayName") or "Child")
    out: list[dict] = []

    old_log = [x for x in (old_data.get("wordAndMilestoneLog") or []) if isinstance(x, dict)]
    new_log = [x for x in (new_data.get("wordAndMilestoneLog") or []) if isinstance(x, dict)]
    old_keys = {(x.get("date"), x.get("type"), x.get("entry")) for x in old_log}
    for item in new_log:
        key = (item.get("date"), item.get("type"), item.get("entry"))
        if key not in old_keys:
            dev_type = str(item.get("type") or "Milestone")
            out.append({
                "timestamp": ts,
                "scope": "shared",
                "area": "child",
                "category": dev_type,
                "subjectId": f"child-{dev_type.lower().replace(' ', '-')}",
                "subjectTitle": f"{dep_name} — {dev_type}",
                "actor": actor,
                "source": "web",
                "summary": f"{dep_name} ({dev_type}): {_trunc(item.get('entry'), 90)}",
                "details": [f"Logged date: {item.get('date') or today_local()}"],
            })

    old_exp = {str(e.get("id") or e.get("expectation")): e for e in (old_data.get("monthlyExpectations") or []) if isinstance(e, dict)}
    new_exp = {str(e.get("id") or e.get("expectation")): e for e in (new_data.get("monthlyExpectations") or []) if isinstance(e, dict)}
    for eid, e in new_exp.items():
        dev_area = str(e.get("area") or "Expectations")
        if eid not in old_exp:
            out.append({
                "timestamp": ts,
                "scope": "shared",
                "area": "child",
                "category": dev_area,
                "subjectId": f"child-{dev_area.lower().replace(' ', '-')}",
                "subjectTitle": f"{dep_name} — {dev_area}",
                "actor": actor,
                "source": "web",
                "summary": f"Added {dev_area} expectation: {_trunc(e.get('expectation'), 80)}",
                "details": [f"Status: {e.get('status', 'Active')}"],
            })
        elif _strip_meta(e) != _strip_meta(old_exp[eid]):
            changes = []
            if old_exp[eid].get("status") != e.get("status"):
                changes.append(f"Status: {old_exp[eid].get('status', '—')} → {e.get('status', '—')}")
            if old_exp[eid].get("expectation") != e.get("expectation"):
                changes.append(f"Updated expectation: {_trunc(e.get('expectation'), 90)}")
            out.append({
                "timestamp": ts,
                "scope": "shared",
                "area": "child",
                "category": dev_area,
                "subjectId": f"child-{dev_area.lower().replace(' ', '-')}",
                "subjectTitle": f"{dep_name} — {dev_area}",
                "actor": actor,
                "source": "web",
                "summary": changes[0] if changes else f"Updated {dev_area} expectation",
                "details": changes,
            })

    if _strip_meta(old_data.get("carePlans")) != _strip_meta(new_data.get("carePlans")):
        old_cp = old_data.get("carePlans") if isinstance(old_data.get("carePlans"), dict) else {}
        new_cp = new_data.get("carePlans") if isinstance(new_data.get("carePlans"), dict) else {}
        cp_details = []
        changed_labels = []
        for k, lbl in (
            ("food", "Food"),
            ("bath", "Bath"),
            ("diaperChanges", "Diaper Changes"),
            ("sleep", "Sleep"),
        ):
            if str(old_cp.get(k) or "").strip() != str(new_cp.get(k) or "").strip():
                changed_labels.append(lbl)
                cp_details.append(f"{lbl}: {_trunc(new_cp.get(k) or '(cleared)', 120)}")
        out.append({
            "timestamp": ts,
            "scope": "shared",
            "area": "child",
            "category": "Care Plans",
            "subjectId": "child-care-plans",
            "subjectTitle": f"{dep_name} — Current Care Plans",
            "actor": actor,
            "source": "web",
            "summary": f"Updated {dep_name} care plans ({', '.join(changed_labels)})" if changed_labels else f"Updated {dep_name} care plans",
            "details": cp_details,
        })

    if _strip_meta(old_data.get("dailyRhythm")) != _strip_meta(new_data.get("dailyRhythm")):
        out.append({
            "timestamp": ts,
            "scope": "shared",
            "area": "child",
            "category": "Daily Rhythm",
            "subjectId": "child-daily-rhythm",
            "subjectTitle": f"{dep_name} — Daily Rhythm",
            "actor": actor,
            "source": "web",
            "summary": f"Updated {dep_name} daily rhythm ({len(new_data.get('dailyRhythm') or [])} blocks)",
            "details": [f"{r.get('time', '')} — {r.get('block', '')}" for r in (new_data.get("dailyRhythm") or [])[:8] if isinstance(r, dict)],
        })

    if _strip_meta(old_data.get("games")) != _strip_meta(new_data.get("games")):
        out.append({
            "timestamp": ts,
            "scope": "shared",
            "area": "child",
            "category": "Play & Games",
            "subjectId": "child-play-games",
            "subjectTitle": f"{dep_name} — Play & Games",
            "actor": actor,
            "source": "web",
            "summary": f"Updated {dep_name} play & learning games",
            "details": [f"{g.get('name', '')}: {_trunc(g.get('goal'), 70)}" for g in (new_data.get("games") or [])[:6] if isinstance(g, dict)],
        })

    if _strip_meta(old_data.get("caregiverNotes")) != _strip_meta(new_data.get("caregiverNotes")):
        out.append({
            "timestamp": ts,
            "scope": "shared",
            "area": "child",
            "category": "Caregiver Notes",
            "subjectId": "child-caregiver-notes",
            "subjectTitle": f"{dep_name} — Caregiver Notes",
            "actor": actor,
            "source": "web",
            "summary": f"Updated {dep_name} caregiver notes",
            "details": [str(n) for n in (new_data.get("caregiverNotes") or [])[:6]],
        })

    if old_data.get("windowLabel") != new_data.get("windowLabel") or old_data.get("currentAgeMonths") != new_data.get("currentAgeMonths"):
        out.append({
            "timestamp": ts,
            "scope": "shared",
            "area": "child",
            "category": "Development Window",
            "subjectId": "child-window",
            "subjectTitle": f"{dep_name} — Development Window",
            "actor": actor,
            "source": "web",
            "summary": f"Updated development window: {new_data.get('windowLabel') or ''} ({new_data.get('currentAgeMonths', '—')} mo)",
            "details": [],
        })

    old_gr = [g for g in (old_data.get("growthLog") or []) if isinstance(g, dict)]
    new_gr = [g for g in (new_data.get("growthLog") or []) if isinstance(g, dict)]
    old_gr_map = {str(g.get("id") or (g.get("date"), g.get("weightLbs"), g.get("heightIn"))): g for g in old_gr}
    for item in new_gr:
        gk = str(item.get("id") or (item.get("date"), item.get("weightLbs"), item.get("heightIn")))
        is_new = gk not in old_gr_map
        is_edited = (not is_new) and (_strip_meta(old_gr_map[gk]) != _strip_meta(item))
        if is_new or is_edited:
            parts = []
            if item.get("weightLbs") not in (None, ""):
                parts.append(f"Weight: {item['weightLbs']} lbs")
            if item.get("heightIn") not in (None, ""):
                parts.append(f"Height: {item['heightIn']} in")
            if item.get("headCircumferenceIn") not in (None, ""):
                parts.append(f"Head: {item['headCircumferenceIn']} in")
            if item.get("ageMonths") not in (None, ""):
                parts.append(f"Age: {item['ageMonths']} mo")
            det = [f"Date: {item.get('date') or today_local()}"]
            if item.get("notes"):
                det.append(f"Notes: {_trunc(item.get('notes'), 110)}")
            verb = "growth check" if is_new else "updated growth check"
            out.append({
                "timestamp": ts,
                "scope": "shared",
                "area": "child",
                "category": "Growth & Health",
                "subjectId": "child-growth-health",
                "subjectTitle": f"{dep_name} — Growth & Health",
                "actor": actor,
                "source": "web",
                "summary": f"{dep_name} {verb}: {', '.join(parts) or ('Logged' if is_new else 'Updated')}",
                "details": det,
            })

    return out


def collect_baseline_history(hh: dict, user: str, member: dict | None, existing_fingerprints: set[str]) -> list[dict]:
    """Derives dated historical entries already stored in current JSON files so history is useful on Day 1."""
    items: list[dict] = []
    dep = get_dependent(hh)
    child_data = load_json(get_child_file(hh), {})
    child_name = str(child_data.get("childName") or dep.get("displayName") or "Child")

    for idx, m in enumerate(child_data.get("wordAndMilestoneLog") or []):
        if not isinstance(m, dict) or not m.get("entry"):
            continue
        d = str(m.get("date") or today_local())
        dev_type = str(m.get("type") or "Milestone")
        summary = f"{child_name} ({dev_type}): {m.get('entry')}"
        fp = f"child|{dev_type}|{summary}"
        if fp in existing_fingerprints:
            continue
        items.append({
            "id": f"base-child-{idx}-{d}",
            "timestamp": d if "T" in d else f"{d}T12:00:00",
            "scope": "shared",
            "area": "child",
            "category": dev_type,
            "subjectId": f"child-{dev_type.lower().replace(' ', '-')}",
            "subjectTitle": f"{child_name} — {dev_type}",
            "actor": "family",
            "source": "record",
            "summary": summary,
            "details": [f"Recorded in child milestone log ({d})"],
        })

    for idx, g in enumerate(child_data.get("growthLog") or []):
        if not isinstance(g, dict):
            continue
        d = str(g.get("date") or today_local())
        parts = []
        if g.get("weightLbs") not in (None, ""):
            parts.append(f"Weight: {g['weightLbs']} lbs")
        if g.get("heightIn") not in (None, ""):
            parts.append(f"Height: {g['heightIn']} in")
        if g.get("headCircumferenceIn") not in (None, ""):
            parts.append(f"Head: {g['headCircumferenceIn']} in")
        if g.get("ageMonths") not in (None, ""):
            parts.append(f"Age: {g['ageMonths']} mo")
        summary = f"{child_name} growth check: {', '.join(parts) or 'Logged'}"
        fp = f"child|Growth & Health|{summary}"
        if fp in existing_fingerprints:
            continue
        items.append({
            "id": f"base-growth-{idx}-{d}",
            "timestamp": d if "T" in d else f"{d}T12:00:00",
            "scope": "shared",
            "area": "child",
            "category": "Growth & Health",
            "subjectId": "child-growth-health",
            "subjectTitle": f"{child_name} — Growth & Health",
            "actor": "family",
            "source": "record",
            "summary": summary,
            "details": [str(g.get("notes") or f"Growth measurement ({d})")],
        })

    sync_data = load_json(SYNC_FILE, {})
    for ag in (sync_data.get("activeAgreements") or []):
        if not isinstance(ag, dict) or not ag.get("title"):
            continue
        d = str(ag.get("date") or today_local())
        fp = f"sync|Written Agreement|Agreement: {ag.get('title')}"
        if fp in existing_fingerprints:
            continue
        items.append({
            "id": f"base-ag-{ag.get('id') or d}",
            "timestamp": d if "T" in d else f"{d}T12:00:00",
            "scope": "shared",
            "area": "sync",
            "category": "Written Agreement",
            "subjectId": str(ag.get("id") or "agreement"),
            "subjectTitle": str(ag.get("title")),
            "actor": "family",
            "source": "record",
            "summary": f"Agreement: {ag.get('title')}",
            "details": [str(ag.get("summary") or "")] if ag.get("summary") else [],
        })

    if member:
        st = load_json(get_member_file(member, "state.json"), {})
        for u in (st.get("upcomingTasks") or []):
            if not isinstance(u, dict) or not u.get("done") or not u.get("completedAt"):
                continue
            d = str(u.get("completedAt"))
            cat = str(u.get("category") or "Milestones")
            txt = str(u.get("text") or "Milestone")
            fp = f"personal|{_trunc(txt, 60)}"
            if fp in existing_fingerprints:
                continue
            items.append({
                "id": f"base-up-{u.get('id') or d}",
                "timestamp": d if "T" in d else f"{d}T12:00:00",
                "scope": "personal",
                "area": "goals",
                "category": cat,
                "subjectId": str(u.get("id") or "milestone"),
                "subjectTitle": _trunc(txt, 60),
                "actor": user,
                "source": "record",
                "summary": f"Completed milestone: {txt}",
                "details": [f"Category: {cat}"],
            })

    return items


def _safe_slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(text or "").strip().lower()).strip("-")
    return s[:48] or f"goal-{secrets.token_hex(2)}"


def get_custom_page_file(slug: str) -> Path:
    clean = re.sub(r"[^a-z0-9-]", "", str(slug or "").lower())
    if not clean:
        raise ValueError("Invalid custom page slug")
    target = (CUSTOM_PAGES_DIR / f"{clean}.json").resolve()
    if CUSTOM_PAGES_DIR.resolve() not in target.parents:
        raise ValueError("Invalid custom page path")
    return target


def default_finances_data() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "currency": "$",
        "overview": {
            "monthlyNetIncome": 0,
            "monthlyEssentials": 0,
            "monthlyDiscretionary": 0,
            "emergencyFundCash": 0,
            "emergencyFundTargetMonths": 6,
            "investmentsTotal": 0,
            "debtTotal": 0,
            "notes": "",
        },
        "buckets": [
            {"id": "fb-housing", "name": "Housing (Rent / Mortgage / HOA)", "kind": "Essential", "budget": 0, "actual": 0},
            {"id": "fb-groceries", "name": "Groceries & Household", "kind": "Essential", "budget": 0, "actual": 0},
            {"id": "fb-child", "name": "Child / Family Care", "kind": "Essential", "budget": 0, "actual": 0},
            {"id": "fb-utilities", "name": "Utilities, Insurance & Transit", "kind": "Essential", "budget": 0, "actual": 0},
            {"id": "fb-discretionary", "name": "Fun, Dining & Discretionary", "kind": "Flexible", "budget": 0, "actual": 0},
            {"id": "fb-savings", "name": "Savings & Investing", "kind": "Savings", "budget": 0, "actual": 0},
        ],
        "goals": [
            {"id": "fg-efund", "title": "6-Month Emergency Fund", "target": 0, "current": 0, "due": "", "notes": "Keep in high-yield liquid savings"},
        ],
        "snapshots": [],
    }


def _add_calendar_interval(base: date, value: int, unit: str) -> date:
    val = max(1, int(value or 1))
    u = str(unit or "weeks").lower()
    if u == "days":
        return base + timedelta(days=val)
    if u == "weeks":
        return base + timedelta(weeks=val)
    if u == "months":
        total_m = (base.year * 12 + (base.month - 1)) + val
        y, m0 = divmod(total_m, 12)
        m = m0 + 1
        # Clamp day to valid days in target month
        import calendar
        last_day = calendar.monthrange(y, m)[1]
        return date(y, m, min(base.day, last_day))
    if u == "years":
        y = base.year + val
        import calendar
        last_day = calendar.monthrange(y, base.month)[1]
        return date(y, base.month, min(base.day, last_day))
    return base + timedelta(weeks=val)


_WEEKDAY_MAP = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}


def _snap_to_weekday(target: date, preferred_day: str | None, min_after: date | None = None) -> date:
    if not preferred_day:
        return target
    wd = _WEEKDAY_MAP.get(str(preferred_day).strip().lower())
    if wd is None:
        return target
    # Nearest occurrence of wd in [-3, +3] days
    diff = (wd - target.weekday() + 7) % 7
    if diff > 3:
        diff -= 7
    snapped = target + timedelta(days=diff)
    if min_after is not None and snapped <= min_after:
        snapped += timedelta(days=7)
    return snapped


def compute_maintenance_next_due(
    task: dict,
    from_date_str: str | None = None,
    advance_past_str: str | None = None,
) -> str:
    """Compute the next due YYYY-MM-DD date for a maintenance task."""
    val = max(1, int(task.get("intervalValue") or 1))
    unit = str(task.get("intervalUnit") or "weeks").lower()
    pref_day = str(task.get("preferredDay") or "").strip()
    mode = str(task.get("scheduleMode") or "floating").lower()
    anchor_str = str(task.get("anchorDate") or "").strip()

    base_str = from_date_str or str(task.get("lastCompleted") or "").strip() or today_local()
    try:
        base = date.fromisoformat(base_str[:10])
    except Exception:
        base = date.today()

    cutoff = base
    if advance_past_str:
        try:
            prev_due = date.fromisoformat(str(advance_past_str).strip()[:10])
            if prev_due > cutoff:
                cutoff = prev_due
        except Exception:
            pass

    if mode == "anchored" and anchor_str:
        try:
            anchor = date.fromisoformat(anchor_str[:10])
            cand = anchor
            snapped = _snap_to_weekday(cand, pref_day, min_after=None)
            # Step forward until strictly after cutoff (safety cap 5000 steps)
            steps = 0
            while snapped <= cutoff and steps < 5000:
                steps += 1
                cand = _add_calendar_interval(anchor, val * steps, unit)
                snapped = _snap_to_weekday(cand, pref_day, min_after=None)
            return snapped.isoformat()
        except Exception:
            pass

    cand = _add_calendar_interval(base, val, unit)
    cand = _snap_to_weekday(cand, pref_day, min_after=cutoff)
    if cand <= cutoff:
        cand = _add_calendar_interval(cutoff, val, unit)
        cand = _snap_to_weekday(cand, pref_day, min_after=cutoff)
    return cand.isoformat()


def _is_public_host(hostname: str) -> bool:
    if not hostname:
        return False
    low = hostname.strip().lower()
    if low in ("localhost", "localhost.localdomain") or low.endswith(".local"):
        return False
    try:
        infos = socket.getaddrinfo(hostname, None)
    except Exception:
        return False
    if not infos:
        return False
    for info in infos:
        ip_str = info[4][0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError:
            return False
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            return False
    return True


def fetch_external_contact_photo(raw_url: str, max_bytes: int = 5 * 1024 * 1024) -> tuple[str | None, str | None]:
    url = str(raw_url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None, "Invalid image URL"
    if not _is_public_host(parsed.hostname):
        return None, "Blocked non-public image host"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "FamilyLifeOS/1.0",
            "Accept": "image/*,*/*;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            final_url = resp.geturl()
            final_host = urlparse(final_url).hostname or ""
            if final_host and not _is_public_host(final_host):
                return None, "Redirected to non-public host"
            ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            data = resp.read(max_bytes + 1)
            if len(data) > max_bytes:
                return None, "Image exceeds 5 MB limit"
            if not data:
                return None, "Empty image response"
            if ctype == "image/jpg":
                ctype = "image/jpeg"
            if ctype not in ("image/jpeg", "image/png", "image/webp", "image/gif"):
                # Sniff magic bytes if server sent generic content-type
                if data.startswith(b"\xff\xd8\xff"):
                    ctype = "image/jpeg"
                elif data.startswith(b"\x89PNG\r\n\x1a\n"):
                    ctype = "image/png"
                elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
                    ctype = "image/webp"
                elif data.startswith((b"GIF87a", b"GIF89a")):
                    ctype = "image/gif"
                else:
                    return None, f"Unsupported image type: {ctype or 'unknown'}"
            b64 = base64.b64encode(data).decode("ascii")
            return f"data:{ctype};base64,{b64}", None
    except urllib.error.HTTPError as exc:
        return None, f"HTTP {exc.code}"
    except Exception as exc:
        return None, str(exc)


def default_contacts_data() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "contacts": [],
    }


def default_family_tree_data() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "people": [],
    }


def default_media_data() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "items": [],
    }


def default_house_data() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "basics": {
            "name": "",
            "address": "",
            "propertyType": "",
            "ownership": "",
            "yearBuilt": "",
            "sqFt": "",
            "lotSize": "",
            "bedrooms": "",
            "bathrooms": "",
            "stories": "",
            "garage": "",
            "moveInDate": "",
            "hoaName": "",
            "parcelNumber": "",
            "trashDay": "",
            "recyclingDay": "",
        },
        "systems": [],
        "contacts": [],
        "notes": "",
    }


def default_maintenance_data() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "notes": "",
        "tasks": [],
    }


def default_storage_data() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "notes": "",
        "locations": [],
        "items": [],
    }


def default_pets_data() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "notes": "",
        "pets": [],
    }


def default_vehicles_data() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "notes": "",
        "vehicles": [],
    }


def default_tech_notes_data() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "notes": "",
        "entries": [],
    }


def default_references_data() -> dict:
    categories = [
        {
            "id": "electricity",
            "name": "Electricity",
            "icon": "⚡",
            "description": "Ohm's Law, electrical power, household circuits, wiring, EV charging & plugs, and home battery systems.",
            "notes": "",
        },
        {
            "id": "physics",
            "name": "Physics",
            "icon": "⚛",
            "description": "Forces, kinematics, energy, pressure, heat transfer, and waves.",
            "notes": "",
        },
        {
            "id": "unit-conversion",
            "name": "Unit Conversion",
            "icon": "⇄",
            "description": "Quick conversions for temperature, length, weight, volume, pressure, and data.",
            "notes": "",
        },
        {
            "id": "math",
            "name": "Math",
            "icon": "∑",
            "description": "Percentages, compound growth, geometry, trigonometry, algebra, and statistics.",
            "notes": "",
        },
        {
            "id": "home-improvement",
            "name": "Home Improvement",
            "icon": "🔨",
            "description": "Condo/HOA renovation rules, paint & coverage, wall mounting & anchors, flooring/acoustics, plumbing/caulking, and lighting/DIY specs.",
            "notes": "",
        },
        {
            "id": "health-first-aid",
            "name": "Health & First Aid",
            "icon": "🩹",
            "description": "Normal vital signs, CPR & choking, bleeding & burns, emergency warning signs, sprains/concussions, and basic home care.",
            "notes": "",
        },
        {
            "id": "biology",
            "name": "Biology",
            "icon": "🧬",
            "description": "Cell structure, DNA/RNA & genetics, photosynthesis & respiration, cell division, human body systems, and taxonomy.",
            "notes": "",
        },
        {
            "id": "chemistry",
            "name": "Chemistry",
            "icon": "🧪",
            "description": "Periodic table (1–118), moles & stoichiometry, pH & acids/bases, solutions & dilutions, gas laws, and chemical bonding.",
            "notes": "",
        },
    ]
    starter_items = [
        # Electricity
        (
            "ref-elec-ohms-law",
            "electricity",
            "Ohm's Law",
            "V = I × R   |   I = V / R   |   R = V / I",
            "Relates voltage (V, volts), current (I, amps), and resistance (R, ohms Ω) in a DC or resistive AC circuit.",
            "A 12 V power supply connected to a 4 Ω load draws I = 12 / 4 = 3 A of current.",
            ["voltage", "current", "resistance", "ohms-law"],
            True,
        ),
        (
            "ref-elec-power",
            "electricity",
            "Electrical Power (Watt's Law)",
            "P = V × I   |   P = I² × R   |   P = V² / R",
            "Power (P, watts W) is the rate of electrical energy transfer. Use I = P / V to check how many amps an appliance draws on a breaker.",
            "A 1,500 W space heater on a 120 V outlet draws I = 1500 / 120 = 12.5 A — leaving almost no headroom on a 15 A breaker (12 A continuous max under the 80% rule).",
            ["watts", "power", "amps", "breaker"],
            True,
        ),
        (
            "ref-elec-energy-cost",
            "electricity",
            "Energy Usage & Electricity Cost (kWh)",
            "kWh = (Watts × Hours) / 1,000   |   Cost = kWh × Rate ($/kWh)",
            "Utilities bill by kilowatt-hours (kWh), measuring total energy consumed over time (1 kWh = 3.6 MJ).",
            "A 200 W home server running 24/7 uses (200 × 24 × 30) / 1000 = 144 kWh/month. At $0.25/kWh, that costs $36.00/month.",
            ["kwh", "energy", "cost", "utility"],
            False,
        ),
        (
            "ref-elec-resistors",
            "electricity",
            "Resistors in Series vs. Parallel",
            "Series: R_total = R₁ + R₂ + ...   |   Parallel: 1/R_total = 1/R₁ + 1/R₂ + ...",
            "In series, current is identical through every component and resistances add directly. In parallel, voltage is identical across branches and total resistance is smaller than the smallest resistor. For two parallel resistors: R_total = (R₁ × R₂) / (R₁ + R₂).",
            "Two 100 Ω resistors in series = 200 Ω. In parallel = (100 × 100) / (100 + 100) = 50 Ω.",
            ["resistors", "series", "parallel", "circuits"],
            False,
        ),
        (
            "ref-elec-household-awg",
            "electricity",
            "US Household Circuits & Wire Gauge (AWG)",
            "15 A → 14 AWG (1,800 W peak / 1,440 W cont.)   |   20 A → 12 AWG (2,400 W peak / 1,920 W cont.)",
            "Standard US branch circuits are 120 V AC (single-pole) or 240 V AC (double-pole for dryers, ranges, EVs). Continuous loads (>3 hrs) should stay at or below 80% of breaker rating. Smaller AWG = thicker copper: 10 AWG = 30 A, 8 AWG = 40 A, 6 AWG = 50–55 A.",
            "A 240 V EV charger on a 50 A circuit should run continuously at 80% max = 40 A, delivering 240 × 40 = 9.6 kW.",
            ["wiring", "awg", "breakers", "household"],
            False,
        ),
        (
            "ref-elec-battery",
            "electricity",
            "Battery Capacity & Runtime (Wh & Ah)",
            "Wh = V × Ah   |   Runtime (hrs) ≈ (Wh × Efficiency) / Load_Watts",
            "Amp-hours (Ah) depend on voltage, so convert to watt-hours (Wh) to compare batteries across voltages. Account for ~85% inverter efficiency when powering AC devices.",
            "A 12.8 V, 100 Ah LiFePO4 battery stores 1,280 Wh. Running a 100 W AC load through an 85% efficient inverter gives (1280 × 0.85) / 100 ≈ 10.9 hours.",
            ["battery", "watt-hours", "amp-hours", "backup"],
            False,
        ),
        (
            "ref-elec-ev-levels",
            "electricity",
            "EV Charging Levels (Level 1, Level 2, DC Fast)",
            "L1: 120 V · 12 A → ~1.4 kW (3–5 mi/hr)   |   L2: 240 V · 16–48 A → 3.8–11.5 kW (15–44 mi/hr)   |   DCFC: 400–800 V DC → 50–350 kW",
            "• Level 1 (120 V AC): Standard wall outlet; fine for plug-in hybrids or ~30–50 mi/day overnight.\n• Level 2 (240 V AC): Home wallboxes & public AC chargers. Speed is capped by the lowest of: breaker 80% rule, EVSE rating, or the car's onboard AC charger (typically 7.2–11.5 kW).\n• DC Fast Charging (Level 3): Feeds DC straight to the battery pack. Fastest between 10–80% state of charge; tapers sharply above 80%.",
            "Adding 40 kWh (~140 miles): Level 1 (1.4 kW) takes ~29 hrs; Level 2 at 32 A (7.7 kW) takes ~5.5 hrs; a 120 kW average DC fast charger takes ~20 min.",
            ["ev", "charging", "level-1", "level-2", "dcfc"],
            False,
        ),
        (
            "ref-elec-ev-plugs",
            "electricity",
            "EV Charging Plug & Connector Types",
            "NACS (J3400): AC + DC (North America)   |   J1772: AC only (L1/L2)   |   CCS1: J1772 + 2 DC pins   |   CHAdeMO: legacy DC",
            "• NACS / SAE J3400 (Tesla & 2025+ North American standard): Single compact plug handles L1/L2 AC and DC Fast Charging up to 1,000 V / 350+ kW.\n• SAE J1772 (Type 1): Standard North American AC plug (up to 80 A / 19.2 kW). Uses a compact passive adapter with NACS for AC charging.\n• CCS1 (Combined Charging System): J1772 top + two heavy DC pins below for fast charging.\n• CHAdeMO: Older DC fast-charge plug (legacy Nissan Leaf); largely phased out in North America.\n• Type 2 / CCS2: European standard (supports 3-phase AC).",
            "A small J1772-to-NACS adapter works at home or hotel Level 2 chargers, but DC Fast Charging a CCS1 car at a NACS Supercharger requires a dedicated high-current NACS-to-CCS1 DC adapter.",
            ["ev", "plugs", "nacs", "j1772", "ccs1", "connectors"],
            False,
        ),
        (
            "ref-elec-nema-outlets",
            "electricity",
            "Garage & EV NEMA Wall Outlet Types",
            "5-15 (120V/15A → 12A) · 5-20 (120V/20A → 16A) · 6-20 (240V/20A → 16A) · 14-30 (240V/30A → 24A) · 14-50 (240V/50A → 40A)",
            "• NEMA 5-15: Standard 3-prong household outlet (1.4 kW continuous).\n• NEMA 5-20: T-slot 120 V outlet (1.9 kW continuous).\n• NEMA 6-20: 240 V / 20 A outlet (3.8 kW, ~12–15 mi/hr — uses 12 AWG wire).\n• NEMA 14-30 (4-prong) / 10-30 (older 3-prong): Electric dryer outlet (5.8 kW, ~20–22 mi/hr).\n• NEMA 14-50 (4-prong) / 6-50 (3-prong): Range / RV / EV outlet (9.6 kW, ~30–36 mi/hr). Use heavy-duty EV-rated receptacles (e.g., Hubbell/Bryant) instead of cheap builder-grade outlets — or hardwire a wallbox (required for 48 A on a 60 A breaker → 11.5 kW).",
            "Hardwiring a 48 A wallbox on a 60 A breaker (6 AWG copper) eliminates plug-heat failure points and delivers 240 × 48 = 11.5 kW vs. 9.6 kW max on a NEMA 14-50 outlet.",
            ["ev", "nema", "14-50", "outlets", "hardwire", "wiring"],
            False,
        ),
        (
            "ref-elec-ev-math",
            "electricity",
            "EV Charging Time, Range & Cost per Mile",
            "Charge Hrs ≈ (kWh_added / Charger_kW) ÷ 0.90   |   EV $/mi = ($/kWh) / (mi/kWh)   |   Gas $/mi = ($/gal) / MPG",
            "Account for wall-to-battery losses (~88–92% efficient on Level 2; ~80–85% on Level 1). Typical EV efficiency: sedans ~3.5–4.2 mi/kWh, crossovers/SUVs ~2.8–3.5 mi/kWh, trucks ~2.0–2.5 mi/kWh. Cold weather and 70+ mph speeds cut efficiency 15–30%. Energy needed = Battery_kWh × (Target_% − Current_%).",
            "Charging a 75 kWh EV from 20% to 80% adds 45 kWh. On a 40 A (9.6 kW) L2 charger at 90% efficiency: 45 / (9.6 × 0.90) ≈ 5.2 hrs (~50 kWh drawn from wall). At $0.20/kWh and 3.5 mi/kWh, driving costs $0.057/mi vs. $0.15/mi for a 30 MPG car at $4.50/gal.",
            ["ev", "range", "efficiency", "cost-per-mile", "charging-time"],
            False,
        ),
        (
            "ref-elec-ev-battery-pack",
            "electricity",
            "EV Battery Chemistry, 400 V vs. 800 V & Regen",
            "400 V pack (most EVs) vs. 800 V pack (half the amps for same kW)   |   Daily target: 80% (NMC) or 100% weekly (LFP)",
            "• NMC / NCA packs (most long-range trims): Best kept between 20–80% daily; charge to 90–100% right before road trips.\n• LFP packs (many standard-range trims): Handle 100% well and benefit from charging to 100% weekly for BMS calibration.\n• 800 V packs deliver the same power at half the current (P = V × I), keeping cables cooler for faster 10–80% DCFC (~18–22 min).\n• Regenerative braking recovers ~60–70% of braking energy; limited when cold or near 100% full.",
            "Delivering 240 kW DC fast charge requires 600 A on a 400 V pack, but only 300 A on an 800 V pack — allowing thinner cables and longer peak charging speeds.",
            ["ev", "battery", "lfp", "nmc", "800v", "regen"],
            False,
        ),
        # Physics
        (
            "ref-phys-newton",
            "physics",
            "Newton's Second Law & Weight",
            "F = m × a   |   Weight: W = m × g   (g ≈ 9.81 m/s²)",
            "Net force (F, newtons N) equals mass (m, kg) times acceleration (a, m/s²). Gravity near Earth's surface accelerates objects at g ≈ 9.81 m/s² (32.17 ft/s²).",
            "Lifting a 10 kg box requires overcoming its weight of W = 10 × 9.81 = 98.1 N (~22 lbf).",
            ["newton", "force", "gravity", "mechanics"],
            True,
        ),
        (
            "ref-phys-kinematics",
            "physics",
            "Kinematics (Constant Acceleration)",
            "v = v₀ + a·t   |   d = v₀·t + ½·a·t²   |   v² = v₀² + 2·a·d",
            "Straight-line motion with constant acceleration (v₀ = initial velocity, v = final velocity, a = acceleration, t = time, d = displacement). For constant speed: v = d / t.",
            "A ball dropped from rest (v₀ = 0) falls for 2 s: distance d = ½ × 9.81 × 2² = 19.6 m, reaching speed v = 9.81 × 2 = 19.6 m/s.",
            ["motion", "velocity", "acceleration", "kinematics"],
            True,
        ),
        (
            "ref-phys-energy",
            "physics",
            "Kinetic Energy, Potential Energy & Work",
            "KE = ½·m·v²   |   PE = m·g·h   |   Work: W = F·d·cos(θ)   |   Power: P = W / t",
            "Energy is measured in joules (J). Doubling speed quadruples kinetic energy (why braking distance grows with the square of speed). Mechanical power is work per second in watts (1 W = 1 J/s).",
            "A 1,500 kg car at 30 m/s (~67 mph) has KE = 0.5 × 1500 × 900 = 675 kJ — 4× the kinetic energy of going 15 m/s (~34 mph).",
            ["energy", "kinetic", "potential", "work"],
            False,
        ),
        (
            "ref-phys-pressure",
            "physics",
            "Density & Fluid Pressure",
            "ρ = m / V   |   P = F / A   |   Hydrostatic: P = ρ·g·h",
            "Density (ρ) is mass per unit volume (fresh water ≈ 1,000 kg/m³ = 1 g/cm³ = 8.34 lb/gal). Pressure (P, pascals Pa or psi) is force divided by area.",
            "Water pressure at 10 m depth increases by 1000 × 9.81 × 10 = 98,100 Pa ≈ 0.97 atm (~14.2 psi) above atmospheric pressure.",
            ["density", "pressure", "fluids", "water"],
            False,
        ),
        (
            "ref-phys-heat",
            "physics",
            "Heat Transfer & Specific Heat",
            "Q = m × c × ΔT",
            "Thermal energy (Q, joules) needed to raise mass m by temperature change ΔT. Water has a high specific heat capacity: c ≈ 4,186 J/(kg·°C). In imperial units, 1 BTU raises 1 lb of water by 1 °F.",
            "Heating 1 L (1 kg) of water from 20 °C to 100 °C (ΔT = 80 °C) takes Q = 1 × 4186 × 80 = 334,880 J. A 1,500 W kettle takes 334,880 / 1500 ≈ 223 s (~3 min 43 s) ideally.",
            ["heat", "thermodynamics", "temperature", "water"],
            False,
        ),
        (
            "ref-phys-waves",
            "physics",
            "Waves, Frequency & Speed of Sound / Light",
            "v = f × λ   |   Period: T = 1 / f",
            "Wave speed (v) equals frequency (f, Hz) times wavelength (λ, m). Speed of light in vacuum c ≈ 3.00 × 10⁸ m/s; speed of sound in dry air at 20 °C ≈ 343 m/s (~1,125 ft/s, or ~1 mile every 4.7 seconds).",
            "If you see lightning and hear thunder 10 seconds later, the strike was roughly 10 × 343 = 3,430 m (~2.1 miles) away.",
            ["waves", "frequency", "sound", "light"],
            False,
        ),
        # Unit Conversion
        (
            "ref-unit-temp",
            "unit-conversion",
            "Temperature (°F, °C, K)",
            "°C = (°F − 32) × 5/9   |   °F = (°C × 9/5) + 32   |   K = °C + 273.15",
            "Benchmarks: Freezing = 0 °C / 32 °F · Room = 20–22 °C / 68–72 °F · Body = 37 °C / 98.6 °F · Boiling = 100 °C / 212 °F. Mental shortcut: °F ≈ (°C × 2) + 30.",
            "Oven at 180 °C → (180 × 9/5) + 32 = 356 °F (~350 °F). Fever at 101.3 °F → (101.3 − 32) × 5/9 = 38.5 °C.",
            ["temperature", "celsius", "fahrenheit", "kelvin"],
            True,
        ),
        (
            "ref-unit-length",
            "unit-conversion",
            "Length & Distance (Metric ↔ Imperial)",
            "1 in = 2.54 cm   |   1 ft = 0.3048 m   |   1 m = 3.2808 ft   |   1 mi = 1.6093 km   |   1 km = 0.6214 mi",
            "Exact definitions: 1 inch = 25.4 mm exactly, 1 yard = 3 ft = 0.9144 m, 1 mile = 5,280 ft.",
            "A 5K run is 5 × 0.6214 = 3.11 miles. A 10 mm socket is 10 / 25.4 ≈ 0.394 in (closest fractional is 3/8\" = 9.5 mm, slightly too small).",
            ["length", "distance", "metric", "imperial"],
            True,
        ),
        (
            "ref-unit-weight",
            "unit-conversion",
            "Mass & Weight",
            "1 kg = 2.2046 lb   |   1 lb = 16 oz = 453.59 g   |   1 oz = 28.35 g",
            "Metric steps scale by 1,000: 1,000 mg = 1 g, 1,000 g = 1 kg, 1,000 kg = 1 metric ton (tonne).",
            "A 50 lb luggage limit equals 50 / 2.2046 ≈ 22.7 kg. A recipe asking for 250 g of flour is 250 / 28.35 ≈ 8.8 oz.",
            ["weight", "mass", "kg", "pounds", "grams"],
            False,
        ),
        (
            "ref-unit-volume",
            "unit-conversion",
            "Volume & Kitchen Measures",
            "1 tsp = 5 mL   |   1 tbsp = 3 tsp = 15 mL   |   1 cup = 16 tbsp = 8 fl oz ≈ 237 mL   |   1 US gal = 4 qt = 3.785 L",
            "1 L = 1,000 mL ≈ 33.81 fl oz ≈ 4.23 US cups. Fluid ounces (fl oz) measure volume; ounces (oz) measure weight (only equal for water).",
            "Converting 1.5 cups of broth to metric: 1.5 × 237 ≈ 355 mL.",
            ["volume", "cooking", "kitchen", "liters", "cups"],
            False,
        ),
        (
            "ref-unit-speed-pressure",
            "unit-conversion",
            "Speed, Area & Pressure",
            "1 m/s = 3.6 km/h = 2.237 mph   |   1 acre = 43,560 sq ft ≈ 4,047 m²   |   1 atm = 101.3 kPa = 14.696 psi = 1.013 bar",
            "Handy for weather, tires, real estate, and travel. 1 sq m = 10.764 sq ft; 1 bar ≈ 14.504 psi.",
            "Tire spec says 2.4 bar → 2.4 × 14.504 ≈ 35 psi. A 0.25 acre lot is 0.25 × 43,560 = 10,890 sq ft.",
            ["speed", "area", "pressure", "psi", "acres"],
            False,
        ),
        (
            "ref-unit-si-data",
            "unit-conversion",
            "SI Metric Prefixes & Digital Storage",
            "kilo (10³) · mega (10⁶) · giga (10⁹) · tera (10¹²)   |   milli (10⁻³) · micro (10⁻⁶) · nano (10⁻⁹)",
            "Network speeds are in bits/sec (Mbps) while file sizes are in bytes (MB): 1 Byte = 8 bits (100 Mbps ≈ 12.5 MB/s max). Binary storage uses powers of 1,024 (1 GiB = 1,024 MiB ≈ 1.074 GB).",
            "Downloading a 5 GB (40,000 Mb) file on a 200 Mbps connection takes at least 40,000 / 200 = 200 seconds (~3 min 20 s).",
            ["prefixes", "metric", "bytes", "bits", "bandwidth"],
            False,
        ),
        # Math
        (
            "ref-math-percent",
            "math",
            "Percentages, Discounts & Reverse Tax",
            "% Change = ((New − Old) / Old) × 100   |   After x% off: Price × (1 − x/100)   |   Before x% tax: Total / (1 + x/100)",
            "Percent changes are asymmetric: −20% then +20% gives 0.80 × 1.20 = 0.96 (−4%). Always divide by the original value when computing percent change.",
            "An item costs $86.40 including 8% sales tax. Pre-tax price = 86.40 / 1.08 = $80.00.",
            ["percent", "discount", "tax", "change"],
            True,
        ),
        (
            "ref-math-compound",
            "math",
            "Compound Interest & Rule of 72",
            "A = P × (1 + r/n)^(n·t)   |   Doubling Time ≈ 72 / (% annual rate)",
            "P = principal, r = annual rate (decimal), n = compounding periods per year, t = years. The Rule of 72 gives a fast mental estimate of how many years it takes to double money.",
            "$10,000 invested at 7% compounded annually for 10 years: 10000 × (1.07)^10 ≈ $19,672. Rule of 72 check: 72 / 7 ≈ 10.3 years to double.",
            ["compound-interest", "rule-of-72", "finance", "exponential"],
            True,
        ),
        (
            "ref-math-geometry",
            "math",
            "Geometry: Areas & Volumes",
            "Circle: A = πr², C = 2πr   |   Triangle: A = ½bh   |   Cylinder: V = πr²h   |   Sphere: V = (4/3)πr³",
            "π ≈ 3.14159. Box volume V = l × w × h. Scaling all lengths by factor k scales area by k² and volume by k³.",
            "A 16\" pizza (r = 8\") has area π × 64 ≈ 201 in², while two 10\" pizzas (r = 5\") total only 2 × π × 25 ≈ 157 in² — the single 16\" has 28% more pizza.",
            ["geometry", "area", "volume", "circle"],
            False,
        ),
        (
            "ref-math-pythagorean",
            "math",
            "Pythagorean Theorem & Right-Triangle Trig",
            "a² + b² = c²   |   sin θ = Opp/Hyp   |   cos θ = Adj/Hyp   |   tan θ = Opp/Adj",
            "Applies to any right triangle (c is the hypotenuse opposite the 90° angle). Classic integer right triangles for squaring corners: 3-4-5 and 5-12-13.",
            "To verify a deck or frame corner is square, mark 3 ft along one side and 4 ft along the other; the diagonal between marks must be exactly 5 ft.",
            ["pythagorean", "trigonometry", "triangles", "carpentry"],
            False,
        ),
        (
            "ref-math-algebra",
            "math",
            "Linear Slope & Quadratic Formula",
            "y = m·x + b,  m = (y₂ − y₁)/(x₂ − x₁)   |   ax² + bx + c = 0 ⇒ x = (−b ± √(b² − 4ac)) / (2a)",
            "In the quadratic formula, the discriminant D = b² − 4ac gives the number of real solutions: D > 0 (two), D = 0 (one), D < 0 (none).",
            "Solve x² − 5x + 6 = 0 (a=1, b=−5, c=6): x = (5 ± √(25 − 24)) / 2 = (5 ± 1)/2, giving x = 3 or x = 2.",
            ["algebra", "quadratic", "slope", "linear"],
            False,
        ),
        (
            "ref-math-stats",
            "math",
            "Statistics: Mean, Median, Std Dev & Combinations",
            "Mean = (Σx)/n   |   Sample Variance s² = Σ(x − x̄)²/(n − 1)   |   nCr = n! / (r!(n − r)!)",
            "Use median (middle value) when data has outliers like home prices; use mean for symmetric sets. In a normal distribution, ~68% / 95% / 99.7% of values fall within 1 / 2 / 3 standard deviations.",
            "Choosing 3 toppings from 8 options (order doesn't matter): 8C3 = (8 × 7 × 6) / (3 × 2 × 1) = 56 combinations.",
            ["statistics", "mean", "median", "probability"],
            False,
        ),
        # Electricity
        (
            "ref-elec-home-battery-sizing",
            "electricity",
            "Home Battery Sizing: kWh (Capacity) vs. kW (Output)",
            "Usable kWh = Energy Stored (10–15 kWh/unit)   |   Continuous kW = Running Loads (5–11.5 kW)   |   LRA = Startup Surge",
            "• Capacity (kWh) sets how long the battery lasts; Power (kW) sets how many appliances can run simultaneously.\n• Typical residential units: ~13.5 kWh usable (e.g., Powerwall 3: 13.5 kWh / 11.5 kW cont.; FranklinWH aPower 2: 15 kWh / 10 kW cont.; Enphase IQ 5P: 5 kWh / 3.84 kW cont. modular).\n• Typical US home usage: ~25–35 kWh/day whole-home; essential backup loads (fridge, Wi-Fi, lights, outlets, gas furnace blower) draw ~0.5–1.5 kW (~12–25 kWh/day).\n• Startup surge (LRA): Central AC compressors and well pumps briefly pull 3–5× running amps — check the battery LRA rating or install a soft-start kit.",
            "A 13.5 kWh battery running 1.0 kW of essential loads (fridge + Wi-Fi + lights) at ~90% efficiency lasts ~12 hrs without solar recharge; running a 3.5 kW central AC drains it in ~3.5 hrs.",
            ["home-battery", "ess", "kwh", "kw", "backup", "sizing"],
            False,
        ),
        (
            "ref-elec-home-battery-chemistry",
            "electricity",
            "Home Battery Chemistry, Efficiency & Lifespan",
            "Round-Trip Eff.: ~89–92% (AC) / ~95–97% (DC)   |   LFP: 4,000–6,000+ cycles (10–15+ yrs)   |   DoD: 90–100%",
            "• LiFePO4 (LFP): Modern residential standard — thermally stable (very low thermal-runaway risk), 90–100% usable Depth of Discharge (DoD), and 4,000–6,000+ full cycles.\n• NMC (older home packs): Higher energy density per lb, shorter cycle life (~3,000–4,000 cycles), higher thermal sensitivity.\n• Round-Trip Efficiency (RTE): Charging 10 kWh from the grid and discharging it back yields ~8.9–9.2 kWh usable due to AC↔DC conversion losses (~10% loss).\n• Temperature & warranty: Most LFP packs cannot charge below 32 °F (0 °C) without built-in heaters; standard warranties cover 10–15 years at ≥70–80% retained capacity.",
            "At 90% round-trip efficiency, TOU arbitrage only breaks even when Peak Rate > Off-Peak Rate ÷ 0.90 (e.g., with $0.20/kWh off-peak, peak must exceed $0.222/kWh before accounting for battery wear).",
            ["home-battery", "lfp", "efficiency", "lifespan", "tou", "arbitrage"],
            False,
        ),
        (
            "ref-elec-home-battery-coupling",
            "electricity",
            "AC-Coupled vs. DC-Coupled & Whole-Home vs. Partial Backup",
            "DC-Coupled: Solar DC → Battery DC → AC (1 conversion)   |   AC-Coupled: Solar DC → AC → DC → AC (retrofits)",
            "• DC-Coupled (hybrid inverter): Solar charges the battery directly in DC (~95–97% solar-to-battery efficiency), captures clipped excess solar, and is ideal for new solar + storage installs.\n• AC-Coupled: Compatible with any existing solar inverter (including microinverters) with ~89–92% round-trip efficiency.\n• Whole-Home Backup: Uses an automatic transfer switch (MID / gateway) at the main service; backs up the entire panel (often paired with smart load shedding for EV/HVAC/dryer).\n• Partial / Critical-Loads Backup: Feeds a dedicated subpanel (fridge, Wi-Fi, lights, key circuits) — lower install cost and prevents heavy 240 V loads from rapidly draining the pack.",
            "Standard grid-tied solar shuts off during a blackout for anti-islanding safety; adding a battery + transfer gateway isolates the home in <20 ms so solar can keep recharging the battery off-grid.",
            ["home-battery", "ac-coupled", "dc-coupled", "backup", "solar", "transfer-switch"],
            False,
        ),
        (
            "ref-elec-home-battery-economics",
            "electricity",
            "Home Battery Operating Modes, Reserve & Payback Math",
            "Annual TOU Savings ≈ Daily_kWh × (Peak_$/kWh − OffPeak_$/kWh ÷ RTE) × 365   |   Reserve: 20–30% daily / 80–100% storm",
            "• Self-Consumption (NEM 3.0 / low export rates): Stores excess daytime solar instead of exporting for pennies, then powers evening loads after sunset.\n• Time-of-Use (TOU) Arbitrage: Charges from solar or off-peak power and discharges during expensive peak windows (e.g., 4–9 PM).\n• Backup Reserve: Keep 20–30% reserved for surprise outages, or 80–100% (Storm Watch) ahead of severe weather.\n• Installed Cost Rule of Thumb: Roughly $800–$1,300/kWh installed before incentives (~$11k–$16k for one 13.5 kWh unit; stacked expansion units cost less per kWh). Check local utility rebates, VPP programs, and current incentives.",
            "Shifting 10 kWh/day from $0.55/kWh peak to $0.25/kWh off-peak (90% RTE): net spread = $0.55 − ($0.25 / 0.90) = $0.272/kWh → ~$2.72/day (~$993/yr).",
            ["home-battery", "tou", "nem3", "backup-reserve", "cost", "payback"],
            False,
        ),
        # Health & First Aid
        (
            "ref-health-vitals",
            "health-first-aid",
            "Normal Adult & Child Vital Signs",
            "Temp: 97.8–99.1 °F (36.5–37.3 °C)   |   Adult HR: 60–100 bpm   |   BP: <120/80 mmHg   |   SpO₂: 95–100%",
            "• Fever threshold: ≥100.4 °F (38.0 °C). Seek urgent care for infants <3 mo with any fever ≥100.4 °F, or adults with ≥103 °F, stiff neck, or confusion.\n• Resting Heart Rate: Adults 60–100 bpm; toddlers (1–3 yr) 90–140 bpm; infants 100–160 bpm.\n• Respiratory Rate: Adults 12–20 breaths/min; toddlers 24–40/min; infants 30–60/min.\n• Blood Pressure (Adult): Normal <120/<80 · Elevated 120–129/<80 · Stage 1: 130–139 or 80–89 · Crisis: ≥180/≥120.",
            "Adult SpO₂ dropping below 92% at rest, or resting respiratory rate >24/min with shortness of breath, warrants prompt medical evaluation.",
            ["vitals", "fever", "blood-pressure", "heart-rate", "oxygen"],
            True,
        ),
        (
            "ref-health-cpr-choking",
            "health-first-aid",
            "CPR, AED & Choking (Heimlich / Infant)",
            "CPR Rate: 100–120/min   |   Depth: 2–2.4 in (adult), ~1.5 in (infant)   |   Ratio: 30 compressions : 2 breaths",
            "• Unresponsive & not breathing normally: Call 911, get an AED, start hard & fast center-of-chest compressions immediately (hands-only CPR is effective for adults).\n• Choking (Adult / Child >1 yr, unable to cough or speak): Alternate 5 firm back blows between shoulder blades and 5 abdominal thrusts (inward & upward above navel) until object clears.\n• Choking (Infant <1 yr): Support head/jaw face-down along forearm; give 5 back slaps, then turn face-up and give 5 two-finger chest thrusts. Never do abdominal thrusts on an infant.\n• If choking person becomes unresponsive: Lower to ground, call 911, begin CPR; look in mouth before breaths and remove object only if clearly visible.",
            "The tempo of \"Stayin' Alive\" (~103 bpm) matches the 100–120/min CPR compression pace. Allow full chest recoil between every compression.",
            ["cpr", "choking", "heimlich", "aed", "emergency", "first-aid"],
            True,
        ),
        (
            "ref-health-bleeding-burns",
            "health-first-aid",
            "Bleeding Control, Cuts & Burns",
            "Burns: Cool running water 10–20 min (NO ice/butter)   |   Bleeding: Direct firm pressure + elevation",
            "• Minor cuts: Wash with mild soap and clean water, apply a thin layer of petroleum jelly or antibiotic ointment, cover with sterile bandage.\n• Severe bleeding: Apply firm, continuous direct pressure with clean cloth/gauze; do not remove soaked gauze (add more on top). For life-threatening limb bleeding that won't stop, apply a tourniquet 2–3 in above the wound and note the time.\n• Burns (1st / minor 2nd degree): Hold under cool (not ice-cold) running water 10–20 min; loosely cover with sterile non-stick gauze; do NOT pop blisters.\n• Seek ER care for burns >3 in, burns on face/hands/feet/groin/major joints, electrical or chemical burns, or deep/gaping wounds.",
            "Kitchen scald on forearm: immediately run cool tap water over it for 15 minutes, remove tight rings/watches before swelling starts, and cover loosely with clean non-stick dressing.",
            ["bleeding", "burns", "cuts", "wound-care", "first-aid"],
            False,
        ),
        (
            "ref-health-stroke-heart-allergy",
            "health-first-aid",
            "Emergency Warning Signs: Stroke, Heart Attack & Anaphylaxis",
            "Stroke (BE FAST): Balance · Eyes · Face · Arms · Speech · Time (Call 911)   |   US Poison Control: 1-800-222-1222",
            "• Stroke (BE FAST): Sudden loss of Balance, blurred/double vision (Eyes), Face drooping, Arm weakness, Slurred Speech → Time to call 911 immediately (note time symptoms started).\n• Heart Attack: Chest pressure/squeezing, pain radiating to jaw/neck/back/arm, shortness of breath, cold sweat, nausea. Call 911; if not allergic and advised, chew one 325 mg regular aspirin.\n• Anaphylaxis (severe allergic reaction): Hives/swelling + breathing trouble, wheezing, throat tightness, or dizziness → Inject epinephrine (EpiPen) into outer mid-thigh immediately, then call 911 (second dose after 5–15 min if needed).\n• Poison Control (US): 1-800-222-1222 (24/7 free, confidential; do not induce vomiting unless instructed).",
            "If someone develops lip swelling and wheezing after eating nuts, use epinephrine first — antihistamines (Benadryl) are too slow to stop anaphylaxis.",
            ["stroke", "heart-attack", "anaphylaxis", "epipen", "poison-control", "emergency"],
            False,
        ),
        (
            "ref-health-sprains-head",
            "health-first-aid",
            "Sprains, Fractures & Head Injuries (Concussion)",
            "Soft-Tissue Injury: Rest · Ice (15–20 min) · Compression · Elevation   |   Suspected Spine/Neck: Do NOT move",
            "• Sprains & strains: Rest the joint, apply wrapped ice 15–20 min every 2–3 hrs for first 48 hrs, light elastic wrap (not tight enough to cause numbness), elevate above heart.\n• Suspected fracture: Immobilize in the position found; do not attempt to realign bone. Seek urgent care/ER if visibly deformed, unable to bear weight, or numb/pale below injury.\n• Concussion red flags (ER immediately): Loss of consciousness, worsening severe headache, repeated vomiting, unequal pupils, slurred speech, confusion, seizure, or unusual drowsiness.",
            "After a rolled ankle, if the person cannot take 4 steps or has sharp tenderness directly over the ankle bone, get an X-ray to rule out a fracture.",
            ["sprain", "fracture", "concussion", "rice", "first-aid"],
            False,
        ),
        (
            "ref-health-hydration-otc",
            "health-first-aid",
            "Hydration, Fever Relief & Basic OTC Reference",
            "ORS (1 L water): 6 level tsp sugar + ½ level tsp salt   |   Acetaminophen adult max: 3,000–4,000 mg/day",
            "• Rehydration: Small, frequent sips of electrolyte solution (Pedialyte/ORS) after vomiting or diarrhea; watch for dry mouth, no tears, or <3 wet diapers/day in toddlers.\n• Acetaminophen (Tylenol): Pain/fever reducer (gentle on stomach); never exceed daily max and check combination cold meds to avoid double-dosing.\n• Ibuprofen (Advil/Motrin): NSAID for pain, fever, and inflammation; take with food; avoid in infants <6 mo, severe dehydration, or kidney/ulcer issues.\n• Pediatric dosing: Always dose children by current weight (kg/lb), not age, using the included oral syringe.",
            "For a 30 lb (13.6 kg) child, check the weight row on the bottle rather than guessing by age, and verify liquid concentration (e.g., 160 mg / 5 mL).",
            ["otc", "fever", "hydration", "acetaminophen", "ibuprofen", "health"],
            False,
        ),
        # Biology
        (
            "ref-bio-cells",
            "biology",
            "Cell Types & Key Organelles",
            "Prokaryotes (no nucleus: bacteria, archaea)   |   Eukaryotes (nucleus + membrane organelles: animals, plants, fungi)",
            "• Nucleus: Stores DNA and regulates gene expression.\n• Mitochondria: Generates ATP via cellular respiration.\n• Ribosomes: Synthesize proteins from mRNA instructions.\n• Endoplasmic Reticulum (ER) & Golgi: Fold, modify, package, and ship proteins and lipids.\n• Plant-only extras: Rigid cellulose cell wall, chloroplasts (photosynthesis), and large central vacuole.",
            "Human red blood cells eject their nucleus during maturation to pack more hemoglobin, while muscle cells hold thousands of mitochondria to sustain high ATP demand.",
            ["cells", "organelles", "eukaryote", "prokaryote", "biology"],
            True,
        ),
        (
            "ref-bio-central-dogma",
            "biology",
            "Central Dogma: DNA → RNA → Protein",
            "DNA pairs: A–T, C–G   |   RNA pairs: A–U, C–G   |   3 bases (1 codon) = 1 amino acid",
            "• Replication (DNA → DNA): Copies the genome before cell division.\n• Transcription (DNA → mRNA): RNA polymerase copies a gene into messenger RNA in the nucleus.\n• Translation (mRNA → Protein): Ribosomes read 3-base codons; tRNA brings matching amino acids (20 standard amino acids) to assemble a protein.\n• Start codon: AUG (Methionine) · Stop codons: UAA, UAG, UGA.",
            "DNA template 3'-TAC-GGA-5' transcribes to mRNA 5'-AUG-CCU-3', which translates to Methionine (Start) – Proline.",
            ["dna", "rna", "protein", "genetics", "central-dogma", "codons"],
            True,
        ),
        (
            "ref-bio-metabolism",
            "biology",
            "Photosynthesis vs. Cellular Respiration",
            "Photosynthesis: 6 CO₂ + 6 H₂O + light → C₆H₁₂O₆ + 6 O₂   |   Respiration: C₆H₁₂O₆ + 6 O₂ → 6 CO₂ + 6 H₂O + ~30–32 ATP",
            "• Photosynthesis (chloroplasts): Converts light energy into chemical energy (glucose) and releases O₂.\n• Aerobic Respiration (cytoplasm + mitochondria): Breaks down glucose in 3 stages — Glycolysis (2 ATP), Citric Acid/Krebs Cycle (2 ATP), and Oxidative Phosphorylation (~26–28 ATP).\n• Anaerobic Fermentation: Without O₂, yields only 2 ATP/glucose (lactic acid in muscles; ethanol + CO₂ in yeast).",
            "Aerobic respiration yields ~15× more ATP per glucose than anaerobic fermentation, explaining why all-out sprinting builds fatigue in seconds while steady jogging lasts hours.",
            ["photosynthesis", "respiration", "atp", "metabolism", "glucose"],
            False,
        ),
        (
            "ref-bio-cell-division",
            "biology",
            "Mitosis vs. Meiosis & Mendelian Genetics",
            "Mitosis: 1 diploid (2n) → 2 identical diploid (2n)   |   Meiosis: 1 diploid (2n) → 4 unique haploid (n)",
            "• Mitosis (PMAT — Prophase, Metaphase, Anaphase, Telophase): Growth and tissue repair; produces identical somatic cells (46 chromosomes in humans).\n• Meiosis: Produces gametes (sperm/egg, 23 chromosomes each); crossing-over and independent assortment generate genetic diversity.\n• Mendelian inheritance: Dominant allele (A) masks recessive (a) in heterozygotes (Aa); Aa × Aa produces 1 AA : 2 Aa : 1 aa genotype (3:1 phenotype ratio).",
            "Two carrier parents (Aa × Aa) for a recessive trait have a 25% chance of an affected child (aa), 50% chance of a carrier (Aa), and 25% chance of unaffected non-carrier (AA).",
            ["mitosis", "meiosis", "genetics", "punnett", "chromosomes"],
            False,
        ),
        (
            "ref-bio-body-systems",
            "biology",
            "Major Human Body Systems & Homeostasis",
            "Homeostasis = dynamic internal balance (temp ~98.6 °F, blood pH 7.35–7.45, fasting glucose ~70–99 mg/dL)",
            "• Cardiovascular & Respiratory: Heart/vessels transport O₂, nutrients, hormones, and CO₂; lungs exchange gases across alveoli.\n• Nervous & Endocrine: Fast electrical/synaptic signaling (brain, spinal cord, nerves) vs. slower blood-borne hormones (thyroid, pancreas, adrenals).\n• Digestive & Urinary: Breaks down food and absorbs nutrients (GI tract, liver, pancreas); kidneys filter blood and balance water/electrolytes.\n• Immune & Musculoskeletal: Innate + adaptive defense (white blood cells, antibodies); bones, joints, and muscles provide structure and movement.",
            "Negative feedback loop: rising blood glucose triggers pancreatic beta cells to release insulin, signaling cells to absorb glucose until blood sugar returns to baseline.",
            ["anatomy", "physiology", "homeostasis", "body-systems", "biology"],
            False,
        ),
        (
            "ref-bio-taxonomy",
            "biology",
            "Taxonomy & Biological Classification",
            "Domain → Kingdom → Phylum → Class → Order → Family → Genus → Species",
            "• Mnemonic: \"Dear King Philip Came Over For Good Soup.\"\n• Three Domains of Life: Bacteria, Archaea (both prokaryotic), and Eukarya (protists, fungi, plants, animals).\n• Binomial nomenclature: Genus capitalized + species lowercase (e.g., Homo sapiens, Canis lupus familiaris).\n• Viruses: Acellular (DNA/RNA inside a protein capsid); require a host cell to replicate.",
            "Humans: Eukarya → Animalia → Chordata → Mammalia → Primates → Hominidae → Homo → Homo sapiens.",
            ["taxonomy", "classification", "domains", "species", "viruses"],
            False,
        ),
        # Chemistry
        (
            "ref-chem-periodic-table",
            "chemistry",
            "Periodic Table of Elements (Z = 1–118)",
            "1  2  3  4  5  6  7  8  9  10 11 12 13 14 15 16 17 18\nH                                                  He\nLi Be                               B  C  N  O  F  Ne\nNa Mg                               Al Si P  S  Cl Ar\nK  Ca Sc Ti V  Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr\nRb Sr Y  Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I  Xe\nCs Ba *  Hf Ta W  Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn\nFr Ra ** Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og\n*  La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu (57-71)\n** Ac Th Pa U  Np Pu Am Cm Bk Cf Es Fm Md No Lr (89-103)",
            "• Groups (columns 1–18): 1 Alkali metals · 2 Alkaline earth · 3–12 Transition metals · 17 Halogens · 18 Noble gases (full valence shell, inert).\n• Periods (rows 1–7): Number of electron shells; atomic number (Z) = number of protons.\n• Periodic trends: Atomic radius increases down & left; ionization energy and electronegativity increase up & right (Fluorine is highest at 3.98).",
            "Common atomic numbers & molar masses (g/mol): H(1) 1.01 · C(6) 12.01 · N(7) 14.01 · O(8) 16.00 · Na(11) 22.99 · Mg(12) 24.31 · Al(13) 26.98 · Si(14) 28.09 · P(15) 30.97 · S(16) 32.06 · Cl(17) 35.45 · K(19) 39.10 · Ca(20) 40.08 · Fe(26) 55.85 · Cu(29) 63.55 · Ag(47) 107.9 · Au(79) 197.0 · Pb(82) 207.2",
            ["periodic-table", "elements", "atomic-number", "molar-mass", "chemistry"],
            True,
        ),
        (
            "ref-chem-moles-stoich",
            "chemistry",
            "Moles, Avogadro's Number & Stoichiometry",
            "n = mass (g) / Molar_Mass (g/mol)   |   N_A = 6.022 × 10²³ particles/mol",
            "• 1 mole of any substance contains 6.022 × 10²³ atoms, molecules, or ions.\n• Molar mass of a compound equals the sum of the atomic masses of its elements.\n• Balanced equations give mole ratios — convert mass → moles → target moles → mass.\n• Limiting reactant: Whichever reactant runs out first caps the maximum theoretical yield.",
            "Water (H₂O) molar mass = 2(1.008) + 16.00 = 18.02 g/mol. So 36.04 g of water equals 36.04 / 18.02 = 2.00 moles (~1.20 × 10²⁴ molecules).",
            ["moles", "avogadro", "stoichiometry", "molar-mass", "chemistry"],
            True,
        ),
        (
            "ref-chem-ph-acids",
            "chemistry",
            "pH Scale, Acids, Bases & Household Safety",
            "pH = −log₁₀[H⁺]   |   pH + pOH = 14 (25 °C)   |   Acid < 7 · Neutral = 7 · Base > 7",
            "• Logarithmic scale: Every 1-unit shift in pH is a 10× change in [H⁺] concentration (pH 3 is 100× more acidic than pH 5).\n• Common benchmarks: Battery acid ~1 · Lemon/vinegar 2–3 · Coffee ~5 · Pure water 7 · Baking soda ~8.3 · Ammonia ~11 · Bleach ~12–13.\n• Neutralization: Acid + Base → Salt + Water (e.g., HCl + NaOH → NaCl + H₂O).\n• Household safety rule: NEVER mix bleach (NaOCl) with ammonia (creates toxic chloramine gas) or with vinegar/acids (creates toxic chlorine gas).",
            "A solution with [H⁺] = 1 × 10⁻⁴ M has pH = 4 (mildly acidic) and pOH = 10.",
            ["ph", "acids", "bases", "bleach", "safety", "chemistry"],
            False,
        ),
        (
            "ref-chem-solutions",
            "chemistry",
            "Solutions, Molarity & Dilution",
            "Molarity: M = moles_solute / Liters_solution   |   Dilution: C₁·V₁ = C₂·V₂",
            "• Concentration units: Molarity (mol/L), % w/v (g per 100 mL), ppm (≈ mg/L in water).\n• Dilution conserves total solute: C₁V₁ = C₂V₂ works with any consistent concentration and volume units (M, %, mL, oz).\n• Solubility rule: \"Like dissolves like\" — polar solvents (water) dissolve polar/ionic solutes; nonpolar solvents (oil, mineral spirits) dissolve nonpolar grease and waxes.",
            "To make 1,000 mL of 0.5% bleach sanitizing solution from 5% household bleach: V₁ = (0.5% × 1000 mL) / 5% = 100 mL bleach + 900 mL water.",
            ["molarity", "dilution", "solutions", "concentration", "chemistry"],
            False,
        ),
        (
            "ref-chem-gas-laws",
            "chemistry",
            "Ideal Gas Law & STP",
            "P·V = n·R·T   |   Combined: (P₁V₁)/T₁ = (P₂V₂)/T₂   |   R = 0.08206 L·atm/(mol·K) = 8.314 J/(mol·K)",
            "• Always use absolute temperature in Kelvin: K = °C + 273.15.\n• Boyle's Law (constant T): P₁V₁ = P₂V₂ (pressure and volume are inversely proportional).\n• Charles's Law (constant P): V₁/T₁ = V₂/T₂ (volume scales with Kelvin temperature).\n• STP (0 °C / 273.15 K, 1 atm): 1 mole of an ideal gas occupies ~22.4 L.",
            "Car tires filled to 35 psi (~49.7 psia) at 75 °F (297 K) drop in 35 °F (275 K) cold weather to ~49.7 × (275/297) ≈ 46.0 psia → ~31.3 psi gauge (~1 psi drop per 10 °F).",
            ["gas-laws", "ideal-gas", "pressure", "kelvin", "stp"],
            False,
        ),
        (
            "ref-chem-bonding",
            "chemistry",
            "Chemical Bonding & Reaction Types",
            "Ionic: electron transfer (metal + nonmetal)   |   Covalent: electron sharing (nonmetals)   |   Redox: OIL RIG",
            "• Ionic bonds: Electrostatic attraction between ions (e.g., Na⁺Cl⁻); high melting points, conduct electricity when dissolved.\n• Covalent bonds: Shared electrons — nonpolar (equal sharing, e.g., O₂, CH₄) or polar (unequal sharing, e.g., H₂O, enabling hydrogen bonding).\n• Redox mnemonic (OIL RIG): Oxidation Is Loss of electrons; Reduction Is Gain of electrons.\n• Endothermic vs. Exothermic: Endothermic absorbs heat (ΔH > 0, feels cold, e.g., instant cold packs); exothermic releases heat (ΔH < 0, feels hot, e.g., combustion).",
            "Rusting iron (4 Fe + 3 O₂ → 2 Fe₂O₃) is a slow exothermic redox reaction where iron is oxidized (loses electrons) and oxygen is reduced.",
            ["bonding", "ionic", "covalent", "redox", "reactions", "chemistry"],
            False,
        ),
        # Home Improvement
        (
            "ref-hi-condo-hoa",
            "home-improvement",
            "Condo & HOA Renovation Checklist (Before Starting)",
            "Cosmetic (paint, hardware, fixtures): usually no HOA approval   |   Flooring / Plumbing / Electrical / Walls: check HOA + permits",
            "• Know your boundary: Condo owners typically own \"studs-in\" (paint, flooring, cabinets, appliances, interior non-load-bearing walls); HOA owns exterior, roof, windows, and shared risers.\n• Get written HOA approval before changing hard flooring (acoustic IIC/STC proof), moving plumbing/electrical, or altering walls.\n• Contractor requirements: Most HOAs require a licensed/insured contractor with a Certificate of Insurance (COI) naming the HOA, weekday work hours (e.g., 8 AM–5 PM), and elevator/hallway floor protection.\n• Locate your unit main water shutoff valve and electrical subpanel before any DIY project.",
            "Swapping cabinet pulls, faucets, or painting walls is usually DIY-friendly without HOA review; replacing carpet with LVP/wood almost always requires HOA approval of the underlayment acoustic rating.",
            ["condo", "hoa", "permits", "renovation", "checklist"],
            True,
        ),
        (
            "ref-hi-paint-sheens",
            "home-improvement",
            "Paint Coverage, Sheens & 2BR Condo Estimates",
            "1 gal ≈ 350–400 sq ft (1 coat)   |   Wall Area ≈ Perimeter × Height − Doors/Windows   |   2BR Condo (900–1,200 sq ft): ~6–8 gal walls (2 coats)",
            "• Ceilings: Flat / Matte (hides roller marks and drywall flaws).\n• Living room & bedrooms: Eggshell or Matte washable (low glare, wipeable).\n• Kitchen, bathrooms & hallways: Satin (better moisture and scrub resistance).\n• Trim, doors & baseboards: Semi-Gloss (durable, easy to wipe scuffs).\n• Primer rules: Always prime bare drywall, dark-to-light color changes, water/smoke stains (shellac/oil stain-blocking primer), and glossy cabinets before painting.",
            "A 12 × 14 ft bedroom with 8 ft ceilings has 52 ft perimeter × 8 ft = 416 sq ft of wall. Minus ~56 sq ft for door/window = 360 sq ft → 1 gallon covers 1 coat (~2 gallons for 2 full coats).",
            ["paint", "sheen", "coverage", "primer", "condo"],
            True,
        ),
        (
            "ref-hi-wall-mounting",
            "home-improvement",
            "Wall Mounting, Studs & Drywall Anchors (Condo Walls)",
            "Stud spacing: 16 in OC (standard) or 24 in OC   |   Plastic plug: ~10–25 lb   |   Self-drilling: ~30–50 lb   |   Snap toggle: ~75–100+ lb",
            "• Check stud type first: Wood-frame condos use wood studs (standard lag bolts/screws); mid/high-rise condos often use steel/metal studs (require snap toggles like Toggler Snaptoggle, NOT wood lag screws).\n• Heavy loads (TVs, floating shelves, mirrors): Anchor into at least 2 studs whenever possible; never hang a full-motion TV mount on drywall anchors alone.\n• Party walls (shared with neighbors): Often double-layer 5/8 in Type X fire-rated drywall or concrete/CMU — avoid deep cutouts that compromise fire/sound barriers.\n• Safe drilling zones: Avoid drilling directly above/below outlets, switches, or plumbing fixtures where wires and pipes run vertically.",
            "Mounting a 55 in TV (~40 lb) on metal studs: use 4 × 1/4 in steel snap toggles through the metal stud flanges rather than standard wood lag bolts, which strip out of thin-gauge steel.",
            ["studs", "drywall", "anchors", "tv-mount", "condo"],
            False,
        ),
        (
            "ref-hi-flooring-acoustics",
            "home-improvement",
            "Condo Flooring, Underlayment & Soundproofing (IIC / STC)",
            "HOA Acoustic Target: typically IIC ≥ 50–70 & STC ≥ 50+   |   Expansion Gap: 1/4–3/8 in around perimeter   |   Order +10% waste",
            "• IIC (Impact Insulation Class) measures footsteps/dropped objects; STC (Sound Transmission Class) measures airborne noise like voices/TV. Most condo HOAs require spec-sheet proof before installing hard flooring.\n• LVP (Luxury Vinyl Plank, 5–8 mm rigid core SPC): Waterproof, scratch-resistant, easy floating install; verify attached pad + extra cork/rubber underlayment meets HOA IIC.\n• Engineered hardwood: Real wood top layer, more stable than solid hardwood over concrete slabs; solid hardwood is rarely allowed over condo concrete.\n• Concrete subfloors: Require a 6-mil poly vapor barrier and floor leveling (within 3/16 in over 10 ft) so floating clicks do not flex or squeak.",
            "A 1,000 sq ft 2BR condo replacing 750 sq ft of flooring (living + 2 bedrooms) should order 750 × 1.10 = 825 sq ft of planks plus matching transition strips and baseboards/quarter-round.",
            ["flooring", "lvp", "underlayment", "iic", "stc", "soundproofing"],
            False,
        ),
        (
            "ref-hi-plumbing-moisture",
            "home-improvement",
            "Plumbing, Caulking & Leak Prevention (Condo Essentials)",
            "Wet areas (tub/shower/sink): 100% Silicone   |   Trim/baseboards: Paintable Acrylic Latex   |   Bath Fan: ≥1 CFM per sq ft",
            "• Water leaks are the #1 condo liability (damage flows into units below): place smart water-leak sensors under kitchen/bath sinks, dishwasher, fridge ice line, laundry, and water heater.\n• Supply lines: Replace rubber washing-machine hoses and plastic toilet/sink lines with braided stainless steel lines every 5–10 years; exercise quarter-turn angle stops yearly.\n• Caulking rule: Completely scrape old moldy caulk, wipe with isopropyl alcohol, let dry, then apply 100% silicone at tub/tile joints (leave bottom of toilet flange back uncaulked so leaks show early).\n• Moisture control: Run bathroom exhaust fans during showers and 20 min after; clean dryer lint ducts annually (condo runs are often long).",
            "A 60 sq ft condo bathroom needs at least a 60–80 CFM quiet exhaust fan (≤1.5 sones) paired with a humidity-sensing or countdown timer switch to prevent mildew.",
            ["plumbing", "caulk", "silicone", "leaks", "moisture", "condo"],
            False,
        ),
        (
            "ref-hi-lighting-roi",
            "home-improvement",
            "Lighting, Electrical Basics & High-ROI Condo Upgrades",
            "Living/Bedrooms: 2700K–3000K   |   Kitchen/Bath: 3000K–4000K   |   CRI ≥ 90   |   GFCI: within 6 ft of sinks/wet areas",
            "• Layered lighting: Combine overhead ambient light, task lighting (under-cabinet LED strips, vanity sconces), and warm lamps to make a 2BR condo feel larger.\n• Smart switches & dimmers: Use LED-compatible dimmers (CL/ELV rated) to avoid flicker; verify whether switch boxes have a neutral (white) wire before buying smart switches.\n• Highest-ROI low-disruption upgrades: Fresh neutral paint, matching matte/brushed cabinet hardware, modern faucets & showerheads, recessed/flush LED fixtures, and modular closet organizers.\n• Small-space wins: Pocket/sliding closet doors, wall-mounted shelving, under-cabinet organizers, and weatherstripping the unit entry door (cuts hallway noise and drafts).",
            "Swapping builder-grade 5000K harsh bulbs and boob-lights for 3000K CRI-90+ low-profile LED flush mounts + dimmers transforms a 2BR condo in an afternoon with zero HOA approval.",
            ["lighting", "led", "electrical", "gfci", "upgrades", "roi", "condo"],
            False,
        ),
        # Health & First Aid
        (
            "ref-health-child-tooth",
            "health-first-aid",
            "Knocked-Out or Broken Tooth (Baby vs. Permanent)",
            "Baby Tooth: Do NOT reinsert (risks adult bud)   |   Permanent Tooth: Hold crown only, rinse gently, reinsert or store in cold milk (<30–60 min)",
            "• Baby (primary) tooth knocked out: Do NOT try to push it back in — doing so can damage the developing permanent tooth underneath. Control bleeding with damp gauze, apply a cold compress to the lip/cheek, and call your pediatric dentist.\n• Permanent tooth knocked out (dental emergency): Pick up by the crown (white chewing surface) only — never touch the root. Gently rinse dirt with milk or saline (do not scrub), reinsert if child is calm/cooperative, or store in cold milk / saliva / Save-A-Tooth and see a dentist within 30–60 min.\n• Chipped or displaced tooth: Rinse mouth with warm water, save any broken pieces in milk or water, apply a cold compress for swelling, and call the dentist.\n• Lip, gum, or tongue cuts: Bleed heavily due to rich blood supply; apply firm pressure with clean damp gauze or a cold popsicle for 10 min. Seek care if a cut crosses the lip border, gapes open, or will not stop bleeding.",
            "Toddler falls and knocks out a front baby tooth: press damp gauze to the gum for 5–10 min, offer a cold compress or popsicle, do NOT reinsert the tooth, and call the pediatric dentist to check the socket.",
            ["toddler", "child", "tooth", "dental", "first-aid"],
            False,
        ),
        (
            "ref-health-child-nosebleed-foreign",
            "health-first-aid",
            "Nosebleeds & Objects in Nose / Ear / Swallowed",
            "Nosebleed: Lean FORWARD + pinch soft nose 10–15 min   |   Button Battery or 2+ Magnets Swallowed: ER IMMEDIATELY",
            "• Nosebleeds: Sit child upright leaning slightly forward (never tilt head back, which causes swallowing blood and vomiting). Pinch the soft lower nostrils continuously for 10–15 min without peeking; seek care if bleeding lasts >20 min or follows a hard head injury.\n• Object in nose or ear: Do NOT poke with tweezers or cotton swabs (pushes it deeper). Have a clinic remove it; a button battery in the nose or ear is an immediate ER emergency.\n• Swallowed button battery (ER immediately): Can burn the esophagus in under 2 hours. For children ≥12 months who swallowed a lithium coin battery within 12 hrs, guidelines allow 2 tsp (10 mL) of honey every 10 min en route to the ER (NEVER give honey to infants <12 mo).\n• Swallowed high-powered magnets (2+ magnets or magnet + metal): ER immediately — magnets can pinch bowel walls together.",
            "For a routine toddler nosebleed, set a 10-minute timer while pinching the soft part of the nose forward and reading a book — releasing early to check restarts bleeding.",
            ["toddler", "child", "nosebleed", "button-battery", "foreign-object", "first-aid"],
            False,
        ),
        (
            "ref-health-child-febrile-seizure",
            "health-first-aid",
            "Febrile Seizures & Child Breathing Red Flags (Croup)",
            "Febrile Seizure: Lay on side · Time it · Nothing in mouth · Call 911 if >5 min",
            "• Febrile seizures (ages ~6 mo–5 yr, triggered by rapid fever rise): Usually last 1–3 min and rarely cause harm. Place child on their side on a safe surface, clear nearby objects, time the episode, and never restrain or put anything in their mouth.\n• Call 911 if: seizure lasts >5 min, child has trouble breathing or turns blue, it is a first seizure with stiff neck/extreme lethargy, or child does not wake up normally afterward.\n• Croup (\"barking seal\" cough): Try 15–20 min of steamy bathroom air or cool night air; keep child calm because crying worsens airway swelling.\n• Breathing red flags (ER/911): Ribs or neck sucking in with each breath (retractions), nostrils flaring, grunting, high-pitched squeak (stridor) while resting calmly, or blue/gray lips.",
            "If a toddler with a 102 °F fever has a 90-second shaking episode, lay them on their side, start a phone timer, and call the pediatrician once it stops (or 911 immediately if it passes 5 minutes).",
            ["toddler", "child", "febrile-seizure", "croup", "breathing", "first-aid"],
            False,
        ),
        (
            "ref-health-child-bites-stings-splinters",
            "health-first-aid",
            "Insect Stings, Animal Bites, Splinters & Ticks",
            "Bee Sting: Scrape stinger flat (do not squeeze)   |   Tick: Fine tweezers close to skin, pull straight up",
            "• Bee/wasp stings: Scrape a bee stinger out sideways with a credit card edge (squeezing with tweezers injects more venom). Wash, apply a cold pack, and use weight-dosed OTC pain relief or hydrocortisone/antihistamine for itching; watch for anaphylaxis.\n• Splinters: Wash with soap and water; pull along the entry angle with alcohol-cleaned fine tweezers. Leave deep or glass splinters for a clinic.\n• Ticks: Grasp close to skin with fine-tipped tweezers and pull straight up with steady pressure (no twisting, petroleum jelly, or matches). Wash area and note date/rash.\n• Animal or human bites breaking skin: Wash thoroughly with soap and running water for 5+ min and call the pediatrician (cat and human puncture bites often need antibiotics).",
            "After removing a deer tick from a child, photograph it and note how long it was attached — Lyme transmission risk rises primarily after 36+ hours of attachment.",
            ["toddler", "child", "stings", "ticks", "splinters", "bites", "first-aid"],
            False,
        ),
        (
            "ref-health-child-eye-bumps",
            "health-first-aid",
            "Eye Flush, Head Bumps (\"Goose Eggs\") & Nursemaid's Elbow",
            "Eye Irritant/Chemical: Flush lukewarm water 15 min (inner → outer corner)   |   Head Bump: Monitor 24–48 hrs",
            "• Soap, sand, or chemical in eye: Stop child from rubbing the eye. Flush continuously with lukewarm tap water or saline from inner corner outward for 15 min (wrap toddler in a towel if needed); call Poison Control or ER for any household chemical.\n• Forehead/scalp \"goose egg\": Swells fast because scalp vessels are superficial. Apply wrapped ice 15–20 min; seek ER for vomiting >1×, worsening headache, unequal pupils, confusion, inconsolable crying, or falls >3 ft (infant) / >5 ft (toddler).\n• Nursemaid's elbow (pulled elbow, ages 1–4): Caused by yanking or swinging a toddler by the hand/wrist — child refuses to move the arm and holds it slightly bent against belly. Do NOT try to pop it back yourself; urgent care or pediatrician fixes it in seconds.",
            "Never swing a toddler by their hands or lift them onto a curb by one arm — lift under the armpits instead to prevent nursemaid's elbow.",
            ["toddler", "child", "eye-flush", "head-bump", "nursemaids-elbow", "first-aid"],
            False,
        ),
        (
            "ref-health-child-poison-choking-hazards",
            "health-first-aid",
            "Toddler Poisoning & Choking Prevention",
            "US Poison Control: 1-800-222-1222   |   Choking Rule: Quarter grapes/tomatoes lengthwise; <4 yr avoid whole nuts, popcorn, hot dogs",
            "• Suspected ingestion (meds, detergent pods, plants, cleaners): Stay calm, wipe residue from mouth, grab the container, and call Poison Control (1-800-222-1222) immediately. Call 911 if child is unconscious, seizing, or struggling to breathe. Never induce vomiting.\n• Top food choking hazards (<4 yr): Whole grapes, cherry tomatoes, hot dogs, raw carrots/apples, popcorn, nuts/seeds, thick globs of peanut butter, hard/sticky candy. Cut round foods into lengthwise quarters.\n• Top household hazards: Laundry/dishwasher pods, button batteries, water beads (expand in gut), small magnets, coins, and adult medications in purses or nightstands.",
            "Keep the exact bottle or package in hand when calling Poison Control — knowing the active ingredient, concentration, and estimated amount swallowed lets them quickly confirm whether home observation is safe.",
            ["toddler", "child", "poison", "choking-hazards", "safety", "first-aid"],
            False,
        ),
    ]
    items = [
        {
            "id": iid,
            "categoryId": cid,
            "title": title,
            "formula": formula,
            "body": body,
            "example": example,
            "tags": tags,
            "pinned": pinned,
            "createdAt": None,
            "updatedAt": None,
        }
        for iid, cid, title, formula, body, example, tags, pinned in starter_items
    ]
    return {
        "version": 1,
        "updatedAt": None,
        "categories": categories,
        "items": items,
    }


def default_shopping_data() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "stores": [
            "Grocery",
            "Warehouse Club",
            "Target",
            "Pharmacy",
            "Hardware",
            "Other",
        ],
        "defaults": [
            {"id": "def-milk", "name": "Milk", "store": "Grocery", "qty": "", "notes": ""},
            {"id": "def-eggs", "name": "Eggs", "store": "Grocery", "qty": "", "notes": ""},
            {"id": "def-bread", "name": "Bread", "store": "Grocery", "qty": "", "notes": ""},
            {"id": "def-bananas", "name": "Bananas", "store": "Grocery", "qty": "", "notes": ""},
            {"id": "def-spinach", "name": "Spinach / Greens", "store": "Grocery", "qty": "", "notes": ""},
            {"id": "def-chicken", "name": "Chicken", "store": "Grocery", "qty": "", "notes": ""},
            {"id": "def-paper-towels", "name": "Paper Towels", "store": "Warehouse Club", "qty": "", "notes": ""},
            {"id": "def-toilet-paper", "name": "Toilet Paper", "store": "Warehouse Club", "qty": "", "notes": ""},
            {"id": "def-trash-bags", "name": "Trash Bags", "store": "Warehouse Club", "qty": "", "notes": ""},
            {"id": "def-dish-soap", "name": "Dish Soap", "store": "Warehouse Club", "qty": "", "notes": ""},
            {"id": "def-laundry", "name": "Laundry Detergent", "store": "Warehouse Club", "qty": "", "notes": ""},
            {"id": "def-hand-soap", "name": "Hand Soap", "store": "Target", "qty": "", "notes": ""},
            {"id": "def-storage-bags", "name": "Food Storage Bags", "store": "Target", "qty": "", "notes": ""},
            {"id": "def-toothpaste", "name": "Toothpaste", "store": "Pharmacy", "qty": "", "notes": ""},
            {"id": "def-batteries", "name": "AA / AAA Batteries", "store": "Hardware", "qty": "", "notes": ""},
        ],
        "items": [],
    }


def default_food_reviews_data() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "reviews": [],
    }


def default_diary_data() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "entries": [],
    }


def default_exercises_starter_routines() -> list[dict]:
    starters = [
        (
            "ex-starter-zone2-run",
            "Easy Zone 2 Run",
            "Running",
            ["Running"],
            30,
            "Easy",
            "Aerobic Base / Cardio",
            (
                "Warm-up (5 min): Brisk walk into easy jog.\n"
                "Main Set (20 min): Steady conversational pace (Zone 2 — able to speak in short sentences).\n"
                "Cool-down (5 min): Easy walk + calf & hamstring stretch."
            ),
            ["running", "zone2", "cardio", "aerobic"],
            True,
        ),
        (
            "ex-starter-run-intervals",
            "Running Intervals (1-Min Repeats)",
            "Running",
            ["Running"],
            25,
            "Hard",
            "VO2 Max / Running Speed",
            (
                "Warm-up (5 min): Easy jog + 2 × 20s light strides.\n"
                "Main Set (15 min): 8 rounds of 1 min brisk/threshold run + 1 min easy jog or walk recovery.\n"
                "Cool-down (5 min): Easy walk + hip flexor & calf stretch."
            ),
            ["running", "intervals", "hiit", "cardio"],
            False,
        ),
        (
            "ex-starter-cycle-endurance",
            "Zone 2 Endurance Ride",
            "Indoor Cycle",
            ["Indoor Cycle"],
            35,
            "Easy",
            "Aerobic Base / Low-Impact Cardio",
            (
                "Warm-up (5 min): Light resistance, smooth cadence (80–90 RPM).\n"
                "Main Set (25 min): Steady moderate resistance at conversational effort (Zone 2, 75–90 RPM).\n"
                "Cool-down (5 min): Easy spin, drop resistance gradually."
            ),
            ["indoor-cycle", "zone2", "cardio", "low-impact"],
            True,
        ),
        (
            "ex-starter-cycle-hiit",
            "20-Min HIIT Spin Intervals",
            "Indoor Cycle",
            ["Indoor Cycle"],
            20,
            "Hard",
            "Conditioning / Legs & Cardio",
            (
                "Warm-up (4 min): Easy spin with 2 short 15s pickups.\n"
                "Main Set (12 min): 8 rounds of 30s hard climb/sprint + 60s easy recovery spin.\n"
                "Cool-down (4 min): Light resistance spin + quad & glute stretch."
            ),
            ["indoor-cycle", "hiit", "intervals", "express"],
            False,
        ),
        (
            "ex-starter-upper-db-bar",
            "Upper Body Push & Pull (Dumbbells + Pull-Up Bar)",
            "Strength (Dumbbells)",
            ["Adjustable Dumbbells (up to 50 lbs)", "Pull-Up Bar"],
            30,
            "Moderate",
            "Back, Chest, Shoulders & Arms",
            (
                "Warm-up (3 min): Arm circles, band/scapular pull-ups (2×6), light overhead presses.\n"
                "1. Pull-Ups or Chin-Ups: 3 × 5–10 reps (or slow 4s negatives / assisted)\n"
                "2. Dumbbell Floor Press or Bench Press: 3 × 8–12 (25–50 lbs each)\n"
                "3. One-Arm Dumbbell Row: 3 × 10/side (30–50 lbs)\n"
                "4. Dumbbell Overhead Press: 3 × 8–10 (20–35 lbs each)\n"
                "Finisher (2 rounds): Hammer Curls (10–12 @ 15–30 lbs) + Lateral Raises (12 @ 10–20 lbs)"
            ),
            ["strength", "upper-body", "dumbbells", "pull-up-bar"],
            True,
        ),
        (
            "ex-starter-lower-db",
            "Lower Body Dumbbell Strength",
            "Strength (Dumbbells)",
            ["Adjustable Dumbbells (up to 50 lbs)"],
            30,
            "Moderate",
            "Quads, Hamstrings & Glutes",
            (
                "Warm-up (4 min): Bodyweight squats (15), hip hinges (10), alternating lunges (10).\n"
                "1. Dumbbell Goblet Squat: 3 × 10–12 (single 35–50 lb DB)\n"
                "2. Dumbbell Romanian Deadlift (RDL): 3 × 10 (30–50 lbs each)\n"
                "3. Reverse Lunges or Split Squats: 3 × 8–10/leg (15–35 lbs each)\n"
                "4. Weighted Glute Bridge or Standing Calf Raises: 3 × 15 (35–50 lbs)\n"
                "Rest 60–90s between sets."
            ),
            ["strength", "lower-body", "legs", "dumbbells"],
            False,
        ),
        (
            "ex-starter-fullbody-express",
            "20-Min Express Full-Body Circuit",
            "Hybrid / Full Body",
            ["Adjustable Dumbbells (up to 50 lbs)", "Pull-Up Bar", "Bodyweight"],
            20,
            "Moderate",
            "Full Body (Busy-Day Routine)",
            (
                "3 rounds, 45–60s rest between exercises (90s between rounds):\n"
                "• Dumbbell Goblet Squat: 12 reps (30–50 lbs)\n"
                "• Push-Ups or Dumbbell Floor Press: 10–15 reps\n"
                "• Pull-Ups or One-Arm DB Row: 6–10 reps\n"
                "• Dumbbell Romanian Deadlift: 10 reps (25–45 lbs each)\n"
                "• Hanging Knee Raises or Plank: 10 reps / 40s"
            ),
            ["full-body", "express", "dumbbells", "pull-up-bar"],
            True,
        ),
        (
            "ex-starter-pullup-core",
            "Pull-Up Bar & Core Builder",
            "Pull-Up Bar & Calisthenics",
            ["Pull-Up Bar", "Bodyweight"],
            15,
            "Moderate",
            "Back, Grip & Core",
            (
                "1. Scapular Pull-Ups: 2 × 8 (controlled pause at top)\n"
                "2. Pull-Ups or Chin-Ups: 4 sets leaving 1–2 reps in reserve (90s rest)\n"
                "3. Dead Hangs: 2 × 30–45s (grip strength & shoulder decompression)\n"
                "4. Hanging Knee or Leg Raises: 3 × 8–12\n"
                "5. Side Planks or Hollow Body Hold: 2 × 30s/side"
            ),
            ["pull-up-bar", "calisthenics", "core", "grip"],
            False,
        ),
        (
            "ex-starter-mobility",
            "10-Min Post-Workout Stretch & Mobility",
            "Core & Mobility",
            ["Pull-Up Bar", "Bodyweight"],
            10,
            "Easy",
            "Recovery / Hips, Shoulders & Back",
            (
                "• Easy Dead Hang (pull-up bar): 30s (relax shoulders, breathe slowly)\n"
                "• World's Greatest Stretch: 5/side\n"
                "• Half-Kneeling Hip Flexor Stretch: 45s/side\n"
                "• Seated or Standing Hamstring + Calf Stretch: 45s/side\n"
                "• Thoracic Open-Book Rotations: 6/side\n"
                "• Child's Pose with 5 slow deep breaths"
            ),
            ["mobility", "recovery", "stretching"],
            False,
        ),
    ]
    return [
        {
            "id": rid,
            "title": title,
            "category": cat,
            "equipment": equip,
            "durationMin": dur,
            "difficulty": diff,
            "targetMuscles": focus,
            "body": body,
            "tags": tags,
            "pinned": pinned,
            "doneCount": 0,
            "lastDoneAt": None,
            "createdAt": None,
            "updatedAt": None,
        }
        for (rid, title, cat, equip, dur, diff, focus, body, tags, pinned) in starters
    ]


def default_exercises_data() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "equipment": [
            "Running",
            "Indoor Cycle",
            "Adjustable Dumbbells (up to 50 lbs)",
            "Pull-Up Bar",
            "Bodyweight",
        ],
        "notes": "",
        "routines": default_exercises_starter_routines(),
        "logs": [],
    }


def default_mental_health_data() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "entries": [],
        "spirals": [],
    }


def default_intimacy_starter_ideas() -> list[dict]:
    items = [
        ("Slow Blindfold Sensory Massage", "Sensory", 2, "Warm oil, soft music, and slow touch while one partner is blindfolded so every sensation is amplified."),
        ("Temperature Play (Ice & Warmth)", "Sensory", 3, "Alternate an ice cube or chilled spoon with warm breath or warm massage oil across sensitive areas."),
        ("Hands-Off Tease (10-Minute Rule)", "Foreplay & Tease", 2, "Kissing and teasing only for 10 full minutes—no rushing ahead until the timer goes off."),
        ("Flirty Strangers at a Bar / Lounge", "Roleplay", 2, "Arrive separately or sit apart, buy each other a drink, and flirt like you just met before heading back."),
        ("Take Turns Being Completely in Charge", "Foreplay & Tease", 3, "Flip a coin: the winner directs the entire pace, positions, and vibe for the night while the other surrenders control."),
        ("Lights On & Mirror Play", "Positions & Variety", 3, "Keep soft warm lighting on and position near a mirror so you can watch each other the whole time."),
        ("Steamy Shower Together", "New Setting", 2, "Wash each other slowly with hot water and plenty of lather before moving to the bed."),
        ("Whispered Fantasy Swap", "Foreplay & Tease", 2, "Trade turns whispering one fantasy or favorite memory in the other's ear with the lights low."),
        ("7-Minute Morning Quickie", "Quickie", 2, "Set the tone for the day with a spontaneous, high-energy quickie before getting out of bed."),
        ("Silk Scarf / Light Restraints", "Toys & Props", 3, "Use a soft scarf or tie to gently keep one partner's wrists together while the other takes their time."),
        ("Dress-Up Date Night In", "Date Night", 1, "Put on your favorite outfits, pour a drink, phones in another room, and slow-dance before heading to the bedroom."),
        ("Out-of-the-Bedroom Surprise", "New Setting", 3, "Pick a different room in the house—couch, kitchen counter, or hallway—for a spontaneous change of scenery."),
        ("Mutual Toy Exploration", "Toys & Props", 3, "Bring a vibrator or favorite toy into foreplay and let the other partner control the speed and placement."),
        ("All-Day Flirty Text Build-Up", "Foreplay & Tease", 2, "Send 2–3 teasing texts throughout the day describing exactly what you want to do once you're alone tonight."),
        ("Slow-Motion Only", "Sensory", 1, "Commit to moving at half your usual speed for the entire session—deep eye contact, lingering kisses, zero rush."),
        ("3-Position Tour", "Positions & Variety", 3, "Pick three different positions (including one you rarely do) and switch every few minutes."),
        ("Hotel Room Getaway Energy", "New Setting", 2, "Fresh sheets, dim lamp, do-not-disturb vibe—treat tonight like a weekend hotel stay with zero chore talk."),
        ("Guided Touch Tour", "Sensory", 2, "Place your hand over your partner's hand and guide them with exact pressure, rhythm, and speed for 5 minutes, then swap."),
        ("Truth or Dare: Bedroom Edition", "Date Night", 3, "Alternate asking one bold truth or giving one playful physical dare for 5 rounds before moving to the main event."),
        ("Pre-Negotiated Fantasy Night", "Roleplay", 4, "Spend 5 minutes beforehand agreeing on a bold fantasy, a safeword, and any props, then go all-in on acting it out."),
    ]
    return [
        {
            "id": f"starter-{idx}",
            "title": title,
            "category": cat,
            "spiceLevel": spice,
            "status": "want_to_try",
            "notes": notes,
            "addedBy": "starter",
            "votes": {},
        }
        for idx, (title, cat, spice, notes) in enumerate(items, start=1)
    ]


def default_intimacy_data() -> dict:
    return {
        "version": 1,
        "updatedAt": None,
        "starterSeeded": True,
        "goals": {
            "targetCount": 2,
            "period": "week",
            "checkInNotes": "",
            "preferences": "",
            "updatedAt": None,
        },
        "entries": [],
        "ideas": default_intimacy_starter_ideas(),
    }


def build_sync_digest(hh: dict, days: int = 7) -> dict:
    cutoff_dt = datetime.now().astimezone() - timedelta(days=max(1, min(30, days)))
    cutoff_iso = cutoff_dt.isoformat(timespec="seconds")

    hist = load_history_file(SHARED_HISTORY_FILE).get("entries") or []
    recent_hist = [e for e in hist if str(e.get("timestamp") or "") >= cutoff_iso]

    meals = load_json(MEALS_FILE, {})
    open_groceries = [g for g in (meals.get("groceryList") or []) if isinstance(g, dict) and not g.get("checked")]

    prios = load_json(PRIORITIES_FILE, {})
    active_prios = [g for g in (prios.get("goals") or []) if isinstance(g, dict) and g.get("bucket") == "active"]

    conflicts = load_json(CONFLICTS_FILE, {}).get("conflicts") or []
    needs_disc = [c for c in conflicts if isinstance(c, dict) and c.get("status") in ("Needs Discussion", "Experimenting")]

    maint = load_json(MAINTENANCE_FILE, {})
    today_s = today_local()
    soon_s = (date.today() + timedelta(days=7)).isoformat()
    maint_due = [
        t for t in (maint.get("tasks") or [])
        if isinstance(t, dict) and not t.get("paused") and str(t.get("nextDue") or "") and str(t.get("nextDue")) <= soon_s
    ]
    maint_overdue = [t for t in maint_due if str(t.get("nextDue")) < today_s]

    child = load_json(get_child_file(hh), {})
    child_name = str(child.get("childName") or get_dependent(hh).get("displayName") or "Child")
    recent_child_events = [e for e in recent_hist if e.get("area") == "child"]

    suggested: list[str] = []
    if active_prios:
        top_titles = ", ".join(_trunc(g.get("title"), 38) for g in active_prios[:2])
        suggested.append(f"Check realistic progress on active priorities ({len(active_prios)}/{prios.get('maxActive', 3)}): {top_titles}")
    if open_groceries:
        sample = ", ".join(_trunc(g.get("item"), 22) for g in open_groceries[:4])
        suggested.append(f"Confirm next week's batch meal + {len(open_groceries)} open groceries ({sample})")
    if needs_disc:
        suggested.append(f"Review open experiment/topic: {_trunc(needs_disc[0].get('title'), 60)}")
    elif recent_child_events:
        suggested.append(f"Review {child_name} updates ({len(recent_child_events)} logged this week) & adjust next 30-day rhythm if needed")
    if maint_due:
        sample_m = ", ".join(_trunc(t.get("title"), 28) for t in maint_due[:3])
        suggested.append(f"Home maintenance due soon ({len(maint_due)}): {sample_m}")

    return {
        "generatedAt": now_iso(),
        "windowDays": days,
        "since": cutoff_iso[:10],
        "counts": {
            "recentEvents": len(recent_hist),
            "childEvents": len(recent_child_events),
            "openGroceries": len(open_groceries),
            "activePriorities": len(active_prios),
            "maxActive": int(prios.get("maxActive") or 3),
            "conflictsNeedsDiscussion": len(needs_disc),
            "maintenanceDueSoon": len(maint_due),
            "maintenanceOverdue": len(maint_overdue),
        },
        "activePriorities": [{"title": g.get("title"), "nextAction": g.get("nextAction", "")} for g in active_prios],
        "recentHighlights": [
            {"timestamp": e.get("timestamp"), "area": e.get("area"), "category": e.get("category"), "summary": e.get("summary")}
            for e in recent_hist[:10]
        ],
        "suggestedBullets": suggested[:4],
    }


def run_global_search(hh: dict, user: str, member: dict | None, query: str, limit: int = 30, respect_ai_consent: bool = False) -> list[dict]:
    q = str(query or "").strip().lower()
    if len(q) < 2:
        return []
    hits: list[dict] = []
    restricted_pages = set(get_ai_consent_pages(hh, user)) if respect_ai_consent else set()
    child_mode = is_child_profile(hh, user)
    child_allowed = get_child_allowed_pages(hh, user) if child_mode else None

    def maybe_add(title: str, snippet: str, href: str, area: str, scope: str = "shared"):
        if respect_ai_consent and normalize_ai_consent_page_key(href) in restricted_pages:
            return
        if child_mode:
            if scope != "shared":
                return
            hp = "/" + str(href or "").split("#", 1)[0].split("?", 1)[0].lstrip("/")
            if hp not in (child_allowed or set()):
                return
        hay = f"{title} {snippet} {area}".lower()
        if q in hay:
            hits.append({"title": _trunc(title, 72), "snippet": _trunc(snippet, 110), "href": href, "area": area, "scope": scope})

    # Shared: Priorities
    for g in (load_json(PRIORITIES_FILE, {}).get("goals") or []):
        if isinstance(g, dict):
            maybe_add(g.get("title", ""), f"[{g.get('bucket', '')}] {g.get('why', '')} {g.get('nextAction', '')}", "priorities.html", "Priority Goals")

    # Shared: Child
    child = load_json(get_child_file(hh), {})
    dep_name = str(child.get("childName") or get_dependent(hh).get("displayName") or "Child")
    c_prof = child.get("profile") if isinstance(child.get("profile"), dict) else {}
    for pk, plbl in (
        ("birthDate", "Birthdate"),
        ("nickname", "Nickname"),
        ("bloodType", "Blood Type"),
        ("allergies", "Allergies"),
        ("pediatrician", "Pediatrician"),
        ("clothingSize", "Clothing Size"),
        ("shoeSize", "Shoe Size"),
        ("diaperSize", "Diaper Size"),
        ("emergencyContact", "Emergency Contact"),
        ("notes", "Profile Notes"),
    ):
        if c_prof.get(pk):
            maybe_add(f"{dep_name} — {plbl}", str(c_prof[pk]), "child.html", dep_name)
    for cf in (child.get("facts") or []):
        if isinstance(cf, dict):
            maybe_add(f"{dep_name} Fact: {cf.get('label', '')}", f"[{cf.get('category', 'General')}] {cf.get('value', '')}", "child.html", dep_name)
    for gr in (child.get("growthLog") or []):
        if isinstance(gr, dict):
            maybe_add(f"{dep_name} Growth ({gr.get('date', '')})", f"Weight {gr.get('weightLbs', '—')} lbs · Length/Height {gr.get('heightIn', '—')} in · {gr.get('notes', '')}", "child.html", dep_name)
    for m in (child.get("wordAndMilestoneLog") or []):
        if isinstance(m, dict):
            maybe_add(f"{dep_name} ({m.get('type', 'Log')})", f"{m.get('date', '')}: {m.get('entry', '')} {m.get('notes', '')}", "child.html?tab=milestones", dep_name)
    for u in (child.get("upcomingMilestones") or []):
        if isinstance(u, dict):
            steps_txt = " · ".join(str(s) for s in (u.get("encourageSteps") or []) if s)
            maybe_add(f"{dep_name} Upcoming: {u.get('title', '')}", f"[{u.get('domain', '')} · {u.get('targetAge', '')} · {u.get('status', '')}] {u.get('whyItMatters', '')} {steps_txt}", "child.html?tab=upcoming", dep_name)
    c_plans = child.get("carePlans") if isinstance(child.get("carePlans"), dict) else {}
    for ck, clbl in (
        ("food", "Food Plan"),
        ("bath", "Bath Plan"),
        ("diaperChanges", "Diaper Changes Plan"),
        ("sleep", "Sleep Plan"),
    ):
        if c_plans.get(ck):
            maybe_add(f"{dep_name} — {clbl}", str(c_plans[ck]), "child.html?tab=schedule", dep_name)
    for e in (child.get("monthlyExpectations") or []):
        if isinstance(e, dict):
            maybe_add(f"{dep_name} — {e.get('area', '')}", e.get("expectation", ""), "child.html?tab=schedule", dep_name)
    for g in (child.get("games") or []):
        if isinstance(g, dict):
            maybe_add(f"Game: {g.get('name', '')}", g.get("goal", ""), "child.html?tab=schedule", dep_name)

    # Shared: Meals & Recipes
    meals = load_json(MEALS_FILE, {})
    for g in (meals.get("groceryList") or []):
        if isinstance(g, dict):
            maybe_add(f"Grocery: {g.get('item', '')}", f"{g.get('store', '')} · {'Done' if g.get('checked') else 'Open'}", "meals.html#groceries", "Meals")
    for r in (meals.get("recipes") or []):
        if isinstance(r, dict):
            maybe_add(f"Recipe: {r.get('name', '')}", f"{r.get('servings', '')} · {r.get('notes', '')}", "meals.html", "Meals")

    # Shared: Sync & Agreements
    sync = load_json(SYNC_FILE, {})
    for a in (sync.get("nextAgenda") or []):
        if isinstance(a, dict):
            maybe_add("Sync Agenda", a.get("text", ""), "sync.html", "Weekly Sync")
    for ag in (sync.get("activeAgreements") or []):
        if isinstance(ag, dict):
            maybe_add(f"Agreement: {ag.get('title', '')}", ag.get("summary", ""), "sync.html#agreements", "Weekly Sync")

    # Shared: Conflicts
    for c in (load_json(CONFLICTS_FILE, {}).get("conflicts") or []):
        if isinstance(c, dict):
            maybe_add(c.get("title", ""), f"{c.get('category', '')} · {c.get('currentPlan', '')} {c.get('sharedGround', '')}", "conflicts.html", "Conflicts")

    # Shared: Finances
    fin = load_json(FINANCES_FILE, {})
    for fg in (fin.get("goals") or []):
        if isinstance(fg, dict):
            maybe_add(f"Financial Goal: {fg.get('title', '')}", fg.get("notes", ""), "finances.html", "Financial Health")
    for fb in (fin.get("buckets") or []):
        if isinstance(fb, dict):
            maybe_add(f"Budget: {fb.get('name', '')}", f"{fb.get('kind', '')} · budget {fb.get('budget', 0)}", "finances.html", "Financial Health")

    # Shared: House
    house = load_json(HOUSE_FILE, {})
    hb = house.get("basics") if isinstance(house.get("basics"), dict) else {}
    if hb:
        basics_summary = " · ".join(
            str(hb.get(k) or "").strip()
            for k in ("name", "address", "propertyType", "yearBuilt", "hoaName", "trashDay", "recyclingDay")
            if str(hb.get(k) or "").strip()
        )
        if basics_summary or house.get("notes"):
            maybe_add(
                hb.get("name") or "House Facts",
                f"{basics_summary} {house.get('notes') or ''}".strip(),
                "house.html",
                "House",
            )
    for hs in (house.get("systems") or []):
        if isinstance(hs, dict):
            maybe_add(
                f"{hs.get('label') or 'House Spec'}",
                f"{hs.get('category') or 'System'} · {hs.get('value') or ''} · {hs.get('notes') or ''}",
                "house.html",
                "House",
            )
    for hc in (house.get("contacts") or []):
        if isinstance(hc, dict):
            maybe_add(
                f"{hc.get('name') or 'House Contact'}",
                f"{hc.get('category') or 'Contact'} · {hc.get('phone') or ''} · {hc.get('account') or ''} · {hc.get('notes') or ''}",
                "house.html",
                "House",
            )

    # Shared: Contacts
    contacts_doc = load_json(CONTACTS_FILE, {})
    for ct in (contacts_doc.get("contacts") or []):
        if isinstance(ct, dict):
            tags_s = ", ".join(str(t) for t in (ct.get("tags") or []) if t)
            log_s = " ".join(str(n.get("text") or "") for n in (ct.get("noteLog") or []) if isinstance(n, dict))
            meta_bits = " · ".join(
                str(x).strip()
                for x in (
                    ct.get("category"),
                    ct.get("relationship"),
                    ct.get("company"),
                    ct.get("role"),
                    ct.get("phone"),
                    ct.get("email"),
                    ct.get("address"),
                    tags_s,
                    ct.get("notes"),
                    log_s,
                )
                if str(x or "").strip()
            )
            maybe_add(
                ct.get("name") or ct.get("company") or "Contact",
                meta_bits,
                "contacts.html",
                "Contacts",
            )

    # Shared: Family Tree
    ft_doc = load_json(FAMILY_TREE_FILE, {})
    for fp in (ft_doc.get("people") or []):
        if isinstance(fp, dict):
            lifespan = "-".join(str(x).strip() for x in (fp.get("birthYear"), fp.get("deathYear")) if str(x or "").strip())
            meta_bits = " · ".join(
                str(x).strip()
                for x in (
                    fp.get("relationLabel"),
                    fp.get("branch"),
                    lifespan,
                    fp.get("location"),
                    fp.get("notes"),
                )
                if str(x or "").strip()
            )
            maybe_add(
                fp.get("name") or "Family Member",
                meta_bits,
                "family-tree.html",
                "Family Tree",
            )

    # Shared: Media & Books
    media_doc = load_json(MEDIA_FILE, {})
    for mi in (media_doc.get("items") or []):
        if isinstance(mi, dict):
            rating_s = f"{mi.get('rating')}/5" if mi.get("rating") else ""
            tags_s = ", ".join(str(t) for t in (mi.get("tags") or []) if t)
            meta_bits = " · ".join(
                str(x).strip()
                for x in (
                    mi.get("mediaType"),
                    mi.get("status"),
                    mi.get("creator"),
                    mi.get("year"),
                    mi.get("releaseDate"),
                    rating_s,
                    tags_s,
                    mi.get("review"),
                )
                if str(x or "").strip()
            )
            maybe_add(
                mi.get("title") or "Media Item",
                meta_bits,
                "media.html",
                "Media & Books",
            )

    # Shared: Home Maintenance
    maint = load_json(MAINTENANCE_FILE, {})
    for mt in (maint.get("tasks") or []):
        if isinstance(mt, dict):
            cadence = f"every {mt.get('intervalValue', 1)} {mt.get('intervalUnit', 'weeks')}"
            if mt.get("preferredDay"):
                cadence += f" ({mt.get('preferredDay')})"
            maybe_add(
                mt.get("title", ""),
                f"{mt.get('category', 'General')} · {cadence} · next {mt.get('nextDue') or 'unscheduled'} · {mt.get('notes', '')}",
                "maintenance.html",
                "Home Maintenance",
            )

    # Shared: Home Storage Inventory
    storage_doc = load_json(STORAGE_FILE, {})
    storage_loc_map = {}
    for loc in (storage_doc.get("locations") or []):
        if isinstance(loc, dict) and loc.get("id"):
            storage_loc_map[str(loc["id"])] = str(loc.get("name") or "").strip()
            lmeta = " · ".join(
                str(x).strip()
                for x in (loc.get("area"), loc.get("notes"))
                if str(x or "").strip()
            )
            maybe_add(
                f"Location: {loc.get('name', '')}",
                lmeta or "Storage location",
                "storage.html",
                "Home Storage",
            )
    for si in (storage_doc.get("items") or []):
        if isinstance(si, dict):
            loc_name = storage_loc_map.get(str(si.get("locationId") or ""), "Unassigned")
            qty_s = f"Qty {si['quantity']}" if str(si.get("quantity") or "").strip() else ""
            imeta = " · ".join(
                str(x).strip()
                for x in (loc_name, si.get("category"), qty_s, si.get("notes"))
                if str(x or "").strip()
            )
            maybe_add(
                si.get("name") or "Storage Item",
                imeta,
                "storage.html",
                "Home Storage",
            )

    # Shared: Pets & Food Schedule
    pets_doc = load_json(PETS_FILE, {})
    for pet in (pets_doc.get("pets") or []):
        if not isinstance(pet, dict):
            continue
        pname = str(pet.get("name") or "").strip() or "Pet"
        feed_bits = []
        for slot in (pet.get("feedingSchedule") or []):
            if isinstance(slot, dict):
                fb = " ".join(
                    str(x).strip()
                    for x in (slot.get("label"), slot.get("time"), slot.get("amount"), slot.get("food"))
                    if str(x or "").strip()
                )
                if fb:
                    feed_bits.append(fb)
        pmeta = " · ".join(
            str(x).strip()
            for x in (
                pet.get("species"),
                pet.get("breed"),
                pet.get("foodBrand"),
                "; ".join(feed_bits),
                pet.get("vetName"),
                pet.get("notes"),
            )
            if str(x or "").strip()
        )
        maybe_add(pname, pmeta or "Pet profile", "pets.html", "Pets")

    # Shared: Tech Notes
    tech_doc = load_json(TECH_NOTES_FILE, {})
    for entry in (tech_doc.get("entries") or []):
        if not isinstance(entry, dict):
            continue
        etitle = str(entry.get("title") or "").strip() or "Tech Note"
        tags_s = ", ".join(str(t).strip() for t in (entry.get("tags") or []) if str(t or "").strip())
        tmeta = " · ".join(
            str(x).strip()
            for x in (
                entry.get("category"),
                entry.get("url"),
                entry.get("ipAddress"),
                entry.get("deviceModel"),
                entry.get("location"),
                tags_s,
                entry.get("notes"),
            )
            if str(x or "").strip()
        )
        maybe_add(etitle, tmeta or "Tech note", "tech-notes.html", "Tech Notes")
    if str(tech_doc.get("notes") or "").strip():
        maybe_add("General Tech Notes", str(tech_doc.get("notes") or "").strip(), "tech-notes.html", "Tech Notes")

    # Shared: Exercises
    ex_doc = load_json(EXERCISES_FILE, default_exercises_data())
    for r in (ex_doc.get("routines") or []):
        if not isinstance(r, dict):
            continue
        rtitle = str(r.get("title") or "").strip() or "Exercise Routine"
        eq_s = ", ".join(str(x).strip() for x in (r.get("equipment") or []) if str(x or "").strip())
        tags_s = ", ".join(str(t).strip() for t in (r.get("tags") or []) if str(t or "").strip())
        dur_s = f"{r['durationMin']} min" if r.get("durationMin") else ""
        rmeta = " · ".join(
            str(x).strip()
            for x in (
                r.get("category"),
                dur_s,
                r.get("difficulty"),
                r.get("targetMuscles"),
                eq_s,
                tags_s,
                r.get("body"),
            )
            if str(x or "").strip()
        )
        maybe_add(rtitle, rmeta or "Exercise routine", "exercises.html", "Exercises")
    if str(ex_doc.get("notes") or "").strip():
        maybe_add("General Exercise Notes", str(ex_doc.get("notes") or "").strip(), "exercises.html", "Exercises")

    # Shared: Mental Health
    mh_doc = load_json(MENTAL_HEALTH_FILE, default_mental_health_data())
    for item in (mh_doc.get("entries") or []):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        feelings_s = ", ".join(str(f).strip() for f in (item.get("feelings") or []) if str(f or "").strip())
        tags_s = ", ".join(str(t).strip() for t in (item.get("tags") or []) if str(t or "").strip())
        author_s = str(item.get("authorName") or item.get("author") or "").strip()
        date_s = str(item.get("date") or "").strip()
        heading = title or feelings_s or f"Mental Health Note ({date_s})" if date_s else "Mental Health Note"
        snippet = " · ".join(
            p for p in (
                author_s,
                date_s,
                feelings_s if title else "",
                tags_s,
                str(item.get("body") or "").strip(),
            )
            if p
        )
        maybe_add(heading, snippet or "Mental health note", "mental-health.html", "Mental Health")
    for item in (mh_doc.get("spirals") or []):
        if not isinstance(item, dict):
            continue
        trigger = str(item.get("trigger") or "").strip()
        patterns_s = ", ".join(str(p).strip() for p in (item.get("patterns") or []) if str(p or "").strip())
        helped_s = ", ".join(str(h).strip() for h in (item.get("helped") or []) if str(h or "").strip())
        tags_s = ", ".join(str(t).strip() for t in (item.get("tags") or []) if str(t or "").strip())
        author_s = str(item.get("authorName") or item.get("author") or "").strip()
        date_s = str(item.get("date") or "").strip()
        heading = trigger or patterns_s or (f"Thought Spiral ({date_s})" if date_s else "Thought Spiral")
        snippet = " · ".join(
            p for p in (
                author_s,
                date_s,
                patterns_s,
                str(item.get("thought") or "").strip(),
                str(item.get("reframe") or "").strip(),
                helped_s,
                tags_s,
            )
            if p
        )
        maybe_add(heading, snippet or "Thought spiral entry", "mental-health.html#spirals", "Mental Health · Thought Spirals")

    # Shared: References
    ref_doc = load_json(REFERENCES_FILE, default_references_data())
    ref_cats = {
        str(c.get("id") or ""): c
        for c in (ref_doc.get("categories") or [])
        if isinstance(c, dict) and c.get("id")
    }
    for cid, cat in ref_cats.items():
        cname = str(cat.get("name") or cid).strip()
        cnotes = str(cat.get("notes") or "").strip()
        if cnotes:
            maybe_add(f"{cname} Notes", cnotes, f"references.html?cat={cid}", f"References · {cname}")
    for item in (ref_doc.get("items") or []):
        if not isinstance(item, dict):
            continue
        cid = str(item.get("categoryId") or "").strip()
        cname = str((ref_cats.get(cid) or {}).get("name") or cid or "General").strip()
        rtitle = str(item.get("title") or "").strip() or _trunc(item.get("body") or "Reference", 60)
        tags_s = ", ".join(str(t).strip() for t in (item.get("tags") or []) if str(t or "").strip())
        rmeta = " · ".join(
            str(x).strip()
            for x in (
                item.get("formula"),
                item.get("body"),
                item.get("example"),
                tags_s,
            )
            if str(x or "").strip()
        )
        ref_href = f"references.html?cat={cid}" if cid else "references.html"
        maybe_add(rtitle, rmeta or cname, ref_href, f"References · {cname}")

    # Shared: Vehicles
    vehicles_doc = load_json(VEHICLES_FILE, {})
    for vh in (vehicles_doc.get("vehicles") or []):
        if not isinstance(vh, dict):
            continue
        ymm = " ".join(str(vh.get(k) or "").strip() for k in ("year", "make", "model", "trim") if str(vh.get(k) or "").strip())
        vtitle = str(vh.get("nickname") or "").strip() or ymm or "Vehicle"
        vmeta = " · ".join(
            str(x).strip()
            for x in (
                ymm if vtitle != ymm else "",
                vh.get("color"),
                f"Plate {vh['licensePlate']}" if vh.get("licensePlate") else "",
                f"VIN {vh['vin']}" if vh.get("vin") else "",
                f"{vh['odometer']} mi" if vh.get("odometer") else "",
                vh.get("insurance"),
                vh.get("notes"),
            )
            if str(x or "").strip()
        )
        maybe_add(vtitle, vmeta, "vehicles.html", "Vehicles")
        for le in (vh.get("maintenanceLog") or []):
            if not isinstance(le, dict):
                continue
            lmeta = " · ".join(
                str(x).strip()
                for x in (
                    le.get("date"),
                    le.get("category"),
                    f"{le['odometer']} mi" if le.get("odometer") else "",
                    f"${le['cost']}" if str(le.get("cost") or "").strip() else "",
                    le.get("shop"),
                    le.get("notes"),
                )
                if str(x or "").strip()
            )
            maybe_add(f"{vtitle}: {le.get('service') or 'Service'}", lmeta, "vehicles.html", "Vehicles")

    # Shared: Shopping List
    shopping = load_json(SHOPPING_FILE, {})
    for si in (shopping.get("items") or []):
        if isinstance(si, dict):
            qty_s = f" ({si.get('qty')})" if si.get("qty") else ""
            status_s = "Done" if si.get("checked") else "Open"
            maybe_add(
                f"Shopping: {si.get('name', '')}{qty_s}",
                f"{si.get('store', 'Other')} · {status_s} · {si.get('notes', '')}",
                "shopping.html",
                "Shopping List",
            )
    for sd in (shopping.get("defaults") or []):
        if isinstance(sd, dict):
            maybe_add(
                f"Staple: {sd.get('name', '')}",
                f"{sd.get('store', 'Other')} · Quick-add default · {sd.get('notes', '')}",
                "shopping.html",
                "Shopping List",
            )

    # Shared: Food Reviews
    food_reviews = load_json(FOOD_REVIEWS_FILE, {})
    for rev in (food_reviews.get("reviews") or []):
        if isinstance(rev, dict):
            meal = str(rev.get("meal") or "").strip()
            src = str(rev.get("sourceName") or "").strip()
            rating = rev.get("rating")
            rating_s = f"{rating}/5" if rating not in (None, "") else ""
            title = f"{meal} ({src})" if src else (meal or "Food Review")
            snippet = " · ".join(
                p for p in [
                    rating_s,
                    str(rev.get("sourceType") or "").strip().capitalize(),
                    str(rev.get("date") or "").strip(),
                    str(rev.get("description") or "").strip(),
                ]
                if p
            )
            maybe_add(title, snippet, "food-reviews.html", "Food Reviews")

    # Shared: Custom Goal Pages
    if CUSTOM_PAGES_DIR.exists():
        for pf in sorted(CUSTOM_PAGES_DIR.glob("*.json")):
            try:
                cp = json.loads(pf.read_text(encoding="utf-8"))
                slug = pf.stem
                maybe_add(cp.get("title", slug), cp.get("summary", ""), f"goal-page.html?slug={slug}", "Custom Goal")
                for it in (cp.get("items") or []):
                    if isinstance(it, dict):
                        maybe_add(f"{cp.get('title', slug)}: {it.get('text') or it.get('label') or it.get('option') or ''}", it.get("notes", ""), f"goal-page.html?slug={slug}", "Custom Goal")
            except Exception:
                pass

    # Shared: History
    for he in (load_history_file(SHARED_HISTORY_FILE).get("entries") or [])[:150]:
        maybe_add(he.get("summary", ""), f"{str(he.get('timestamp') or '')[:16]} · {' '.join(he.get('details') or [])}", "history.html", "History")

    # Personal Lane ONLY for the signed-in adult member!
    if member:
        home_href = str(member.get("dashboard") or "/personal.html").lstrip("/")
        st = load_json(get_member_file(member, "state.json"), {})
        for g in (st.get("goals") or []):
            if isinstance(g, dict):
                maybe_add(g.get("title", ""), f"[{g.get('status', '')}] {g.get('notes', '')}", home_href, "My Goals", scope="personal")
        for u in (st.get("upcomingTasks") or []):
            if isinstance(u, dict):
                maybe_add(f"Milestone: {u.get('text', '')}", f"{u.get('category', '')} · {u.get('due', '')}", home_href, "My Goals", scope="personal")
        if "/romance.html" in get_member_pages(member):
            rom = load_json(get_member_file(member, "romance.json"), {})
            for idea in (rom.get("ideas") or []):
                if isinstance(idea, dict):
                    maybe_add(
                        idea.get("title", ""),
                        f"[{idea.get('category', '')} · {idea.get('status', '')}] {idea.get('notes', '')}",
                        "romance.html",
                        "Romance & Dates",
                        scope="personal",
                    )
            for pl in (rom.get("plans") or []):
                if isinstance(pl, dict):
                    chk_txt = " · ".join(str(c.get("text") or "") for c in (pl.get("checklist") or []) if isinstance(c, dict))
                    maybe_add(
                        f"Plan: {pl.get('title', '')}",
                        f"[{pl.get('targetDate', '')} · {pl.get('sitterStatus', '')}] {pl.get('notes', '')} {chk_txt}",
                        "romance.html",
                        "Romance & Dates",
                        scope="personal",
                    )

    return hits[:limit]


_REMINDER_ICON_CACHE: dict[tuple[str, int, int, bool], tuple[bytes, int, int]] = {}
_REMINDER_ICON_FILES = {
    (192, False): "icon-192.png",
    (512, False): "icon-512.png",
    (512, True): "icon-maskable-512.png",
    (180, False): "apple-touch-icon.png",
}
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_MAX_REMINDER_PNG_BYTES = 5 * 1024 * 1024
_MAX_ICON_PNG_BYTES = 2 * 1024 * 1024


def get_profile_assets_dir(hh: dict, user_id: str | None) -> Path | None:
    if not user_id:
        return None
    uid = str(user_id).strip()
    if not uid:
        return None
    member = get_member(hh, uid)
    if member:
        sub = str(member.get("dataDir") or member["id"]).strip("/")
        target = (DATA_DIR / sub / "assets").resolve()
        if DATA_DIR in target.parents:
            return target
        return None
    wb_id = get_wallboard_id(hh)
    if uid == "shared" or (wb_id and uid == wb_id):
        return (DATA_DIR / "shared" / "assets").resolve()
    if is_child_profile(hh, uid):
        safe_id = re.sub(r"[^a-zA-Z0-9_-]+", "_", uid).strip("_")
        if safe_id:
            target = (DATA_DIR / "shared" / "assets" / "profiles" / safe_id).resolve()
            if DATA_DIR in target.parents:
                return target
    return None


def resolve_reminder_image_path(hh: dict | None, user_id: str | None = None) -> tuple[Path | None, str]:
    """Returns (path, source) where source is 'custom', 'shared', or 'none'."""
    shared_resolved = REMINDER_IMG.resolve()
    if hh is not None and user_id:
        assets_dir = get_profile_assets_dir(hh, user_id)
        if assets_dir:
            candidate = assets_dir / "reminder.png"
            if candidate.exists() and candidate.is_file():
                src = "shared" if candidate.resolve() == shared_resolved else "custom"
                return candidate, src
    if REMINDER_IMG.exists() and REMINDER_IMG.is_file():
        return REMINDER_IMG, "shared"
    return None, "none"


def get_reminder_image_info(hh: dict, user_id: str | None = None) -> dict:
    img_path, src = resolve_reminder_image_path(hh, user_id)
    mtime = 0
    if img_path is not None:
        try:
            mtime = int(img_path.stat().st_mtime)
        except Exception:
            mtime = 0
    assets_dir = get_profile_assets_dir(hh, user_id) if user_id else None
    has_custom = False
    if assets_dir:
        cand = assets_dir / "reminder.png"
        if cand.exists() and cand.is_file() and cand.resolve() != REMINDER_IMG.resolve():
            has_custom = True
    is_shared_target = bool(user_id == "shared" or (user_id and user_id == get_wallboard_id(hh)))
    return {
        "source": src,
        "hasCustom": has_custom,
        "hasShared": REMINDER_IMG.exists() and REMINDER_IMG.is_file(),
        "version": mtime,
        "isWallboard": is_shared_target,
    }


def _decode_png_data_url(data_url: str, max_bytes: int) -> bytes:
    if not isinstance(data_url, str) or not data_url.startswith("data:image/png;base64,"):
        raise ValueError("Image must be a base64-encoded PNG data URL")
    b64_part = data_url.split(",", 1)[1].strip()
    if not b64_part:
        raise ValueError("Empty image payload")
    # Quick upper-bound check before decoding
    if len(b64_part) > int(max_bytes * 1.4) + 64:
        raise ValueError(f"Image exceeds maximum size ({max_bytes // (1024 * 1024)} MB)")
    try:
        raw = base64.b64decode(b64_part, validate=True)
    except Exception as exc:
        raise ValueError("Invalid base64 image data") from exc
    if len(raw) > max_bytes:
        raise ValueError(f"Image exceeds maximum size ({max_bytes // (1024 * 1024)} MB)")
    if len(raw) < 24 or raw[:8] != _PNG_SIGNATURE or raw[12:16] != b"IHDR":
        raise ValueError("Uploaded file is not a valid PNG image")
    return raw


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _clear_reminder_cache_for_dir(assets_dir: Path) -> None:
    prefix = str(assets_dir.resolve())
    stale = [k for k in _REMINDER_ICON_CACHE if k[0].startswith(prefix)]
    for k in stale:
        _REMINDER_ICON_CACHE.pop(k, None)


def save_profile_reminder_image(hh: dict, user_id: str, image_data_url: str, icons: dict | None = None) -> dict:
    assets_dir = get_profile_assets_dir(hh, user_id)
    if not assets_dir:
        raise ValueError("Cannot resolve profile asset directory")
    main_bytes = _decode_png_data_url(image_data_url, _MAX_REMINDER_PNG_BYTES)
    _atomic_write_bytes(assets_dir / "reminder.png", main_bytes)

    # Keep one singular profile picture file (reminder.png); clean up any legacy companion icon files
    for fname in ("icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png"):
        stale_file = assets_dir / fname
        if stale_file.exists():
            try:
                stale_file.unlink()
            except OSError:
                pass
    _clear_reminder_cache_for_dir(assets_dir)
    return get_reminder_image_info(hh, user_id)


def reset_profile_reminder_image(hh: dict, user_id: str) -> dict:
    assets_dir = get_profile_assets_dir(hh, user_id)
    if not assets_dir:
        raise ValueError("Cannot resolve profile asset directory")
    for fname in ("reminder.png", "icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png"):
        fp = assets_dir / fname
        if fp.exists():
            try:
                fp.unlink()
            except OSError:
                pass
    _clear_reminder_cache_for_dir(assets_dir)
    return get_reminder_image_info(hh, user_id)


def _detect_image_size(data: bytes, fallback: int) -> tuple[int, int]:
    try:
        # PNG IHDR: 8-byte signature + 4-byte len + 'IHDR' + 4-byte width + 4-byte height
        if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
            w, h = struct.unpack(">II", data[16:24])
            if w > 0 and h > 0:
                return w, h
    except Exception:
        pass
    return fallback, fallback


def _crop_png_square_stdlib(raw: bytes) -> tuple[bytes, int, int] | None:
    """Pure-stdlib center-crop to square for 8-bit non-interlaced RGB/RGBA PNGs when PIL is unavailable."""
    if len(raw) < 33 or raw[:8] != _PNG_SIGNATURE:
        return None
    pos = 8
    ihdr = None
    idat_parts: list[bytes] = []
    while pos + 12 <= len(raw):
        clen = struct.unpack(">I", raw[pos:pos + 4])[0]
        ctype = raw[pos + 4:pos + 8]
        cdata_end = pos + 8 + clen
        if cdata_end + 4 > len(raw):
            return None
        cdata = raw[pos + 8:cdata_end]
        pos = cdata_end + 4
        if ctype == b"IHDR":
            ihdr = cdata
        elif ctype == b"IDAT":
            idat_parts.append(cdata)
        elif ctype == b"IEND":
            break
    if not ihdr or len(ihdr) != 13 or not idat_parts:
        return None
    w, h, bit_depth, color_type, comp, filt, interlace = struct.unpack(">IIBBBBB", ihdr)
    if w <= 0 or h <= 0 or w == h:
        return None
    if bit_depth != 8 or color_type not in (2, 6) or comp != 0 or filt != 0 or interlace != 0:
        return None
    bpp = 3 if color_type == 2 else 4
    stride = w * bpp
    try:
        decomp = zlib.decompress(b"".join(idat_parts))
    except Exception:
        return None
    if len(decomp) < h * (stride + 1):
        return None

    rows: list[bytearray] = []
    prev = bytearray(stride)
    idx = 0
    for _ in range(h):
        ftype = decomp[idx]
        idx += 1
        scan = decomp[idx:idx + stride]
        idx += stride
        cur = bytearray(stride)
        if ftype == 0:
            cur[:] = scan
        elif ftype == 1:
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                cur[i] = (scan[i] + a) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                cur[i] = (scan[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                cur[i] = (scan[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa = abs(p - a)
                pb = abs(p - b)
                pc = abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                cur[i] = (scan[i] + pr) & 0xFF
        else:
            return None
        rows.append(cur)
        prev = cur

    side = min(w, h)
    left_b = ((w - side) // 2) * bpp
    top = (h - side) // 2
    row_len = side * bpp
    cropped_raw = b"".join(b"\x00" + bytes(rows[top + y][left_b:left_b + row_len]) for y in range(side))

    def _chunk(ct: bytes, payload: bytes) -> bytes:
        body = ct + payload
        return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    new_ihdr = struct.pack(">IIBBBBB", side, side, 8, color_type, 0, 0, 0)
    out = _PNG_SIGNATURE + _chunk(b"IHDR", new_ihdr) + _chunk(b"IDAT", zlib.compress(cropped_raw, 6)) + _chunk(b"IEND", b"")
    return out, side, side


def _get_reminder_icon(
    target_size: int,
    maskable: bool = False,
    hh: dict | None = None,
    user_id: str | None = None,
) -> tuple[bytes, int, int] | None:
    """Returns (png_bytes, width, height) from the user's or shared singular profile picture if present, else None."""
    img_path, _ = resolve_reminder_image_path(hh, user_id)
    if img_path is None:
        return None
    try:
        rem_mtime_ns = img_path.stat().st_mtime_ns
    except Exception:
        return None

    cache_key = (str(img_path.resolve()), rem_mtime_ns, target_size, maskable)
    cached = _REMINDER_ICON_CACHE.get(cache_key)
    if cached is not None:
        return cached

    raw = img_path.read_bytes()
    out_bytes = raw
    out_w, out_h = _detect_image_size(raw, target_size)

    try:
        from PIL import Image  # optional; pure-stdlib fallback below if unavailable

        with Image.open(io.BytesIO(raw)) as img:
            img = img.convert("RGBA")
            w, h = img.size
            side = min(w, h)
            left = (w - side) // 2
            top = (h - side) // 2
            cropped = img.crop((left, top, left + side, top + side))
            if maskable:
                inner = int(target_size * 0.8)
                resized = cropped.resize((inner, inner), Image.LANCZOS)
                canvas = Image.new("RGBA", (target_size, target_size), (13, 17, 23, 255))
                off = (target_size - inner) // 2
                canvas.paste(resized, (off, off), resized)
                final_img = canvas
            else:
                final_img = cropped.resize((target_size, target_size), Image.LANCZOS)
            buf = io.BytesIO()
            final_img.save(buf, format="PNG", optimize=True)
            out_bytes = buf.getvalue()
            out_w, out_h = target_size, target_size
    except Exception:
        if out_w != out_h:
            sq = _crop_png_square_stdlib(raw)
            if sq is not None:
                out_bytes, out_w, out_h = sq

    if len(_REMINDER_ICON_CACHE) > 48:
        _REMINDER_ICON_CACHE.clear()
    _REMINDER_ICON_CACHE[cache_key] = (out_bytes, out_w, out_h)
    return out_bytes, out_w, out_h


def _inject_user_pwa_head(html_text: str, hh: dict, user_id: str) -> str:
    """Rewrites PWA manifest/icon links in served HTML for the signed-in user so mobile
    'Add to Home Screen' (iOS Safari & Android Chrome) sees the user's custom icon on
    initial HTML parse before any JS runs."""
    info = get_reminder_image_info(hh, user_id)
    ver = info.get("version") or 0
    qs = f"?u={urllib.parse.quote(user_id)}" + (f"&v={ver}" if ver else "")
    has_img = info.get("source") != "none"

    html_text = re.sub(
        r'<link\s+rel="manifest"\s+href="manifest\.json(?:\?[^"]*)?"\s*/?>',
        f'<link rel="manifest" href="manifest.json{qs}" crossorigin="use-credentials" />',
        html_text,
        count=1,
    )
    html_text = re.sub(
        r'<link\s+rel="apple-touch-icon"(?:\s+sizes="[^"]*")?\s+href="apple-touch-icon\.png(?:\?[^"]*)?"\s*/?>',
        f'<link rel="apple-touch-icon" sizes="180x180" href="apple-touch-icon.png{qs}" />',
        html_text,
        count=1,
    )
    if has_img:
        html_text = re.sub(
            r'\s*<link\s+rel="icon"\s+type="image/svg\+xml"\s+href="icon\.svg"\s*/?>',
            "",
            html_text,
            count=1,
        )
        html_text = re.sub(
            r'<link\s+rel="icon"\s+type="image/png"\s+href="reminder\.png(?:\?[^"]*)?"\s*/?>',
            f'<link rel="icon" type="image/png" href="reminder.png{qs}" />',
            html_text,
            count=1,
        )
        html_text = html_text.replace('href="reminder.png"', f'href="reminder.png{qs}"')
        html_text = html_text.replace('src="reminder.png"', f'src="reminder.png{qs}"')
    return html_text


def _build_dynamic_manifest(hh: dict | None = None, user_id: str | None = None) -> bytes | None:
    manifest_file = WEB_DIR / "manifest.json"
    if not manifest_file.exists():
        return None
    img_path, _ = resolve_reminder_image_path(hh, user_id)
    if img_path is None:
        return manifest_file.read_bytes()
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        mtime_tag = int(img_path.stat().st_mtime)
        icon_192 = _get_reminder_icon(192, False, hh=hh, user_id=user_id)
        icon_512 = _get_reminder_icon(512, False, hh=hh, user_id=user_id)
        icon_mask = _get_reminder_icon(512, True, hh=hh, user_id=user_id)
        sz_192 = f"{icon_192[1]}x{icon_192[2]}" if icon_192 else "192x192"
        sz_512 = f"{icon_512[1]}x{icon_512[2]}" if icon_512 else "512x512"
        sz_mask = f"{icon_mask[1]}x{icon_mask[2]}" if icon_mask else "512x512"
        u_prefix = f"u={urllib.parse.quote(user_id)}&" if user_id else ""
        # Omit icon.svg when reminder.png is active so Android/Firefox pick the reminder image instead of the default compass SVG
        manifest["icons"] = [
            {"src": f"./icon-192.png?{u_prefix}v={mtime_tag}", "sizes": sz_192, "type": "image/png", "purpose": "any"},
            {"src": f"./icon-512.png?{u_prefix}v={mtime_tag}", "sizes": sz_512, "type": "image/png", "purpose": "any"},
            {"src": f"./icon-maskable-512.png?{u_prefix}v={mtime_tag}", "sizes": sz_mask, "type": "image/png", "purpose": "maskable"},
        ]
        for sc in manifest.get("shortcuts") or []:
            if isinstance(sc, dict):
                sc["icons"] = [{"src": f"./icon-192.png?{u_prefix}v={mtime_tag}", "sizes": sz_192, "type": "image/png"}]
        return json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8")
    except Exception:
        return manifest_file.read_bytes()


def build_scoped_backup_zip(hh: dict, member: dict | None) -> bytes:
    """Builds a privacy-scoped ZIP archive (shared/ + household.json + ONLY signed-in member's private dir)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        shared_dir = DATA_DIR / "shared"
        if shared_dir.exists():
            for fp in sorted(shared_dir.rglob("*")):
                if fp.is_file() and not fp.name.endswith(".tmp"):
                    zf.write(fp, arcname=str(fp.relative_to(DATA_DIR)))
        if HOUSEHOLD_FILE.exists():
            zf.write(HOUSEHOLD_FILE, arcname="system/household.json")
        if member:
            m_dir = (DATA_DIR / str(member.get("dataDir") or member["id"]).strip("/")).resolve()
            if m_dir.exists() and DATA_DIR in m_dir.parents:
                for fp in sorted(m_dir.rglob("*")):
                    if fp.is_file() and fp.name not in ("steam_config.json",) and not fp.name.endswith(".tmp"):
                        zf.write(fp, arcname=str(fp.relative_to(DATA_DIR)))
    return buf.getvalue()


def _read_prompt_text(path: Path | None, max_chars: int = 120000) -> tuple[bool, str, bool]:
    if not path or not path.is_file():
        return (False, "", False)
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return (False, "", False)
    truncated = len(raw) > max_chars
    if truncated:
        raw = raw[:max_chars].rstrip() + "\n\n... [truncated]"
    return (True, raw, truncated)


def _safe_profile_prompt_path(profile_id: str, filename: str) -> Path | None:
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", str(profile_id or "")):
        return None
    profiles_root = (BASE_DIR / "profiles").resolve()
    candidate = (profiles_root / profile_id / filename).resolve()
    try:
        candidate.relative_to(profiles_root)
    except ValueError:
        return None
    return candidate


def _render_member_gemini_template(member: dict) -> str:
    tpl_path = BASE_DIR / "profiles" / "member.GEMINI.template.md"
    exists, raw, _ = _read_prompt_text(tpl_path)
    if not exists:
        return ""
    mid = str(member.get("id") or "member")
    disp = str(member.get("displayName") or mid.title())
    data_dir = str(member.get("dataDir") or mid).strip("/")
    mods = member.get("personalModules") or member.get("modules") or []
    mod_labels = [
        str(x.get("label") or x.get("id") or "")
        for x in mods
        if isinstance(x, dict) and x.get("status") != "archived"
    ]
    mod_txt = ", ".join([m for m in mod_labels if m]) or "Personal Dashboard"
    return (
        raw.replace("<DISPLAY_NAME>", disp)
        .replace("<MEMBER_ID>", mid)
        .replace("<DATA_DIR>", data_dir)
        .replace("<PERSONAL_MODULES>", mod_txt)
    )


def _prompt_file_entry(key: str, title: str, rel_path: str, path: Path | None, note: str = "", template_preview: str = "") -> dict:
    exists, content, truncated = _read_prompt_text(path)
    entry = {
        "key": key,
        "title": title,
        "path": rel_path,
        "exists": exists,
        "editable": bool(path is not None and not truncated),
        "content": content,
        "truncated": truncated,
        "lines": len(content.splitlines()) if content else 0,
        "chars": len(content),
    }
    if note:
        entry["note"] = note
    if not exists and template_preview:
        entry["templatePreview"] = template_preview
    return entry


def resolve_admin_prompt_target(hh: dict, current_user: str, scope: str, file_key: str) -> tuple[Path | None, str, str, dict | None, str]:
    """Resolves an allowlisted (scope, file_key) target for editing.
    Returns (path, rel_path, title, member_or_none, error_msg).
    Enforces strict privacy: private member files may ONLY be edited by that signed-in member.
    """
    scope = str(scope or "").strip()
    file_key = str(file_key or "").strip()
    if scope == "family":
        mapping = {
            "core-gemini": (BASE_DIR / "GEMINI.md", "GEMINI.md", "Core Workspace Rules"),
            "family-gemini": (_safe_profile_prompt_path("family", "GEMINI.md"), "profiles/family/GEMINI.md", "Joint Family Workspace Prompt"),
            "family-context": (DATA_DIR / "shared" / "family_context.md", "shared/family_context.md", "Shared Family Context"),
        }
        if file_key not in mapping:
            return (None, "", "", None, "Unknown shared prompt file key")
        fp, rel_path, title = mapping[file_key]
        if fp is None:
            return (None, "", "", None, "Invalid prompt file path")
        return (fp, rel_path, title, None, "")

    member = get_member(hh, scope)
    if not member:
        return (None, "", "", None, "Unknown profile scope")
    if scope != current_user:
        return (None, "", "", None, "You can only edit your own private AI prompt context")

    mid = str(member["id"])
    data_dir = str(member.get("dataDir") or mid).strip("/")
    mapping = {
        "member-gemini": (_safe_profile_prompt_path(mid, "GEMINI.md"), f"profiles/{mid}/GEMINI.md", "Workspace Prompt (GEMINI.md)"),
        "coach-rules": (get_member_file(member, "coach_rules.md"), f"{data_dir}/coach_rules.md", "Coaching Rules (coach_rules.md)"),
        "coach-notes": (get_member_file(member, "coach_notes.md"), f"{data_dir}/coach_notes.md", "Coaching Notes (coach_notes.md)"),
        "member-soul": (_safe_profile_prompt_path(mid, "SOUL.md"), f"profiles/{mid}/SOUL.md", "Agent Charter (SOUL.md)"),
    }
    if file_key not in mapping:
        return (None, "", "", None, "Unknown member prompt file key")
    fp, rel_path, title = mapping[file_key]
    if fp is None:
        return (None, "", "", None, "Invalid prompt file path")
    return (fp, rel_path, title, member, "")


def build_admin_prompt_context(hh: dict, current_user: str) -> dict:
    """Returns core Life OS AI prompt context for shared family + each member.
    Enforces strict privacy: private member prompt/coaching files are ONLY read and
    returned for the currently signed-in member (never for other members or wallboard).
    """
    shared_files = [
        _prompt_file_entry(
            "core-gemini",
            "Core Workspace Rules",
            "GEMINI.md",
            BASE_DIR / "GEMINI.md",
            note="Always-on repo rules: realistic coaching principle, code/data separation, strict privacy firewall.",
        ),
        _prompt_file_entry(
            "family-gemini",
            "Joint Family Workspace Prompt",
            "profiles/family/GEMINI.md",
            _safe_profile_prompt_path("family", "GEMINI.md"),
            note="Shared-only AI workspace prompt (never accesses individual private lanes).",
        ),
        _prompt_file_entry(
            "family-context",
            "Shared Family Context",
            "shared/family_context.md",
            DATA_DIR / "shared" / "family_context.md",
            note="Shared household overview loaded in Family & member AI briefs.",
        ),
    ]

    members_out: list[dict] = []
    for m in (hh.get("members") or []):
        if not isinstance(m, dict) or not m.get("id"):
            continue
        mid = str(m["id"])
        disp = str(m.get("displayName") or mid.title())
        accent = str(m.get("accent") or "accent")
        role = str(m.get("role") or "adult")
        data_dir = str(m.get("dataDir") or mid).strip("/")
        is_self = mid == current_user

        workspace_fp = _safe_profile_prompt_path(mid, "GEMINI.md")
        soul_fp = _safe_profile_prompt_path(mid, "SOUL.md")
        rules_fp = get_member_file(m, "coach_rules.md")
        notes_fp = get_member_file(m, "coach_notes.md")
        brief_cmd = f"python3 scripts/lifeos_cli.py brief --profile {mid} --mark-seen"

        if is_self:
            files = [
                _prompt_file_entry(
                    "member-gemini",
                    "Workspace Prompt (GEMINI.md)",
                    f"profiles/{mid}/GEMINI.md",
                    workspace_fp,
                    note="Per-member workspace instructions automatically bound to your profile.",
                    template_preview=_render_member_gemini_template(m),
                ),
            ]
            if rules_fp.is_file():
                files.append(
                    _prompt_file_entry(
                        "coach-rules",
                        "Coaching Rules (coach_rules.md)",
                        f"{data_dir}/coach_rules.md",
                        rules_fp,
                        note="Hot evergreen coaching rules injected into turn-1 AI briefs.",
                    )
                )
            elif notes_fp.is_file():
                files.append(
                    _prompt_file_entry(
                        "coach-notes",
                        "Coaching Notes (coach_notes.md)",
                        f"{data_dir}/coach_notes.md",
                        notes_fp,
                        note="Fallback coaching context (migrate to coach_rules.md for leaner briefs).",
                    )
                )
            else:
                files.append(
                    _prompt_file_entry(
                        "coach-rules",
                        "Coaching Rules (coach_rules.md)",
                        f"{data_dir}/coach_rules.md",
                        rules_fp,
                        note="Not created yet. Add evergreen tone and coaching rules here.",
                    )
                )
            if soul_fp and soul_fp.is_file():
                files.append(
                    _prompt_file_entry(
                        "member-soul",
                        "Agent Charter (SOUL.md)",
                        f"profiles/{mid}/SOUL.md",
                        soul_fp,
                        note="Optional local agent charter (e.g. Hermes Agent).",
                    )
                )
            members_out.append({
                "id": mid,
                "displayName": disp,
                "accent": accent,
                "role": role,
                "isCurrentUser": True,
                "accessible": True,
                "workspacePath": f"profiles/{mid}/GEMINI.md",
                "briefCommand": brief_cmd,
                "hasWorkspacePrompt": bool(workspace_fp and workspace_fp.is_file()),
                "hasCoachRules": bool(rules_fp.is_file() or notes_fp.is_file()),
                "files": files,
            })
        else:
            members_out.append({
                "id": mid,
                "displayName": disp,
                "accent": accent,
                "role": role,
                "isCurrentUser": False,
                "accessible": False,
                "reason": f"Private AI prompt context is only visible when signed in as {disp}.",
                "workspacePath": f"profiles/{mid}/GEMINI.md",
                "briefCommand": brief_cmd,
                "hasWorkspacePrompt": bool(workspace_fp and workspace_fp.is_file()),
                "hasCoachRules": bool(rules_fp.is_file() or notes_fp.is_file()),
                "files": [],
            })

    return {
        "ok": True,
        "currentUser": current_user,
        "shared": {
            "id": "family",
            "displayName": "Core & Family (Shared)",
            "briefCommand": "python3 scripts/lifeos_cli.py brief --profile family",
            "files": shared_files,
        },
        "members": members_out,
    }


def _item_merge_key(item, key_fields: tuple[str, ...]) -> str | None:
    if not isinstance(item, dict):
        return f"val:{json.dumps(item, sort_keys=True, ensure_ascii=False)}"
    for field in key_fields:
        if "+" in field:
            parts = [str(item.get(p) or "").strip().lower() for p in field.split("+")]
            if all(parts):
                return f"{field}:{'|'.join(parts)}"
        else:
            val = item.get(field)
            if val is not None and str(val).strip():
                return f"{field}:{str(val).strip().lower()}"
    return None


def _merge_list_by_keys(existing_list, incoming_list, key_fields: tuple[str, ...] = ("id", "title", "name", "item", "text")) -> list:
    base = list(existing_list) if isinstance(existing_list, list) else []
    inc = list(incoming_list) if isinstance(incoming_list, list) else []
    if not inc:
        return base
    if not base:
        return inc
    index_by_key: dict[str, int] = {}
    for idx, item in enumerate(base):
        k = _item_merge_key(item, key_fields)
        if k:
            index_by_key[k] = idx
    for item in inc:
        k = _item_merge_key(item, key_fields)
        if k and k in index_by_key:
            cur = base[index_by_key[k]]
            if isinstance(cur, dict) and isinstance(item, dict):
                cur_ts = str(cur.get("updatedAt") or cur.get("timestamp") or cur.get("date") or "")
                inc_ts = str(item.get("updatedAt") or item.get("timestamp") or item.get("date") or "")
                if inc_ts and (not cur_ts or inc_ts > cur_ts):
                    merged = dict(cur)
                    merged.update(item)
                    base[index_by_key[k]] = merged
            continue
        base.append(item)
        if k:
            index_by_key[k] = len(base) - 1
    return base


def _merge_sync_json(rel_key: str, existing: dict, incoming: dict) -> dict:
    """Conservatively merges an incoming phone JSON file into an existing server JSON file."""
    if not isinstance(existing, dict) or not existing:
        return dict(incoming) if isinstance(incoming, dict) else {}
    if not isinstance(incoming, dict) or not incoming:
        return dict(existing)

    out = json.loads(json.dumps(existing))
    fname = rel_key.rsplit("/", 1)[-1]

    list_rules: dict[str, list[tuple[str, tuple[str, ...]]]] = {
        "state.json": [
            ("goals", ("id", "title")),
            ("weeklyHabits", ("id", "label")),
            ("milestones", ("id", "date+text", "text")),
        ],
        "meals.json": [
            ("groceryList", ("id", "item")),
            ("recipes", ("id", "name", "title")),
            ("days", ("day", "id")),
        ],
        "priorities.json": [
            ("goals", ("id", "title")),
        ],
        "sync.json": [
            ("nextAgenda", ("id", "text")),
            ("activeAgreements", ("id", "title", "summary")),
            ("pastSyncs", ("id", "date")),
        ],
        "child.json": [
            ("facts", ("id", "label")),
            ("growthLog", ("id", "date")),
            ("upcomingMilestones", ("id", "title")),
            ("wordAndMilestoneLog", ("id", "date+entry", "entry")),
            ("monthlyExpectations", ("id", "area")),
            ("dailyRhythm", ("id", "time+block", "block")),
            ("games", ("id", "name")),
            ("milestones", ("id", "date+title", "title")),
            ("growth", ("id", "date")),
            ("schedule", ("id", "time+label", "label")),
        ],
        "care_log.json": [
            ("entries", ("id", "timestamp+type", "timestamp+note")),
        ],
        "conflicts.json": [
            ("conflicts", ("id", "title")),
        ],
        "finances.json": [
            ("accounts", ("id", "name")),
            ("bills", ("id", "name")),
            ("goals", ("id", "title", "name")),
            ("snapshots", ("id", "month", "date")),
        ],
        "house.json": [
            ("systems", ("id", "label")),
            ("contacts", ("id", "name")),
        ],
        "contacts.json": [
            ("contacts", ("id", "name")),
        ],
        "family_tree.json": [
            ("people", ("id", "name")),
        ],
        "media.json": [
            ("items", ("id", "title")),
        ],
        "maintenance.json": [
            ("tasks", ("id", "title")),
        ],
        "storage.json": [
            ("locations", ("id", "name")),
            ("items", ("id", "name")),
        ],
        "pets.json": [
            ("pets", ("id", "name")),
        ],
        "vehicles.json": [
            ("vehicles", ("id", "vin", "licensePlate", "nickname")),
        ],
        "tech_notes.json": [
            ("entries", ("id", "title")),
        ],
        "references.json": [
            ("categories", ("id", "name")),
            ("items", ("id", "title")),
        ],
        "shopping.json": [
            ("items", ("id", "name")),
            ("defaults", ("id", "name")),
        ],
        "food_reviews.json": [
            ("reviews", ("id", "meal")),
        ],
        "diary.json": [
            ("entries", ("id", "date+createdAt")),
        ],
        "exercises.json": [
            ("routines", ("id", "title")),
            ("logs", ("id", "date+createdAt")),
        ],
        "mental_health.json": [
            ("entries", ("id", "date+createdAt")),
            ("spirals", ("id", "date+createdAt")),
        ],
        "intimacy.json": [
            ("entries", ("id", "date+createdAt")),
            ("ideas", ("id", "title")),
        ],
        "history.json": [
            ("entries", ("id", "timestamp+summary", "timestamp")),
        ],
    }

    if fname in list_rules:
        for field, keys in list_rules[fname]:
            if field in incoming:
                out[field] = _merge_list_by_keys(out.get(field), incoming.get(field), keys)
        for k, v in incoming.items():
            if k not in out or out[k] in (None, "", []):
                out[k] = v
        out["updatedAt"] = max(str(out.get("updatedAt") or ""), str(incoming.get("updatedAt") or ""), now_iso())
        return out

    # Generic dict merge for custom pages / housing / etc.
    ex_ts = str(existing.get("updatedAt") or "")
    inc_ts = str(incoming.get("updatedAt") or "")
    if inc_ts and (not ex_ts or inc_ts > ex_ts):
        merged = dict(existing)
        merged.update(incoming)
        return merged
    for k, v in incoming.items():
        if k not in out or out[k] in (None, "", []):
            out[k] = v
    return out


def build_scoped_sync_bundle(hh: dict, user: str, member: dict | None) -> dict:
    """Returns a privacy-scoped JSON bundle (shared/* + household.json + ONLY signed-in member's JSON files)."""
    files: dict[str, object] = {}
    shared_dir = DATA_DIR / "shared"
    if shared_dir.exists():
        for fp in sorted(shared_dir.rglob("*.json")):
            if fp.is_file() and not fp.name.endswith(".tmp"):
                rel = str(fp.relative_to(DATA_DIR)).replace("\\", "/")
                try:
                    files[rel] = load_json(fp, {})
                except Exception:
                    pass
    files["system/household.json"] = build_public_household(hh, user)
    member_dir_rel = None
    if member:
        member_dir_rel = str(member.get("dataDir") or member["id"]).strip("/")
        m_dir = (DATA_DIR / member_dir_rel).resolve()
        if m_dir.exists() and DATA_DIR in m_dir.parents:
            for fp in sorted(m_dir.rglob("*.json")):
                if fp.is_file() and fp.name not in ("steam_config.json",) and not fp.name.endswith(".tmp"):
                    rel = str(fp.relative_to(DATA_DIR)).replace("\\", "/")
                    try:
                        files[rel] = load_json(fp, {})
                    except Exception:
                        pass
    return {
        "format": "lifeos-local-backup-v1",
        "exportedAt": now_iso(),
        "user": user,
        "memberDataDir": member_dir_rel,
        "files": files,
    }


def import_scoped_sync_bundle(hh: dict, user: str, member: dict | None, payload: dict) -> dict:
    """Imports/merges a phone sync bundle strictly within shared/ and the signed-in member's private directory."""
    if not isinstance(payload, dict) or not isinstance(payload.get("files"), dict):
        raise ValueError("Invalid sync bundle: expected { files: {...} }")
    strategy = str(payload.get("strategy") or "merge").strip().lower()
    if strategy not in ("merge", "overwrite"):
        strategy = "merge"

    raw_files: dict = payload.get("files") or {}
    source_member_dir = str(payload.get("sourceMemberDataDir") or "").strip("/")
    target_member_dir = str(member.get("dataDir") or member["id"]).strip("/") if member else None

    applied: list[str] = []
    skipped: list[str] = []

    for raw_key, value in raw_files.items():
        if not isinstance(raw_key, str) or not isinstance(value, dict):
            skipped.append(str(raw_key))
            continue
        key = raw_key.replace("\\", "/").lstrip("/")
        if ".." in key or not key.endswith(".json") or len(key) > 160:
            skipped.append(key)
            continue
        # Never overwrite system config/auth/household or activity log wholesale from phone sync
        if key.startswith("system/") or key == "shared/activity.json":
            skipped.append(key)
            continue

        dest_rel: str | None = None
        if key.startswith("shared/"):
            dest_rel = key
        elif target_member_dir:
            prefix_target = f"{target_member_dir}/"
            prefix_source = f"{source_member_dir}/" if source_member_dir else ""
            if key.startswith(prefix_target):
                dest_rel = key
            elif prefix_source and key.startswith(prefix_source):
                dest_rel = f"{target_member_dir}/{key[len(prefix_source):]}"

        if not dest_rel:
            skipped.append(key)
            continue

        fname = dest_rel.rsplit("/", 1)[-1]
        if fname in ("steam_config.json", "auth_config.json", "sync_config.json"):
            skipped.append(key)
            continue

        target_path = (DATA_DIR / dest_rel).resolve()
        if DATA_DIR not in target_path.parents:
            skipped.append(key)
            continue

        if strategy == "overwrite" or not target_path.exists():
            final_data = value
        else:
            existing = load_json(target_path, {})
            final_data = _merge_sync_json(dest_rel, existing, value)

        atomic_write_json(target_path, final_data)
        applied.append(dest_rel)

    if applied:
        try:
            append_activity(
                hh,
                user,
                "phone-sync",
                "family",
                "/family.html",
                f"Synced {len(applied)} file(s) from phone ({strategy})",
                applied[:6],
            )
        except Exception:
            pass

    return {
        "ok": True,
        "strategy": strategy,
        "applied": applied,
        "skipped": skipped,
        "syncedAt": now_iso(),
    }


def fetch_steam_summary(member: dict, force_refresh: bool = False) -> dict:
    steam_cfg_file = get_member_file(member, "steam_config.json")
    cfg = load_json(steam_cfg_file, {"apiKey": "", "steamId": "", "cacheMinutes": 15})
    api_key = str(cfg.get("apiKey") or "").strip()
    steam_id = str(cfg.get("steamId") or "").strip()
    cache_sec = max(60, int(cfg.get("cacheMinutes") or 15) * 60)

    if not api_key or not steam_id:
        return {
            "configured": False,
            "hint": "Paste your Steam Web API key and 17-digit SteamID64 into steam_config.json, then click Refresh.",
        }

    mid = str(member["id"])
    cached = _STEAM_CACHE.get(mid) or {"ts": 0.0, "data": None}
    now_ts = time.time()
    if not force_refresh and cached["data"] and (now_ts - cached["ts"]) < cache_sec:
        return cached["data"]

    def steam_get(url: str) -> dict:
        req = urllib.request.Request(url, headers={"User-Agent": "FamilyLifeOS/2.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            return json.loads(resp.read().decode("utf-8"))

    q = urllib.parse.urlencode({"key": api_key, "steamid": steam_id, "count": 8})
    recent_url = f"https://api.steampowered.com/IPlayerService/GetRecentlyPlayedGames/v1/?{q}"
    recent_resp = steam_get(recent_url).get("response", {})
    raw_games = recent_resp.get("games", []) or []

    games = []
    total_2wk_min = 0
    for idx, g in enumerate(raw_games):
        appid = g.get("appid")
        p2w = int(g.get("playtime_2weeks") or 0)
        pforever = int(g.get("playtime_forever") or 0)
        total_2wk_min += p2w
        ach_unlocked = None
        ach_total = None
        latest_unlock = None

        if appid and idx < 5:
            try:
                aq = urllib.parse.urlencode({"key": api_key, "steamid": steam_id, "appid": appid})
                aurl = f"https://api.steampowered.com/ISteamUserStats/GetPlayerAchievements/v1/?{aq}"
                ap = steam_get(aurl).get("playerstats", {})
                achs = ap.get("achievements") or []
                if achs:
                    ach_total = len(achs)
                    unlocked = [a for a in achs if a.get("achieved") == 1]
                    ach_unlocked = len(unlocked)
                    times = [int(a.get("unlocktime") or 0) for a in unlocked if a.get("unlocktime")]
                    if times:
                        latest_unlock = datetime.fromtimestamp(max(times)).astimezone().strftime("%Y-%m-%d")
            except Exception:
                pass

        games.append(
            {
                "appid": appid,
                "name": g.get("name", f"App {appid}"),
                "hours2Weeks": round(p2w / 60.0, 1),
                "hoursForever": round(pforever / 60.0, 1),
                "capsuleUrl": f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/capsule_231x87.jpg",
                "achUnlocked": ach_unlocked,
                "achTotal": ach_total,
                "latestUnlock": latest_unlock,
            }
        )

    result = {
        "configured": True,
        "fetchedAt": now_iso(),
        "totalCount": recent_resp.get("total_count", len(games)),
        "totalHours2Weeks": round(total_2wk_min / 60.0, 1),
        "games": games,
    }
    _STEAM_CACHE[mid] = {"ts": now_ts, "data": result}
    return result


def load_health(hh: dict | None = None) -> dict:
    hh = hh or load_household()
    default_users = {
        str(m["id"]): {"daily": {}, "workouts": []}
        for m in (hh.get("members") or [])
        if isinstance(m, dict) and m.get("id") and (m.get("health") or {}).get("enabled", True)
    }
    health = load_json(HEALTH_FILE, {"version": 1, "updatedAt": now_iso(), "users": default_users})
    users = health.setdefault("users", {})
    for uid in default_users:
        users.setdefault(uid, {"daily": {}, "workouts": []})
    return health


def resolve_user_from_token(token: str, config: dict):
    if not token:
        return None
    for user_id, info in config.get("users", {}).items():
        if info.get("token") == token:
            return user_id
    return None


def normalize_workout(raw: dict) -> dict | None:
    if not isinstance(raw, dict):
        return None
    start = (
        raw.get("startTime")
        or raw.get("start_time")
        or raw.get("start")
        or raw.get("timestamp")
        or ""
    )
    date_str = raw.get("date") or (str(start)[:10] if len(str(start)) >= 10 else today_local())
    wtype = str(
        raw.get("type")
        or raw.get("exercise_type")
        or raw.get("exerciseType")
        or raw.get("activity")
        or "WORKOUT"
    ).upper()

    dur = raw.get("durationMin") or raw.get("duration_minutes") or raw.get("duration")
    if dur is not None:
        try:
            dur = round(float(dur), 1)
        except Exception:
            dur = None

    dist = raw.get("distanceMiles") or raw.get("distance_miles")
    if dist is None and (raw.get("distanceMeters") or raw.get("distance_meters") or raw.get("distance")):
        try:
            val = float(raw.get("distanceMeters") or raw.get("distance_meters") or raw.get("distance"))
            dist = round(val / 1609.344, 2) if val > 100 else round(val, 2)
        except Exception:
            dist = None
    elif dist is not None:
        try:
            dist = round(float(dist), 2)
        except Exception:
            dist = None

    hr = raw.get("avgHr") or raw.get("avg_hr") or raw.get("heartRate")
    if hr is not None:
        try:
            hr = int(round(float(hr)))
        except Exception:
            hr = None

    wid = str(raw.get("id") or f"{date_str}-{wtype}-{start}-{dur or 0}")
    return {
        "id": wid,
        "date": date_str,
        "startTime": str(start) if start else f"{date_str}T07:00:00",
        "type": wtype,
        "durationMin": dur,
        "distanceMiles": dist,
        "avgHr": hr,
        "source": str(raw.get("source") or raw.get("source_app") or "Health Connect"),
        "notes": str(raw.get("notes") or ""),
    }


def compute_cycle_summary(cycle_obj: dict | None) -> dict:
    """Computes current cycle day, averages, predictions, and full period log from manual + synced entries."""
    from datetime import timedelta

    cycle = cycle_obj if isinstance(cycle_obj, dict) else {}
    raw_periods = [p for p in (cycle.get("periods") or []) if isinstance(p, dict) and p.get("startDate")]
    raw_flows = [f for f in (cycle.get("flows") or []) if isinstance(f, dict) and f.get("date")]

    # Deduplicate periods by startDate (preferring Manual or longer/more detailed records)
    by_start = {}
    for idx, p in enumerate(raw_periods):
        sd = str(p["startDate"])[:10]
        if len(sd) < 10:
            continue
        raw_ed = str(p.get("endDate") or "").strip()[:10]
        ed = raw_ed if len(raw_ed) == 10 and raw_ed >= sd else ""
        rec = {
            "id": str(p.get("id") or f"period|{sd}|{idx}"),
            "startDate": sd,
            "endDate": ed,
            "flow": str(p.get("flow") or "").strip().lower(),
            "notes": str(p.get("notes") or "").strip(),
            "source": str(p.get("source") or "Health Connect"),
            "updatedAt": str(p.get("updatedAt") or ""),
        }
        prev = by_start.get(sd)
        if not prev:
            by_start[sd] = rec
        else:
            # Prefer manual edits over synced duplicates on the same start date, otherwise latest endDate
            prev_manual = prev["source"].lower() == "manual"
            cur_manual = rec["source"].lower() == "manual"
            if (cur_manual and not prev_manual) or (cur_manual == prev_manual and (rec["endDate"] >= prev["endDate"])):
                by_start[sd] = rec

    # If flow events fall outside recorded periods, group consecutive flow days (<=2d gap)
    if raw_flows:
        flow_dates = sorted({str(f["date"])[:10] for f in raw_flows if len(str(f.get("date") or "")) >= 10})
        groups = []
        for fd in flow_dates:
            try:
                dt = datetime.strptime(fd, "%Y-%m-%d").date()
            except ValueError:
                continue
            if not groups or (dt - groups[-1][1]).days > 2:
                groups.append([dt, dt])
            else:
                groups[-1][1] = dt
        for g_start, g_end in groups:
            sd = g_start.isoformat()
            ed = g_end.isoformat()
            covered = False
            for psd, prec in by_start.items():
                try:
                    ps = datetime.strptime(psd, "%Y-%m-%d").date()
                    pe = datetime.strptime(prec["endDate"] or psd, "%Y-%m-%d").date()
                    if (g_start - pe).days <= 2 and (ps - g_end).days <= 2:
                        covered = True
                        break
                except ValueError:
                    pass
            if not covered:
                by_start[sd] = {
                    "id": f"flow-group|{sd}",
                    "startDate": sd,
                    "endDate": ed,
                    "flow": "",
                    "notes": "",
                    "source": "Flow log",
                    "updatedAt": "",
                }

    periods_asc = sorted(by_start.values(), key=lambda x: x["startDate"])
    flows = sorted(raw_flows, key=lambda x: x.get("date") or "", reverse=True)[:30]

    if not periods_asc:
        return {
            "hasData": False,
            "lastPeriodStart": None,
            "lastPeriodEnd": None,
            "cycleDay": None,
            "avgCycleLength": None,
            "avgPeriodLength": None,
            "nextExpectedStart": None,
            "nextExpectedEnd": None,
            "estimatedOvulationDate": None,
            "nextExpectedIsDefault28": True,
            "periods": [],
            "flows": flows,
        }

    # Compute cycle lengths (gaps between consecutive period start dates) and period durations
    gaps = []
    durations = []
    enriched = []
    for i, p in enumerate(periods_asc):
        item = dict(p)
        dur_days = None
        if p["endDate"]:
            try:
                d_start = datetime.strptime(p["startDate"], "%Y-%m-%d").date()
                d_end = datetime.strptime(p["endDate"], "%Y-%m-%d").date()
                diff_d = (d_end - d_start).days + 1
                if 1 <= diff_d <= 20:
                    dur_days = diff_d
                    if diff_d <= 15:
                        durations.append(diff_d)
            except ValueError:
                pass
        item["durationDays"] = dur_days

        cycle_len = None
        if i + 1 < len(periods_asc):
            try:
                d1 = datetime.strptime(p["startDate"], "%Y-%m-%d").date()
                d2 = datetime.strptime(periods_asc[i + 1]["startDate"], "%Y-%m-%d").date()
                diff = (d2 - d1).days
                if diff > 0:
                    cycle_len = diff
                if 18 <= diff <= 60:
                    gaps.append(diff)
            except ValueError:
                pass
        item["cycleLength"] = cycle_len
        enriched.append(item)

    avg_len = round(sum(gaps) / len(gaps)) if gaps else None
    avg_period_len = round(sum(durations) / len(durations)) if durations else None
    latest = enriched[-1]
    today_d = datetime.now().astimezone().date()
    try:
        last_start_d = datetime.strptime(latest["startDate"], "%Y-%m-%d").date()
        cycle_day = (today_d - last_start_d).days + 1
        est_len = avg_len or 28
        est_dur = avg_period_len or 5
        next_start_d = last_start_d + timedelta(days=est_len)
        next_exp = next_start_d.isoformat()
        next_exp_end = (next_start_d + timedelta(days=max(est_dur - 1, 0))).isoformat()
        est_ovu = (next_start_d - timedelta(days=14)).isoformat()
    except ValueError:
        cycle_day = None
        next_exp = None
        next_exp_end = None
        est_ovu = None

    return {
        "hasData": True,
        "lastPeriodStart": latest["startDate"],
        "lastPeriodEnd": latest["endDate"] or None,
        "cycleDay": cycle_day,
        "avgCycleLength": avg_len,
        "avgPeriodLength": avg_period_len,
        "nextExpectedStart": next_exp,
        "nextExpectedEnd": next_exp_end,
        "estimatedOvulationDate": est_ovu,
        "nextExpectedIsDefault28": avg_len is None,
        "periods": list(reversed(enriched)),
        "flows": flows,
    }


def merge_health_payload(health: dict, user_id: str, payload: dict) -> dict:
    """Idempotently merges single or batch Health Connect / HC Webhook / custom payloads."""
    users = health.setdefault("users", {})
    u = users.setdefault(user_id, {"daily": {}, "workouts": []})
    daily = u.setdefault("daily", {})
    workouts = u.setdefault("workouts", [])
    existing_ids = {w["id"]: i for i, w in enumerate(workouts)}

    stats = {"dailyUpserted": 0, "workoutsAdded": 0, "workoutsUpdated": 0, "cycleUpserted": 0}
    ts = now_iso()
    cycle_store = u.setdefault("cycle", {"periods": [], "flows": []})
    cycle_periods = cycle_store.setdefault("periods", [])
    cycle_flows = cycle_store.setdefault("flows", [])
    period_idx = {p.get("id"): i for i, p in enumerate(cycle_periods) if isinstance(p, dict) and p.get("id")}
    flow_idx = {f.get("id"): i for i, f in enumerate(cycle_flows) if isinstance(f, dict) and f.get("id")}

    def upsert_period(start_raw: str, end_raw: str | None = None, rec_id: str | None = None, source: str = "Health Connect"):
        sd = str(start_raw or "")[:10]
        if len(sd) < 10:
            return
        ed = str(end_raw or sd)[:10] if end_raw else sd
        pid = str(rec_id or f"period|{sd}|{ed}")
        item = {"id": pid, "startDate": sd, "endDate": ed, "source": source, "updatedAt": ts}
        if pid in period_idx:
            cycle_periods[period_idx[pid]] = item
        else:
            period_idx[pid] = len(cycle_periods)
            cycle_periods.append(item)
        stats["cycleUpserted"] += 1

    def upsert_flow(time_raw: str, flow_val=None, rec_id: str | None = None, source: str = "Health Connect"):
        fd = str(time_raw or "")[:10]
        if len(fd) < 10:
            return
        fid = str(rec_id or f"flow|{time_raw}")
        item = {"id": fid, "date": fd, "time": str(time_raw), "flow": flow_val, "source": source, "updatedAt": ts}
        if fid in flow_idx:
            cycle_flows[flow_idx[fid]] = item
        else:
            flow_idx[fid] = len(cycle_flows)
            cycle_flows.append(item)
        stats["cycleUpserted"] += 1

    def upsert_daily(
        date_str: str,
        steps=None,
        weight_lbs=None,
        sleep_hrs=None,
        distance_mi=None,
        active_kcal=None,
        body_fat_pct=None,
        lean_mass_lbs=None,
        bone_mass_lbs=None,
        water_mass_lbs=None,
        water_pct=None,
        bmr_kcal=None,
        visceral_fat=None,
    ):
        if not date_str or len(date_str) < 10:
            date_str = today_local()
        date_str = date_str[:10]
        rec = daily.setdefault(
            date_str,
            {
                "steps": None,
                "weightLbs": None,
                "sleepHours": None,
                "distanceMiles": None,
                "activeCalories": None,
                "bodyFatPct": None,
                "leanMassLbs": None,
                "boneMassLbs": None,
                "waterMassLbs": None,
                "waterPct": None,
                "bmrKcal": None,
                "visceralFat": None,
                "updatedAt": ts,
            },
        )
        changed = False
        if steps is not None:
            try:
                s_val = int(round(float(steps)))
                if rec.get("steps") is None or s_val >= rec["steps"]:
                    rec["steps"] = s_val
                    changed = True
            except Exception:
                pass
        if weight_lbs is not None:
            try:
                w_val = round(float(weight_lbs), 1)
                if 70 <= w_val <= 400:
                    rec["weightLbs"] = w_val
                    changed = True
            except Exception:
                pass
        if sleep_hrs is not None:
            try:
                sl_val = round(float(sleep_hrs), 2)
                if 0 < sl_val <= 20:
                    rec["sleepHours"] = sl_val
                    changed = True
            except Exception:
                pass
        if distance_mi is not None:
            try:
                d_val = round(float(distance_mi), 2)
                if rec.get("distanceMiles") is None or d_val >= rec["distanceMiles"]:
                    rec["distanceMiles"] = d_val
                    changed = True
            except Exception:
                pass
        if active_kcal is not None:
            try:
                c_val = int(round(float(active_kcal)))
                if rec.get("activeCalories") is None or c_val >= rec["activeCalories"]:
                    rec["activeCalories"] = c_val
                    changed = True
            except Exception:
                pass
        if body_fat_pct is not None:
            try:
                bf_val = float(body_fat_pct)
                if 0 < bf_val <= 1.0:
                    bf_val *= 100.0
                bf_val = round(bf_val, 1)
                if 2.0 <= bf_val <= 70.0:
                    rec["bodyFatPct"] = bf_val
                    changed = True
            except Exception:
                pass
        if lean_mass_lbs is not None:
            try:
                lm_val = round(float(lean_mass_lbs), 1)
                if 40.0 <= lm_val <= 300.0:
                    rec["leanMassLbs"] = lm_val
                    changed = True
            except Exception:
                pass
        if bone_mass_lbs is not None:
            try:
                bm_val = round(float(bone_mass_lbs), 1)
                if 1.0 <= bm_val <= 30.0:
                    rec["boneMassLbs"] = bm_val
                    changed = True
            except Exception:
                pass
        if water_mass_lbs is not None:
            try:
                wm_val = round(float(water_mass_lbs), 1)
                if 20.0 <= wm_val <= 250.0:
                    rec["waterMassLbs"] = wm_val
                    changed = True
            except Exception:
                pass
        if water_pct is not None:
            try:
                wp_val = float(water_pct)
                if 0 < wp_val <= 1.0:
                    wp_val *= 100.0
                wp_val = round(wp_val, 1)
                if 20.0 <= wp_val <= 85.0:
                    rec["waterPct"] = wp_val
                    changed = True
            except Exception:
                pass
        if bmr_kcal is not None:
            try:
                bmr_val = int(round(float(bmr_kcal)))
                if 500 <= bmr_val <= 5000:
                    rec["bmrKcal"] = bmr_val
                    changed = True
            except Exception:
                pass
        if visceral_fat is not None:
            try:
                vf_val = round(float(visceral_fat), 1)
                if 1.0 <= vf_val <= 50.0:
                    rec["visceralFat"] = vf_val
                    changed = True
            except Exception:
                pass
        if changed:
            rec["updatedAt"] = ts
            stats["dailyUpserted"] += 1

    def extract_mass_lbs(rec: dict, nested_key: str = "mass"):
        if not isinstance(rec, dict):
            return None
        obj = rec.get(nested_key) if isinstance(rec.get(nested_key), dict) else rec
        for k in ("inPounds", "pounds", "lbs", "massLbs", "mass_lbs", "weightLbs", "weight_lbs"):
            if obj.get(k) is not None:
                try:
                    return float(obj[k])
                except Exception:
                    pass
        for k in ("inKilograms", "kilograms", "kg", "massKg", "mass_kg", "weightKg", "weight_kg"):
            if obj.get(k) is not None:
                try:
                    return float(obj[k]) * 2.20462
                except Exception:
                    pass
        return None

    def extract_pct(rec: dict):
        if not isinstance(rec, dict):
            return None
        for k in ("percentage", "percent", "pct", "value", "bodyFatPct", "body_fat_pct", "waterPct", "water_pct"):
            v = rec.get(k)
            if isinstance(v, dict):
                v = v.get("value") if v.get("value") is not None else v.get("percentage")
            if v is not None:
                try:
                    return float(v)
                except Exception:
                    pass
        return None

    def extract_bmr_kcal(rec: dict):
        if not isinstance(rec, dict):
            return None
        obj = rec.get("basalMetabolicRate") if isinstance(rec.get("basalMetabolicRate"), dict) else rec
        for k in ("inKilocaloriesPerDay", "kilocalories_per_day", "kcal_per_day", "bmrKcal", "bmr_kcal", "kcal", "calories"):
            if obj.get(k) is not None:
                try:
                    return float(obj[k])
                except Exception:
                    pass
        for k in ("watts", "inWatts", "power_watts"):
            if obj.get(k) is not None:
                try:
                    return float(obj[k]) * 86400.0 / 4184.0
                except Exception:
                    pass
        return None

    # 1. Top-level or nested daily metrics
    sync_date = (
        payload.get("date")
        or (str(payload.get("sync_timestamp") or payload.get("timestamp") or "")[:10])
        or today_local()
    )
    metrics = payload.get("metrics") if isinstance(payload.get("metrics"), dict) else {}
    top_steps = payload.get("steps") if payload.get("steps") is not None else metrics.get("steps")
    top_weight = (
        payload.get("weightLbs")
        or payload.get("weight_lbs")
        or metrics.get("weightLbs")
        or metrics.get("weight_lbs")
    )
    if top_weight is None and (payload.get("weightKg") or payload.get("weight_kg") or metrics.get("weight_kg")):
        try:
            kg = float(payload.get("weightKg") or payload.get("weight_kg") or metrics.get("weight_kg"))
            top_weight = round(kg * 2.20462, 1)
        except Exception:
            pass
    top_sleep = payload.get("sleepHours") or payload.get("sleep_hours") or metrics.get("sleep_hours")
    top_bf = payload.get("bodyFatPct") or payload.get("body_fat_pct") or metrics.get("bodyFatPct") or metrics.get("body_fat_pct")
    top_lm = payload.get("leanMassLbs") or payload.get("lean_mass_lbs") or metrics.get("leanMassLbs") or metrics.get("lean_mass_lbs")
    top_bm = payload.get("boneMassLbs") or payload.get("bone_mass_lbs") or metrics.get("boneMassLbs") or metrics.get("bone_mass_lbs")
    top_wm = payload.get("waterMassLbs") or payload.get("water_mass_lbs") or metrics.get("waterMassLbs") or metrics.get("water_mass_lbs")
    top_wp = payload.get("waterPct") or payload.get("water_pct") or metrics.get("waterPct") or metrics.get("water_pct")
    top_bmr = payload.get("bmrKcal") or payload.get("bmr_kcal") or metrics.get("bmrKcal") or metrics.get("bmr_kcal")
    top_vf = payload.get("visceralFat") or payload.get("visceral_fat") or metrics.get("visceralFat") or metrics.get("visceral_fat")
    if any(v is not None for v in (top_steps, top_weight, top_sleep, top_bf, top_lm, top_bm, top_wm, top_wp, top_bmr, top_vf)):
        upsert_daily(
            sync_date,
            steps=top_steps,
            weight_lbs=top_weight,
            sleep_hrs=top_sleep,
            body_fat_pct=top_bf,
            lean_mass_lbs=top_lm,
            bone_mass_lbs=top_bm,
            water_mass_lbs=top_wm,
            water_pct=top_wp,
            bmr_kcal=top_bmr,
            visceral_fat=top_vf,
        )

    # 2. Batch daily records (historical import or HC Webhook steps array)
    for item in payload.get("daily", []) if isinstance(payload.get("daily"), list) else []:
        if isinstance(item, dict):
            upsert_daily(
                item.get("date") or item.get("start_time") or "",
                steps=item.get("steps") or item.get("count"),
                weight_lbs=item.get("weightLbs") or item.get("weight_lbs"),
                sleep_hrs=item.get("sleepHours") or item.get("sleep_hours"),
                body_fat_pct=item.get("bodyFatPct") or item.get("body_fat_pct"),
                lean_mass_lbs=item.get("leanMassLbs") or item.get("lean_mass_lbs"),
                bone_mass_lbs=item.get("boneMassLbs") or item.get("bone_mass_lbs"),
                water_mass_lbs=item.get("waterMassLbs") or item.get("water_mass_lbs"),
                water_pct=item.get("waterPct") or item.get("water_pct"),
                bmr_kcal=item.get("bmrKcal") or item.get("bmr_kcal"),
                visceral_fat=item.get("visceralFat") or item.get("visceral_fat"),
            )

    # HC Webhook v1.9+ top-level OR nested "data" dict
    # Supports both top-level keys (steps, distance, active_calories, weight, sleep_session, exercise_session)
    # and payload["data"] dict.
    d_obj = payload["data"] if isinstance(payload.get("data"), dict) else payload
    if isinstance(d_obj, dict):
        seen_steps = u.setdefault("stepRecords", {})

        # Steps array (handles both HC Webhook midnight-anchored daily aggregates and raw StepsRecord items)
        step_list = d_obj.get("steps") if isinstance(d_obj.get("steps"), list) else (
            d_obj.get("StepsRecord") or d_obj.get("step") or []
        )
        if isinstance(step_list, list) and step_list:
            affected_dates = set()
            for rec in step_list:
                if not isinstance(rec, dict):
                    continue
                st = str(rec.get("startTime") or rec.get("start_time") or rec.get("time") or today_local())
                en = str(rec.get("endTime") or rec.get("end_time") or "")
                rdate = st[:10] if len(st) >= 10 else today_local()
                meta_id = (rec.get("metadata") or {}).get("id")
                try:
                    cnt = int(round(float(rec.get("count") or rec.get("steps") or 0)))
                except Exception:
                    cnt = 0
                if cnt <= 0:
                    continue
                is_midnight_agg = (not meta_id) and ("T00:00:00" in st)
                if is_midnight_agg:
                    rid = f"daily|{rdate}"
                    prev = seen_steps.get(rid, {}).get("count", 0)
                    seen_steps[rid] = {"date": rdate, "count": max(prev, cnt), "aggregate": True}
                else:
                    rid = str(meta_id or f"{st}|{en}")
                    seen_steps[rid] = {"date": rdate, "count": cnt}
                affected_dates.add(rdate)
            for ad in affected_dates:
                agg_key = f"daily|{ad}"
                if agg_key in seen_steps:
                    day_total = seen_steps[agg_key]["count"]
                else:
                    day_total = sum(v["count"] for v in seen_steps.values() if v["date"] == ad)
                upsert_daily(ad, steps=day_total)

        # Distance array (HC Webhook v1.9.32: [{"meters": ..., "start_time": ..., "end_time": ...}])
        dist_list = d_obj.get("distance") if isinstance(d_obj.get("distance"), list) else []
        if dist_list:
            dist_by_day = {}
            for rec in dist_list:
                if not isinstance(rec, dict):
                    continue
                st = str(rec.get("start_time") or rec.get("startTime") or today_local())
                rdate = st[:10]
                m_val = rec.get("meters") or rec.get("distance") or 0
                try:
                    dist_by_day[rdate] = dist_by_day.get(rdate, 0.0) + float(m_val)
                except Exception:
                    pass
            for d, meters in dist_by_day.items():
                upsert_daily(d, distance_mi=meters / 1609.344)

        # Active calories array (HC Webhook v1.9.32: [{"calories": ..., "start_time": ..., "end_time": ...}])
        cal_list = d_obj.get("active_calories") if isinstance(d_obj.get("active_calories"), list) else []
        if cal_list:
            cal_by_day = {}
            for rec in cal_list:
                if not isinstance(rec, dict):
                    continue
                st = str(rec.get("start_time") or rec.get("startTime") or today_local())
                rdate = st[:10]
                c_val = rec.get("calories") or rec.get("kcal") or 0
                try:
                    cal_by_day[rdate] = cal_by_day.get(rdate, 0.0) + float(c_val)
                except Exception:
                    pass
            for d, kcal in cal_by_day.items():
                upsert_daily(d, active_kcal=kcal)

        # Weight array
        weight_list = d_obj.get("weight") if isinstance(d_obj.get("weight"), list) else (d_obj.get("WeightRecord") or [])
        if isinstance(weight_list, list):
            for rec in weight_list:
                if not isinstance(rec, dict):
                    continue
                rdate = str(rec.get("time") or rec.get("start_time") or rec.get("startTime") or today_local())[:10]
                w_lbs = extract_mass_lbs(rec, "weight")
                if w_lbs is not None:
                    upsert_daily(rdate, weight_lbs=w_lbs)

        # Body Fat array (HC Webhook: body_fat / BodyFatRecord)
        bf_list = d_obj.get("body_fat") if isinstance(d_obj.get("body_fat"), list) else (d_obj.get("BodyFatRecord") or [])
        if isinstance(bf_list, list):
            for rec in bf_list:
                if not isinstance(rec, dict):
                    continue
                rdate = str(rec.get("time") or rec.get("start_time") or rec.get("startTime") or today_local())[:10]
                pct = extract_pct(rec)
                if pct is not None:
                    upsert_daily(rdate, body_fat_pct=pct)

        # Lean Body Mass array (HC Webhook: lean_body_mass / LeanBodyMassRecord / muscle_mass)
        lm_list = (
            d_obj.get("lean_body_mass")
            if isinstance(d_obj.get("lean_body_mass"), list)
            else (d_obj.get("LeanBodyMassRecord") or d_obj.get("muscle_mass") or [])
        )
        if isinstance(lm_list, list):
            for rec in lm_list:
                if not isinstance(rec, dict):
                    continue
                rdate = str(rec.get("time") or rec.get("start_time") or rec.get("startTime") or today_local())[:10]
                lm_lbs = extract_mass_lbs(rec, "mass")
                if lm_lbs is not None:
                    upsert_daily(rdate, lean_mass_lbs=lm_lbs)

        # Bone Mass array (HC Webhook: bone_mass / BoneMassRecord)
        bm_list = d_obj.get("bone_mass") if isinstance(d_obj.get("bone_mass"), list) else (d_obj.get("BoneMassRecord") or [])
        if isinstance(bm_list, list):
            for rec in bm_list:
                if not isinstance(rec, dict):
                    continue
                rdate = str(rec.get("time") or rec.get("start_time") or rec.get("startTime") or today_local())[:10]
                bm_lbs = extract_mass_lbs(rec, "mass")
                if bm_lbs is not None:
                    upsert_daily(rdate, bone_mass_lbs=bm_lbs)

        # Body Water Mass array (HC Webhook: body_water_mass / BodyWaterMassRecord / body_water)
        wm_list = (
            d_obj.get("body_water_mass")
            if isinstance(d_obj.get("body_water_mass"), list)
            else (d_obj.get("BodyWaterMassRecord") or d_obj.get("body_water") or [])
        )
        if isinstance(wm_list, list):
            for rec in wm_list:
                if not isinstance(rec, dict):
                    continue
                rdate = str(rec.get("time") or rec.get("start_time") or rec.get("startTime") or today_local())[:10]
                wm_lbs = extract_mass_lbs(rec, "mass")
                wp = extract_pct(rec) if wm_lbs is None else None
                if wm_lbs is not None or wp is not None:
                    upsert_daily(rdate, water_mass_lbs=wm_lbs, water_pct=wp)

        # Basal Metabolic Rate array (HC Webhook: basal_metabolic_rate / BasalMetabolicRateRecord)
        bmr_list = (
            d_obj.get("basal_metabolic_rate")
            if isinstance(d_obj.get("basal_metabolic_rate"), list)
            else (d_obj.get("BasalMetabolicRateRecord") or d_obj.get("bmr") or [])
        )
        if isinstance(bmr_list, list):
            for rec in bmr_list:
                if not isinstance(rec, dict):
                    continue
                rdate = str(rec.get("time") or rec.get("start_time") or rec.get("startTime") or today_local())[:10]
                kcal = extract_bmr_kcal(rec)
                if kcal is not None:
                    upsert_daily(rdate, bmr_kcal=kcal)

        # Sleep array
        sleep_list = (
            d_obj.get("sleep_session")
            or d_obj.get("sleep")
            or d_obj.get("SleepSessionRecord")
            or []
        )
        if isinstance(sleep_list, list):
            for rec in sleep_list:
                if not isinstance(rec, dict):
                    continue
                st = rec.get("startTime") or rec.get("start_time")
                en = rec.get("endTime") or rec.get("end_time")
                if st and en:
                    try:
                        t1 = datetime.fromisoformat(str(st).replace("Z", "+00:00"))
                        t2 = datetime.fromisoformat(str(en).replace("Z", "+00:00"))
                        hrs = round((t2 - t1).total_seconds() / 3600.0, 2)
                        upsert_daily(str(en)[:10], sleep_hrs=hrs)
                    except Exception:
                        pass

        # Menstruation Period & Flow arrays (HC Webhook / Health Connect)
        for mkey in ("menstruation_period", "menstruation_periods", "MenstruationPeriodRecord", "menstruation"):
            mlist = d_obj.get(mkey)
            if not isinstance(mlist, list):
                continue
            for rec in mlist:
                if not isinstance(rec, dict):
                    continue
                meta = rec.get("metadata") if isinstance(rec.get("metadata"), dict) else {}
                rid = rec.get("id") or meta.get("id")
                src = str(meta.get("data_origin") or rec.get("source") or "Health Connect")
                st = rec.get("start_time") or rec.get("startTime") or rec.get("startDate")
                en = rec.get("end_time") or rec.get("endTime") or rec.get("endDate")
                tm = rec.get("time") or rec.get("date")
                flow_v = rec.get("flow") if rec.get("flow") is not None else rec.get("flow_type")
                if st and (en or mkey != "menstruation" or flow_v is None):
                    upsert_period(st, en, rid, src)
                elif tm or flow_v is not None:
                    upsert_flow(tm or st, flow_v, rid, src)

        for fkey in ("menstruation_flow", "menstruation_flows", "MenstruationFlowRecord"):
            flist = d_obj.get(fkey)
            if not isinstance(flist, list):
                continue
            for rec in flist:
                if not isinstance(rec, dict):
                    continue
                meta = rec.get("metadata") if isinstance(rec.get("metadata"), dict) else {}
                rid = rec.get("id") or meta.get("id")
                src = str(meta.get("data_origin") or rec.get("source") or "Health Connect")
                tm = rec.get("time") or rec.get("start_time") or rec.get("startTime") or rec.get("date")
                flow_v = rec.get("flow") if rec.get("flow") is not None else rec.get("flow_type")
                upsert_flow(tm, flow_v, rid, src)

        # Exercise / Workouts array
        ex_list = (
            d_obj.get("exercise_session")
            or d_obj.get("exercise_sessions")
            or d_obj.get("exercise")
            or d_obj.get("exercises")
            or d_obj.get("ExerciseSessionRecord")
            or []
        )
        if isinstance(ex_list, list):
            for rec in ex_list:
                if isinstance(rec, dict):
                    st = rec.get("startTime") or rec.get("start_time")
                    en = rec.get("endTime") or rec.get("end_time")
                    if rec.get("durationMin") is None and st and en:
                        try:
                            t1 = datetime.fromisoformat(str(st).replace("Z", "+00:00"))
                            t2 = datetime.fromisoformat(str(en).replace("Z", "+00:00"))
                            rec = {**rec, "durationMin": round((t2 - t1).total_seconds() / 60.0, 1)}
                        except Exception:
                            pass
                    if rec.get("id") is None and isinstance(rec.get("metadata"), dict) and rec["metadata"].get("id"):
                        rec = {**rec, "id": rec["metadata"]["id"]}
                    nw = normalize_workout(rec)
                    if nw:
                        if nw["id"] in existing_ids:
                            workouts[existing_ids[nw["id"]]] = nw
                            stats["workoutsUpdated"] += 1
                        else:
                            existing_ids[nw["id"]] = len(workouts)
                            workouts.append(nw)
                            stats["workoutsAdded"] += 1

    # HC Webhook style "data" list (generic Health Connect records)
    if isinstance(payload.get("data"), list):
        step_buckets = {}
        for rec in payload["data"]:
            if not isinstance(rec, dict):
                continue
            rtype = str(rec.get("type") or rec.get("recordType") or "").lower()
            rdate = str(rec.get("startTime") or rec.get("start_time") or rec.get("time") or today_local())[:10]
            if "step" in rtype:
                cnt = rec.get("count") or rec.get("steps") or 0
                try:
                    step_buckets[rdate] = step_buckets.get(rdate, 0) + int(round(float(cnt)))
                except Exception:
                    pass
            elif "weight" in rtype:
                w = extract_mass_lbs(rec, "weight")
                upsert_daily(rdate, weight_lbs=w)
            elif "bodyfat" in rtype or "body_fat" in rtype:
                upsert_daily(rdate, body_fat_pct=extract_pct(rec))
            elif "leanbodymass" in rtype or "lean_body_mass" in rtype:
                upsert_daily(rdate, lean_mass_lbs=extract_mass_lbs(rec, "mass"))
            elif "bonemass" in rtype or "bone_mass" in rtype:
                upsert_daily(rdate, bone_mass_lbs=extract_mass_lbs(rec, "mass"))
            elif "bodywater" in rtype or "body_water" in rtype:
                wm = extract_mass_lbs(rec, "mass")
                upsert_daily(rdate, water_mass_lbs=wm, water_pct=(extract_pct(rec) if wm is None else None))
            elif "basalmetabolic" in rtype or "basal_metabolic" in rtype or rtype == "bmr":
                upsert_daily(rdate, bmr_kcal=extract_bmr_kcal(rec))
            elif "exercise" in rtype or "workout" in rtype:
                nw = normalize_workout(rec)
                if nw:
                    if nw["id"] in existing_ids:
                        workouts[existing_ids[nw["id"]]] = nw
                        stats["workoutsUpdated"] += 1
                    else:
                        existing_ids[nw["id"]] = len(workouts)
                        workouts.append(nw)
                        stats["workoutsAdded"] += 1
        for d, s_total in step_buckets.items():
            upsert_daily(d, steps=s_total)

    # 3. Workouts list
    w_list = payload.get("workouts") or payload.get("exercises") or []
    if isinstance(w_list, list):
        for raw_w in w_list:
            nw = normalize_workout(raw_w)
            if not nw:
                continue
            if nw["id"] in existing_ids:
                workouts[existing_ids[nw["id"]]] = nw
                stats["workoutsUpdated"] += 1
            else:
                existing_ids[nw["id"]] = len(workouts)
                workouts.append(nw)
                stats["workoutsAdded"] += 1

    workouts.sort(key=lambda x: x.get("startTime") or x.get("date") or "", reverse=True)
    health["updatedAt"] = ts
    return stats


def sync_member_weight_to_state(hh: dict, member_id: str, health: dict):
    """Reflects latest synced weight into the member's state.json when enabled in household.json."""
    member = get_member(hh, member_id)
    if not member or not (member.get("health") or {}).get("syncWeightToState"):
        return
    state_file = get_member_file(member, "state.json")
    if not state_file.exists():
        return
    try:
        state = load_json(state_file, {})
        m_daily = health.get("users", {}).get(member_id, {}).get("daily", {})
        dated_weights = [(d, rec["weightLbs"]) for d, rec in m_daily.items() if rec.get("weightLbs") is not None]
        if dated_weights:
            dated_weights.sort(key=lambda x: x[0])
            latest_w = dated_weights[-1][1]
            if state.get("metrics", {}).get("weightCurrent") != latest_w:
                state.setdefault("metrics", {})["weightCurrent"] = latest_w
                state["updatedAt"] = now_iso()
                atomic_write_json(state_file, state)
    except Exception:
        pass


def parse_csv_import(csv_text: str, tz_name: str = "America/Los_Angeles") -> dict:
    """Strictly parses Samsung Health summary CSV exports (exercise, pedometer_day_summary,
    step_daily_trend, weight) or generic simple CSVs. Skips unrelated com.samsung.* tables
    so selecting all files in a Samsung export folder never pollutes workouts/steps.
    """
    from zoneinfo import ZoneInfo

    local_tz = ZoneInfo(tz_name or "America/Los_Angeles")
    lines = [ln for ln in csv_text.splitlines() if ln.strip()]
    if not lines:
        return {"daily": [], "workouts": []}

    meta_table = ""
    if lines[0].startswith("com.samsung."):
        meta_table = lines[0].split(",")[0].strip().lower()
        lines = lines[1:]

    # Strict whitelist when file is a Samsung Health export
    is_samsung = bool(meta_table)
    is_samsung_exercise = meta_table == "com.samsung.shealth.exercise"
    is_samsung_steps = meta_table in (
        "com.samsung.shealth.tracker.pedometer_day_summary",
        "com.samsung.shealth.step_daily_trend",
    )
    is_samsung_weight = meta_table == "com.samsung.health.weight"

    if is_samsung and not (is_samsung_exercise or is_samsung_steps or is_samsung_weight):
        return {"daily": [], "workouts": []}

    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    daily_rows = []
    workout_rows = []
    if not reader.fieldnames:
        return {"daily": [], "workouts": []}

    cols = {}
    for c in reader.fieldnames:
        if not c:
            continue
        cl = c.strip().lower()
        cols[cl] = c
        short = cl.split(".")[-1]
        if short not in cols:
            cols[short] = c

    SAMSUNG_EX_TYPES = {
        "1001": "WALKING",
        "1002": "RUNNING",
        "11007": "CYCLING",
        "13001": "HIKING",
        "14001": "SWIMMING",
        "10001": "STRENGTH",
        "10002": "CIRCUIT",
        "10004": "STRENGTH",
        "15001": "TREADMILL",
        "15003": "INDOOR_WORKOUT",
    }

    def utc_to_local_str(ts_raw: str) -> tuple[str, str]:
        if not ts_raw:
            d = today_local()
            return d, f"{d}T07:00:00-08:00"
        if ts_raw.isdigit() and len(ts_raw) >= 12:
            dt = datetime.fromtimestamp(int(ts_raw) / 1000, tz=local_tz)
            return dt.strftime("%Y-%m-%d"), dt.isoformat(timespec="seconds")
        try:
            clean = ts_raw.replace(" ", "T")
            if "+" not in clean and "Z" not in clean and len(clean) >= 19:
                dt = datetime.fromisoformat(clean + "+00:00").astimezone(local_tz)
            else:
                dt = datetime.fromisoformat(clean.replace("Z", "+00:00")).astimezone(local_tz)
            return dt.strftime("%Y-%m-%d"), dt.isoformat(timespec="seconds")
        except Exception:
            return ts_raw[:10], ts_raw

    for row in reader:
        def get_col(*names):
            for n in names:
                if n in cols and row.get(cols[n]) not in (None, ""):
                    return row[cols[n]].strip()
            return None

        if is_samsung_exercise or (not is_samsung and get_col("exercise_type", "activity")):
            ex_type = get_col("exercise_type", "type", "activity") or "WORKOUT"
            ex_type = SAMSUNG_EX_TYPES.get(ex_type, ex_type)
            dur_val = get_col("duration", "duration_minutes", "duration_min")
            dur_num = None
            if dur_val:
                try:
                    d_f = float(dur_val)
                    dur_num = round(d_f / 60000.0, 1) if is_samsung_exercise else (round(d_f / 60000.0, 1) if d_f > 600 else round(d_f, 1))
                except Exception:
                    pass
            if dur_num is not None and dur_num < 3.0:
                continue

            dist_val = get_col("distance", "distance_miles", "distance_meters")
            dist_miles = None
            if dist_val:
                try:
                    dm = float(dist_val)
                    dist_miles = round(dm / 1609.344, 2) if (is_samsung_exercise or "distance_meters" in cols) else round(dm, 2)
                except Exception:
                    pass

            st_raw = get_col("start_time", "create_time", "date")
            d_local, st_local = utc_to_local_str(st_raw)
            workout_rows.append(
                {
                    "date": d_local,
                    "startTime": st_local,
                    "type": ex_type,
                    "durationMin": dur_num,
                    "distanceMiles": dist_miles,
                    "avgHr": get_col("mean_heart_rate", "avg_hr", "heart_rate"),
                    "source": "Samsung Health CSV" if is_samsung else "CSV Historical Import",
                }
            )
            continue

        if is_samsung_steps or is_samsung_weight or not is_samsung:
            step_val = get_col("step_count", "steps", "count") if (is_samsung_steps or not is_samsung) else None
            weight_val = get_col("weight_lbs", "weightlbs", "weight") if (is_samsung_weight or not is_samsung) else None
            if weight_val is not None and (is_samsung_weight or ("weight_lbs" not in cols and "weightlbs" not in cols)):
                try:
                    wf = float(weight_val)
                    if 35 <= wf <= 130:
                        weight_val = str(round(wf * 2.20462, 1))
                except Exception:
                    pass
            if step_val is None and weight_val is None:
                continue
            dt_raw = get_col("date", "day_time", "start_time", "create_time")
            d_local, _ = utc_to_local_str(dt_raw)
            daily_rows.append(
                {
                    "date": d_local,
                    "steps": step_val,
                    "weightLbs": weight_val,
                    "sleepHours": get_col("sleep_hours", "sleep") if not is_samsung else None,
                }
            )

    return {"daily": daily_rows, "workouts": workout_rows}


class DashboardHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def _send_json(self, code: int, payload: dict, extra_headers: list[tuple[str, str]] | None = None):
        body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        origin = self.headers.get("Origin")
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.send_header("Vary", "Origin")
        else:
            self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-LifeOS-Client-Sync")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        for hk, hv in (extra_headers or []):
            self.send_header(hk, hv)
        self.end_headers()
        self.wfile.write(body)

    def _redirect(self, location: str):
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _get_session_user(self, hh: dict | None = None) -> str | None:
        hh = hh or load_household()
        active_profiles = get_all_profile_ids(hh)
        auth_hdr = (self.headers.get("Authorization") or "").strip()
        if auth_hdr.lower().startswith("bearer "):
            bearer = auth_hdr[7:].strip()
            if bearer:
                uid = verify_session(bearer, load_auth_config(hh))
                if uid and uid in active_profiles:
                    return uid
        raw_cookie = self.headers.get("Cookie")
        if not raw_cookie:
            return None
        c = SimpleCookie()
        try:
            c.load(raw_cookie)
        except Exception:
            return None
        morsel = c.get(SESSION_COOKIE_NAME)
        if not morsel:
            return None
        uid = verify_session(morsel.value, load_auth_config(hh))
        return uid if (uid and uid in active_profiles) else None

    def _resolve_icon_user(self, hh: dict, query_str: str) -> str | None:
        session_user = self._get_session_user(hh)
        qs = parse_qs(query_str)
        req_u = (qs.get("u") or [""])[0].strip()
        wb_id = get_wallboard_id(hh)
        if session_user:
            if not req_u or req_u == session_user:
                return session_user
            if req_u == "shared" or (wb_id and req_u == wb_id):
                return "shared"
            if session_user in get_adult_and_wallboard_profile_ids(hh) and is_child_profile(hh, req_u):
                return req_u
            return session_user
        if req_u == "shared" or (req_u and req_u in get_all_profile_ids(hh)):
            return req_u
        return None

    def _client_ip(self) -> str:
        try:
            return str(self.client_address[0] or "unknown")
        except Exception:
            return "unknown"

    def _send_pin_rate_limited(self, retry_after: int) -> None:
        self._send_json(
            429,
            {
                "error": f"Too many failed PIN attempts. Try again in {retry_after} seconds.",
                "retryAfter": retry_after,
            },
            extra_headers=[("Retry-After", str(retry_after))],
        )

    def _is_admin_unlocked(self, hh: dict, user: str) -> tuple[bool, bool]:
        auth_cfg = load_auth_config(hh)
        admin_pin = str((auth_cfg.get("admin") or {}).get("pin") or "").strip()
        if not admin_pin:
            return (False, True)
        pin_hdr = (self.headers.get("X-LifeOS-Admin-Pin") or "").strip()
        if pin_hdr:
            ip = self._client_ip()
            if pin_rate_limit_check("admin", ip, "admin") == 0:
                if verify_pin(pin_hdr, admin_pin):
                    pin_rate_limit_reset("admin", ip, "admin")
                    return (True, True)
                pin_rate_limit_record_failure("admin", ip, "admin")
        raw_cookie = self.headers.get("Cookie")
        if raw_cookie:
            c = SimpleCookie()
            try:
                c.load(raw_cookie)
                morsel = c.get(ADMIN_COOKIE_NAME)
                if morsel and verify_admin_session(morsel.value, user, auth_cfg):
                    return (True, True)
            except Exception:
                pass
        return (True, False)

    def _require_admin(self, hh: dict, user: str) -> bool:
        has_pin, unlocked = self._is_admin_unlocked(hh, user)
        if has_pin and not unlocked:
            self._send_json(403, {"error": "Admin PIN required", "adminLocked": True})
            return False
        return True

    def _require_access(self, hh: dict, allowed: set[str], is_api: bool = True) -> str | None:
        user = self._get_session_user(hh)
        if not user:
            if is_api:
                self._send_json(401, {"error": "Sign in required", "loginUrl": "/login.html"})
            else:
                next_q = urllib.parse.quote(self.path, safe="/?=&")
                self._redirect(f"/login.html?next={next_q}")
            return None
        if user not in allowed:
            if is_api:
                self._send_json(403, {"error": "Forbidden for current profile", "currentUser": user})
            else:
                auth_cfg = load_auth_config(hh)
                home = auth_cfg.get("profiles", {}).get(user, {}).get("home", "/family.html")
                self._redirect(home)
            return None
        return user

    def _require_member(self, hh: dict, required_page: str | None = None) -> tuple[str | None, dict | None]:
        members = get_members_map(hh)
        if required_page:
            allowed = {mid for mid, m in members.items() if required_page in get_member_pages(m)}
        else:
            allowed = set(members.keys())
        uid = self._require_access(hh, allowed, is_api=True)
        if not uid:
            return None, None
        return uid, members.get(uid)

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length", "0"))
        return self.rfile.read(length) if length > 0 else b""

    def do_OPTIONS(self):
        self.send_response(204)
        origin = self.headers.get("Origin")
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.send_header("Vary", "Origin")
        else:
            self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-LifeOS-Client-Sync")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.end_headers()

    def do_HEAD(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path in ("/manifest.json", "/icon-192.png", "/icon-512.png", "/icon-maskable-512.png", "/apple-touch-icon.png", "/reminder.png"):
            hh = load_household()
            icon_user = self._resolve_icon_user(hh, parsed.query)
            if path == "/manifest.json":
                data = _build_dynamic_manifest(hh=hh, user_id=icon_user)
                if data is None:
                    self.send_error(404, "manifest.json not found")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/manifest+json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Vary", "Cookie")
                self.end_headers()
                return
            if path == "/reminder.png":
                img_path, _ = resolve_reminder_image_path(hh, icon_user)
                if img_path is None:
                    self.send_error(404, "reminder.png not found")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(img_path.stat().st_size))
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Vary", "Cookie")
                self.end_headers()
                return
            size_map = {
                "/icon-192.png": (192, False),
                "/icon-512.png": (512, False),
                "/icon-maskable-512.png": (512, True),
                "/apple-touch-icon.png": (180, False),
            }
            req_size, is_maskable = size_map[path]
            rem_icon = _get_reminder_icon(req_size, is_maskable, hh=hh, user_id=icon_user)
            if rem_icon is not None:
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(rem_icon[0])))
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Vary", "Cookie")
                self.end_headers()
                return
        super().do_HEAD()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        hh = load_household()
        all_profiles = get_all_profile_ids(hh)
        adult_wallboard_profiles = get_adult_and_wallboard_profile_ids(hh)
        member_ids = set(get_members_map(hh).keys())

        if path == "/sw.js":
            sw_file = WEB_DIR / "sw.js"
            if not sw_file.exists():
                self.send_error(404, "sw.js not found")
                return
            data = sw_file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)
            return

        if path == "/manifest.json":
            icon_user = self._resolve_icon_user(hh, parsed.query)
            data = _build_dynamic_manifest(hh=hh, user_id=icon_user)
            if data is None:
                self.send_error(404, "manifest.json not found")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/manifest+json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Vary", "Cookie")
            self.end_headers()
            self.wfile.write(data)
            return

        if path in ("/icon-192.png", "/icon-512.png", "/icon-maskable-512.png", "/apple-touch-icon.png"):
            size_map = {
                "/icon-192.png": (192, False),
                "/icon-512.png": (512, False),
                "/icon-maskable-512.png": (512, True),
                "/apple-touch-icon.png": (180, False),
            }
            req_size, is_maskable = size_map[path]
            icon_user = self._resolve_icon_user(hh, parsed.query)
            rem_icon = _get_reminder_icon(req_size, is_maskable, hh=hh, user_id=icon_user)
            if rem_icon is not None:
                data = rem_icon[0]
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Vary", "Cookie")
                self.end_headers()
                self.wfile.write(data)
                return

        if path == "/reminder.png":
            icon_user = self._resolve_icon_user(hh, parsed.query)
            img_path, _ = resolve_reminder_image_path(hh, icon_user)
            if img_path is None:
                self.send_error(404, "reminder.png not found")
                return
            data = img_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Vary", "Cookie")
            self.end_headers()
            self.wfile.write(data)
            return

        if path == "/api/ping":
            self._send_json(200, {"ok": True, "server": "life-os", "ts": now_iso()})
            return

        if path == "/api/household":
            cur_user = self._get_session_user(hh)
            self._send_json(200, build_public_household(hh, cur_user))
            return

        if path == "/api/interstitial":
            try:
                qs = parse_qs(parsed.query)
                include_personal = (qs.get("includePersonal") or ["0"])[0] == "1"
                session_user = self._get_session_user(hh) if include_personal else None
                self._send_json(
                    200,
                    build_interstitial_payload(hh, user=session_user, include_personal=include_personal),
                )
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/interstitial/config":
            try:
                self._send_json(200, load_interstitial_config())
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/widgets/catalog":
            user = self._get_session_user(hh)
            if not user:
                self._send_json(401, {"error": "Sign in required", "loginUrl": "/login.html"})
                return
            try:
                self._send_json(200, build_widget_catalog(hh, user))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path.startswith("/api/widgets/"):
            page_id = path[len("/api/widgets/"):].strip().strip("/").lower()
            qs = parse_qs(parsed.query)
            include_done = (qs.get("includeDone") or ["0"])[0] in ("1", "true", "yes")
            if page_id == "shopping":
                user = self._require_access(
                    hh,
                    get_allowed_profiles_for_shared_page(hh, "/shopping.html"),
                    is_api=True,
                )
                if not user:
                    return
                try:
                    self._send_json(200, build_shopping_widget_payload(hh, user, include_done=include_done))
                except Exception as exc:
                    self._send_json(500, {"error": str(exc)})
                return
            if page_id == "personal-tasks":
                uid, member = self._require_member(hh)
                if not member or not uid:
                    return
                try:
                    self._send_json(200, build_personal_tasks_widget_payload(hh, uid, member, include_done=include_done))
                except Exception as exc:
                    self._send_json(500, {"error": str(exc)})
                return
            self._send_json(404, {"error": f"Unknown widget page: {page_id}"})
            return

        if path == "/api/auth/profiles":
            if not is_household_initialized():
                self._send_json(
                    200,
                    {
                        "householdName": "Family Life OS",
                        "profiles": [],
                        "initialized": False,
                        "localMode": False,
                    },
                )
                return
            auth_cfg = load_auth_config(hh)
            ordered_ids = [str(m["id"]) for m in (hh.get("members") or []) if isinstance(m, dict) and m.get("id")]
            for cid in get_child_login_profiles(hh).keys():
                if cid not in ordered_ids:
                    ordered_ids.append(cid)
            wb_id = get_wallboard_id(hh)
            if wb_id and wb_id not in ordered_ids:
                ordered_ids.append(wb_id)
            profiles = []
            for pid in ordered_ids:
                info = auth_cfg.get("profiles", {}).get(pid)
                if info:
                    profiles.append(
                        {
                            "id": pid,
                            "displayName": info.get("displayName", pid.title()),
                            "home": info.get("home", "/family.html"),
                            "accent": info.get("accent", "accent"),
                            "role": info.get("role", "adult"),
                            "hasPin": bool(str(info.get("pin") or "").strip()),
                            "pages": sorted(get_child_allowed_pages(hh, pid)) if info.get("role") == "child" else None,
                        }
                    )
            self._send_json(
                200,
                {
                    "householdName": hh.get("householdName", "Family Life OS"),
                    "profiles": profiles,
                    "initialized": True,
                    "localMode": False,
                },
            )
            return

        if path == "/api/auth/me":
            if not is_household_initialized():
                self._send_json(200, {"authenticated": False, "user": None, "initialized": False})
                return
            auth_cfg = load_auth_config(hh)
            user = self._get_session_user(hh)
            if not user:
                self._send_json(200, {"authenticated": False, "user": None, "initialized": True})
                return
            info = auth_cfg.get("profiles", {}).get(user, {})
            member = get_member(hh, user)
            is_child = is_child_profile(hh, user)
            self._send_json(
                200,
                {
                    "authenticated": True,
                    "initialized": True,
                    "user": user,
                    "displayName": info.get("displayName", user.title()),
                    "home": info.get("home", "/family.html"),
                    "accent": info.get("accent", "accent"),
                    "role": info.get("role", "adult"),
                    "pages": sorted(get_child_allowed_pages(hh, user)) if is_child else (sorted(get_member_pages(member)) if member else []),
                    "nav": [] if is_child else ((member.get("nav") or []) if member else []),
                    "childId": user if is_child else None,
                    "hasPin": bool(str(info.get("pin") or "").strip()),
                    "reminderImage": get_reminder_image_info(hh, user),
                },
            )
            return

        if path == "/api/profile/reminder-image":
            user = self._require_access(hh, all_profiles, is_api=True)
            if not user:
                return
            self._send_json(200, {"ok": True, "user": user, "reminderImage": get_reminder_image_info(hh, user)})
            return

        if path == "/api/admin/status":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            has_pin, unlocked = self._is_admin_unlocked(hh, user)
            self._send_json(
                200,
                {
                    "ok": True,
                    "user": user,
                    "isMember": user in member_ids,
                    "hasPin": has_pin,
                    "unlocked": unlocked,
                },
            )
            return

        if path == "/api/admin/prompt-context":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            if not self._require_admin(hh, user):
                return
            try:
                self._send_json(200, build_admin_prompt_context(hh, user))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/admin/reminder-images":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            if not self._require_admin(hh, user):
                return
            targets = []
            member = get_member(hh, user)
            if member:
                targets.append(
                    {
                        "id": user,
                        "label": f"{member.get('displayName') or user.title()} (My Profile)",
                        "role": "self",
                        "info": get_reminder_image_info(hh, user),
                    }
                )
            targets.append(
                {
                    "id": "shared",
                    "label": "Shared Household Default (Fallback & Wallboard)",
                    "role": "shared",
                    "info": get_reminder_image_info(hh, "shared"),
                }
            )
            for cid, dep in get_child_login_profiles(hh).items():
                targets.append(
                    {
                        "id": cid,
                        "label": f"{dep.get('displayName') or cid.title()} (Child Profile)",
                        "role": "child",
                        "info": get_reminder_image_info(hh, cid),
                    }
                )
            self._send_json(200, {"ok": True, "currentUser": user, "targets": targets})
            return

        if path == "/api/activity":
            user = self._require_access(hh, all_profiles, is_api=True)
            if not user:
                return
            if is_child_profile(hh, user):
                self._send_json(200, {"currentUser": user, "lastSeen": "", "unreadCount": 0, "unread": [], "recent": []})
                return
            try:
                act = load_activity(hh)
                entries = act.get("entries") or []
                last_seen = str((act.get("lastSeen") or {}).get(user) or "")
                if user in member_ids:
                    unread = [
                        e
                        for e in entries
                        if e.get("actor") != user and (not last_seen or str(e.get("timestamp") or "") > last_seen)
                    ]
                else:
                    unread = []
                self._send_json(
                    200,
                    {
                        "currentUser": user,
                        "lastSeen": last_seen,
                        "unreadCount": len(unread),
                        "unread": unread[:25],
                        "recent": entries[:30],
                    },
                )
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/history":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            try:
                qs = parse_qs(parsed.query)
                scope_filter = (qs.get("scope") or ["all"])[0].strip().lower()
                area_filter = (qs.get("area") or [""])[0].strip().lower()
                cat_filter = (qs.get("category") or [""])[0].strip().lower()
                subj_filter = (qs.get("subject") or [""])[0].strip().lower()
                q_filter = (qs.get("q") or [""])[0].strip().lower()
                from_date = (qs.get("from") or [""])[0].strip()
                to_date = (qs.get("to") or [""])[0].strip()
                limit = min(500, max(10, int((qs.get("limit") or ["250"])[0])))

                member = get_member(hh, user)
                combined: list[dict] = []
                fingerprints: set[str] = set()

                shared_entries = load_history_file(SHARED_HISTORY_FILE).get("entries") or []
                for e in shared_entries:
                    combined.append(e)
                    fingerprints.add(f"{e.get('area')}|{e.get('category')}|{e.get('summary')}")

                if member:
                    personal_entries = load_history_file(get_member_file(member, "history.json")).get("entries") or []
                    for e in personal_entries:
                        combined.append(e)
                        fingerprints.add(f"personal|{e.get('subjectTitle')}")

                combined.extend(collect_baseline_history(hh, user, member, fingerprints))
                combined.sort(key=lambda x: str(x.get("timestamp") or ""), reverse=True)

                goals_facet = []
                if member:
                    st = load_json(get_member_file(member, "state.json"), {})
                    for g in (st.get("goals") or []):
                        if isinstance(g, dict) and g.get("id"):
                            goals_facet.append({
                                "id": str(g["id"]),
                                "title": str(g.get("title") or "Untitled"),
                                "lane": str(g.get("lane") or g.get("tier") or ""),
                                "status": str(g.get("status") or ""),
                            })

                child_cats = sorted({
                    str(e.get("category"))
                    for e in combined
                    if e.get("area") == "child" and e.get("category")
                })
                all_cats = sorted({str(e.get("category")) for e in combined if e.get("category")})

                filtered = []
                for e in combined:
                    if scope_filter in ("personal", "shared") and e.get("scope") != scope_filter:
                        continue
                    if area_filter and str(e.get("area") or "").lower() != area_filter:
                        continue
                    if cat_filter and str(e.get("category") or "").lower() != cat_filter:
                        continue
                    if subj_filter:
                        sid = str(e.get("subjectId") or "").lower()
                        stitle = str(e.get("subjectTitle") or "").lower()
                        if subj_filter not in sid and subj_filter not in stitle:
                            continue
                    ts_str = str(e.get("timestamp") or "")
                    d_str = ts_str[:10]
                    if from_date and d_str and d_str < from_date:
                        continue
                    if to_date and d_str and d_str > to_date:
                        continue
                    if q_filter:
                        hay = " ".join([
                            str(e.get("summary") or ""),
                            str(e.get("subjectTitle") or ""),
                            str(e.get("category") or ""),
                            str(e.get("area") or ""),
                            " ".join(str(x) for x in (e.get("details") or [])),
                        ]).lower()
                        if q_filter not in hay:
                            continue
                    filtered.append(e)

                self._send_json(
                    200,
                    {
                        "currentUser": user,
                        "isMember": bool(member),
                        "totalCount": len(filtered),
                        "entries": filtered[:limit],
                        "facets": {
                            "goals": goals_facet,
                            "childCategories": child_cats,
                            "categories": all_cats,
                        },
                    },
                )
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/profile/reminder-image":
            user = self._require_access(hh, all_profiles, is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8") or "{}")
                if not isinstance(body, dict):
                    self._send_json(400, {"error": "Invalid JSON payload"})
                    return
                target = str(body.get("target") or "").strip()
                wb_id = get_wallboard_id(hh)
                if not target or target == user:
                    effective_target = user
                elif target == "shared" or (wb_id and target == wb_id) or is_child_profile(hh, target):
                    if user not in adult_wallboard_profiles:
                        self._send_json(403, {"error": "Forbidden for current profile"})
                        return
                    if not self._require_admin(hh, user):
                        return
                    effective_target = "shared" if (target == "shared" or (wb_id and target == wb_id)) else target
                else:
                    self._send_json(403, {"error": "Cannot modify another adult member's private picture"})
                    return
                if body.get("reset"):
                    info = reset_profile_reminder_image(hh, effective_target)
                    self._send_json(200, {"ok": True, "user": effective_target, "reminderImage": info})
                    return
                img_url = body.get("imageDataUrl")
                if not isinstance(img_url, str) or not img_url.strip():
                    self._send_json(400, {"error": "Missing imageDataUrl"})
                    return
                icons = body.get("icons") if isinstance(body.get("icons"), dict) else None
                info = save_profile_reminder_image(hh, effective_target, img_url, icons=icons)
                self._send_json(200, {"ok": True, "user": effective_target, "reminderImage": info})
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/member/state":
            uid, member = self._require_member(hh)
            if not member:
                return
            state_file = get_member_file(member, "state.json")
            if not state_file.exists():
                self._send_json(404, {"error": "state.json not found for current member"})
                return
            try:
                self._send_json(200, load_json(state_file, {}))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/member/housing":
            uid, member = self._require_member(hh, required_page="/housing.html")
            if not member:
                return
            try:
                self._send_json(200, load_json(get_member_file(member, "housing.json"), {}))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/member/care-log":
            uid, member = self._require_member(hh, required_page="/care-log.html")
            if not member:
                return
            try:
                fname = str(member.get("careLogFile") or "care_log.json")
                self._send_json(200, load_json(get_member_file(member, fname), {"version": 1, "entries": []}))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/member/romance":
            uid, member = self._require_member(hh, required_page="/romance.html")
            if not member:
                return
            try:
                default_rom = {
                    "version": 1,
                    "updatedAt": None,
                    "partnerProfile": {"notes": "", "loveSignals": [], "frictionBlockers": []},
                    "ideas": [],
                    "plans": [],
                }
                self._send_json(200, load_json(get_member_file(member, "romance.json"), default_rom))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/member/diary":
            uid, member = self._require_member(hh)
            if not member:
                return
            try:
                self._send_json(200, load_json(get_member_file(member, "diary.json"), default_diary_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/member/steam":
            uid, member = self._require_member(hh, required_page="/stats.html")
            if not member:
                return
            try:
                qs = parse_qs(parsed.query)
                force = qs.get("refresh", ["0"])[0] in ("1", "true")
                self._send_json(200, fetch_steam_summary(member, force_refresh=force))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/member/playnite":
            uid, member = self._require_member(hh, required_page="/stats.html")
            if not member:
                return
            try:
                self._send_json(200, load_json(get_member_file(member, "playnite_games.json"), {"updatedAt": None, "games": []}))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/child":
            user = self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/child.html"), is_api=True)
            if not user:
                return
            try:
                qs = parse_qs(parsed.query)
                req_id = (qs.get("id") or [""])[0].strip() or None
                dep_id = user if is_child_profile(hh, user) else req_id
                dep = get_dependent(hh, dep_id)
                data = load_json(get_child_file(hh, dep_id), default_child_data(dep.get("displayName", "Child")))
                self._send_json(200, data)
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/meals":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/meals.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(MEALS_FILE, {"version": 1, "days": [], "recipes": [], "groceryList": []}))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/sync":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/sync.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(SYNC_FILE, {"version": 1, "cadence": "", "nextAgenda": [], "activeAgreements": []}))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/priorities":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/priorities.html"), is_api=True):
                return
            try:
                self._send_json(
                    200,
                    load_json(
                        PRIORITIES_FILE,
                        {
                            "version": 1,
                            "updatedAt": None,
                            "maxActive": 3,
                            "currentContext": "",
                            "goals": [],
                        },
                    ),
                )
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/finances":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/finances.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(FINANCES_FILE, default_finances_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/house":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/house.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(HOUSE_FILE, default_house_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/maintenance":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/maintenance.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(MAINTENANCE_FILE, default_maintenance_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/storage":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/storage.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(STORAGE_FILE, default_storage_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/pets":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/pets.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(PETS_FILE, default_pets_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/vehicles":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/vehicles.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(VEHICLES_FILE, default_vehicles_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/tech-notes":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/tech-notes.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(TECH_NOTES_FILE, default_tech_notes_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/shopping":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/shopping.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(SHOPPING_FILE, default_shopping_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/food-reviews":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/food-reviews.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(FOOD_REVIEWS_FILE, default_food_reviews_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/contacts":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/contacts.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(CONTACTS_FILE, default_contacts_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/family-tree":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/family-tree.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(FAMILY_TREE_FILE, default_family_tree_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/media":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/media.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(MEDIA_FILE, default_media_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/references":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/references.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(REFERENCES_FILE, default_references_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/diary":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/diary.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(DIARY_FILE, default_diary_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/exercises":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/exercises.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(EXERCISES_FILE, default_exercises_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/mental-health":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/mental-health.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(MENTAL_HEALTH_FILE, default_mental_health_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/intimacy":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/intimacy.html"), is_api=True):
                return
            try:
                self._send_json(200, load_json(INTIMACY_FILE, default_intimacy_data()))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/sync-digest":
            if not self._require_access(hh, adult_wallboard_profiles, is_api=True):
                return
            try:
                qs = parse_qs(parsed.query)
                days = int((qs.get("days") or ["7"])[0])
                self._send_json(200, build_sync_digest(hh, days=days))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/search":
            user = self._require_access(hh, all_profiles, is_api=True)
            if not user:
                return
            try:
                qs = parse_qs(parsed.query)
                q = (qs.get("q") or [""])[0]
                member = get_member(hh, user)
                hits = run_global_search(hh, user, member, q)
                self._send_json(200, {"query": q, "count": len(hits), "results": hits})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/custom-page":
            if not self._require_access(hh, adult_wallboard_profiles, is_api=True):
                return
            try:
                qs = parse_qs(parsed.query)
                slug = (qs.get("slug") or [""])[0]
                pf = get_custom_page_file(slug)
                if not pf.exists():
                    self._send_json(404, {"error": "Custom goal page not found"})
                    return
                self._send_json(200, load_json(pf, {}))
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})
            return

        if path == "/api/sync/bundle":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            try:
                member = get_member(hh, user)
                self._send_json(200, build_scoped_sync_bundle(hh, user, member))
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/backup":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            try:
                member = get_member(hh, user)
                zip_bytes = build_scoped_backup_zip(hh, member)
                fname = f"life-os-backup-{user}-{today_local()}.zip"
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                self.send_header("Content-Length", str(len(zip_bytes)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(zip_bytes)
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/conflicts":
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/conflicts.html"), is_api=True):
                return
            try:
                members = hh.get("members") or []
                default_partners = [m.get("displayName", m.get("id", "Partner")) for m in members[:2]] or ["Partner A", "Partner B"]
                self._send_json(
                    200,
                    load_json(
                        CONFLICTS_FILE,
                        {
                            "version": 1,
                            "updatedAt": None,
                            "partners": default_partners,
                            "guide": "",
                            "conflicts": [],
                        },
                    ),
                )
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/contacts/fetch-photo":
            user = self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/contacts.html"), is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                url = str((body or {}).get("url") or "").strip()
                data_url, err = fetch_external_contact_photo(url)
                if err or not data_url:
                    self._send_json(502, {"error": err or "Could not fetch image"})
                    return
                self._send_json(200, {"ok": True, "dataUrl": data_url})
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})
            return

        if path == "/api/health-sync":
            cfg = load_config(hh)
            qs = parse_qs(parsed.query)
            token = qs["token"][0] if "token" in qs else ""
            user_id = resolve_user_from_token(token, cfg) if token else None
            self._send_json(
                200,
                {
                    "ok": True,
                    "endpoint": "/api/health-sync",
                    "acceptedMethods": ["POST"],
                    "tokenValid": bool(user_id) if token else None,
                    "user": user_id,
                    "hint": "Paste this URL with ?token=<USER_TOKEN> into HC Webhook (uses POST).",
                },
            )
            return

        if path == "/api/health":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            try:
                health = load_health(hh)
                cfg = load_config(hh)
                health_members = []
                shared = {}
                scoped_config = {}
                for m in (hh.get("members") or []):
                    if not isinstance(m, dict) or not m.get("id"):
                        continue
                    h_meta = m.get("health") or {}
                    if not h_meta.get("enabled", True):
                        continue
                    uid = str(m["id"])
                    uinfo = cfg.get("users", {}).get(uid, {})
                    prefs = uinfo.get("sharing", {})
                    udata = health.get("users", {}).get(uid, {"daily": {}, "workouts": []})
                    filtered_daily = {}
                    for d, rec in udata.get("daily", {}).items():
                        show_w = bool(prefs.get("weight"))
                        filtered_daily[d] = {
                            "steps": rec.get("steps") if prefs.get("steps") else None,
                            "weightLbs": rec.get("weightLbs") if show_w else None,
                            "bodyFatPct": rec.get("bodyFatPct") if show_w else None,
                            "leanMassLbs": rec.get("leanMassLbs") if show_w else None,
                            "boneMassLbs": rec.get("boneMassLbs") if show_w else None,
                            "waterMassLbs": rec.get("waterMassLbs") if show_w else None,
                            "waterPct": rec.get("waterPct") if show_w else None,
                            "bmrKcal": rec.get("bmrKcal") if show_w else None,
                            "visceralFat": rec.get("visceralFat") if show_w else None,
                            "sleepHours": rec.get("sleepHours") if prefs.get("sleep") else None,
                        }
                    disp = m.get("displayName", uinfo.get("displayName", uid.title()))
                    shared[uid] = {
                        "displayName": disp,
                        "sharing": prefs,
                        "daily": filtered_daily,
                        "workouts": udata.get("workouts", [])[:30] if prefs.get("workouts") else [],
                        "cycle": compute_cycle_summary(udata.get("cycle")) if prefs.get("cycle") else None,
                    }
                    cfg_entry = {
                        "displayName": disp,
                        "sharing": prefs,
                    }
                    if uid == user:
                        cfg_entry["token"] = uinfo.get("token", "")
                    scoped_config[uid] = cfg_entry
                    health_members.append(
                        {
                            "id": uid,
                            "displayName": disp,
                            "accent": m.get("accent", "accent"),
                            "trackCycle": bool(h_meta.get("trackCycle")),
                        }
                    )

                scoped_users = {}
                if user in member_ids:
                    own_raw = health.get("users", {}).get(user, {"daily": {}, "workouts": []})
                    own_copy = dict(own_raw)
                    own_copy["cycleSummary"] = compute_cycle_summary(own_raw.get("cycle"))
                    scoped_users[user] = own_copy

                self._send_json(
                    200,
                    {
                        "currentUser": user,
                        "updatedAt": health.get("updatedAt"),
                        "members": health_members,
                        "users": scoped_users,
                        "shared": shared,
                        "config": scoped_config,
                    },
                )
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        # Never serve sensitive config files directly over static HTTP
        if path.lstrip("/") in ("steam_config.json", "sync_config.json", "auth_config.json", "household.json", ".lifeos.local.json"):
            self._send_json(403, {"error": "Forbidden"})
            return

        # Optional legacy redirects configured in household.json
        legacy_target = (hh.get("legacyRedirects") or {}).get(path)
        if legacy_target:
            self._redirect(legacy_target)
            return

        # Root redirects to signed-in user's home page (or login)
        if path == "/":
            user = self._get_session_user(hh)
            if not user:
                self._redirect("/login.html")
                return
            auth_cfg = load_auth_config(hh)
            home = auth_cfg.get("profiles", {}).get(user, {}).get("home", "/family.html")
            self._redirect(home)
            return

        # Enforce profile access on HTML pages
        private_allowed = get_allowed_users_for_page(hh, path)
        if private_allowed is not None:
            if not self._require_access(hh, private_allowed, is_api=False):
                return
        elif path in SHARED_PAGES:
            if not self._require_access(hh, get_allowed_profiles_for_shared_page(hh, path), is_api=False):
                return
        elif path not in PUBLIC_STATIC and path.endswith(".html"):
            if not self._require_access(hh, adult_wallboard_profiles, is_api=False):
                return

        if path.endswith(".html") and path != "/login.html":
            session_user = self._get_session_user(hh)
            if session_user:
                html_file = (WEB_DIR / path.lstrip("/")).resolve()
                if html_file.exists() and html_file.is_file() and WEB_DIR in html_file.parents:
                    try:
                        html_text = _inject_user_pwa_head(html_file.read_text(encoding="utf-8"), hh, session_user)
                        data = html_text.encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "text/html; charset=utf-8")
                        self.send_header("Content-Length", str(len(data)))
                        self.send_header("Cache-Control", "no-cache")
                        self.send_header("Vary", "Cookie")
                        self.end_headers()
                        self.wfile.write(data)
                        return
                    except Exception:
                        pass

        super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        hh = load_household()
        all_profiles = get_all_profile_ids(hh)
        adult_wallboard_profiles = get_adult_and_wallboard_profile_ids(hh)
        member_ids = set(get_members_map(hh).keys())

        if path == "/api/setup":
            if is_household_initialized():
                self._send_json(409, {"error": "Life OS is already configured on this machine."})
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                new_hh = _build_household_from_setup(body if isinstance(body, dict) else {})
                atomic_write_json(HOUSEHOLD_FILE, new_hh)
                (DATA_DIR / "shared" / "assets").mkdir(parents=True, exist_ok=True)
                first_goal = str((body or {}).get("firstGoal") or "").strip()
                now_str = datetime.now().isoformat(timespec="seconds")

                for idx, m in enumerate(new_hh.get("members") or []):
                    m_dir = DATA_DIR / str(m.get("dataDir") or m["id"])
                    state_path = m_dir / "state.json"
                    if not state_path.exists():
                        goals = []
                        if idx == 0 and first_goal:
                            goals.append(
                                {
                                    "id": f"g-{secrets.token_hex(3)}",
                                    "title": first_goal,
                                    "tier": 1,
                                    "category": "Focus",
                                    "status": "active",
                                    "progress": 0,
                                    "milestones": [],
                                }
                            )
                        atomic_write_json(
                            state_path,
                            {
                                "version": 2,
                                "theme": "dark",
                                "weeklyHabits": [],
                                "upcomingTasks": [],
                                "goals": goals,
                            },
                        )

                if not PRIORITIES_FILE.exists():
                    prio_goals = (
                        [
                            {
                                "id": f"pg-{secrets.token_hex(3)}",
                                "title": first_goal,
                                "bucket": "active",
                                "owner": new_hh["members"][0]["displayName"],
                                "why": "Top realistic priority for this month",
                                "nextAction": "Take one small concrete step this week",
                                "updatedAt": now_str,
                            }
                        ]
                        if first_goal
                        else []
                    )
                    atomic_write_json(
                        PRIORITIES_FILE,
                        {
                            "version": 1,
                            "updatedAt": now_str,
                            "maxActive": 3,
                            "currentContext": "",
                            "goals": prio_goals,
                        },
                    )

                if new_hh.get("dependents"):
                    dep = new_hh["dependents"][0]
                    dep_file = DATA_DIR / str(dep.get("dataFile") or "shared/child.json")
                    if not dep_file.exists():
                        atomic_write_json(
                            dep_file,
                            {
                                "version": 1,
                                "childName": dep.get("displayName", "Child"),
                                "carePlans": {"food": "", "bath": "", "diaperChanges": "", "sleep": ""},
                                "dailyRhythm": [],
                                "monthlyExpectations": [],
                                "games": [],
                                "wordAndMilestoneLog": [],
                                "growthLog": [],
                                "caregiverNotes": [],
                            },
                        )

                auth_cfg = load_auth_config(new_hh)
                primary = new_hh["members"][0]
                primary_id = str(primary["id"])
                token = sign_session(primary_id, auth_cfg["secret"])
                cookie_hdr = f"{SESSION_COOKIE_NAME}={token}; Max-Age={SESSION_MAX_AGE}; Path=/; HttpOnly; SameSite=Lax"
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "user": primary_id,
                        "displayName": primary.get("displayName", primary_id.title()),
                        "home": primary.get("dashboard", "/index.html"),
                    },
                    extra_headers=[("Set-Cookie", cookie_hdr)],
                )
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/auth/login":
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                profile_id = str(body.get("profile") or "").strip().lower()
                pin_input = str(body.get("pin") or "").strip()
                auth_cfg = load_auth_config(hh)
                info = auth_cfg.get("profiles", {}).get(profile_id)
                if not info or profile_id not in all_profiles:
                    self._send_json(400, {"error": "Unknown profile"})
                    return
                expected_pin = str(info.get("pin") or "").strip()
                ip = self._client_ip()
                if expected_pin:
                    retry_after = pin_rate_limit_check("login", ip, profile_id)
                    if retry_after > 0:
                        self._send_pin_rate_limited(retry_after)
                        return
                    if not verify_pin(pin_input, expected_pin):
                        lockout = pin_rate_limit_record_failure("login", ip, profile_id)
                        if lockout > 0:
                            self._send_pin_rate_limited(lockout)
                        else:
                            self._send_json(403, {"error": "Incorrect PIN"})
                        return
                    pin_rate_limit_reset("login", ip, profile_id)
                token = sign_session(profile_id, auth_cfg["secret"])
                cookie_hdr = f"{SESSION_COOKIE_NAME}={token}; Max-Age={SESSION_MAX_AGE}; Path=/; HttpOnly; SameSite=Lax"
                resp_payload = {
                    "ok": True,
                    "user": profile_id,
                    "displayName": info.get("displayName", profile_id.title()),
                    "home": info.get("home", "/family.html"),
                }
                if body.get("includeToken"):
                    resp_payload["sessionToken"] = token
                self._send_json(
                    200,
                    resp_payload,
                    extra_headers=[("Set-Cookie", cookie_hdr)],
                )
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/auth/logout":
            cookie_hdr = f"{SESSION_COOKIE_NAME}=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax"
            admin_hdr = f"{ADMIN_COOKIE_NAME}=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax"
            self._send_json(200, {"ok": True}, extra_headers=[("Set-Cookie", cookie_hdr), ("Set-Cookie", admin_hdr)])
            return

        if path == "/api/admin/unlock":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                pin_input = str(body.get("pin") or "").strip()
                auth_cfg = load_auth_config(hh)
                expected_pin = str((auth_cfg.get("admin") or {}).get("pin") or "").strip()
                if not expected_pin:
                    self._send_json(200, {"ok": True, "hasPin": False, "unlocked": True})
                    return
                ip = self._client_ip()
                retry_after = pin_rate_limit_check("admin", ip, "admin")
                if retry_after > 0:
                    self._send_pin_rate_limited(retry_after)
                    return
                if not verify_pin(pin_input, expected_pin):
                    lockout = pin_rate_limit_record_failure("admin", ip, "admin")
                    if lockout > 0:
                        self._send_pin_rate_limited(lockout)
                    else:
                        self._send_json(403, {"error": "Incorrect Admin PIN"})
                    return
                pin_rate_limit_reset("admin", ip, "admin")
                tok = sign_admin_session(user, auth_cfg["secret"], expected_pin)
                cookie_hdr = f"{ADMIN_COOKIE_NAME}={tok}; Max-Age={ADMIN_SESSION_MAX_AGE}; Path=/; HttpOnly; SameSite=Lax"
                self._send_json(200, {"ok": True, "hasPin": True, "unlocked": True}, extra_headers=[("Set-Cookie", cookie_hdr)])
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/admin/lock":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            admin_hdr = f"{ADMIN_COOKIE_NAME}=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax"
            self._send_json(200, {"ok": True, "unlocked": False}, extra_headers=[("Set-Cookie", admin_hdr)])
            return

        if path == "/api/admin/pin":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                current_pin = str(body.get("currentPin") or "").strip()
                new_pin = str(body.get("newPin") or "").strip()
                auth_cfg = load_auth_config(hh)
                existing = str((auth_cfg.get("admin") or {}).get("pin") or "").strip()
                ip = self._client_ip()
                if existing:
                    retry_after = pin_rate_limit_check("admin", ip, "admin")
                    if retry_after > 0:
                        self._send_pin_rate_limited(retry_after)
                        return
                    if not verify_pin(current_pin, existing):
                        lockout = pin_rate_limit_record_failure("admin", ip, "admin")
                        if lockout > 0:
                            self._send_pin_rate_limited(lockout)
                        else:
                            self._send_json(403, {"error": "Current Admin PIN does not match"})
                        return
                    pin_rate_limit_reset("admin", ip, "admin")
                if new_pin and (len(new_pin) < 4 or len(new_pin) > 16):
                    self._send_json(400, {"error": "Admin PIN must be 4–16 characters (or blank to disable)"})
                    return
                stored_new_pin = hash_pin(new_pin) if new_pin else ""
                auth_cfg.setdefault("admin", {})["pin"] = stored_new_pin
                atomic_write_json(AUTH_CONFIG_FILE, auth_cfg)

                action_txt = (
                    "Enabled Admin PIN" if (not existing and new_pin)
                    else ("Removed Admin PIN" if (existing and not new_pin) else "Updated Admin PIN")
                )
                append_activity(hh, user, "web", "family", "/admin.html", action_txt, ["Admin security settings updated"])
                append_history_entries(
                    SHARED_HISTORY_FILE,
                    [{
                        "scope": "shared",
                        "area": "family",
                        "category": "Admin Settings",
                        "subjectId": "admin-pin",
                        "subjectTitle": "Admin PIN",
                        "actor": user,
                        "source": "web",
                        "summary": action_txt,
                        "details": ["Admin security settings updated"],
                    }],
                )

                if stored_new_pin:
                    tok = sign_admin_session(user, auth_cfg["secret"], stored_new_pin)
                    cookie_hdr = f"{ADMIN_COOKIE_NAME}={tok}; Max-Age={ADMIN_SESSION_MAX_AGE}; Path=/; HttpOnly; SameSite=Lax"
                else:
                    cookie_hdr = f"{ADMIN_COOKIE_NAME}=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax"
                self._send_json(200, {"ok": True, "hasPin": bool(stored_new_pin), "unlocked": True}, extra_headers=[("Set-Cookie", cookie_hdr)])
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/admin/prompt-context":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            if not self._require_admin(hh, user):
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                scope = str(body.get("scope") or "").strip()
                file_key = str(body.get("key") or "").strip()
                content = body.get("content")
                if not isinstance(content, str):
                    self._send_json(400, {"error": "Content must be a string"})
                    return
                if len(content) > 200000:
                    self._send_json(400, {"error": "Prompt context exceeds 200,000 character limit"})
                    return
                fp, rel_path, title, target_member, err = resolve_admin_prompt_target(hh, user, scope, file_key)
                if err:
                    status = 403 if "only edit your own" in err else 400
                    self._send_json(status, {"error": err})
                    return
                existed = bool(fp and fp.is_file())
                atomic_write_text(fp, content)
                line_count = len(content.splitlines()) if content else 0
                action_verb = "Updated" if existed else "Created"
                summary = f"{action_verb} AI prompt context: {rel_path}"
                details = [f"{title} ({line_count} lines)"]
                if scope == "family":
                    append_activity(hh, user, "web", "family", "/admin.html", summary, details)
                    append_history_entries(
                        SHARED_HISTORY_FILE,
                        [{
                            "scope": "shared",
                            "area": "family",
                            "category": "AI Prompt Context",
                            "subjectId": f"prompt:{file_key}",
                            "subjectTitle": rel_path,
                            "actor": user,
                            "source": "web",
                            "summary": summary,
                            "details": details,
                        }],
                    )
                elif target_member:
                    append_history_entries(
                        get_member_file(target_member, "history.json"),
                        [{
                            "scope": "personal",
                            "area": "personal",
                            "category": "AI Prompt Context",
                            "subjectId": f"prompt:{file_key}",
                            "subjectTitle": rel_path,
                            "actor": user,
                            "source": "web",
                            "summary": summary,
                            "details": details,
                        }],
                    )
                self._send_json(200, {
                    "ok": True,
                    "savedPath": rel_path,
                    "summary": summary,
                    "promptContext": build_admin_prompt_context(hh, user),
                })
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/admin/household":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            if not self._require_admin(hh, user):
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                changes: list[str] = []

                if "householdName" in body:
                    new_name = str(body.get("householdName") or "").strip()
                    if not new_name or len(new_name) > 80:
                        self._send_json(400, {"error": "Household name must be 1–80 characters"})
                        return
                    old_name = str(hh.get("householdName") or "")
                    if new_name != old_name:
                        hh["householdName"] = new_name
                        changes.append(f"Household name: {old_name} → {new_name}")

                if "timezone" in body:
                    new_tz = str(body.get("timezone") or "").strip()
                    if not new_tz or len(new_tz) > 64:
                        self._send_json(400, {"error": "Timezone must be 1–64 characters"})
                        return
                    old_tz = str(hh.get("timezone") or "")
                    if new_tz != old_tz:
                        hh["timezone"] = new_tz
                        changes.append(f"Timezone: {old_tz} → {new_tz}")

                if isinstance(body.get("wallboard"), dict):
                    wb_in = body["wallboard"]
                    wb = hh.setdefault("shared", {}).setdefault(
                        "wallboard",
                        {"enabled": True, "id": "family", "displayName": "Family Wallboard", "home": "/family.html"},
                    )
                    if "displayName" in wb_in:
                        wb_name = str(wb_in.get("displayName") or "").strip()
                        if not wb_name or len(wb_name) > 60:
                            self._send_json(400, {"error": "Wallboard display name must be 1–60 characters"})
                            return
                        if wb_name != wb.get("displayName"):
                            changes.append(f"Wallboard name: {wb.get('displayName', '')} → {wb_name}")
                            wb["displayName"] = wb_name
                    if "enabled" in wb_in:
                        wb_en = bool(wb_in["enabled"])
                        if wb_en != bool(wb.get("enabled", True)):
                            changes.append(f"Wallboard enabled: {bool(wb.get('enabled', True))} → {wb_en}")
                            wb["enabled"] = wb_en

                if isinstance(body.get("members"), list):
                    valid_accents = {"accent", "purple", "green", "yellow", "red"}
                    by_id = get_members_map(hh)
                    for m_in in body["members"]:
                        if not isinstance(m_in, dict):
                            continue
                        mid = str(m_in.get("id") or "").strip()
                        target = by_id.get(mid)
                        if not target:
                            continue
                        if "displayName" in m_in:
                            dn = str(m_in.get("displayName") or "").strip()
                            if not dn or len(dn) > 60:
                                self._send_json(400, {"error": f"Member '{mid}' display name must be 1–60 characters"})
                                return
                            if dn != target.get("displayName"):
                                changes.append(f"Member {mid} name: {target.get('displayName', mid)} → {dn}")
                                target["displayName"] = dn
                        if "accent" in m_in:
                            acc = str(m_in.get("accent") or "").strip().lower()
                            if acc in valid_accents and acc != target.get("accent"):
                                changes.append(f"Member {mid} accent: {target.get('accent', '')} → {acc}")
                                target["accent"] = acc

                if isinstance(body.get("dependents"), list):
                    valid_accents = {"accent", "purple", "green", "yellow", "red"}
                    dep_map = {str(d.get("id")): d for d in (hh.get("dependents") or []) if isinstance(d, dict) and d.get("id")}
                    for d_in in body["dependents"]:
                        if not isinstance(d_in, dict):
                            continue
                        did = str(d_in.get("id") or "").strip()
                        target = dep_map.get(did)
                        if not target:
                            continue
                        if "displayName" in d_in:
                            dn = str(d_in.get("displayName") or "").strip()
                            if not dn or len(dn) > 60:
                                self._send_json(400, {"error": f"Dependent '{did}' display name must be 1–60 characters"})
                                return
                            if dn != target.get("displayName"):
                                changes.append(f"Child {did} name: {target.get('displayName', did)} → {dn}")
                                target["displayName"] = dn
                        if "accent" in d_in:
                            acc = str(d_in.get("accent") or "").strip().lower()
                            if acc in valid_accents and acc != target.get("accent", "yellow"):
                                changes.append(f"Child {did} accent: {target.get('accent', 'yellow')} → {acc}")
                                target["accent"] = acc
                        if "loginEnabled" in d_in:
                            le = bool(d_in["loginEnabled"])
                            if le != bool(target.get("loginEnabled", False)):
                                changes.append(f"Child {did} login view: {'enabled' if le else 'disabled'}")
                                target["loginEnabled"] = le
                        if "allowedPages" in d_in:
                            ap = sanitize_child_allowed_pages(d_in.get("allowedPages"))
                            old_ap = sanitize_child_allowed_pages(target.get("allowedPages"))
                            if ap != old_ap:
                                changes.append(f"Child {did} allowed pages updated ({len(ap)} pages)")
                                target["allowedPages"] = ap

                if isinstance(body.get("ui"), dict):
                    ui_in = body["ui"]
                    if "maxNavCategories" in ui_in:
                        try:
                            max_cats = int(ui_in["maxNavCategories"])
                        except (TypeError, ValueError):
                            self._send_json(400, {"error": "maxNavCategories must be an integer between 0 and 20"})
                            return
                        if max_cats < 0 or max_cats > 20:
                            self._send_json(400, {"error": "maxNavCategories must be between 0 (all) and 20"})
                            return
                        ui = hh.setdefault("ui", {})
                        if max_cats != ui.get("maxNavCategories", 6):
                            changes.append(f"Max visible nav tabs: {ui.get('maxNavCategories', 6)} → {max_cats}")
                            ui["maxNavCategories"] = max_cats
                    if "colorfulTheme" in ui_in:
                        ct_in = ui_in.get("colorfulTheme")
                        if not isinstance(ct_in, dict):
                            self._send_json(400, {"error": "colorfulTheme must be an object with primary and secondary hex colors"})
                            return
                        raw_p = str(ct_in.get("primary") or "").strip()
                        raw_s = str(ct_in.get("secondary") or "").strip()
                        if not _HEX_COLOR_RE.match(raw_p) or not _HEX_COLOR_RE.match(raw_s):
                            self._send_json(400, {"error": "Colorful theme colors must be valid 6-digit hex values (e.g. #6366f1)"})
                            return
                        new_ct = {"primary": raw_p.lower(), "secondary": raw_s.lower()}
                        ui = hh.setdefault("ui", {})
                        old_ct = sanitize_colorful_theme(ui.get("colorfulTheme"))
                        if new_ct["primary"] != old_ct["primary"]:
                            changes.append(f"Colorful theme primary: {old_ct['primary']} → {new_ct['primary']}")
                        if new_ct["secondary"] != old_ct["secondary"]:
                            changes.append(f"Colorful theme secondary: {old_ct['secondary']} → {new_ct['secondary']}")
                        ui["colorfulTheme"] = new_ct

                if isinstance(body.get("modules"), list):
                    mods = hh.setdefault("shared", {}).setdefault("modules", [])
                    mod_map = {str(m.get("id")): m for m in mods if isinstance(m, dict) and m.get("id")}
                    for mod_in in body["modules"]:
                        if not isinstance(mod_in, dict):
                            continue
                        mod_id = str(mod_in.get("id") or "").strip()
                        target = mod_map.get(mod_id)
                        if not target:
                            continue
                        if "label" in mod_in:
                            lbl = str(mod_in.get("label") or "").strip()
                            if lbl and len(lbl) <= 60 and lbl != target.get("label"):
                                changes.append(f"Module {mod_id} label: {target.get('label', '')} → {lbl}")
                                target["label"] = lbl
                        if "status" in mod_in:
                            st = str(mod_in.get("status") or "").strip().lower()
                            if st in ("active", "archived"):
                                if mod_id in ("family", "history", "priorities") and st == "archived":
                                    continue
                                if st != target.get("status", "active"):
                                    changes.append(f"Module {mod_id} status: {target.get('status', 'active')} → {st}")
                                    target["status"] = st
                                    if st == "archived":
                                        target["archivedAt"] = now_iso()
                                    else:
                                        target.pop("archivedAt", None)

                atomic_write_json(HOUSEHOLD_FILE, hh)
                load_auth_config(hh)

                if changes:
                    summary = "Updated household metadata"
                    append_activity(hh, user, "web", "family", "/admin.html", summary, changes)
                    append_history_entries(
                        SHARED_HISTORY_FILE,
                        [{
                            "scope": "shared",
                            "area": "family",
                            "category": "Household Metadata",
                            "subjectId": "household-metadata",
                            "subjectTitle": hh.get("householdName", "Household"),
                            "actor": user,
                            "source": "web",
                            "summary": summary,
                            "details": changes,
                        }],
                    )

                self._send_json(200, {"ok": True, "changes": changes, "household": build_public_household(hh, user)})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/admin/children":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            if not self._require_admin(hh, user):
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                action = str(body.get("action") or "").strip().lower()
                valid_accents = {"accent", "purple", "green", "yellow", "red"}
                deps = hh.setdefault("dependents", [])

                if action == "add":
                    dn = str(body.get("displayName") or "").strip()
                    if not dn or len(dn) > 60:
                        self._send_json(400, {"error": "Child display name must be 1–60 characters"})
                        return
                    acc = str(body.get("accent") or "yellow").strip().lower()
                    if acc not in valid_accents:
                        acc = "yellow"
                    login_enabled = bool(body.get("loginEnabled", False))
                    allowed_pages = sanitize_child_allowed_pages(body.get("allowedPages"))
                    pin = str(body.get("pin") or "").strip()
                    if pin and (len(pin) < 4 or len(pin) > 16):
                        self._send_json(400, {"error": "Child PIN must be 4–16 characters (or blank)"})
                        return

                    existing_ids = set(get_members_map(hh).keys()) | {str(d.get("id") or "").lower() for d in deps if isinstance(d, dict)}
                    wb_id = get_wallboard_id(hh)
                    if wb_id:
                        existing_ids.add(wb_id.lower())
                    cid = slugify_child_id(dn, existing_ids)
                    data_rel = "shared/child.json" if not deps else f"shared/child_{cid}.json"
                    new_dep = {
                        "id": cid,
                        "displayName": dn,
                        "dataFile": data_rel,
                        "mealsField": cid,
                        "page": "/child.html",
                        "accent": acc,
                        "loginEnabled": login_enabled,
                        "allowedPages": allowed_pages,
                    }
                    deps.append(new_dep)
                    target_file = get_child_file(hh, cid)
                    if not target_file.exists():
                        atomic_write_json(target_file, default_child_data(dn))
                    atomic_write_json(HOUSEHOLD_FILE, hh)
                    auth_cfg = load_auth_config(hh)
                    if login_enabled and pin and cid in auth_cfg.get("profiles", {}):
                        auth_cfg["profiles"][cid]["pin"] = hash_pin(pin)
                        atomic_write_json(AUTH_CONFIG_FILE, auth_cfg)

                    summary = f"Added child profile: {dn}"
                    details = [f"ID: {cid}", f"Login view: {'enabled' if login_enabled else 'disabled'}", f"Allowed pages: {', '.join(allowed_pages)}"]
                    append_activity(hh, user, "web", "family", "/admin.html", summary, details)
                    append_history_entries(
                        SHARED_HISTORY_FILE,
                        [{
                            "scope": "shared",
                            "area": "family",
                            "category": "Child Management",
                            "subjectId": f"child-profile-{cid}",
                            "subjectTitle": dn,
                            "actor": user,
                            "source": "web",
                            "summary": summary,
                            "details": details,
                        }],
                    )
                    self._send_json(200, {"ok": True, "child": new_dep, "household": build_public_household(hh, user)})
                    return

                if action == "update":
                    cid = str(body.get("id") or "").strip().lower()
                    target = next((d for d in deps if isinstance(d, dict) and str(d.get("id") or "").strip().lower() == cid), None)
                    if not target:
                        self._send_json(404, {"error": "Child profile not found"})
                        return
                    changes: list[str] = []
                    if "displayName" in body:
                        dn = str(body.get("displayName") or "").strip()
                        if not dn or len(dn) > 60:
                            self._send_json(400, {"error": "Child display name must be 1–60 characters"})
                            return
                        if dn != target.get("displayName"):
                            changes.append(f"Name: {target.get('displayName', cid)} → {dn}")
                            target["displayName"] = dn
                    if "accent" in body:
                        acc = str(body.get("accent") or "").strip().lower()
                        if acc in valid_accents and acc != target.get("accent", "yellow"):
                            changes.append(f"Accent: {target.get('accent', 'yellow')} → {acc}")
                            target["accent"] = acc
                    if "loginEnabled" in body:
                        le = bool(body["loginEnabled"])
                        if le != bool(target.get("loginEnabled", False)):
                            changes.append(f"Login view: {'enabled' if le else 'disabled'}")
                            target["loginEnabled"] = le
                    if "allowedPages" in body:
                        ap = sanitize_child_allowed_pages(body.get("allowedPages"))
                        old_ap = sanitize_child_allowed_pages(target.get("allowedPages"))
                        if ap != old_ap:
                            changes.append(f"Allowed pages: {', '.join(ap)}")
                            target["allowedPages"] = ap
                    atomic_write_json(HOUSEHOLD_FILE, hh)
                    load_auth_config(hh)
                    if changes:
                        summary = f"Updated child profile: {target.get('displayName', cid)}"
                        append_activity(hh, user, "web", "family", "/admin.html", summary, changes)
                        append_history_entries(
                            SHARED_HISTORY_FILE,
                            [{
                                "scope": "shared",
                                "area": "family",
                                "category": "Child Management",
                                "subjectId": f"child-profile-{cid}",
                                "subjectTitle": str(target.get("displayName") or cid),
                                "actor": user,
                                "source": "web",
                                "summary": summary,
                                "details": changes,
                            }],
                        )
                    self._send_json(200, {"ok": True, "changes": changes, "household": build_public_household(hh, user)})
                    return

                if action == "set-pin":
                    cid = str(body.get("id") or "").strip().lower()
                    target = next((d for d in deps if isinstance(d, dict) and str(d.get("id") or "").strip().lower() == cid), None)
                    if not target:
                        self._send_json(404, {"error": "Child profile not found"})
                        return
                    new_pin = str(body.get("pin") or "").strip()
                    if new_pin and (len(new_pin) < 4 or len(new_pin) > 16):
                        self._send_json(400, {"error": "Child PIN must be 4–16 characters (or blank to clear)"})
                        return
                    auth_cfg = load_auth_config(hh)
                    pinfo = auth_cfg.setdefault("profiles", {}).setdefault(
                        cid,
                        {
                            "displayName": target.get("displayName", cid.title()),
                            "home": sanitize_child_allowed_pages(target.get("allowedPages"))[0],
                            "accent": target.get("accent", "yellow"),
                            "role": "child",
                            "pin": "",
                        },
                    )
                    pinfo["pin"] = hash_pin(new_pin) if new_pin else ""
                    atomic_write_json(AUTH_CONFIG_FILE, auth_cfg)
                    summary = f"{'Updated' if new_pin else 'Cleared'} login PIN for {target.get('displayName', cid)}"
                    append_activity(hh, user, "web", "family", "/admin.html", summary, ["Child login security updated"])
                    self._send_json(200, {"ok": True, "hasPin": bool(new_pin), "household": build_public_household(hh, user)})
                    return

                if action == "remove":
                    cid = str(body.get("id") or "").strip().lower()
                    idx = next((i for i, d in enumerate(deps) if isinstance(d, dict) and str(d.get("id") or "").strip().lower() == cid), None)
                    if idx is None:
                        self._send_json(404, {"error": "Child profile not found"})
                        return
                    removed = deps.pop(idx)
                    atomic_write_json(HOUSEHOLD_FILE, hh)
                    auth_cfg = load_auth_config(hh)
                    if cid in (auth_cfg.get("profiles") or {}):
                        auth_cfg["profiles"].pop(cid, None)
                        atomic_write_json(AUTH_CONFIG_FILE, auth_cfg)
                    summary = f"Removed child profile from household: {removed.get('displayName', cid)}"
                    append_activity(hh, user, "web", "family", "/admin.html", summary, ["Data file retained on disk"])
                    append_history_entries(
                        SHARED_HISTORY_FILE,
                        [{
                            "scope": "shared",
                            "area": "family",
                            "category": "Child Management",
                            "subjectId": f"child-profile-{cid}",
                            "subjectTitle": str(removed.get("displayName") or cid),
                            "actor": user,
                            "source": "web",
                            "summary": summary,
                            "details": ["Data file retained on disk"],
                        }],
                    )
                    self._send_json(200, {"ok": True, "removedId": cid, "household": build_public_household(hh, user)})
                    return

                self._send_json(400, {"error": "Unknown action (expected 'add', 'update', 'set-pin', or 'remove')"})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/admin/reset":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            if not self._require_admin(hh, user):
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                scope = str(body.get("scope") or "").strip().lower()
                if scope == "ui":
                    hh["ui"] = {"maxNavCategories": 6}
                    atomic_write_json(HOUSEHOLD_FILE, hh)
                    summary = "Reset navigation & UI preferences to defaults"
                    append_activity(hh, user, "web", "family", "/admin.html", summary, ["Restored default tab count (6), tab order, and custom tab labels"])
                    append_history_entries(
                        SHARED_HISTORY_FILE,
                        [{
                            "scope": "shared",
                            "area": "family",
                            "category": "Admin Reset",
                            "subjectId": "reset-ui",
                            "subjectTitle": "UI & Navigation",
                            "actor": user,
                            "source": "web",
                            "summary": summary,
                            "details": ["Restored default tab count (6), tab order, and custom tab labels"],
                        }],
                    )
                    self._send_json(200, {"ok": True, "scope": "ui", "summary": summary, "household": build_public_household(hh, user)})
                    return

                if scope == "modules":
                    mods = hh.setdefault("shared", {}).setdefault("modules", [])
                    for m in mods:
                        if isinstance(m, dict):
                            m["enabled"] = True
                            m["status"] = "active"
                            m.pop("archivedAt", None)
                    atomic_write_json(HOUSEHOLD_FILE, hh)
                    summary = "Restored all shared modules to active defaults"
                    append_activity(hh, user, "web", "family", "/admin.html", summary, ["All shared modules set to active and visible"])
                    append_history_entries(
                        SHARED_HISTORY_FILE,
                        [{
                            "scope": "shared",
                            "area": "family",
                            "category": "Admin Reset",
                            "subjectId": "reset-modules",
                            "subjectTitle": "Shared Modules",
                            "actor": user,
                            "source": "web",
                            "summary": summary,
                            "details": ["All shared modules set to active and visible"],
                        }],
                    )
                    self._send_json(200, {"ok": True, "scope": "modules", "summary": summary, "household": build_public_household(hh, user)})
                    return

                if scope == "personal":
                    member = get_member(hh, user)
                    if not member:
                        self._send_json(400, {"error": "Switch to a personal member profile to reset personal dashboard defaults"})
                        return
                    state_file = get_member_file(member, "state.json")
                    new_state = default_member_state(member)
                    atomic_write_json(state_file, new_state)
                    summary = "Reset personal dashboard state to defaults"
                    append_history_entries(
                        get_member_file(member, "history.json"),
                        [{
                            "scope": "personal",
                            "area": "goals",
                            "category": "Admin Reset",
                            "subjectId": "reset-personal",
                            "subjectTitle": "Personal Dashboard",
                            "actor": user,
                            "source": "web",
                            "summary": summary,
                            "details": ["Reset goals, weekly habits, schedule, upcoming tasks, and baseline metrics"],
                        }],
                    )
                    self._send_json(200, {"ok": True, "scope": "personal", "summary": summary})
                    return

                self._send_json(400, {"error": "Unknown reset scope (expected 'ui', 'modules', or 'personal')"})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/auth/pin":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                current_pin = str(body.get("currentPin") or "").strip()
                new_pin = str(body.get("newPin") or "").strip()
                auth_cfg = load_auth_config(hh)
                info = auth_cfg.get("profiles", {}).get(user, {})
                existing = str(info.get("pin") or "").strip()
                ip = self._client_ip()
                if existing:
                    retry_after = pin_rate_limit_check("pin_change", ip, user)
                    if retry_after > 0:
                        self._send_pin_rate_limited(retry_after)
                        return
                    if not verify_pin(current_pin, existing):
                        lockout = pin_rate_limit_record_failure("pin_change", ip, user)
                        if lockout > 0:
                            self._send_pin_rate_limited(lockout)
                        else:
                            self._send_json(403, {"error": "Current PIN does not match"})
                        return
                    pin_rate_limit_reset("pin_change", ip, user)
                if new_pin and (len(new_pin) < 4 or len(new_pin) > 16):
                    self._send_json(400, {"error": "PIN must be 4–16 characters (or blank to disable)"})
                    return
                stored_new_pin = hash_pin(new_pin) if new_pin else ""
                auth_cfg["profiles"][user]["pin"] = stored_new_pin
                atomic_write_json(AUTH_CONFIG_FILE, auth_cfg)
                self._send_json(200, {"ok": True, "hasPin": bool(stored_new_pin)})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/activity/seen":
            user = self._require_access(hh, all_profiles, is_api=True)
            if not user:
                return
            try:
                act = load_activity(hh)
                ts = now_iso_ms()
                if user in member_ids:
                    act.setdefault("lastSeen", {})[user] = ts
                    act["updatedAt"] = ts
                    atomic_write_json(ACTIVITY_FILE, act)
                self._send_json(200, {"ok": True, "lastSeen": ts})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/activity/log":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                summary = str(body.get("summary") or "").strip()
                if not summary:
                    self._send_json(400, {"error": "Missing summary"})
                    return
                area = str(body.get("area") or "family").strip()
                page = str(body.get("page") or "/family.html").strip()
                source = str(body.get("source") or "web").strip()
                details = body.get("details") if isinstance(body.get("details"), list) else []
                entry = append_activity(hh, user, source, area, page, summary, details)
                self._send_json(200, {"ok": True, "entry": entry})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/playnite-sync":
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                name = str(body.get("name") or "").strip()
                if not name:
                    self._send_json(400, {"error": "Missing game name"})
                    return
                req_member = (qs.get("member") or [body.get("member") or ""])[0]
                target_member = get_member(hh, req_member) if req_member else None
                if not target_member:
                    for m in (hh.get("members") or []):
                        if isinstance(m, dict) and m.get("playnite"):
                            target_member = m
                            break
                if not target_member and (hh.get("members") or []):
                    target_member = hh["members"][0]
                if not target_member:
                    self._send_json(400, {"error": "No household member configured"})
                    return
                playnite_file = get_member_file(target_member, "playnite_games.json")
                gid = str(body.get("id") or name.lower())
                sec = int(body.get("playtimeSeconds") or 0)
                hours = round(sec / 3600.0, 1)
                pdata = load_json(playnite_file, {"updatedAt": None, "games": []})
                games = pdata.setdefault("games", [])
                idx = next((i for i, g in enumerate(games) if g.get("id") == gid), None)
                existing = games[idx] if idx is not None and isinstance(games[idx], dict) else {}

                raw_score = body.get("userScore") if "userScore" in body else body.get("UserScore")
                has_score_key = ("userScore" in body) or ("UserScore" in body)
                if has_score_key:
                    if raw_score is None or str(raw_score).strip() == "":
                        user_score = None
                    else:
                        try:
                            user_score = max(0, min(100, int(round(float(raw_score)))))
                        except Exception:
                            user_score = existing.get("userScore")
                else:
                    user_score = existing.get("userScore")

                has_notes_key = ("notes" in body) or ("Notes" in body)
                if has_notes_key:
                    raw_notes = body.get("notes") if "notes" in body else body.get("Notes")
                    notes_val = str(raw_notes or "").strip()
                else:
                    notes_val = str(existing.get("notes") or "").strip()

                has_status_key = ("completionStatus" in body) or ("CompletionStatus" in body)
                if has_status_key:
                    raw_status = body.get("completionStatus") if "completionStatus" in body else body.get("CompletionStatus")
                    comp_status = str(raw_status or "").strip()
                else:
                    comp_status = str(existing.get("completionStatus") or "").strip()

                rec = {
                    "id": gid,
                    "name": name,
                    "hoursForever": hours,
                    "playCount": int(body.get("playCount") or 1),
                    "source": str(body.get("source") or "Playnite"),
                    "platform": str(body.get("platform") or "PC"),
                    "lastPlayed": str(body.get("lastActivity") or now_iso())[:10],
                    "userScore": user_score,
                    "notes": notes_val,
                    "completionStatus": comp_status,
                    "updatedAt": now_iso(),
                }
                if idx is not None:
                    games[idx] = rec
                else:
                    games.append(rec)
                games.sort(key=lambda g: g.get("updatedAt") or "", reverse=True)
                pdata["updatedAt"] = now_iso()
                atomic_write_json(playnite_file, pdata)
                self._send_json(200, {"ok": True, "member": target_member["id"], "game": rec})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/history/snapshot":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                kind = str(body.get("kind") or "child").strip().lower()
                label = str(body.get("label") or "").strip()
                note = str(body.get("note") or "").strip()

                if kind == "child":
                    child_data = load_json(get_child_file(hh), {})
                    dep_name = str(child_data.get("childName") or get_dependent(hh).get("displayName") or "Child")
                    win = label or str(child_data.get("windowLabel") or f"{today_local()} Snapshot")
                    word_log = child_data.get("wordAndMilestoneLog") or []
                    exps = child_data.get("monthlyExpectations") or []
                    rhythm = child_data.get("dailyRhythm") or []
                    games = child_data.get("games") or []
                    details = []
                    if note:
                        details.append(f"Note: {note}")
                    details.append(f"Age: {child_data.get('currentAgeMonths', '—')} months · {len(rhythm)} rhythm blocks · {len(exps)} expectations · {len(word_log)} milestones/words")
                    entry = append_history_entries(
                        SHARED_HISTORY_FILE,
                        [{
                            "scope": "shared",
                            "area": "child",
                            "category": "Snapshot",
                            "subjectId": "child-snapshot",
                            "subjectTitle": f"{dep_name} — {win}",
                            "actor": user,
                            "source": "snapshot",
                            "summary": f"Saved {dep_name} development snapshot: {win}",
                            "details": details,
                            "snapshot": {
                                "childName": dep_name,
                                "currentAgeMonths": child_data.get("currentAgeMonths"),
                                "windowLabel": win,
                                "carePlans": child_data.get("carePlans") or {},
                                "dailyRhythm": rhythm,
                                "monthlyExpectations": exps,
                                "games": games,
                                "wordAndMilestoneCount": len(word_log),
                                "recentWordsAndMilestones": word_log[:20],
                                "caregiverNotes": child_data.get("caregiverNotes") or [],
                            },
                        }],
                    )[0]
                    append_activity(hh, user, "web", "child", "/history.html", f"Saved {dep_name} development snapshot: {win}", details)
                    self._send_json(200, {"ok": True, "entry": entry})
                    return

                if kind == "goal":
                    member = get_member(hh, user)
                    if not member:
                        self._send_json(403, {"error": "Goal snapshots require an individual member profile"})
                        return
                    goal_id = str(body.get("goalId") or "").strip()
                    st = load_json(get_member_file(member, "state.json"), {})
                    goal = next((g for g in (st.get("goals") or []) if isinstance(g, dict) and str(g.get("id")) == goal_id), None)
                    if not goal:
                        self._send_json(404, {"error": "Goal not found"})
                        return
                    tasks = goal.get("tasks") or []
                    done_n = sum(1 for t in tasks if isinstance(t, dict) and t.get("done"))
                    title = str(goal.get("title") or "Untitled Goal")
                    snap_label = label or f"{title} ({goal.get('status', 'Snapshot')})"
                    details = [f"Status: {goal.get('status', '—')} · Tier: {goal.get('tier', '—')} · Tasks: {done_n}/{len(tasks)}"]
                    if note:
                        details.insert(0, f"Note: {note}")
                    entry = append_history_entries(
                        get_member_file(member, "history.json"),
                        [{
                            "scope": "personal",
                            "area": "goals",
                            "category": str(goal.get("lane") or "Snapshot"),
                            "subjectId": str(goal.get("id")),
                            "subjectTitle": title,
                            "actor": user,
                            "source": "snapshot",
                            "summary": f"Saved goal snapshot: {snap_label}",
                            "details": details,
                            "snapshot": goal,
                        }],
                    )[0]
                    self._send_json(200, {"ok": True, "entry": entry})
                    return

                self._send_json(400, {"error": "Unknown snapshot kind (expected 'child' or 'goal')"})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/history/note":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                scope = str(body.get("scope") or "shared").strip().lower()
                summary = str(body.get("summary") or "").strip()
                if not summary:
                    self._send_json(400, {"error": "Missing summary"})
                    return
                area = str(body.get("area") or ("goals" if scope == "personal" else "child")).strip().lower()
                category = str(body.get("category") or "Note").strip()
                subject_id = str(body.get("subjectId") or "").strip()
                subject_title = str(body.get("subjectTitle") or category).strip()
                details = body.get("details") if isinstance(body.get("details"), list) else ([str(body.get("note"))] if body.get("note") else [])

                if scope == "personal":
                    member = get_member(hh, user)
                    if not member:
                        self._send_json(403, {"error": "Personal notes require an individual member profile"})
                        return
                    entry = append_history_entries(
                        get_member_file(member, "history.json"),
                        [{
                            "scope": "personal",
                            "area": area,
                            "category": category,
                            "subjectId": subject_id,
                            "subjectTitle": subject_title,
                            "actor": user,
                            "source": "manual",
                            "summary": summary,
                            "details": details,
                        }],
                    )[0]
                    self._send_json(200, {"ok": True, "entry": entry})
                    return

                entry = append_history_entries(
                    SHARED_HISTORY_FILE,
                    [{
                        "scope": "shared",
                        "area": area,
                        "category": category,
                        "subjectId": subject_id,
                        "subjectTitle": subject_title,
                        "actor": user,
                        "source": "manual",
                        "summary": summary,
                        "details": details,
                    }],
                )[0]
                append_activity(hh, user, "web", area, "/history.html", summary, details)
                self._send_json(200, {"ok": True, "entry": entry})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/profile/reminder-image":
            user = self._require_access(hh, all_profiles, is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8") or "{}")
                if not isinstance(body, dict):
                    self._send_json(400, {"error": "Invalid JSON payload"})
                    return
                target = str(body.get("target") or "").strip()
                wb_id = get_wallboard_id(hh)
                if not target or target == user:
                    effective_target = user
                elif target == "shared" or (wb_id and target == wb_id) or is_child_profile(hh, target):
                    if user not in adult_wallboard_profiles:
                        self._send_json(403, {"error": "Forbidden for current profile"})
                        return
                    if not self._require_admin(hh, user):
                        return
                    effective_target = "shared" if (target == "shared" or (wb_id and target == wb_id)) else target
                else:
                    self._send_json(403, {"error": "Cannot modify another adult member's private picture"})
                    return
                if body.get("reset"):
                    info = reset_profile_reminder_image(hh, effective_target)
                    self._send_json(200, {"ok": True, "user": effective_target, "reminderImage": info})
                    return
                img_url = body.get("imageDataUrl")
                if not isinstance(img_url, str) or not img_url.strip():
                    self._send_json(400, {"error": "Missing imageDataUrl"})
                    return
                icons = body.get("icons") if isinstance(body.get("icons"), dict) else None
                info = save_profile_reminder_image(hh, effective_target, img_url, icons=icons)
                self._send_json(200, {"ok": True, "user": effective_target, "reminderImage": info})
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/member/state":
            uid, member = self._require_member(hh)
            if not member:
                return
            try:
                data = json.loads(self._read_body().decode("utf-8"))
                if not isinstance(data, dict) or "goals" not in data:
                    self._send_json(400, {"error": "Invalid state payload"})
                    return
                state_file = get_member_file(member, "state.json")
                old_state = load_json(state_file, {})
                data["updatedAt"] = now_iso()
                atomic_write_json(state_file, data)
                audit_entries = build_member_state_audit_entries(uid, old_state, data)
                if audit_entries:
                    append_history_entries(get_member_file(member, "history.json"), audit_entries)
                self._send_json(200, {"ok": True, "updatedAt": data["updatedAt"]})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/member/housing":
            uid, member = self._require_member(hh, required_page="/housing.html")
            if not member:
                return
            try:
                data = json.loads(self._read_body().decode("utf-8"))
                if not isinstance(data, dict):
                    self._send_json(400, {"error": "Invalid housing payload"})
                    return
                data["updatedAt"] = now_iso()
                atomic_write_json(get_member_file(member, "housing.json"), data)
                self._send_json(200, {"ok": True, "updatedAt": data["updatedAt"]})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/member/care-log":
            uid, member = self._require_member(hh, required_page="/care-log.html")
            if not member:
                return
            try:
                data = json.loads(self._read_body().decode("utf-8"))
                if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
                    self._send_json(400, {"error": "Invalid care-log payload"})
                    return
                data["updatedAt"] = now_iso()
                fname = str(member.get("careLogFile") or "care_log.json")
                atomic_write_json(get_member_file(member, fname), data)
                self._send_json(200, {"ok": True, "updatedAt": data["updatedAt"]})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/member/romance":
            uid, member = self._require_member(hh, required_page="/romance.html")
            if not member:
                return
            try:
                data = json.loads(self._read_body().decode("utf-8"))
                if not isinstance(data, dict) or not isinstance(data.get("ideas"), list) or not isinstance(data.get("plans"), list):
                    self._send_json(400, {"error": "Invalid romance payload"})
                    return
                data["updatedAt"] = now_iso()
                atomic_write_json(get_member_file(member, "romance.json"), data)
                self._send_json(200, {"ok": True, "updatedAt": data["updatedAt"]})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/member/diary":
            uid, member = self._require_member(hh)
            if not member:
                return
            try:
                data = json.loads(self._read_body().decode("utf-8"))
                if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
                    self._send_json(400, {"error": "Invalid diary payload"})
                    return
                data["updatedAt"] = now_iso()
                atomic_write_json(get_member_file(member, "diary.json"), data)
                self._send_json(200, {"ok": True, "updatedAt": data["updatedAt"]})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/household/ui":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                ui = hh.get("ui")
                if not isinstance(ui, dict):
                    ui = {}
                    hh["ui"] = ui
                if "maxNavCategories" not in body and "navOrder" not in body and "navLabels" not in body and "aiConsentPage" not in body and "colorfulTheme" not in body and "themes" not in body:
                    self._send_json(400, {"error": "Provide maxNavCategories, navOrder, navLabels, aiConsentPage, colorfulTheme, and/or themes"})
                    return
                if "maxNavCategories" in body:
                    raw_max = body.get("maxNavCategories")
                    try:
                        max_cats = int(raw_max)
                    except (TypeError, ValueError):
                        self._send_json(400, {"error": "maxNavCategories must be an integer between 0 and 20"})
                        return
                    if max_cats < 0 or max_cats > 20:
                        self._send_json(400, {"error": "maxNavCategories must be between 0 (all) and 20"})
                        return
                    ui["maxNavCategories"] = max_cats
                nav_order_map = ui.get("navOrderByProfile")
                if not isinstance(nav_order_map, dict):
                    nav_order_map = {}
                    ui["navOrderByProfile"] = nav_order_map
                if "navOrder" in body:
                    raw_order = body.get("navOrder")
                    if raw_order is None or raw_order == []:
                        nav_order_map.pop(user, None)
                    elif isinstance(raw_order, list) and len(raw_order) <= 50:
                        cleaned = []
                        seen = set()
                        for item in raw_order:
                            s = str(item or "").strip()
                            if not s or len(s) > 200 or s in seen:
                                continue
                            seen.add(s)
                            cleaned.append(s)
                        if cleaned:
                            nav_order_map[user] = cleaned
                        else:
                            nav_order_map.pop(user, None)
                    else:
                        self._send_json(400, {"error": "navOrder must be a list of page paths (up to 50)"})
                        return
                nav_labels_map = ui.get("navLabelsByProfile")
                if not isinstance(nav_labels_map, dict):
                    nav_labels_map = {}
                    ui["navLabelsByProfile"] = nav_labels_map
                if "navLabels" in body:
                    raw_labels = body.get("navLabels")
                    if raw_labels is None or raw_labels == {}:
                        nav_labels_map.pop(user, None)
                    elif isinstance(raw_labels, dict) and len(raw_labels) <= 50:
                        cleaned_labels = {}
                        for k, v in raw_labels.items():
                            ks = str(k or "").strip()
                            vs = str(v or "").strip()
                            if not ks or len(ks) > 200 or not vs or len(vs) > 60:
                                continue
                            cleaned_labels[ks] = vs
                        if cleaned_labels:
                            nav_labels_map[user] = cleaned_labels
                        else:
                            nav_labels_map.pop(user, None)
                    else:
                        self._send_json(400, {"error": "navLabels must be an object mapping page paths to tab labels (up to 50)"})
                        return
                if "aiConsentPage" in body:
                    cfg = body.get("aiConsentPage")
                    if not isinstance(cfg, dict):
                        self._send_json(400, {"error": "aiConsentPage must be { page, restricted }"})
                        return
                    page_key = normalize_ai_consent_page_key(cfg.get("page") or "")
                    if not page_key:
                        self._send_json(400, {"error": "Provide a valid page path for aiConsentPage"})
                        return
                    restricted = bool(cfg.get("restricted"))
                    is_personal = page_key.split("?", 1)[0] in PERSONAL_AI_CONSENT_PATHS
                    if is_personal:
                        by_prof = ui.get("aiConsentPagesByProfile")
                        if not isinstance(by_prof, dict):
                            by_prof = {}
                            ui["aiConsentPagesByProfile"] = by_prof
                        cur = [normalize_ai_consent_page_key(x) for x in (by_prof.get(user) or [])]
                        cur = [x for x in cur if x and x != page_key]
                        if restricted:
                            cur.append(page_key)
                        if cur:
                            by_prof[user] = cur
                        else:
                            by_prof.pop(user, None)
                    else:
                        cur = [normalize_ai_consent_page_key(x) for x in (ui.get("aiConsentPages") or [])]
                        cur = [x for x in cur if x and x != page_key]
                        if restricted:
                            cur.append(page_key)
                        ui["aiConsentPages"] = cur
                if "colorfulTheme" in body:
                    ct_in = body.get("colorfulTheme")
                    if not isinstance(ct_in, dict):
                        self._send_json(400, {"error": "colorfulTheme must be an object with primary and secondary hex colors"})
                        return
                    raw_p = str(ct_in.get("primary") or "").strip()
                    raw_s = str(ct_in.get("secondary") or "").strip()
                    if not _HEX_COLOR_RE.match(raw_p) or not _HEX_COLOR_RE.match(raw_s):
                        self._send_json(400, {"error": "Colorful theme colors must be valid 6-digit hex values (e.g. #6366f1)"})
                        return
                    cur_themes = sanitize_themes(ui)
                    old_ct = cur_themes["colorful"]
                    new_ct = {"primary": raw_p.lower(), "secondary": raw_s.lower()}
                    cur_themes["colorful"] = new_ct
                    ui["themes"] = cur_themes
                    ui["colorfulTheme"] = new_ct
                    ct_changes = []
                    if new_ct["primary"] != old_ct["primary"]:
                        ct_changes.append(f"Colorful primary: {old_ct['primary']} → {new_ct['primary']}")
                    if new_ct["secondary"] != old_ct["secondary"]:
                        ct_changes.append(f"Colorful secondary: {old_ct['secondary']} → {new_ct['secondary']}")
                    if ct_changes:
                        append_activity(hh, user, "web", "family", "/dashboard-settings.html", "Updated theme colors", ct_changes)
                if "themes" in body:
                    themes_in = body.get("themes")
                    if not isinstance(themes_in, dict):
                        self._send_json(400, {"error": "themes must be an object mapping dark/light/colorful to { primary, secondary }"})
                        return
                    cur_themes = sanitize_themes(ui)
                    theme_changes = []
                    for mode_key in ("dark", "light", "colorful"):
                        if mode_key not in themes_in:
                            continue
                        pair_in = themes_in.get(mode_key)
                        if not isinstance(pair_in, dict):
                            self._send_json(400, {"error": f"themes.{mode_key} must be an object with primary and secondary hex colors"})
                            return
                        raw_p = str(pair_in.get("primary") or "").strip()
                        raw_s = str(pair_in.get("secondary") or "").strip()
                        if not _HEX_COLOR_RE.match(raw_p) or not _HEX_COLOR_RE.match(raw_s):
                            self._send_json(400, {"error": f"themes.{mode_key} colors must be valid 6-digit hex values (e.g. #6366f1)"})
                            return
                        old_pair = cur_themes[mode_key]
                        new_pair = {"primary": raw_p.lower(), "secondary": raw_s.lower()}
                        cur_themes[mode_key] = new_pair
                        label = mode_key.title()
                        if new_pair["primary"] != old_pair["primary"]:
                            theme_changes.append(f"{label} primary: {old_pair['primary']} → {new_pair['primary']}")
                        if new_pair["secondary"] != old_pair["secondary"]:
                            theme_changes.append(f"{label} secondary: {old_pair['secondary']} → {new_pair['secondary']}")
                    ui["themes"] = cur_themes
                    ui["colorfulTheme"] = cur_themes["colorful"]
                    if theme_changes:
                        append_activity(hh, user, "web", "family", "/dashboard-settings.html", "Updated theme colors", theme_changes)
                atomic_write_json(HOUSEHOLD_FILE, hh)
                saved_themes = sanitize_themes(ui)
                self._send_json(200, {
                    "ok": True,
                    "ui": {
                        "maxNavCategories": ui.get("maxNavCategories", 6),
                        "navOrder": list(nav_order_map.get(user) or []),
                        "navLabels": dict(nav_labels_map.get(user) or {}),
                        "aiConsentPages": get_ai_consent_pages(hh, user),
                        "colorfulTheme": saved_themes["colorful"],
                        "themes": saved_themes,
                    },
                })
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/household/modules":
            user = self._require_access(hh, member_ids, is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                mod_id = str(body.get("id") or "").strip()
                new_status = str(body.get("status") or "").strip().lower()
                if not mod_id or new_status not in ("active", "archived"):
                    self._send_json(400, {"error": "Provide module id and status ('active' or 'archived')"})
                    return
                if mod_id in ("family", "history", "priorities") and new_status == "archived":
                    self._send_json(400, {"error": "Core navigation pages (Family Today, Priority Goals, History) stay pinned"})
                    return
                modules = (hh.setdefault("shared", {})).setdefault("modules", [])
                target = next((m for m in modules if isinstance(m, dict) and str(m.get("id")) == mod_id), None)
                if not target:
                    self._send_json(404, {"error": "Module not found in household.json"})
                    return
                old_status = str(target.get("status") or "active")
                target["status"] = new_status
                if "enabled" in body:
                    target["enabled"] = bool(body["enabled"])
                else:
                    target["enabled"] = True
                if new_status == "archived":
                    target["archivedAt"] = now_iso()
                else:
                    target.pop("archivedAt", None)
                atomic_write_json(HOUSEHOLD_FILE, hh)

                if old_status != new_status:
                    verb = "Archived page to Historical Reference" if new_status == "archived" else "Pinned page to Dashboard"
                    lbl = str(target.get("label") or mod_id)
                    summary = f"{verb}: {lbl}"
                    append_activity(hh, user, "web", "family", target.get("href") or "/history.html", summary, [f"Module: {mod_id} ({old_status} → {new_status})"])
                    append_history_entries(
                        SHARED_HISTORY_FILE,
                        [{
                            "scope": "shared",
                            "area": "family",
                            "category": "Dashboard Pages",
                            "subjectId": f"module-{mod_id}",
                            "subjectTitle": lbl,
                            "actor": user,
                            "source": "web",
                            "summary": summary,
                            "details": [f"Href: {target.get('href', '')} · Status: {old_status} → {new_status}"],
                        }],
                    )
                self._send_json(200, {"ok": True, "module": target, "modules": modules})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/household/custom-page":
            user = self._require_access(hh, member_ids, is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                title = str(body.get("title") or "").strip()
                if not title:
                    self._send_json(400, {"error": "Missing page title"})
                    return
                template = str(body.get("template") or "checklist-tracker").strip().lower()
                if template not in ("habit-sprint", "checklist-tracker", "decision-matrix"):
                    template = "checklist-tracker"
                slug = _safe_slug(body.get("slug") or title)
                pf = get_custom_page_file(slug)
                if pf.exists():
                    slug = f"{slug}-{secrets.token_hex(2)}"
                    pf = get_custom_page_file(slug)

                horizon = str(body.get("horizon") or "Next 30 Days").strip()
                summary_txt = str(body.get("summary") or "").strip()
                ts = now_iso()
                page_doc = {
                    "version": 1,
                    "slug": slug,
                    "moduleId": f"custom-{slug}",
                    "title": title,
                    "template": template,
                    "horizon": horizon,
                    "summary": summary_txt,
                    "createdAt": ts,
                    "updatedAt": ts,
                    "items": [],
                    "notes": "",
                }
                if template == "habit-sprint":
                    page_doc["sprintDays"] = int(body.get("sprintDays") or 30)
                    page_doc["items"] = [
                        {"id": f"hs-{secrets.token_hex(2)}", "label": "Daily Core Habit", "log": []}
                    ]
                elif template == "decision-matrix":
                    page_doc["criteria"] = ["Realistic Effort", "Family Impact", "Cost / Time"]
                    page_doc["items"] = [
                        {"id": f"dm-{secrets.token_hex(2)}", "option": "Option A", "pros": "", "cons": "", "score": 3, "status": "Evaluating"}
                    ]
                else:
                    page_doc["items"] = [
                        {"id": f"ck-{secrets.token_hex(2)}", "text": "Define clear done criteria", "owner": "Shared", "done": False}
                    ]

                atomic_write_json(pf, page_doc)

                mod = {
                    "id": f"custom-{slug}",
                    "label": title,
                    "href": f"/goal-page.html?slug={slug}",
                    "enabled": True,
                    "status": "active",
                    "custom": True,
                    "slug": slug,
                }
                modules = (hh.setdefault("shared", {})).setdefault("modules", [])
                modules.append(mod)
                atomic_write_json(HOUSEHOLD_FILE, hh)

                msg = f"Created custom goal page: {title} ({template})"
                append_activity(hh, user, "web", "family", mod["href"], msg, [f"Horizon: {horizon}"])
                append_history_entries(
                    SHARED_HISTORY_FILE,
                    [{
                        "scope": "shared",
                        "area": "family",
                        "category": "Dashboard Pages",
                        "subjectId": mod["id"],
                        "subjectTitle": title,
                        "actor": user,
                        "source": "web",
                        "summary": msg,
                        "details": [f"Template: {template} · Horizon: {horizon}"],
                    }],
                )
                self._send_json(200, {"ok": True, "slug": slug, "module": mod, "page": page_doc})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/custom-page":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            try:
                slug = (qs.get("slug") or [""])[0]
                pf = get_custom_page_file(slug)
                if not pf.exists():
                    self._send_json(404, {"error": "Custom goal page not found"})
                    return
                old_doc = load_json(pf, {})
                data = json.loads(self._read_body().decode("utf-8"))
                if not isinstance(data, dict):
                    self._send_json(400, {"error": "Invalid JSON object"})
                    return
                data["slug"] = slug
                data["updatedAt"] = now_iso()
                atomic_write_json(pf, data)
                if _strip_meta(old_doc) != _strip_meta(data):
                    title = str(data.get("title") or slug)
                    msg = f"Updated custom goal page: {title}"
                    append_activity(hh, user, "web", "priorities", f"/goal-page.html?slug={slug}", msg, [])
                    append_history_entries(
                        SHARED_HISTORY_FILE,
                        [{
                            "scope": "shared",
                            "area": "priorities",
                            "category": "Custom Goal Page",
                            "subjectId": f"custom-{slug}",
                            "subjectTitle": title,
                            "actor": user,
                            "source": "web",
                            "summary": msg,
                            "details": [f"Items: {len(data.get('items') or [])}"],
                        }],
                    )
                self._send_json(200, {"ok": True, "updatedAt": data["updatedAt"]})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path in (
            "/api/shared/child",
            "/api/shared/meals",
            "/api/shared/shopping",
            "/api/shared/food-reviews",
            "/api/shared/sync",
            "/api/shared/conflicts",
            "/api/shared/priorities",
            "/api/shared/finances",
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
        ):
            required_page = SHARED_API_PAGE_MAP[path]
            user = self._require_access(hh, get_allowed_profiles_for_shared_page(hh, required_page), is_api=True)
            if not user:
                return
            req_child_id = (qs.get("id") or [""])[0].strip() or None
            eff_child_id = user if is_child_profile(hh, user) else req_child_id
            target_map = {
                "/api/shared/child": (get_child_file(hh, eff_child_id), "child", "/child.html"),
                "/api/shared/meals": (MEALS_FILE, "meals", "/meals.html"),
                "/api/shared/shopping": (SHOPPING_FILE, "shopping", "/shopping.html"),
                "/api/shared/food-reviews": (FOOD_REVIEWS_FILE, "food-reviews", "/food-reviews.html"),
                "/api/shared/sync": (SYNC_FILE, "sync", "/sync.html"),
                "/api/shared/conflicts": (CONFLICTS_FILE, "conflicts", "/conflicts.html"),
                "/api/shared/priorities": (PRIORITIES_FILE, "priorities", "/priorities.html"),
                "/api/shared/finances": (FINANCES_FILE, "finances", "/finances.html"),
                "/api/shared/house": (HOUSE_FILE, "house", "/house.html"),
                "/api/shared/maintenance": (MAINTENANCE_FILE, "maintenance", "/maintenance.html"),
                "/api/shared/storage": (STORAGE_FILE, "storage", "/storage.html"),
                "/api/shared/pets": (PETS_FILE, "pets", "/pets.html"),
                "/api/shared/vehicles": (VEHICLES_FILE, "vehicles", "/vehicles.html"),
                "/api/shared/tech-notes": (TECH_NOTES_FILE, "tech-notes", "/tech-notes.html"),
                "/api/shared/contacts": (CONTACTS_FILE, "contacts", "/contacts.html"),
                "/api/shared/family-tree": (FAMILY_TREE_FILE, "family-tree", "/family-tree.html"),
                "/api/shared/media": (MEDIA_FILE, "media", "/media.html"),
                "/api/shared/references": (REFERENCES_FILE, "references", "/references.html"),
                "/api/shared/diary": (DIARY_FILE, "diary", "/diary.html"),
                "/api/shared/exercises": (EXERCISES_FILE, "exercises", "/exercises.html"),
                "/api/shared/mental-health": (MENTAL_HEALTH_FILE, "mental-health", "/mental-health.html"),
                "/api/shared/intimacy": (INTIMACY_FILE, "intimacy", "/intimacy.html"),
            }
            target_file, area, page = target_map[path]
            try:
                data = json.loads(self._read_body().decode("utf-8"))
                if not isinstance(data, dict):
                    self._send_json(400, {"error": "Invalid JSON object"})
                    return
                old_data = load_json(target_file, {})
                data["updatedAt"] = now_iso()
                atomic_write_json(target_file, data)
                summary, details = summarize_shared_change(hh, area, old_data, data)
                if summary:
                    append_activity(hh, user, "web", area, page, summary, details)
                if area == "child":
                    child_hist = build_child_audit_entries(hh, user, old_data, data)
                    if child_hist:
                        append_history_entries(SHARED_HISTORY_FILE, child_hist)
                elif area == "priorities":
                    prio_hist = build_priorities_audit_entries(user, old_data, data)
                    if prio_hist:
                        append_history_entries(SHARED_HISTORY_FILE, prio_hist)
                elif summary:
                    append_history_entries(
                        SHARED_HISTORY_FILE,
                        [{
                            "scope": "shared",
                            "area": area,
                            "category": area.title(),
                            "subjectId": f"shared-{area}",
                            "subjectTitle": f"Shared — {area.title()}",
                            "actor": user,
                            "source": "web",
                            "summary": summary,
                            "details": details,
                        }],
                    )
                self._send_json(200, {"ok": True, "updatedAt": data["updatedAt"]})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/shared/contacts/fetch-photo":
            user = self._require_access(hh, get_allowed_profiles_for_shared_page(hh, "/contacts.html"), is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                url = str((body or {}).get("url") or "").strip()
                data_url, err = fetch_external_contact_photo(url)
                if err or not data_url:
                    self._send_json(502, {"error": err or "Could not fetch image"})
                    return
                self._send_json(200, {"ok": True, "dataUrl": data_url})
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})
            return

        if path == "/api/health-sync":
            try:
                cfg = load_config(hh)
                candidates = []
                auth = (self.headers.get("Authorization") or "").strip()
                if auth:
                    candidates.append(auth[7:].strip() if auth.lower().startswith("bearer ") else auth)
                for hdr in ("X-API-Key", "X-Token"):
                    hv = (self.headers.get(hdr) or "").strip()
                    if hv:
                        candidates.append(hv)
                if "token" in qs and qs["token"]:
                    candidates.append(qs["token"][0].strip())
                user_id = None
                for cand in candidates:
                    user_id = resolve_user_from_token(cand, cfg)
                    if user_id:
                        break
                if not user_id:
                    print(
                        f"[health-sync 401] from={self.client_address[0]} has_auth={bool(auth)} has_qs_token={'token' in qs} qs_keys={list(qs.keys())}",
                        flush=True,
                    )
                    self._send_json(401, {"error": "Invalid or missing Bearer token"})
                    return

                payload = json.loads(self._read_body().decode("utf-8"))
                try:
                    atomic_write_json(LAST_WEBHOOK_FILE, {"receivedAt": now_iso(), "user": user_id, "payload": payload})
                except Exception:
                    pass
                health = load_health(hh)
                stats = merge_health_payload(health, user_id, payload)
                atomic_write_json(HEALTH_FILE, health)
                sync_member_weight_to_state(hh, user_id, health)
                self._send_json(200, {"ok": True, "user": user_id, "stats": stats, "updatedAt": health["updatedAt"]})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/health-import":
            user = self._require_access(hh, member_ids, is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                user_id = body.get("user", user)
                if user_id != user:
                    self._send_json(403, {"error": "You can only import health data into your own account"})
                    return
                fmt = body.get("format", "json")
                content = body.get("content", "")
                cfg = load_config(hh)
                if user_id not in cfg.get("users", {}):
                    self._send_json(400, {"error": "Unknown user"})
                    return

                if fmt == "csv":
                    payload = parse_csv_import(content, hh.get("timezone", "America/Los_Angeles"))
                else:
                    payload = json.loads(content) if isinstance(content, str) else content

                health = load_health(hh)
                stats = merge_health_payload(health, user_id, payload)
                atomic_write_json(HEALTH_FILE, health)
                sync_member_weight_to_state(hh, user_id, health)
                self._send_json(200, {"ok": True, "user": user_id, "stats": stats})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/interstitial/config":
            try:
                raw = json.loads(self._read_body().decode("utf-8"))
                if not isinstance(raw, dict):
                    self._send_json(400, {"error": "Invalid JSON object"})
                    return
                cfg = _normalize_interstitial_config(raw)
                cfg["updatedAt"] = now_iso()
                atomic_write_json(INTERSTITIAL_FILE, cfg)
                self._send_json(200, {"ok": True, "config": cfg})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/health-prefs":
            user = self._require_access(hh, member_ids, is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                user_id = body.get("user")
                sharing = body.get("sharing")
                if user_id != user:
                    self._send_json(403, {"error": "You can only edit your own health sharing preferences"})
                    return
                cfg = load_config(hh)
                if user_id not in cfg.get("users", {}) or not isinstance(sharing, dict):
                    self._send_json(400, {"error": "Invalid user or sharing prefs"})
                    return
                for k in ("steps", "workouts", "sleep", "weight", "cycle", "cycleEdit"):
                    if k in sharing:
                        cfg["users"][user_id]["sharing"][k] = bool(sharing[k])
                if "cycle" in sharing and not bool(sharing["cycle"]) and not bool(sharing.get("cycleEdit")):
                    cfg["users"][user_id]["sharing"]["cycleEdit"] = False
                elif cfg["users"][user_id]["sharing"].get("cycleEdit"):
                    cfg["users"][user_id]["sharing"]["cycle"] = True
                atomic_write_json(CONFIG_FILE, cfg)
                self._send_json(200, {"ok": True, "sharing": cfg["users"][user_id]["sharing"]})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/health-cycle":
            user = self._require_access(hh, member_ids, is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                user_id = str(body.get("user") or user)
                if user_id not in member_ids:
                    self._send_json(400, {"error": "Unknown member"})
                    return
                if user_id != user:
                    cfg = load_config(hh)
                    target_sharing = (cfg.get("users", {}).get(user_id, {}) or {}).get("sharing", {}) or {}
                    if not (target_sharing.get("cycle") and target_sharing.get("cycleEdit")):
                        self._send_json(403, {"error": "You do not have permission to edit this member's cycle log"})
                        return
                action = str(body.get("action") or "upsert").strip().lower()
                health = load_health(hh)
                u = health.setdefault("users", {}).setdefault(user_id, {"daily": {}, "workouts": []})
                cycle_store = u.setdefault("cycle", {"periods": [], "flows": []})
                periods = cycle_store.setdefault("periods", [])
                ts = now_iso()

                if action == "delete":
                    rec_id = str(body.get("id") or "").strip()
                    start_match = str(body.get("startDate") or "").strip()[:10]
                    if not rec_id and not start_match:
                        self._send_json(400, {"error": "Missing id or startDate to delete"})
                        return
                    before = len(periods)
                    cycle_store["periods"] = [
                        p for p in periods
                        if not (
                            isinstance(p, dict)
                            and (
                                (rec_id and str(p.get("id") or "") == rec_id)
                                or (not rec_id and start_match and str(p.get("startDate") or "")[:10] == start_match)
                            )
                        )
                    ]
                    if len(cycle_store["periods"]) == before:
                        self._send_json(404, {"error": "Period entry not found"})
                        return
                elif action == "upsert":
                    start_date = str(body.get("startDate") or "").strip()[:10]
                    end_date = str(body.get("endDate") or "").strip()[:10]
                    flow = str(body.get("flow") or "").strip().lower()
                    notes = str(body.get("notes") or "").strip()[:500]
                    rec_id = str(body.get("id") or "").strip()
                    if not start_date:
                        self._send_json(400, {"error": "startDate is required (YYYY-MM-DD)"})
                        return
                    try:
                        sd_obj = datetime.strptime(start_date, "%Y-%m-%d").date()
                    except ValueError:
                        self._send_json(400, {"error": "Invalid startDate format (expected YYYY-MM-DD)"})
                        return
                    if end_date:
                        try:
                            ed_obj = datetime.strptime(end_date, "%Y-%m-%d").date()
                        except ValueError:
                            self._send_json(400, {"error": "Invalid endDate format (expected YYYY-MM-DD)"})
                            return
                        if ed_obj < sd_obj:
                            self._send_json(400, {"error": "endDate cannot be earlier than startDate"})
                            return
                    if flow not in ("", "spotting", "light", "medium", "heavy"):
                        self._send_json(400, {"error": "Invalid flow level"})
                        return

                    existing_idx = None
                    if rec_id:
                        for i, p in enumerate(periods):
                            if isinstance(p, dict) and str(p.get("id") or "") == rec_id:
                                existing_idx = i
                                break
                    if existing_idx is None:
                        # Update existing entry on the same startDate if already present
                        for i, p in enumerate(periods):
                            if isinstance(p, dict) and str(p.get("startDate") or "")[:10] == start_date:
                                existing_idx = i
                                rec_id = str(p.get("id") or f"manual|{start_date}|{secrets.token_hex(4)}")
                                break

                    source = str(body.get("source") or "").strip()
                    if not source:
                        if existing_idx is not None:
                            source = str(periods[existing_idx].get("source") or "Manual")
                        else:
                            source = "Manual"

                    item = {
                        "id": rec_id or f"manual|{start_date}|{secrets.token_hex(4)}",
                        "startDate": start_date,
                        "endDate": end_date,
                        "flow": flow,
                        "notes": notes,
                        "source": source,
                        "updatedAt": ts,
                    }
                    if existing_idx is not None:
                        periods[existing_idx] = item
                    else:
                        periods.append(item)
                    cycle_store["periods"] = sorted(
                        [p for p in periods if isinstance(p, dict) and p.get("startDate")],
                        key=lambda x: str(x.get("startDate") or ""),
                    )
                else:
                    self._send_json(400, {"error": f"Unsupported action: {action}"})
                    return

                health["updatedAt"] = ts
                atomic_write_json(HEALTH_FILE, health)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "user": user_id,
                        "cycle": compute_cycle_summary(cycle_store),
                        "updatedAt": ts,
                    },
                )
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/sync/bundle":
            user = self._require_access(hh, adult_wallboard_profiles, is_api=True)
            if not user:
                return
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                member = get_member(hh, user)
                result = import_scoped_sync_bundle(hh, user, member, body)
                self._send_json(200, result)
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        self._send_json(404, {"error": "Not found"})

    def log_message(self, format, *args):
        pass


if __name__ == "__main__":
    import argparse
    import webbrowser

    parser = argparse.ArgumentParser(description="Family Life OS local web server")
    parser.add_argument("--host", default=HOST, help=f"Bind host (default: {HOST})")
    parser.add_argument("--port", type=int, default=PORT, help=f"Bind port (default: {PORT})")
    parser.add_argument("--open", action="store_true", help="Open Life OS in the default web browser on startup")
    args = parser.parse_args()

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((args.host, args.port), DashboardHandler)
    print(
        f"Family Life OS serving on http://{args.host}:{args.port}/ (web: {WEB_DIR}, data: {DATA_DIR})",
        flush=True,
    )
    if args.open:
        browser_host = "127.0.0.1" if args.host in ("0.0.0.0", "::", "") else args.host
        url = f"http://{browser_host}:{args.port}/"
        threading.Timer(0.35, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
