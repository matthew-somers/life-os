#!/usr/bin/env python3
"""Windows system-tray launcher for Family Life OS.

Zero third-party dependencies (stdlib + Win32 ctypes only), so it runs cleanly
inside Python's official Windows Embeddable Package as well as standard Python.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import webbrowser

BASE_DIR = Path(__file__).resolve().parent.parent
SERVER_SCRIPT = BASE_DIR / "server.py"
LOCAL_SETTINGS_FILE = BASE_DIR / ".lifeos.local.json"
ICON_FILE = Path(__file__).resolve().parent / "lifeos.ico"
LAUNCHER_EXE = BASE_DIR / "LifeOS.exe"

APP_NAME = "Life OS"
RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_REG_VALUE = "LifeOS"
MUTEX_NAME = "Local\\FamilyLifeOS_Tray_Mutex"


def _resolve_data_dir() -> Path:
    local_cfg: dict = {}
    if LOCAL_SETTINGS_FILE.exists():
        try:
            local_cfg = json.loads(LOCAL_SETTINGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            local_cfg = {}
    raw = os.environ.get("LIFE_OS_DATA_DIR") or local_cfg.get("dataDir") or str(Path.home() / "life-os-data")
    return Path(raw).expanduser().resolve()


def _get_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except Exception:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    return "127.0.0.1"


def _port_open(host: str, port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _wait_for_server(port: int, timeout_sec: float = 6.0) -> bool:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if _port_open("127.0.0.1", port, timeout=0.2):
            return True
        time.sleep(0.15)
    return False


if sys.platform != "win32":
    def main() -> int:
        print("lifeos_tray.pyw is for Windows. Run `python3 server.py --open` on Linux/macOS.")
        return 1
else:
    import winreg

    # ---- Win32 types (explicit 64-bit safe definitions) ----
    LRESULT = ctypes.c_ssize_t
    WPARAM = ctypes.c_size_t
    LPARAM = ctypes.c_ssize_t
    ULONG_PTR = ctypes.c_size_t
    HANDLE = ctypes.c_void_p
    HWND = HANDLE
    HMENU = HANDLE
    HICON = HANDLE
    HCURSOR = HANDLE
    HBRUSH = HANDLE
    HINSTANCE = HANDLE
    HGLOBAL = HANDLE

    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, HWND, wintypes.UINT, WPARAM, LPARAM)

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    shell32 = ctypes.windll.shell32

    WM_DESTROY = 0x0002
    WM_COMMAND = 0x0111
    WM_USER = 0x0400
    WM_TRAY = WM_USER + 20
    WM_LBUTTONUP = 0x0202
    WM_LBUTTONDBLCLK = 0x0203
    WM_RBUTTONUP = 0x0205

    NIM_ADD = 0x00000000
    NIM_MODIFY = 0x00000001
    NIM_DELETE = 0x00000002

    NIF_MESSAGE = 0x00000001
    NIF_ICON = 0x00000002
    NIF_TIP = 0x00000004
    NIF_INFO = 0x00000010
    NIIF_INFO = 0x00000001

    IMAGE_ICON = 1
    LR_LOADFROMFILE = 0x00000010
    LR_DEFAULTSIZE = 0x00000040
    IDI_APPLICATION = 32512

    MF_STRING = 0x00000000
    MF_CHECKED = 0x00000008
    MF_SEPARATOR = 0x00000800
    TPM_RIGHTBUTTON = 0x0002
    TPM_NONOTIFY = 0x0080
    TPM_RETURNCMD = 0x0100

    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002
    ERROR_ALREADY_EXISTS = 183
    CREATE_NO_WINDOW = 0x08000000

    ID_OPEN = 1001
    ID_COPY_LAN = 1002
    ID_OPEN_DATA = 1003
    ID_OPEN_APP = 1004
    ID_TOGGLE_STARTUP = 1005
    ID_RESTART = 1006
    ID_QUIT = 1007

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", HINSTANCE),
            ("hIcon", HICON),
            ("hCursor", HCURSOR),
            ("hbrBackground", HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
        ]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", HICON),
            ("szTip", wintypes.WCHAR * 128),
            ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD),
            ("szInfo", wintypes.WCHAR * 256),
            ("uVersion", wintypes.UINT),
            ("szInfoTitle", wintypes.WCHAR * 64),
            ("dwInfoFlags", wintypes.DWORD),
            ("guidItem", ctypes.c_byte * 16),
            ("hBalloonIcon", HICON),
        ]

    class POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    class MSG(ctypes.Structure):
        _fields_ = [
            ("hwnd", HWND),
            ("message", wintypes.UINT),
            ("wParam", WPARAM),
            ("lParam", LPARAM),
            ("time", wintypes.DWORD),
            ("pt", POINT),
        ]

    # Function signatures
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = HINSTANCE
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = HANDLE
    kernel32.CloseHandle.argtypes = [HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.GetLastError.argtypes = []
    kernel32.GetLastError.restype = wintypes.DWORD
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = HGLOBAL
    kernel32.GlobalLock.argtypes = [HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL

    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.RegisterClassW.restype = wintypes.ATOM
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        HWND, HMENU, HINSTANCE, ctypes.c_void_p,
    ]
    user32.CreateWindowExW.restype = HWND
    user32.DefWindowProcW.argtypes = [HWND, wintypes.UINT, WPARAM, LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.DestroyWindow.argtypes = [HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.GetMessageW.argtypes = [ctypes.POINTER(MSG), HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = wintypes.BOOL
    user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
    user32.LoadImageW.argtypes = [HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.LoadImageW.restype = HANDLE
    user32.LoadIconW.argtypes = [HINSTANCE, ctypes.c_void_p]
    user32.LoadIconW.restype = HICON
    user32.CreatePopupMenu.argtypes = []
    user32.CreatePopupMenu.restype = HMENU
    user32.AppendMenuW.argtypes = [HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
    user32.AppendMenuW.restype = wintypes.BOOL
    user32.SetMenuDefaultItem.argtypes = [HMENU, wintypes.UINT, wintypes.UINT]
    user32.SetMenuDefaultItem.restype = wintypes.BOOL
    user32.TrackPopupMenu.argtypes = [HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, HWND, ctypes.c_void_p]
    user32.TrackPopupMenu.restype = wintypes.UINT
    user32.DestroyMenu.argtypes = [HMENU]
    user32.DestroyMenu.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = [HWND, wintypes.UINT, WPARAM, LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.OpenClipboard.argtypes = [HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, HANDLE]
    user32.SetClipboardData.restype = HANDLE
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL

    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL

    def _copy_to_clipboard(text: str) -> bool:
        try:
            data = (text + "\0").encode("utf-16-le")
            hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
            if not hmem:
                return False
            ptr = kernel32.GlobalLock(hmem)
            if not ptr:
                return False
            ctypes.memmove(ptr, data, len(data))
            kernel32.GlobalUnlock(hmem)
            if not user32.OpenClipboard(None):
                return False
            try:
                user32.EmptyClipboard()
                user32.SetClipboardData(CF_UNICODETEXT, hmem)
                return True
            finally:
                user32.CloseClipboard()
        except Exception:
            return False

    def _startup_command() -> str:
        if LAUNCHER_EXE.exists():
            return f'"{LAUNCHER_EXE}" --background'
        return f'"{sys.executable}" "{Path(__file__).resolve()}" --background'

    def _is_startup_enabled() -> bool:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, RUN_REG_VALUE)
                return bool(str(val or "").strip())
        except OSError:
            return False

    def _set_startup_enabled(enable: bool) -> bool:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
                if enable:
                    winreg.SetValueEx(key, RUN_REG_VALUE, 0, winreg.REG_SZ, _startup_command())
                else:
                    try:
                        winreg.DeleteValue(key, RUN_REG_VALUE)
                    except FileNotFoundError:
                        pass
            return True
        except OSError:
            return False

    class LifeOSTrayApp:
        def __init__(self, host: str, port: int, open_browser: bool):
            self.host = host
            self.port = port
            self.open_browser = open_browser
            self.data_dir = _resolve_data_dir()
            self.proc: subprocess.Popen | None = None
            self.log_fp = None
            self.hwnd = None
            self.hicon = None
            self._wndproc_ref = WNDPROC(self._wndproc)
            self._stop_event = threading.Event()

        @property
        def local_url(self) -> str:
            return f"http://127.0.0.1:{self.port}/"

        @property
        def lan_url(self) -> str:
            return f"http://{_get_lan_ip()}:{self.port}/"

        def start_server(self) -> None:
            self.stop_server()
            self.data_dir.mkdir(parents=True, exist_ok=True)
            sys_dir = self.data_dir / "system"
            sys_dir.mkdir(parents=True, exist_ok=True)
            log_path = sys_dir / "server.log"
            try:
                self.log_fp = open(log_path, "w", encoding="utf-8", errors="replace")
            except OSError:
                self.log_fp = subprocess.DEVNULL

            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            cmd = [sys.executable, str(SERVER_SCRIPT), "--host", self.host, "--port", str(self.port)]
            self.proc = subprocess.Popen(
                cmd,
                cwd=str(BASE_DIR),
                env=env,
                stdout=self.log_fp,
                stderr=subprocess.STDOUT,
                creationflags=CREATE_NO_WINDOW,
            )

        def stop_server(self) -> None:
            proc = self.proc
            self.proc = None
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=3.0)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            if self.log_fp is not None and self.log_fp is not subprocess.DEVNULL:
                try:
                    self.log_fp.close()
                except Exception:
                    pass
                self.log_fp = None

        def _load_tray_icon(self) -> HICON:
            if ICON_FILE.exists():
                ico = user32.LoadImageW(None, str(ICON_FILE), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
                if ico:
                    return ico
            return user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))

        def _notify_icon(self, action: int, tip: str = "", info_title: str = "", info_body: str = "") -> None:
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = self.hwnd
            nid.uID = 1
            nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            nid.uCallbackMessage = WM_TRAY
            nid.hIcon = self.hicon
            nid.szTip = (tip or f"{APP_NAME} ({self.local_url})")[:127]
            if info_body:
                nid.uFlags |= NIF_INFO
                nid.szInfoTitle = (info_title or APP_NAME)[:63]
                nid.szInfo = info_body[:255]
                nid.dwInfoFlags = NIIF_INFO
            shell32.Shell_NotifyIconW(action, ctypes.byref(nid))

        def _show_menu(self) -> None:
            menu = user32.CreatePopupMenu()
            try:
                user32.AppendMenuW(menu, MF_STRING, ID_OPEN, "Open Life OS")
                user32.SetMenuDefaultItem(menu, ID_OPEN, 0)
                user32.AppendMenuW(menu, MF_STRING, ID_COPY_LAN, f"Copy Phone Link ({self.lan_url})")
                user32.AppendMenuW(menu, MF_STRING, ID_OPEN_DATA, "Open Data Folder")
                user32.AppendMenuW(menu, MF_STRING, ID_OPEN_APP, "Open App Folder (for AI IDE)")
                user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
                startup_flags = MF_STRING | (MF_CHECKED if _is_startup_enabled() else 0)
                user32.AppendMenuW(menu, startup_flags, ID_TOGGLE_STARTUP, "Start with Windows")
                user32.AppendMenuW(menu, MF_STRING, ID_RESTART, "Restart Server")
                user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
                user32.AppendMenuW(menu, MF_STRING, ID_QUIT, "Quit Life OS")

                pt = POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                user32.SetForegroundWindow(self.hwnd)
                cmd = user32.TrackPopupMenu(
                    menu,
                    TPM_RIGHTBUTTON | TPM_NONOTIFY | TPM_RETURNCMD,
                    pt.x,
                    pt.y,
                    0,
                    self.hwnd,
                    None,
                )
                user32.PostMessageW(self.hwnd, 0, 0, 0)
                if cmd:
                    self._handle_command(cmd)
            finally:
                user32.DestroyMenu(menu)

        def _handle_command(self, cmd: int) -> None:
            if cmd == ID_OPEN:
                webbrowser.open(self.local_url)
            elif cmd == ID_COPY_LAN:
                url = self.lan_url
                if _copy_to_clipboard(url):
                    self._notify_icon(NIM_MODIFY, info_title=APP_NAME, info_body=f"Copied phone link:\n{url}")
                else:
                    webbrowser.open(url)
            elif cmd == ID_OPEN_DATA:
                self.data_dir.mkdir(parents=True, exist_ok=True)
                os.startfile(str(self.data_dir))
            elif cmd == ID_OPEN_APP:
                os.startfile(str(BASE_DIR))
            elif cmd == ID_TOGGLE_STARTUP:
                currently = _is_startup_enabled()
                _set_startup_enabled(not currently)
            elif cmd == ID_RESTART:
                self.start_server()
                if _wait_for_server(self.port, timeout_sec=5.0):
                    self._notify_icon(NIM_MODIFY, info_title=APP_NAME, info_body="Local server restarted.")
                else:
                    self._notify_icon(NIM_MODIFY, info_title=APP_NAME, info_body="Server restart timed out. Check system/server.log.")
            elif cmd == ID_QUIT:
                self._stop_event.set()
                self.stop_server()
                self._notify_icon(NIM_DELETE)
                user32.DestroyWindow(self.hwnd)

        def _wndproc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_TRAY:
                event = lparam & 0xFFFF
                if event in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    webbrowser.open(self.local_url)
                elif event == WM_RBUTTONUP:
                    self._show_menu()
                return 0
            if msg == WM_COMMAND:
                self._handle_command(wparam & 0xFFFF)
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        def run(self) -> int:
            hinst = kernel32.GetModuleHandleW(None)
            cls_name = "FamilyLifeOSTrayWindow"
            wc = WNDCLASSW()
            wc.lpfnWndProc = self._wndproc_ref
            wc.hInstance = hinst
            wc.lpszClassName = cls_name
            user32.RegisterClassW(ctypes.byref(wc))

            self.hwnd = user32.CreateWindowExW(0, cls_name, APP_NAME, 0, 0, 0, 0, 0, None, None, hinst, None)
            self.hicon = self._load_tray_icon()

            self.start_server()
            ready = _wait_for_server(self.port, timeout_sec=6.0)
            self._notify_icon(
                NIM_ADD,
                info_title=APP_NAME,
                info_body=(
                    f"Running locally at {self.local_url}. Click the tray icon anytime to open."
                    if ready
                    else "Starting local server..."
                ),
            )
            if self.open_browser and ready:
                webbrowser.open(self.local_url)

            msg = MSG()
            try:
                while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
            finally:
                self.stop_server()
                self._notify_icon(NIM_DELETE)
            return 0

    def main() -> int:
        parser = argparse.ArgumentParser(description="Family Life OS Windows tray launcher")
        parser.add_argument("--host", default=os.environ.get("DASHBOARD_HOST", "0.0.0.0"))
        parser.add_argument("--port", type=int, default=int(os.environ.get("DASHBOARD_PORT", "8765")))
        parser.add_argument("--background", action="store_true", help="Start silently in tray without opening browser")
        args = parser.parse_args()

        mutex = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        already_running = kernel32.GetLastError() == ERROR_ALREADY_EXISTS
        if already_running or _port_open("127.0.0.1", args.port, timeout=0.25):
            if not args.background:
                webbrowser.open(f"http://127.0.0.1:{args.port}/")
            return 0

        app = LifeOSTrayApp(host=args.host, port=args.port, open_browser=not args.background)
        try:
            return app.run()
        finally:
            if mutex:
                kernel32.CloseHandle(mutex)


if __name__ == "__main__":
    raise SystemExit(main())
