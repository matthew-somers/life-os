#!/usr/bin/env python3
"""Auto-syncs the external Life OS private data directory to an SMB NAS
when configured and reachable on the NAS port. Exits silently if unconfigured or offline.
"""

import json
import os
import socket
import subprocess
import sys
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LOCAL_SETTINGS_FILE = BASE_DIR / ".lifeos.local.json"


def _load_local_settings() -> dict:
    if LOCAL_SETTINGS_FILE.exists():
        try:
            return json.loads(LOCAL_SETTINGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


_LOCAL = _load_local_settings()
NAS_HOST = str(os.environ.get("LIFE_OS_NAS_HOST") or _LOCAL.get("nasHost") or "").strip()
NAS_PORT = int(os.environ.get("LIFE_OS_NAS_PORT") or _LOCAL.get("nasPort") or 445)
WSL_DISTRO = str(os.environ.get("LIFE_OS_WSL_DISTRO") or _LOCAL.get("wslDistro") or "Ubuntu").strip()
DATA_DIR = Path(
    os.environ.get("LIFE_OS_DATA_DIR")
    or _LOCAL.get("dataDir")
    or str(Path.home() / "life-os-data")
).expanduser().resolve()
SRC_WIN = os.environ.get(
    "LIFE_OS_NAS_SRC_WIN",
    rf"\\wsl.localhost\{WSL_DISTRO}" + str(DATA_DIR).replace("/", "\\"),
)
DST_WIN = str(os.environ.get("LIFE_OS_NAS_DST_WIN") or _LOCAL.get("nasDstWin") or "").strip()
ROBOCOPY = "/mnt/c/Windows/System32/robocopy.exe"
LOG_FILE = DATA_DIR / "system" / "nas_sync.log"


def nas_online() -> bool:
    if not NAS_HOST or not DST_WIN:
        return False
    try:
        with socket.create_connection((NAS_HOST, NAS_PORT), timeout=1.0):
            return True
    except OSError:
        return False


def main() -> int:
    if not nas_online():
        return 0

    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().astimezone().isoformat(timespec="seconds")
    if not Path(ROBOCOPY).exists():
        LOG_FILE.write_text(f"{ts} ERROR robocopy.exe not found at {ROBOCOPY}\n", encoding="utf-8")
        return 1

    cmd = [
        ROBOCOPY,
        SRC_WIN,
        DST_WIN,
        "/MIR",
        "/FFT",
        "/R:1",
        "/W:1",
        "/NP",
        "/NFL",
        "/NDL",
        "/XF",
        "nas_sync.log",
        "*.tmp",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode <= 7:
        status = "SYNCED" if res.returncode >= 1 else "UP_TO_DATE"
        LOG_FILE.write_text(f"{ts} OK ({status}, rc={res.returncode}) -> {DST_WIN}\n", encoding="utf-8")
        return 0

    err = (res.stdout + "\n" + res.stderr).strip()[:400]
    LOG_FILE.write_text(f"{ts} FAILED (rc={res.returncode}): {err}\n", encoding="utf-8")
    return 1


if __name__ == "__main__":
    sys.exit(main())
