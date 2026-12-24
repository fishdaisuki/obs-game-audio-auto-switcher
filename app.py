"""OBS Game Audio Auto Switcher.

Watches the foreground window, and when it looks like a game, repoints an OBS
"Application Audio Capture" (wasapi_process_output_capture) source at that
game.  This lets you keep the OBS desktop-audio device disabled (so a browser
playing YouTube never reaches the stream) without re-picking the game by hand
every time.

Requires the OBS WebSocket server to be enabled (Tools -> WebSocket Server
Settings).  The server password is read automatically from OBS's config file
unless `obs_password` is set in config.json.
"""
from __future__ import annotations

import ctypes
import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes as wt
from pathlib import Path
from tkinter import filedialog
from tkinter import font as tkfont
from tkinter import messagebox
from tkinter import ttk

import win_info
from detection import DEFAULT_GAME_PATH_HINTS, WinInfo, is_game_window
from i18n import (
    DEFAULT_LANGUAGE,
    LANGUAGE_NAMES,
    LANGUAGE_ORDER,
    get_language,
    normalize_language,
    set_language,
    tr,
)
from obs_ws import ObsClient, ObsError, decode_window_string, encode_window_string

# ---------------------------------------------------------------------------

APP_NAME = "OBS Game Audio Auto Switcher"
APP_VERSION = "1.0"
APP_TITLE = f"{APP_NAME} {APP_VERSION}"

OBS_SOURCE_KIND = "wasapi_process_output_capture"  # "Application Audio Capture"
DEFAULT_NEW_SCENE_NAME = "場景 1"
CONNECT_TIMEOUT = 1.0
CONNECT_RETRY_SECONDS = 5.0

AUTOSTART_OFF = "不要自動開啟"
AUTOSTART_ON = "自動開啟此工具"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "OBSGameAudioAutoSwitcherWatcher"
LEGACY_RUN_VALUES = ("OBSGameAudioSwitcherWatcher",)

_MAIN_MUTEX = None


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


APP_DIR = _app_dir()
CONFIG_PATH = APP_DIR / "config.json"
LOG_PATH = APP_DIR / "switcher.log"


def _resource_path(*parts: str) -> Path:
    """Find a bundled resource in both a frozen build and a source checkout."""
    base = Path(getattr(sys, "_MEIPASS", APP_DIR))
    candidate = base.joinpath(*parts)
    if candidate.exists():
        return candidate
    return APP_DIR.joinpath(*parts)


def log(message: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}"
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass
    try:
        if sys.stdout is not None:
            print(line)
    except Exception:
        pass


def _watcher_trace(message: str) -> None:
    """Lightweight startup trace for diagnosing logon-launch problems."""
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} pid={os.getpid()} {message}\n"
    bases = [os.environ.get("LOCALAPPDATA"), os.environ.get("TEMP"), str(APP_DIR)]
    for base in bases:
        if not base:
            continue
        try:
            path = Path(base) / "OBSGameAudioAutoSwitcher-watcher-startup.log"
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(line)
            return
        except Exception:
            continue


def truncate(text: str, limit: int = 60) -> str:
    text = text or ""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def default_config() -> dict:
    return {
        "obs_host": "127.0.0.1",
        "obs_port": 4455,
        "obs_password": "",
        "source_name": "",
        "auto_setup_source": "",
        "auto_switch": True,
        "poll_seconds": 1.0,
        "autostart_with_obs": False,
        "extra_game_exes": [],
        "extra_excluded_exes": [],
        "game_path_hints": list(DEFAULT_GAME_PATH_HINTS),
        "language": DEFAULT_LANGUAGE,
    }


def load_config() -> dict:
    cfg = default_config()
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update(data)
        except Exception as exc:
            log(tr("config.json 讀取失敗，使用預設值：{error}", error=exc))
    else:
        save_config(cfg)
    return cfg


def save_config(cfg: dict) -> None:
    try:
        CONFIG_PATH.write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except Exception as exc:
        log(tr("config.json 寫入失敗：{error}", error=exc))


def _obs_ws_config_path() -> Path:
    appdata = os.environ.get("APPDATA") or ""
    return Path(appdata) / "obs-studio" / "plugin_config" / "obs-websocket" / "config.json"


def read_obs_ws_config() -> dict:
    try:
        data = json.loads(_obs_ws_config_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _enable_obs_ws_server(port: int = 4455) -> dict:
    """Enable OBS's WebSocket server in its config file; keep existing password."""
    path = _obs_ws_config_path()
    data: dict = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception as exc:
            log(tr("OBS WebSocket 設定檔讀取失敗：{error}", error=exc))
    if not data:
        data = {
            "alerts_enabled": False,
            "auth_required": True,
            "first_load": False,
            "server_enabled": False,
            "server_password": secrets.token_urlsafe(18),
            "server_port": int(port),
        }
    if not data.get("server_password"):
        data["server_password"] = secrets.token_urlsafe(18)
    data.setdefault("server_port", int(port))
    data["server_enabled"] = True
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except Exception as exc:
        raise ObsError(tr("無法寫入 OBS WebSocket 設定：{error}", error=exc)) from exc
    log(tr("OBS WebSocket 已啟用（設定檔：{path}）", path=path))
    return data


# -- auto-start with OBS ----------------------------------------------------


def _launch_command(*extra_args: str) -> list[str]:
    """Command line that re-launches this tool (frozen exe or source)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *extra_args]
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    python = str(pythonw) if pythonw.exists() else str(exe)
    return [python, str(Path(__file__).resolve()), *extra_args]


def _set_run_entry(enabled: bool) -> None:
    """Create/remove the per-user Run entry that starts the OBS watcher."""
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled:
            command = subprocess.list2cmdline(_launch_command("--watch-obs"))
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, command)
        for legacy_value in LEGACY_RUN_VALUES:
            try:
                winreg.DeleteValue(key, legacy_value)
            except FileNotFoundError:
                pass
        if not enabled:
            try:
                winreg.DeleteValue(key, RUN_VALUE)
            except FileNotFoundError:
                pass


def _startup_folder() -> Path:
    appdata = os.environ.get("APPDATA") or ""
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _startup_files() -> list[Path]:
    folder = _startup_folder()
    return [
        folder / "OBSGameAudioAutoSwitcherWatcher.lnk",
        folder / "OBSGameAudioAutoSwitcherWatcher.cmd",
    ]


def _ps_quote(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def _write_startup_cmd() -> Path:
    folder = _startup_folder()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "OBSGameAudioAutoSwitcherWatcher.cmd"
    command = subprocess.list2cmdline(_launch_command("--watch-obs"))
    path.write_text("@echo off\r\nstart \"\" " + command + "\r\n", encoding="utf-8")
    return path


def _create_startup_entry() -> Path:
    folder = _startup_folder()
    folder.mkdir(parents=True, exist_ok=True)
    link = folder / "OBSGameAudioAutoSwitcherWatcher.lnk"
    cmd = _launch_command("--watch-obs")
    ps = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut({_ps_quote(str(link))}); "
        f"$sc.TargetPath = {_ps_quote(cmd[0])}; "
        f"$sc.Arguments = {_ps_quote(subprocess.list2cmdline(cmd[1:]))}; "
        f"$sc.WorkingDirectory = {_ps_quote(str(APP_DIR))}; "
        "$sc.WindowStyle = 7; $sc.Save();"
    )
    try:
        result = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                ps,
            ],
            capture_output=True,
            text=True,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode == 0 and link.exists():
            return link
        log(f"startup shortcut failed: rc={result.returncode} {result.stderr.strip()}")
    except Exception as exc:
        log(f"startup shortcut failed: {exc!r}")
    return _write_startup_cmd()


def _remove_startup_entry() -> None:
    for path in _startup_files():
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def _install_autostart() -> str:
    """Install a per-user logon entry. Returns 'run' or 'startup'."""
    run_error = None
    try:
        _set_run_entry(True)
        return "run"
    except Exception as exc:
        run_error = exc
        log(f"Run entry failed: {exc!r}")
    try:
        _create_startup_entry()
        return "startup"
    except Exception as exc:
        raise RuntimeError(f"Run entry: {run_error}; Startup folder: {exc}") from exc


def _remove_autostart(method: str | None) -> list[str]:
    """Remove the logon entries; returns errors for the mechanism actually used."""
    errors: list[str] = []
    if method == "run":
        try:
            _set_run_entry(False)
        except Exception as exc:
            errors.append(f"Run: {exc}")
    else:
        try:
            _set_run_entry(False)
        except Exception:
            pass
    if method == "startup":
        try:
            _remove_startup_entry()
        except Exception as exc:
            errors.append(f"Startup: {exc}")
    else:
        try:
            _remove_startup_entry()
        except Exception:
            pass
    return errors


def _spawn_watcher() -> None:
    subprocess.Popen(
        _launch_command("--watch-obs"),
        cwd=str(APP_DIR),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


_mutex_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_mutex_kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
_mutex_kernel32.CreateMutexW.restype = wt.HANDLE
_mutex_kernel32.CloseHandle.argtypes = [wt.HANDLE]
_mutex_kernel32.CloseHandle.restype = wt.BOOL


def _acquire_mutex(name: str):
    handle = _mutex_kernel32.CreateMutexW(None, False, name)
    if not handle:
        return None
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        _mutex_kernel32.CloseHandle(handle)
        return None
    return handle


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wt.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


_toolhelp = ctypes.WinDLL("kernel32", use_last_error=True)
_toolhelp.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
_toolhelp.CreateToolhelp32Snapshot.restype = wt.HANDLE
_toolhelp.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
_toolhelp.Process32FirstW.restype = wt.BOOL
_toolhelp.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
_toolhelp.Process32NextW.restype = wt.BOOL
_toolhelp.CloseHandle.argtypes = [wt.HANDLE]
_toolhelp.CloseHandle.restype = wt.BOOL


def _obs_process_running() -> bool:
    try:
        snap = _toolhelp.CreateToolhelp32Snapshot(0x00000002, 0)
        if not snap or snap == (1 << (8 * ctypes.sizeof(ctypes.c_void_p))) - 1:
            return False
        try:
            entry = _PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
            if not _toolhelp.Process32FirstW(snap, ctypes.byref(entry)):
                return False
            while True:
                if entry.szExeFile.lower() in ("obs64.exe", "obs32.exe"):
                    return True
                if not _toolhelp.Process32NextW(snap, ctypes.byref(entry)):
                    return False
        finally:
            _toolhelp.CloseHandle(snap)
    except Exception as exc:
        log(f"watcher process check failed: {exc!r}")
        return False


def _obs_process_paths() -> list[str]:
    """Return full executable paths of running OBS processes."""
    paths: list[str] = []
    try:
        snap = _toolhelp.CreateToolhelp32Snapshot(0x00000002, 0)
        if not snap or snap == (1 << (8 * ctypes.sizeof(ctypes.c_void_p))) - 1:
            return paths
        try:
            entry = _PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
            ok = _toolhelp.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                if entry.szExeFile.lower() in ("obs64.exe", "obs32.exe"):
                    try:
                        _exe, path = win_info._process_info(int(entry.th32ProcessID))
                        if path:
                            paths.append(path)
                    except Exception:
                        pass
                ok = _toolhelp.Process32NextW(snap, ctypes.byref(entry))
        finally:
            _toolhelp.CloseHandle(snap)
    except Exception as exc:
        log(f"listing OBS processes failed: {exc!r}")
    return paths


def _find_obs_exe() -> str | None:
    """Best-effort search for obs64.exe (running process, common paths, registry)."""
    for path in _obs_process_paths():
        try:
            if path and Path(path).is_file():
                return path
        except OSError:
            continue

    candidates: list[Path] = []
    env = os.environ
    if env.get("ProgramFiles"):
        candidates.append(Path(env["ProgramFiles"]) / "obs-studio" / "bin" / "64bit" / "obs64.exe")
        candidates.append(
            Path(env["ProgramFiles"]) / "Steam" / "steamapps" / "common"
            / "OBS Studio" / "bin" / "64bit" / "obs64.exe"
        )
    if env.get("ProgramFiles(x86)"):
        candidates.append(Path(env["ProgramFiles(x86)"]) / "obs-studio" / "bin" / "64bit" / "obs64.exe")
        candidates.append(
            Path(env["ProgramFiles(x86)"]) / "Steam" / "steamapps" / "common"
            / "OBS Studio" / "bin" / "64bit" / "obs64.exe"
        )
    if env.get("LOCALAPPDATA"):
        candidates.append(
            Path(env["LOCALAPPDATA"]) / "Programs" / "obs-studio" / "bin" / "64bit" / "obs64.exe"
        )
    which = shutil.which("obs64.exe")
    if which:
        candidates.append(Path(which))

    try:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                steam = Path(str(winreg.QueryValueEx(key, "SteamPath")[0]))
            candidates.append(
                steam / "steamapps" / "common" / "OBS Studio" / "bin" / "64bit" / "obs64.exe"
            )
            vdf = steam / "steamapps" / "libraryfolders.vdf"
            if vdf.exists():
                text = vdf.read_text(encoding="utf-8", errors="ignore")
                for match in re.finditer(r'"path"\s+"([^"]+)"', text):
                    lib = Path(match.group(1).replace("\\\\", "\\"))
                    candidates.append(
                        lib / "steamapps" / "common" / "OBS Studio" / "bin" / "64bit" / "obs64.exe"
                    )
        except Exception:
            pass

        uninstall_keys = (
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
            r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
        )
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for sub in uninstall_keys:
                try:
                    with winreg.OpenKey(hive, sub) as root_key:
                        index = 0
                        while True:
                            try:
                                sub_name = winreg.EnumKey(root_key, index)
                                index += 1
                            except OSError:
                                break
                            try:
                                with winreg.OpenKey(root_key, sub_name) as entry_key:
                                    try:
                                        display_name = str(
                                            winreg.QueryValueEx(entry_key, "DisplayName")[0]
                                        )
                                    except OSError:
                                        continue
                                    if "obs studio" not in display_name.lower():
                                        continue
                                    for value_name in ("DisplayIcon", "InstallLocation"):
                                        try:
                                            raw = str(winreg.QueryValueEx(entry_key, value_name)[0])
                                        except OSError:
                                            continue
                                        raw = raw.strip().strip('"').split(",")[0].strip().strip('"')
                                        p = Path(raw)
                                        if p.is_file() and p.suffix.lower() == ".exe":
                                            candidates.append(p)
                                        elif p.is_dir():
                                            candidates.append(p / "bin" / "64bit" / "obs64.exe")
                                            candidates.append(p / "obs64.exe")
                            except OSError:
                                pass
                except OSError:
                    pass
    except Exception:
        pass

    for candidate in candidates:
        try:
            if candidate.is_file():
                return str(candidate)
        except OSError:
            continue
    return None


def _request_close_obs() -> bool:
    """Post WM_CLOSE to OBS's visible windows."""
    try:
        u = ctypes.windll.user32
        u.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        u.PostMessageW.restype = wt.BOOL
        posted = False
        for info in win_info.iter_windows():
            try:
                if info.exe_lower in ("obs64.exe", "obs32.exe") and info.hwnd:
                    if u.PostMessageW(info.hwnd, 0x0010, 0, 0):
                        posted = True
            except Exception:
                continue
        return posted
    except Exception as exc:
        log(f"request OBS close failed: {exc!r}")
        return False


def _focus_existing_window() -> None:
    try:
        u = ctypes.windll.user32
        u.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
        u.FindWindowW.restype = wt.HWND
        u.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
        u.SetForegroundWindow.argtypes = [wt.HWND]
        hwnd = u.FindWindowW(None, APP_TITLE)
        if hwnd:
            u.ShowWindow(hwnd, 9)  # SW_RESTORE
            u.SetForegroundWindow(hwnd)
    except Exception:
        pass


def run_watcher() -> int:
    """Background process: launch the tool whenever OBS starts."""
    _watcher_trace(f"entered watcher; argv={sys.argv!r}; cwd={os.getcwd()!r}")
    log("watcher: process entered")
    mutex = _acquire_mutex("Local\\OBSGameAudioAutoSwitcher.Watcher")
    if mutex is None:
        _watcher_trace("mutex unavailable (another watcher is already running); exiting")
        log("watcher: another instance already running; exiting")
        return 0
    _watcher_trace("mutex acquired")
    log("watcher: started")
    obs_was_running = False
    first_loop = True
    while True:
        try:
            cfg = load_config()
        except Exception as exc:
            _watcher_trace(f"load_config failed: {exc!r}")
            cfg = {}
        if not bool(cfg.get("autostart_with_obs")):
            _watcher_trace("autostart setting is off; exiting")
            log("watcher: stopped (setting off)")
            return 0
        running = _obs_process_running()
        if first_loop:
            first_loop = False
            _watcher_trace(
                f"first check: autostart=True; obs_running={running}"
            )
        if running and not obs_was_running:
            log("watcher: OBS started -> launching tool")
            try:
                subprocess.Popen(
                    _launch_command(),
                    cwd=str(APP_DIR),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except Exception as exc:
                log(f"watcher: launch failed: {exc!r}")
        elif not running and obs_was_running:
            log("watcher: OBS closed")
        obs_was_running = running
        time.sleep(2.0)


# -- visual theme & custom controls ----------------------------------------

UI_BG = "#F4F7FC"
UI_CARD = "#FFFFFF"
UI_CARD_BORDER = "#E4EBF5"
UI_TEXT = "#0F172A"
UI_MUTED = "#64748B"
UI_SECONDARY = "#334155"
UI_ACCENT = "#2563EB"
UI_ACCENT_DARK = "#1D4ED8"
UI_SUCCESS = "#059669"
UI_SUCCESS_BG = "#ECFDF5"
UI_SUCCESS_BORDER = "#A7F3D0"
UI_FIELD_BG = "#F8FAFC"
UI_FIELD_BORDER = "#CBD5E1"


def _rounded_polygon(canvas: tk.Canvas, x1, y1, x2, y2, radius, **kwargs):
    """Draw a smooth rounded rectangle on a Tk canvas."""
    radius = max(1, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    points = [
        x1 + radius, y1, x1 + radius, y1,
        x2 - radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
        x2, y1 + radius, x2, y2 - radius, x2, y2 - radius, x2, y2,
        x2 - radius, y2, x2 - radius, y2, x1 + radius, y2,
        x1 + radius, y2, x1, y2, x1, y2 - radius,
        x1, y2 - radius, x1, y1 + radius, x1, y1 + radius, x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, splinesteps=24, **kwargs)


class PillButton(tk.Canvas):
    """Rounded clickable button with a flat modern look."""

    def __init__(
        self, parent, text, command, width, height, fill, hover_fill, text_color,
        font, bg, outline=None,
    ):
        super().__init__(
            parent, width=width, height=height, bg=bg, highlightthickness=0,
            bd=0, cursor="hand2",
        )
        self.text = text
        self._command = command
        self._cw = width
        self._ch = height
        self._fill = fill
        self._hover_fill = hover_fill
        self._text_color = text_color
        self._font = font
        self._outline = outline or fill
        self._hovering = False
        self._draw()
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)

    def _draw(self):
        self.delete("all")
        _rounded_polygon(
            self, 1, 1, self._cw - 1, self._ch - 1, 12,
            fill=self._hover_fill if self._hovering else self._fill,
            outline=self._outline, width=1,
        )
        self.create_text(
            self._cw / 2, self._ch / 2, text=self.text, font=self._font,
            fill=self._text_color,
        )

    def _enter(self, _event=None):
        self._hovering = True
        self._draw()

    def _leave(self, _event=None):
        self._hovering = False
        self._draw()

    def _click(self, _event=None):
        if self._command is not None:
            self._command()

    def cget(self, key):
        if key == "text":
            return self.text
        return super().cget(key)


class ToggleSwitch(tk.Canvas):
    """Small pill switch bound to a tk.BooleanVar."""

    def __init__(self, parent, variable: tk.BooleanVar, command, bg):
        super().__init__(
            parent, width=42, height=24, bg=bg, highlightthickness=0, bd=0,
            cursor="hand2",
        )
        self._var = variable
        self._command = command
        self._bg = bg
        variable.trace_add("write", lambda *_: self._draw())
        self.bind("<Button-1>", self._click)
        self._draw()

    def _draw(self):
        self.delete("all")
        on = bool(self._var.get())
        _rounded_polygon(
            self, 0, 0, 42, 24, 12,
            fill=UI_ACCENT if on else "#CBD5E1", outline=UI_ACCENT if on else "#CBD5E1",
        )
        knob_x = 21 if on else 3
        self.create_oval(
            knob_x, 3, knob_x + 18, 21, fill="#FFFFFF", outline="#FFFFFF",
        )

    def _click(self, _event=None):
        self._var.set(not bool(self._var.get()))
        if self._command is not None:
            self._command()


class Dropdown(tk.Canvas):
    """Rounded read-only dropdown that behaves like a compact combobox."""

    def __init__(
        self, parent, variable: tk.StringVar, values, command, width, height,
        font, bg, radius=10,
    ):
        super().__init__(
            parent, width=width, height=height, bg=bg, highlightthickness=0,
            bd=0, cursor="hand2",
        )
        self._var = variable
        self.values = tuple(values)
        self._command = command
        self._cw = width
        self._ch = height
        self._font = font
        self._bg = bg
        self._radius = radius
        self._hovering = False
        variable.trace_add("write", lambda *_: self._draw())
        self.bind("<Button-1>", self._open)
        self.bind("<Return>", self._open)
        self.bind("<space>", self._open)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self._draw()

    def _fit_text(self, value: str, font_obj) -> str:
        available = self._cw - 26 - 30
        if font_obj.measure(value) <= available:
            return value
        while value and font_obj.measure(value + "…") > available:
            value = value[:-1]
        return value + "…"

    def _draw(self):
        self.delete("all")
        _rounded_polygon(
            self, 1, 1, self._cw - 1, self._ch - 1, self._radius,
            fill=UI_FIELD_BG, outline=UI_ACCENT if self._hovering else UI_FIELD_BORDER,
            width=1,
        )
        font_obj = tkfont.Font(font=self._font)
        text = self._fit_text(self._var.get(), font_obj)
        self.create_text(
            14, self._ch / 2, text=text, anchor="w", font=self._font, fill=UI_TEXT,
        )
        cx = self._cw - 19
        cy = self._ch / 2
        self.create_line(
            cx - 5, cy - 2, cx, cy + 3, cx + 5, cy - 2,
            fill=UI_MUTED, width=1.6, capstyle="round", joinstyle="round",
        )

    def _enter(self, _event=None):
        self._hovering = True
        self._draw()

    def _leave(self, _event=None):
        self._hovering = False
        self._draw()

    def set_values(self, values) -> None:
        values = tuple(values)
        if values == self.values:
            return
        self.values = values
        self._draw()

    def _choose(self, value: str) -> None:
        self._var.set(value)
        if self._command is not None:
            self._command()

    def _open(self, _event=None):
        if not self.values:
            return
        menu = tk.Menu(
            self, tearoff=0, font=self._font, bg=UI_CARD, fg=UI_TEXT,
            activebackground="#DBEAFE", activeforeground=UI_ACCENT_DARK,
            bd=0, relief="flat",
        )
        for value in self.values:
            menu.add_command(label=value, command=lambda v=value: self._choose(v))
        try:
            menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self._ch)
        finally:
            menu.grab_release()


class PillLabel(tk.Canvas):
    """Auto-sized rounded label used for the connection status."""

    def __init__(self, parent, variable: tk.StringVar, font, bg, fill, fg, outline):
        super().__init__(
            parent, width=100, height=26, bg=bg, highlightthickness=0, bd=0,
        )
        self._var = variable
        self._font = font
        self._bg = bg
        self._fill = fill
        self._fg = fg
        self._outline = outline
        self._measure_font = tkfont.Font(font=font)
        variable.trace_add("write", lambda *_: self._draw())
        self._draw()

    def set_colors(self, fill, fg, outline=None):
        self._fill = fill
        self._fg = fg
        self._outline = outline or fill
        self._draw()

    def _draw(self):
        text = self._var.get()
        width = max(56, int(self._measure_font.measure(text)) + 22)
        self.configure(width=width, height=26)
        self.delete("all")
        _rounded_polygon(
            self, 1, 1, width - 1, 25, 12, fill=self._fill,
            outline=self._outline, width=1,
        )
        self.create_text(
            width / 2, 13, text=text, font=self._font, fill=self._fg,
        )


class RoundedCard(tk.Canvas):
    """White rounded panel that tightly wraps a body frame and tracks its height."""

    def __init__(
        self, parent, width=756, radius=16, padx=24, pady=16,
        fill=UI_CARD, outline=UI_CARD_BORDER, bg=UI_BG,
    ):
        super().__init__(
            parent, width=width, height=60, bg=bg, highlightthickness=0, bd=0,
        )
        self._cw = width
        self._radius = radius
        self._padx = padx
        self._pady = pady
        self._fill = fill
        self._outline = outline
        self._height = 60
        self.body = tk.Frame(self, bg=fill)
        self.create_window(
            padx, pady, anchor="nw", window=self.body, width=width - 2 * padx,
        )
        self.body.bind("<Configure>", self._on_body_configure)
        self._draw()

    def _on_body_configure(self, event=None):
        if event is not None and event.height > 1:
            body_h = max(event.height, self.body.winfo_reqheight())
        else:
            body_h = self.body.winfo_reqheight()
        total = int(body_h + 2 * self._pady)
        if total != self._height:
            self._height = total
            self.configure(height=total)
            self._draw()

    def _draw(self):
        self.delete("cardbg")
        _rounded_polygon(
            self, 1, 1, self._cw - 1, self._height - 1, self._radius,
            fill=self._fill, outline=self._outline, width=1, tags=("cardbg",),
        )
        self.tag_lower("cardbg")


# -- application ------------------------------------------------------------

_DPI_READY = False


def _enable_dpi_awareness() -> None:
    """Ask Windows for crisp, correctly scaled text on high-DPI displays."""
    global _DPI_READY
    if _DPI_READY or sys.platform != "win32":
        return
    _DPI_READY = True
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # system DPI aware
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


class App:
    def __init__(self) -> None:
        _enable_dpi_awareness()
        self.cfg = load_config()
        set_language(self.cfg.get("language", DEFAULT_LANGUAGE))
        self.client: ObsClient | None = None
        self.source_name: str | None = None
        self.current_window = ""
        self.connected = False
        self.last_error = ""
        self.fg: WinInfo | None = None
        self.next_connect_at = 0.0
        self.next_auto_at = 0.0
        self._connect_epoch = 0
        self._connecting = False
        self._connect_results: queue.Queue = queue.Queue()
        self.last_message = ""
        self.combo_map: dict[str, WinInfo] = {}
        self._source_items: list[WinInfo] = []
        self._seen_game_exes: set[str] = set()
        self._last_source_refresh = 0.0
        self._follows_current = True
        self._setting_up = False

        self.root = tk.Tk()
        self.ui_family = self._pick_ui_family()
        self.font = (self.ui_family, 10)
        self.font_bold = (self.ui_family, 10, "bold")
        self.font_status = (self.ui_family, 11, "bold")
        self.font_title = (self.ui_family, 15, "bold")
        self.font_card_label = (self.ui_family, 9, "bold")
        self.font_exe = (self.ui_family, 17, "bold")
        self.font_exe_title = (self.ui_family, 12)
        self.font_small = (self.ui_family, 9)
        self.font_small_bold = (self.ui_family, 9, "bold")
        self.font_button = (self.ui_family, 10, "bold")
        self.font_toggle = (self.ui_family, 9, "bold")
        self.font_tip_title = (self.ui_family, 9, "bold")
        self.font_tip = (self.ui_family, 9)
        self.wrap = 700
        self.root.title(APP_TITLE)
        self.root.configure(bg=UI_BG)
        self._apply_window_icon()
        self._build_ui()
        self._fit_window()
        self._ensure_autostart()
        self.root.after(250, self._tick)

    # -- UI ----------------------------------------------------------------
    def _apply_window_icon(self) -> None:
        icon = _resource_path("assets", "app-icon.ico")
        if not icon.exists():
            return
        try:
            # ``default`` also gives the same icon to dialogs created later.
            self.root.iconbitmap(str(icon))
            self.root.iconbitmap(default=str(icon))
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                    "OBSGameAudioAutoSwitcher"
                )
            except Exception:
                pass
        except Exception as exc:
            log(f"window icon load failed: {exc!r}")

    def _pick_ui_family(self) -> str:
        """Pick a CJK-capable UI font.

        Tk's default font on Windows is Segoe UI, which has no CJK glyphs;
        Tk's fallback renders Chinese garbled/overlapping, so use an explicit
        Traditional Chinese UI font instead.
        """
        try:
            available = set(tkfont.families(self.root))
        except Exception:
            available = set()
        for name in (
            "Microsoft JhengHei UI",
            "Microsoft YaHei UI",
            "Microsoft JhengHei",
            "PMingLiU",
            "SimSun",
            "Segoe UI",
        ):
            if name in available:
                return name
        return "Segoe UI"

    def _build_ui(self) -> None:
        try:
            self.root.option_add("*Font", self.font)
        except Exception:
            pass
        # Keep the ttk widgets used by dialogs consistent with the UI font.
        style = ttk.Style(self.root)
        for style_name in ("TButton", "TLabel"):
            try:
                style.configure(style_name, font=self.font)
            except Exception:
                pass

        self.status_var = tk.StringVar(value=tr("● 正在連線…"))
        self.status_detail_var = tk.StringVar(value=tr("等待 OBS 啟動…"))
        self.current_var = tk.StringVar(value=tr("（未設定）"))
        self.current_exe_var = tk.StringVar(value=tr("（未設定）"))
        self.current_title_var = tk.StringVar(value="")
        self.fg_var = tk.StringVar(value="—")
        self.game_var = tk.StringVar(value=tr("無"))
        self.msg_var = tk.StringVar(value="")
        self.source_pick_var = tk.StringVar(value=tr("（未偵測到可切換的程式）"))

        outer = tk.Frame(self.root, bg=UI_BG)
        outer.pack(fill="both", expand=True, padx=24, pady=(18, 16))

        # -- header --------------------------------------------------------
        header = tk.Frame(outer, bg=UI_BG)
        header.pack(fill="x")
        logo = tk.Canvas(
            header, width=40, height=40, bg=UI_BG, highlightthickness=0, bd=0,
        )
        _rounded_polygon(logo, 0, 0, 39, 39, 11, fill=UI_ACCENT, outline=UI_ACCENT)
        for bx, top, bh in [(9, 12, 15), (16, 7, 24), (24, 10, 18), (31, 15, 9)]:
            _rounded_polygon(
                logo, bx, top, bx + 4, top + bh, 2,
                fill="#FFFFFF", outline="#FFFFFF",
            )
        logo.pack(side="left", anchor="n")

        heading = tk.Frame(header, bg=UI_BG)
        heading.pack(side="left", anchor="n", padx=(14, 0))
        tk.Label(
            heading, text=APP_TITLE, bg=UI_BG, fg=UI_TEXT,
            font=self.font_title, anchor="w",
        ).pack(anchor="w")
        status_row = tk.Frame(heading, bg=UI_BG)
        status_row.pack(anchor="w", pady=(3, 0))
        self.status_pill = PillLabel(
            status_row, self.status_var, self.font_small_bold, UI_BG,
            "#F1F5F9", "#475569", "#E2E8F0",
        )
        self.status_pill.pack(side="left")
        self.status_detail_label = tk.Label(
            status_row, textvariable=self.status_detail_var, bg=UI_BG,
            fg=UI_MUTED, font=self.font_small, anchor="w", justify="left",
            wraplength=360,
        )
        self.status_detail_label.pack(side="left", padx=(10, 0))

        self.setup_button = PillButton(
            header, text=tr("一鍵設定"), command=self._quick_setup, width=124,
            height=40, fill=UI_ACCENT, hover_fill=UI_ACCENT_DARK,
            text_color="#FFFFFF", font=self.font_button, bg=UI_BG,
        )
        self.setup_button.pack(side="right", anchor="n")

        self.language_var = tk.StringVar(value=LANGUAGE_NAMES[get_language()])
        language_group = tk.Frame(header, bg=UI_BG)
        language_group.pack(side="right", anchor="n", padx=(12, 10))
        self.language_icon = tk.Canvas(
            language_group, width=20, height=20, bg=UI_BG,
            highlightthickness=0, bd=0,
        )
        self.language_icon.pack(side="left", padx=(0, 6))
        self.language_icon.create_oval(
            2, 2, 18, 18, outline=UI_MUTED, width=1.4,
        )
        self.language_icon.create_oval(
            7, 2, 13, 18, outline=UI_MUTED, width=1.2,
        )
        self.language_icon.create_line(
            2, 10, 18, 10, fill=UI_MUTED, width=1.2,
        )
        self.language_icon.create_line(
            4, 5, 16, 5, fill=UI_MUTED, width=1.0,
        )
        self.language_icon.create_line(
            4, 15, 16, 15, fill=UI_MUTED, width=1.0,
        )
        self.language_combo = Dropdown(
            language_group, variable=self.language_var,
            values=tuple(LANGUAGE_NAMES[code] for code in LANGUAGE_ORDER),
            command=self._on_language_selected, width=106, height=32,
            font=self.font_small, bg=UI_BG, radius=8,
        )
        self.language_combo.pack(side="left")
        self.language_button = self.language_combo

        # -- current capture card -----------------------------------------
        self.current_card = RoundedCard(
            outer, width=712, radius=15, padx=20, pady=12,
        )
        self.current_card.pack(fill="x", pady=(10, 0))
        cbody = self.current_card.body
        tk.Label(
            cbody, text=tr("目前擷取"), bg=UI_CARD, fg=UI_MUTED,
            font=self.font_card_label, anchor="w",
        ).pack(anchor="w")
        capture_row = tk.Frame(cbody, bg=UI_CARD)
        capture_row.pack(fill="x", anchor="w", pady=(2, 0))
        self.current_exe_label = tk.Label(
            capture_row, textvariable=self.current_exe_var, bg=UI_CARD,
            fg=UI_TEXT, font=self.font_exe, anchor="w", justify="left",
        )
        self.current_exe_label.pack(side="left", anchor="w")
        self.current_title_label = tk.Label(
            capture_row, textvariable=self.current_title_var, bg=UI_CARD,
            fg=UI_SECONDARY, font=self.font_exe_title, anchor="w",
            justify="left", wraplength=360,
        )
        self.current_title_label.pack(side="left", anchor="w", padx=(10, 0))

        info_row = tk.Frame(cbody, bg=UI_CARD)
        info_row.pack(fill="x", pady=(9, 0))
        left_info = tk.Frame(info_row, bg=UI_CARD)
        left_info.pack(side="left", fill="x", expand=True)
        tk.Label(
            left_info, text=tr("前景"), bg=UI_CARD, fg=UI_MUTED,
            font=self.font_small_bold, anchor="w",
        ).pack(anchor="w")
        tk.Label(
            left_info, textvariable=self.fg_var, bg=UI_CARD, fg=UI_SECONDARY,
            font=self.font_small, anchor="w", justify="left", wraplength=290,
        ).pack(anchor="w", pady=(1, 0))
        tk.Frame(info_row, bg=UI_CARD_BORDER, width=1, height=34).pack(
            side="left", fill="y", padx=20,
        )
        right_info = tk.Frame(info_row, bg=UI_CARD)
        right_info.pack(side="left", fill="x", expand=True)
        tk.Label(
            right_info, text=tr("偵測到遊戲"), bg=UI_CARD, fg=UI_MUTED,
            font=self.font_small_bold, anchor="w",
        ).pack(anchor="w")
        tk.Label(
            right_info, textvariable=self.game_var, bg=UI_CARD, fg=UI_SECONDARY,
            font=self.font_small, anchor="w", justify="left", wraplength=290,
        ).pack(anchor="w", pady=(1, 0))

        # -- controls card -------------------------------------------------
        self.controls_card = RoundedCard(
            outer, width=712, radius=15, padx=20, pady=12,
        )
        self.controls_card.pack(fill="x", pady=(10, 0))
        cbody = self.controls_card.body
        tk.Label(
            cbody, text=tr("切換來源"), bg=UI_CARD, fg=UI_MUTED,
            font=self.font_card_label, anchor="w",
        ).pack(anchor="w")

        # Read-only dropdown; every detected game window (including background
        # and minimized ones) is listed so two open games can be swapped.
        source_row = tk.Frame(cbody, bg=UI_CARD)
        source_row.pack(fill="x", pady=(4, 0))
        self.source_combo = Dropdown(
            source_row, variable=self.source_pick_var, values=(),
            command=self._on_combo_selected, width=516, height=36,
            font=self.font_small, bg=UI_CARD,
        )
        self.source_combo.pack(side="left")
        self.switch_button = PillButton(
            source_row, text=tr("立即切換"), command=self._manual_switch,
            width=144, height=36, fill="#EBF3FF", hover_fill="#DBEAFE",
            text_color=UI_ACCENT_DARK, font=self.font_button, bg=UI_CARD,
            outline="#BFD8FE",
        )
        self.switch_button.pack(side="left", padx=(12, 0))

        toggle_row = tk.Frame(cbody, bg=UI_CARD)
        toggle_row.pack(fill="x", pady=(8, 0))
        self.auto_var = tk.BooleanVar(value=bool(self.cfg.get("auto_switch", True)))
        auto_group = tk.Frame(toggle_row, bg=UI_CARD)
        auto_group.pack(side="left")
        self.auto_switch = ToggleSwitch(
            auto_group, self.auto_var, self._toggle_auto, UI_CARD,
        )
        self.auto_switch.pack(side="left", anchor="n")
        auto_text = tk.Frame(auto_group, bg=UI_CARD)
        auto_text.pack(side="left", padx=(10, 0))
        tk.Label(
            auto_text, text=tr("自動切換"), bg=UI_CARD, fg=UI_TEXT,
            font=self.font_toggle, anchor="w",
        ).pack(anchor="w")
        tk.Label(
            auto_text, text=tr("偵測到遊戲時自動切換"), bg=UI_CARD, fg=UI_MUTED,
            font=self.font_small, anchor="w",
        ).pack(anchor="w")

        self.lock_var = tk.BooleanVar(value=False)
        lock_group = tk.Frame(toggle_row, bg=UI_CARD)
        lock_group.pack(side="left", padx=(108, 0))
        self.lock_switch = ToggleSwitch(
            lock_group, self.lock_var, self._on_lock_toggle, UI_CARD,
        )
        self.lock_switch.pack(side="left", anchor="n")
        lock_text = tk.Frame(lock_group, bg=UI_CARD)
        lock_text.pack(side="left", padx=(10, 0))
        tk.Label(
            lock_text, text=tr("鎖定目前擷取"), bg=UI_CARD, fg=UI_TEXT,
            font=self.font_toggle, anchor="w",
        ).pack(anchor="w")
        tk.Label(
            lock_text, text=tr("暫停自動切換"), bg=UI_CARD, fg=UI_MUTED,
            font=self.font_small, anchor="w",
        ).pack(anchor="w")

        autostart_row = tk.Frame(cbody, bg=UI_CARD)
        autostart_row.pack(fill="x", pady=(7, 0))
        tk.Label(
            autostart_row, text=tr("OBS 啟動時"), bg=UI_CARD, fg=UI_MUTED,
            font=self.font_small_bold, anchor="w",
        ).pack(side="left")
        self.autostart_var = tk.StringVar(
            value=tr(AUTOSTART_ON) if self.cfg.get("autostart_with_obs") else tr(AUTOSTART_OFF)
        )
        self.autostart_combo = Dropdown(
            autostart_row, variable=self.autostart_var,
            values=[tr(AUTOSTART_OFF), tr(AUTOSTART_ON)], command=self._on_autostart_changed,
            width=176, height=28, font=self.font_small, bg=UI_CARD, radius=8,
        )
        self.autostart_combo.pack(side="left", padx=(12, 0))

        # -- transient message and first-use tip ---------------------------
        self.msg_label = tk.Label(
            outer, textvariable=self.msg_var, bg=UI_BG, fg=UI_ACCENT,
            font=self.font_small_bold, anchor="w", justify="left", wraplength=712,
        )
        self.msg_label.pack(fill="x", pady=(8, 0))

        tip_card = RoundedCard(
            outer, width=712, radius=13, padx=16, pady=7,
            fill="#FFF7DD", outline="#F4D58B", bg=UI_BG,
        )
        tip_card.pack(fill="x", pady=(8, 0))
        tip_body = tip_card.body
        tk.Label(
            tip_body, text=tr("提示"), bg="#F7C758", fg="#5C3D00",
            font=self.font_small_bold, padx=8, pady=1,
        ).pack(side="left", anchor="w")
        tip_col = tk.Frame(tip_body, bg="#FFF7DD")
        tip_col.pack(side="left", fill="x", expand=True, padx=(10, 0))
        tk.Label(
            tip_col, text=tr("第一次使用請按右上角「一鍵設定」"), bg="#FFF7DD",
            fg="#694105", font=self.font_tip_title, anchor="w",
        ).pack(anchor="w")
        tk.Label(
            tip_col,
            text=tr("自動啟用 WebSocket、建立 Game Audio 來源，並靜音所有 Desktop Audio。"),
            bg="#FFF7DD", fg="#7B5311", font=self.font_tip, anchor="w",
            justify="left", wraplength=570,
        ).pack(anchor="w")

    def _on_language_selected(self, event=None) -> None:
        if self._setting_up:
            self.language_var.set(LANGUAGE_NAMES[get_language()])
            return
        selected = self.language_var.get()
        code = next(
            (item for item, name in LANGUAGE_NAMES.items() if name == selected),
            None,
        )
        if code is None or code == get_language():
            return
        locked = bool(self.lock_var.get())
        follows_current = self._follows_current
        shown = self.source_pick_var.get()
        self.cfg["language"] = code
        save_config(self.cfg)
        set_language(code)
        self.last_error = ""
        self.last_message = tr(
            "語言已切換為 {language}。", language=LANGUAGE_NAMES[code]
        )
        self.next_connect_at = 0.0
        self._rebuild_ui(
            locked=locked, follows_current=follows_current, shown=shown
        )

    def _rebuild_ui(
        self,
        *,
        locked: bool = False,
        follows_current: bool = True,
        shown: str = "",
    ) -> None:
        """Rebuild all widgets after a language change without restarting."""
        for child in list(self.root.winfo_children()):
            child.destroy()
        self._build_ui()
        self.lock_var.set(locked)
        self._last_source_refresh = 0.0
        self._refresh_sources(time.time())
        if not follows_current and shown in self.combo_map:
            self.source_pick_var.set(shown)
            self._follows_current = False
        else:
            self._follows_current = True
        self._fit_window()
        self._update_labels()

    def _fit_window(self) -> None:
        self.root.update_idletasks()
        width = max(760, self.root.winfo_reqwidth())
        height = self.root.winfo_reqheight()
        self._win_width = width
        self._win_height = height
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(width, height)
        self.root.resizable(False, False)

    def _ensure_height(self) -> None:
        """Grow the window if a longer status/message wraps to extra lines."""
        try:
            self.root.update_idletasks()
            needed = self.root.winfo_reqheight()
            if needed > self._win_height:
                self._win_height = needed
                self.root.geometry(f"{self._win_width}x{needed}")
                self.root.minsize(self._win_width, needed)
        except Exception:
            pass

    def _toggle_auto(self) -> None:
        self.cfg["auto_switch"] = bool(self.auto_var.get())
        save_config(self.cfg)

    def _ensure_autostart(self) -> None:
        if not bool(self.cfg.get("autostart_with_obs")):
            return
        try:
            method = _install_autostart()
            if self.cfg.get("autostart_method") != method:
                self.cfg["autostart_method"] = method
                save_config(self.cfg)
            _spawn_watcher()
        except Exception as exc:
            log(f"autostart setup failed: {exc!r}")
            self.last_message = tr(
                "自動啟動安裝失敗（權限不足）；請改用檔案總管直接開啟本工具再設定一次。"
            )

    def _on_autostart_changed(self, event=None) -> None:
        enabled = self.autostart_var.get() == AUTOSTART_ON
        if enabled:
            try:
                method = _install_autostart()
            except Exception as exc:
                log(f"autostart enable failed: {exc!r}")
                self.last_message = tr(
                    "設定自動啟動失敗（系統拒絕寫入）。請關閉工具，"
                    "改用檔案總管直接雙擊 exe 再試一次。"
                )
                self.autostart_var.set(
                    AUTOSTART_ON if self.cfg.get("autostart_with_obs") else AUTOSTART_OFF
                )
                self._update_labels()
                return
            self.cfg["autostart_with_obs"] = True
            self.cfg["autostart_method"] = method
            save_config(self.cfg)
            try:
                _spawn_watcher()
            except Exception as exc:
                log(f"watcher spawn failed: {exc!r}")
            self.last_message = tr("已設定：開啟 OBS 時自動啟動此工具（背景監視中）。")
            log(f"autostart_with_obs=True method={method}")
        else:
            method = self.cfg.get("autostart_method")
            errors = _remove_autostart(method or None)
            self.cfg["autostart_with_obs"] = False
            self.cfg.pop("autostart_method", None)
            save_config(self.cfg)
            if errors:
                self.last_message = tr(
                    "已停用自動啟動（但未能移除啟動項目：{error}）",
                    error=truncate(errors[0], 80),
                )
                log(f"autostart remove errors: {errors!r}")
            else:
                self.last_message = tr("已停用：開啟 OBS 時自動啟動。")
            log("autostart_with_obs=False")
        self._update_labels()

    def _on_lock_toggle(self) -> None:
        locked = bool(self.lock_var.get())
        if locked:
            self.last_message = tr(
                "已鎖定目前擷取：自動切換暫停；"
                "手動用「切換來源」揀選後按「立即切換」仍然可以。"
            )
        else:
            self.last_message = tr("已解除鎖定，自動切換恢復運作。")
        log(f"lock {'on' if locked else 'off'}")
        self._update_labels()

    def _on_combo_selected(self, event=None) -> None:
        label = self.source_pick_var.get()
        info = self.combo_map.get(label)
        if info is None:
            self._follows_current = True
            self._update_labels()
            return
        same = self._window_string(info) == self.current_window
        self._follows_current = same
        if same:
            self.last_message = tr("所選的就是目前擷取：{exe}", exe=info.exe)
        else:
            self.last_message = tr(
                "已選擇 {exe} — {title}；按「立即切換」套用。",
                exe=info.exe,
                title=truncate(info.title, 60),
            )
        self._update_labels()

    # -- one-click setup ---------------------------------------------------

    def _setup_status(self, text: str) -> None:
        self.last_message = text
        try:
            self._update_labels()
            self.root.update()
        except Exception:
            pass

    def _obs_connection_params(self) -> tuple[str, int, str]:
        cfg = self.cfg
        ws_cfg = read_obs_ws_config()
        password = str(cfg.get("obs_password") or "") or str(ws_cfg.get("server_password") or "")
        host = str(cfg.get("obs_host") or "127.0.0.1")
        try:
            port = int(cfg.get("obs_port") or 4455)
        except (TypeError, ValueError):
            port = 4455
        return host, port, password

    def _open_obs_client(self, timeout: float = 2.0) -> ObsClient:
        host, port, password = self._obs_connection_params()
        client = ObsClient(host, port, password, timeout=timeout)
        client.connect()
        return client

    def _obs_port(self) -> int:
        try:
            return int(self.cfg.get("obs_port") or 4455)
        except (TypeError, ValueError):
            return 4455

    def _get_obs_exe_for_setup(self) -> str | None:
        exe = _find_obs_exe()
        if exe:
            return exe
        try:
            path = filedialog.askopenfilename(
                parent=self.root,
                title=tr("請選擇 OBS 的 obs64.exe"),
                filetypes=[
                    ("OBS Studio", "obs64.exe"),
                    (tr("執行檔"), "*.exe"),
                    (tr("所有檔案"), "*.*"),
                ],
            )
        except Exception:
            path = ""
        return str(path) if path else None

    def _launch_obs_for_setup(self, exe_path: str) -> None:
        try:
            subprocess.Popen([exe_path], cwd=str(Path(exe_path).resolve().parent))
        except Exception as exc:
            raise ObsError(tr("無法啟動 OBS：{error}", error=exc)) from exc

    def _wait_for_obs_exit(self, timeout: float) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not _obs_process_running():
                return True
            try:
                self.root.update()
            except Exception:
                pass
            time.sleep(0.25)
        return not _obs_process_running()

    def _wait_for_obs_client(self, timeout: float) -> ObsClient | None:
        deadline = time.time() + timeout
        last_error: ObsError | None = None
        while time.time() < deadline:
            client: ObsClient | None = None
            try:
                client = self._open_obs_client(timeout=1.5)
                # A completed WebSocket handshake is not enough: while OBS is
                # still loading, requests such as GetSceneList are answered
                # with status 207 ("OBS is not ready"). Keep retrying until
                # the first real request succeeds.
                client.call("GetSceneList")
                return client
            except ObsError as exc:
                last_error = exc
                if client is not None:
                    try:
                        client.close()
                    except Exception:
                        pass
            try:
                self.root.update()
            except Exception:
                pass
            time.sleep(0.4)
        if last_error is not None:
            log(f"waiting for OBS WebSocket timed out: {last_error}")
        return None

    def _prepare_obs_client_for_setup(self) -> ObsClient | None:
        stale_client = self.client
        if stale_client is not None and stale_client.is_open():
            try:
                stale_client.call("GetSceneList")
                return stale_client
            except ObsError as exc:
                log(f"quick setup: existing connection is stale: {exc}")
                try:
                    stale_client.close()
                except Exception:
                    pass
        if self.client is not None:
            try:
                self.client.close()
            except Exception:
                pass
            self.client = None
        self.connected = False

        client: ObsClient | None = None
        try:
            client = self._open_obs_client(timeout=2.0)
            client.call("GetSceneList")
            return client
        except ObsError as exc:
            log(f"quick setup: initial connect failed: {exc}")
            if client is not None:
                client.close()

        obs_running = _obs_process_running()
        ws_cfg = read_obs_ws_config()
        server_enabled = bool(ws_cfg.get("server_enabled"))

        if obs_running:
            if server_enabled:
                # OBS may have just been launched (or still be starting). Give
                # it a short chance to become ready instead of failing at once.
                client = self._wait_for_obs_client(10.0)
                if client is not None:
                    return client
                raise ObsError(
                    tr(
                        "OBS 正在執行，但無法連線到 WebSocket 伺服器。"
                        "請確認 OBS 已完全啟動，且「WebSocket 伺服器設定」已啟用、密碼正確。"
                    )
                )
            if not messagebox.askyesno(
                tr("需要重新啟動 OBS"),
                tr(
                    "需要重新啟動 OBS 才能啟用 WebSocket 伺服器。\n"
                    "若正在錄影或直播，請先停止。\n\n"
                    "要立即關閉並重新開啟 OBS 嗎？"
                ),
                parent=self.root,
            ):
                self.last_message = tr("已取消一鍵設定。")
                return None
            obs_exe = self._get_obs_exe_for_setup()
            if not obs_exe:
                raise ObsError(tr("找不到 OBS 程式（obs64.exe）；請確認已安裝 OBS。"))
            self._setup_status(tr("一鍵設定：正在關閉 OBS…"))
            if not _request_close_obs():
                raise ObsError(
                    tr("無法要求 OBS 關閉。請手動關閉 OBS 後再按一次「一鍵設定」。")
                )
            if not self._wait_for_obs_exit(15.0):
                raise ObsError(
                    tr(
                        "OBS 尚未關閉。請手動關閉 OBS（若出現確認視窗，請按「是」），"
                        "然後再按一次「一鍵設定」。"
                    )
                )
            # Write only after OBS has exited, so OBS cannot overwrite the change.
            _enable_obs_ws_server(self._obs_port())
            self._launch_obs_for_setup(obs_exe)
            self._setup_status(tr("一鍵設定：正在等候 OBS 啟動…"))
            client = self._wait_for_obs_client(45.0)
            if client is None:
                raise ObsError(
                    tr(
                        "等候 OBS WebSocket 連線逾時。請確認 OBS 已完成啟動，"
                        "然後再按一次「一鍵設定」。"
                    )
                )
            return client

        # OBS is not running: enable the server in its config if needed, then
        # launch OBS ourselves and wait for the WebSocket server.
        if not server_enabled:
            _enable_obs_ws_server(self._obs_port())
        obs_exe = self._get_obs_exe_for_setup()
        if not obs_exe:
            raise ObsError(tr("找不到 OBS 程式（obs64.exe）；請確認已安裝 OBS。"))
        self._setup_status(tr("一鍵設定：正在啟動 OBS…"))
        self._launch_obs_for_setup(obs_exe)
        client = self._wait_for_obs_client(45.0)
        if client is None:
            raise ObsError(
                tr(
                    "等候 OBS WebSocket 連線逾時。請確認 OBS 已完成啟動，"
                    "然後再按一次「一鍵設定」。"
                )
            )
        return client

    def _prompt_scene_choice(self, scenes: list[str], current_scene: str) -> str | None:
        dlg = tk.Toplevel(self.root)
        dlg.title(tr("選擇場景"))
        dlg.transient(self.root)
        dlg.resizable(False, False)
        result: dict[str, str | None] = {"value": None}

        tk.Label(
            dlg,
            text=tr(
                "偵測到多個場景，請選擇要用於遊戲音訊的場景：\n"
                "（建議選擇你直播時使用的場景）"
            ),
            font=self.font, justify="left", wraplength=440,
        ).pack(anchor="w", padx=14, pady=(12, 8))
        list_frame = ttk.Frame(dlg)
        list_frame.pack(fill="both", padx=14)
        listbox = tk.Listbox(
            list_frame,
            height=min(12, max(4, len(scenes))),
            font=self.font,
            exportselection=False,
        )
        listbox.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=listbox.yview)
        scrollbar.pack(side="right", fill="y")
        listbox.configure(yscrollcommand=scrollbar.set)
        for name in scenes:
            listbox.insert("end", name)

        initial = scenes.index(current_scene) if current_scene in scenes else 0
        listbox.selection_set(initial)
        listbox.activate(initial)
        listbox.see(initial)

        def confirm(_event=None):
            selection = listbox.curselection()
            if not selection:
                return
            result["value"] = scenes[selection[0]]
            dlg.destroy()

        def cancel(_event=None):
            dlg.destroy()

        button_row = ttk.Frame(dlg)
        button_row.pack(fill="x", padx=14, pady=(10, 12))
        ttk.Button(button_row, text=tr("取消"), command=cancel).pack(side="right")
        ttk.Button(button_row, text=tr("確定"), command=confirm).pack(side="right", padx=(0, 8))
        dlg.protocol("WM_DELETE_WINDOW", cancel)
        dlg.bind("<Return>", confirm)
        dlg.bind("<Escape>", cancel)
        listbox.bind("<Double-Button-1>", confirm)

        dlg.update_idletasks()
        x = self.root.winfo_rootx() + max(
            0, (self.root.winfo_width() - dlg.winfo_reqwidth()) // 2
        )
        y = self.root.winfo_rooty() + max(
            0, (self.root.winfo_height() - dlg.winfo_reqheight()) // 2
        )
        dlg.geometry(f"+{x}+{y}")
        dlg.grab_set()
        listbox.focus_set()
        self.root.wait_window(dlg)
        return result["value"]

    def _choose_scene_for_setup(self, client: ObsClient) -> tuple[str | None, bool]:
        data = client.call("GetSceneList")
        scenes: list[str] = []
        for item in data.get("scenes") or []:
            if isinstance(item, dict):
                name = str(item.get("sceneName") or "")
            else:
                name = str(item)
            if name and name not in scenes:
                scenes.append(name)
        current_scene = str(data.get("currentProgramSceneName") or "")
        if not scenes:
            new_name = tr(DEFAULT_NEW_SCENE_NAME)
            client.call("CreateScene", {"sceneName": new_name})
            try:
                client.call("SetCurrentProgramScene", {"sceneName": new_name})
            except ObsError as exc:
                log(f"SetCurrentProgramScene failed after creating scene: {exc}")
            log(f"quick setup: created scene {new_name!r}")
            return new_name, True
        if len(scenes) == 1:
            return scenes[0], False
        choice = self._prompt_scene_choice(scenes, current_scene)
        if not choice:
            return None, False
        return choice, False

    def _ensure_scene_item_for_setup(
        self, client: ObsClient, scene_name: str, source_name: str
    ) -> bool:
        response = client.call("GetSceneItemList", {"sceneName": scene_name})
        for item in response.get("sceneItems") or []:
            if item.get("sourceName") == source_name:
                return False
        client.call(
            "CreateSceneItem",
            {
                "sceneName": scene_name,
                "sourceName": source_name,
                "sceneItemEnabled": True,
            },
        )
        return True

    def _find_setup_game_target(self) -> WinInfo | None:
        try:
            if self.fg is not None and self._candidate(self.fg) is not None:
                return self.fg
        except Exception:
            pass
        try:
            for info in win_info.iter_windows():
                if info.pid == os.getpid():
                    continue
                if self._candidate(info) is not None:
                    return info
        except Exception as exc:
            log(f"quick setup: scanning game windows failed: {exc!r}")
        return None

    def _ensure_game_audio_source_for_setup(self, client: ObsClient, scene_name: str) -> dict:
        inputs = client.call("GetInputList").get("inputs", []) or []
        by_lower: dict[str, dict] = {}
        for item in inputs:
            name = str(item.get("inputName") or "")
            if name:
                by_lower[name.lower()] = item
        kind = OBS_SOURCE_KIND
        base_info = by_lower.get("game audio")
        base_correct = base_info is not None and base_info.get("inputKind") == kind

        chosen_info = None
        if base_correct:
            chosen_info = base_info
        else:
            recorded = str(self.cfg.get("auto_setup_source") or "").strip().lower()
            if recorded and recorded != "game audio":
                recorded_info = by_lower.get(recorded)
                if recorded_info is not None and recorded_info.get("inputKind") == kind:
                    chosen_info = recorded_info

        target = self._find_setup_game_target()
        window_string = self._window_string(target) if target is not None else ""
        created = False
        if chosen_info is None:
            if base_info is None:
                new_name = "Game Audio"
            else:
                suffix = 1
                while f"game audio_{suffix}" in by_lower:
                    suffix += 1
                new_name = f"Game Audio_{suffix}"
            input_settings: dict = {"priority": 2}
            if window_string:
                input_settings["window"] = window_string
            client.call(
                "CreateInput",
                {
                    "sceneName": scene_name,
                    "inputName": new_name,
                    "inputKind": kind,
                    "inputSettings": input_settings,
                    "sceneItemEnabled": True,
                },
            )
            chosen_name = new_name
            created = True
            log(f"quick setup: created source {new_name!r} in scene {scene_name!r}")
        else:
            chosen_name = str(chosen_info.get("inputName"))
            settings_update: dict = {"priority": 2}
            if window_string:
                settings_update["window"] = window_string
            client.call(
                "SetInputSettings",
                {
                    "inputName": chosen_name,
                    "inputSettings": settings_update,
                    "overlay": True,
                },
            )
            log(f"quick setup: reusing source {chosen_name!r}")

        self._ensure_scene_item_for_setup(client, scene_name, chosen_name)
        settings = client.call(
            "GetInputSettings", {"inputName": chosen_name}
        ).get("inputSettings", {})
        current_window = str((settings or {}).get("window") or "")

        all_inputs = client.call("GetInputList").get("inputs", []) or []
        others: list[str] = []
        for item in all_inputs:
            name = str(item.get("inputName") or "")
            if (
                item.get("inputKind") == kind
                and name
                and name != chosen_name
                and name not in others
            ):
                others.append(name)

        return {
            "name": chosen_name,
            "created": created,
            "base_conflict": base_info is not None and not base_correct,
            "current_window": current_window,
            "others": others,
            "window_set": bool(window_string),
        }

    def _mute_all_desktop_audio_for_setup(self, client: ObsClient) -> list[str]:
        special = client.call("GetSpecialInputs")
        names: list[str] = []
        for key, value in special.items():
            if str(key).lower().startswith("desktop") and isinstance(value, str) and value:
                if value not in names:
                    names.append(value)
        for name in names:
            client.call("SetInputMute", {"inputName": name, "inputMute": True})
        if names:
            log("quick setup: muted desktop audio inputs: " + ", ".join(names))
        return names

    def _show_setup_summary(self, text: str, warning: bool) -> None:
        if warning:
            messagebox.showwarning(tr("一鍵設定完成（請留意）"), text, parent=self.root)
        else:
            messagebox.showinfo(tr("一鍵設定完成"), text, parent=self.root)

    def _show_setup_error(self, text: str) -> None:
        messagebox.showerror(tr("一鍵設定失敗"), text, parent=self.root)

    def _join_names(self, names: list[str]) -> str:
        return ", ".join(names) if get_language() == "en" else "、".join(names)

    def _build_setup_summary(
        self,
        scene_name: str,
        scene_created: bool,
        result: dict,
        muted: list[str],
    ) -> str:
        lines = [tr("一鍵設定完成！"), ""]
        if scene_created:
            lines.append(tr("場景：{scene}（已自動建立）", scene=scene_name))
        else:
            lines.append(tr("場景：{scene}", scene=scene_name))
        if result.get("created"):
            lines.append(tr("遊戲音訊來源：{name}（已新建）", name=result["name"]))
        else:
            lines.append(tr("遊戲音訊來源：{name}（已沿用）", name=result["name"]))
        if scene_created:
            lines.append(tr("新場景已設為目前的節目場景。"))
        if muted:
            lines.append(tr("已靜音：{names}", names=self._join_names(muted)))
        else:
            lines.append(tr("沒有偵測到已啟用的 Desktop Audio，無需靜音。"))
        if result.get("base_conflict"):
            lines.extend(
                [
                    "",
                    tr(
                        "提醒：OBS 中原本已有名為「Game Audio」的來源，"
                        "但類型不是應用程式音訊擷取。"
                    ),
                    tr(
                        "因此已改用新的應用程式音訊擷取來源「{name}」。",
                        name=result["name"],
                    ),
                ]
            )
        others = result.get("others") or []
        if others:
            lines.extend(
                [
                    "",
                    tr(
                        "提醒：偵測到其他應用程式音訊擷取來源：{names}",
                        names=self._join_names(others),
                    ),
                    tr(
                        "它們可能仍在擷取聲音，而與「{name}」重複或衝突。",
                        name=result["name"],
                    ),
                    tr("建議將上述來源靜音（或停用）。"),
                ]
            )
        if not result.get("window_set"):
            lines.extend(
                [
                    "",
                    tr("目前沒有偵測到遊戲視窗；開始遊戲後，工具會自動設定擷取視窗。"),
                ]
            )
        lines.extend(
            [
                "",
                tr(
                    "之後開啟遊戲即可。詳細說明請參閱 {file}。",
                    file={
                        "zh-TW": "README.zh-TC.txt",
                        "zh-CN": "README.zh-SC.txt",
                        "en": "README.en.txt",
                    }[get_language()],
                )
            ]
        )
        return "\n".join(lines)

    def _quick_setup(self) -> None:
        if self._setting_up:
            return
        self._setting_up = True
        # Invalidate any background connect result that is still in flight.
        self._connect_epoch += 1
        self._connecting = False
        client: ObsClient | None = None
        try:
            self._setup_status(tr("一鍵設定：正在連線到 OBS…"))
            client = self._prepare_obs_client_for_setup()
            if client is None:
                self._update_labels()
                return

            self._setup_status(tr("一鍵設定：正在檢查場景…"))
            scene_name, scene_created = self._choose_scene_for_setup(client)
            if scene_name is None:
                self.last_message = tr("已取消一鍵設定。")
                self._update_labels()
                return

            self._setup_status(tr("一鍵設定：正在設定 Game Audio 來源…"))
            result = self._ensure_game_audio_source_for_setup(client, scene_name)
            source_name = result["name"]

            old_client = self.client
            self.client = client
            self.connected = True
            self.last_error = ""
            self.source_name = source_name
            self.current_window = result["current_window"]
            self._follows_current = True
            if old_client is not None and old_client is not client:
                old_client.close()
            self.cfg["source_name"] = source_name
            self.cfg["auto_setup_source"] = source_name
            save_config(self.cfg)

            self._setup_status(tr("一鍵設定：正在靜音 Desktop Audio…"))
            muted = self._mute_all_desktop_audio_for_setup(client)

            self.last_message = tr("一鍵設定完成。")
            self._last_source_refresh = 0.0
            self._refresh_sources(time.time())
            self._update_labels()
            summary = self._build_setup_summary(scene_name, scene_created, result, muted)
            warning = bool(result.get("base_conflict") or result.get("others"))
            self._show_setup_summary(summary, warning)
        except ObsError as exc:
            log(f"quick setup failed: {exc}")
            self.last_error = str(exc)
            self.connected = bool(self.client is not None and self.client.is_open())
            self.last_message = tr("一鍵設定失敗：{error}", error=exc)
            self._update_labels()
            try:
                self._show_setup_error(str(exc))
            except Exception:
                pass
        except Exception as exc:
            log(f"quick setup unexpected error: {exc!r}")
            self.last_message = tr("一鍵設定失敗：{error}", error=exc)
            try:
                self._update_labels()
                self._show_setup_error(tr("發生未預期的錯誤：{error}", error=exc))
            except Exception:
                pass
        finally:
            if client is not None and client is not self.client:
                client.close()
            self._setting_up = False
            try:
                self._update_labels()
            except Exception:
                pass

    # -- helpers -----------------------------------------------------------
    def _extra_games(self):
        return self.cfg.get("extra_game_exes") or []

    def _extra_excluded(self):
        return self.cfg.get("extra_excluded_exes") or []

    def _path_hints(self):
        hints = self.cfg.get("game_path_hints")
        return hints if hints else DEFAULT_GAME_PATH_HINTS

    def _candidate(self, info: WinInfo | None) -> WinInfo | None:
        if is_game_window(info, self._extra_games(), self._extra_excluded(), self._path_hints()):
            return info
        return None

    def _window_string(self, info: WinInfo) -> str:
        return encode_window_string(info.title, info.cls, info.exe)

    def _refresh_sources(self, now: float) -> None:
        """Rebuild the combobox list of detected game windows (~1/second)."""
        if now - self._last_source_refresh < 0.8:
            return
        self._last_source_refresh = now
        try:
            windows = win_info.iter_windows()
        except Exception as exc:
            log(f"iter_windows failed: {exc!r}")
            windows = []

        current = self.current_window
        items: dict[str, WinInfo] = {}
        for info in windows:
            try:
                if info.pid == os.getpid() or not info.title:
                    continue
                ws = self._window_string(info)
                if ws in items:
                    continue
                if (
                    ws == current
                    or info.exe_lower in self._seen_game_exes
                    or is_game_window(
                        info,
                        self._extra_games(),
                        self._extra_excluded(),
                        self._path_hints(),
                    )
                ):
                    items[ws] = info
            except Exception:
                continue

        ordered = sorted(items.values(), key=lambda i: (i.exe.lower(), i.title.lower()))
        used: dict[str, int] = {}
        mapping: dict[str, WinInfo] = {}
        values: list[str] = []
        for info in ordered:
            base = truncate(f"[{info.exe}] {info.title}", 90)
            count = used.get(base, 0) + 1
            used[base] = count
            label = base if count == 1 else f"{base} ({count})"
            values.append(label)
            mapping[label] = info

        self._source_items = ordered
        self.combo_map = mapping
        try:
            if tuple(self.source_combo.values) != tuple(values):
                self.source_combo.set_values(values)
        except Exception:
            pass

    def _current_pick_label(self) -> str:
        if self.current_window:
            for label, info in self.combo_map.items():
                if self._window_string(info) == self.current_window:
                    return label
            title, _cls, exe = decode_window_string(self.current_window)
            if exe or title:
                return truncate(
                    tr("（目前擷取）[{exe}] {title}", exe=exe or "?", title=title),
                    90,
                )
        if not self.combo_map:
            return tr("（未偵測到可切換的程式）")
        return tr("（請選擇要切換的程式）")

    # -- OBS ---------------------------------------------------------------
    def _connect_attempt(self, timeout: float) -> tuple[ObsClient, str, str]:
        """Blocking connect + source lookup; must not touch Tk from a worker."""
        host, port, password = self._obs_connection_params()
        client = ObsClient(host, port, password, timeout=timeout)
        try:
            client.connect()
            inputs = client.call("GetInputList").get("inputs", []) or []
            caps = [i for i in inputs if i.get("inputKind") == OBS_SOURCE_KIND]
            wanted = str(self.cfg.get("source_name") or "").strip()
            source = None
            if wanted:
                source = next((i for i in caps if i.get("inputName") == wanted), None)
                if source is None:
                    raise ObsError(
                        tr(
                            "OBS 中找不到名為「{wanted}」的應用程式音訊擷取來源",
                            wanted=wanted,
                        )
                    )
            elif caps:
                source = next(
                    (i for i in caps if "game" in str(i.get("inputName", "")).lower()),
                    caps[0],
                )
            if source is None:
                raise ObsError(
                    tr(
                        "OBS 中沒有「應用程式音訊擷取」來源；請先在 OBS 加入一個"
                        "（或設定 config.json 的 source_name）"
                    )
                )
            settings = client.call(
                "GetInputSettings", {"inputName": source["inputName"]}
            ).get("inputSettings", {})
            return (
                client,
                str(source["inputName"]),
                str((settings or {}).get("window") or ""),
            )
        except ObsError:
            client.close()
            raise
        except Exception as exc:
            client.close()
            raise ObsError(str(exc)) from exc

    def _connect(self) -> None:
        """Synchronous connect; used by explicit callers and tests."""
        try:
            client, source_name, window = self._connect_attempt(2.0)
        except ObsError as exc:
            self.connected = False
            self.last_error = str(exc)
            log(f"connect failed: {exc}")
            return
        self.client = client
        self.source_name = source_name
        self.current_window = window
        self.connected = True
        self.last_error = ""
        log(f"connected; source={source_name!r} window={window!r}")

    def _start_async_connect(self) -> None:
        if self._connecting:
            return
        self._connecting = True
        epoch = self._connect_epoch

        def worker() -> None:
            try:
                client, source_name, window = self._connect_attempt(CONNECT_TIMEOUT)
            except Exception as exc:
                self._connect_results.put((epoch, False, str(exc)))
            else:
                self._connect_results.put((epoch, True, (client, source_name, window)))

        threading.Thread(target=worker, name="obs-connect", daemon=True).start()

    def _drain_connect_results(self) -> None:
        while True:
            try:
                epoch, ok, payload = self._connect_results.get_nowait()
            except queue.Empty:
                return
            if epoch != self._connect_epoch:
                if ok:
                    try:
                        payload[0].close()
                    except Exception:
                        pass
                continue
            self._connecting = False
            if ok:
                client, source_name, window = payload
                old_client = self.client
                self.client = client
                if old_client is not None and old_client is not client:
                    try:
                        old_client.close()
                    except Exception:
                        pass
                self.source_name = source_name
                self.current_window = window
                self.connected = True
                self.last_error = ""
                log(f"connected; source={source_name!r} window={window!r}")
            else:
                self.connected = False
                self.last_error = str(payload)
                self.next_connect_at = time.time() + CONNECT_RETRY_SECONDS
                log(f"connect failed: {payload}")

    def _apply_target(self, info: WinInfo, auto: bool) -> bool:
        if not self.connected or self.client is None or not self.source_name:
            self.last_message = tr("OBS 未連線，無法切換")
            return False
        ws = self._window_string(info)
        if ws == self.current_window:
            self.last_message = tr("目前已經是 {exe}，不需切換", exe=info.exe)
            return False
        try:
            self.client.call(
                "SetInputSettings",
                {
                    "inputName": self.source_name,
                    "inputSettings": {"window": ws, "priority": 2},
                    "overlay": True,
                },
            )
        except ObsError as exc:
            self.last_error = str(exc)
            self.last_message = str(exc)
            self.client.close()
            self.connected = False
            self.next_connect_at = 0.0
            log(f"SetInputSettings failed: {exc}")
            return False
        self.current_window = ws
        self.last_message = tr(
            "自動切換 → {exe} — {title}" if auto else "已切換 → {exe} — {title}",
            exe=info.exe,
            title=truncate(info.title, 60),
        )
        log(f"set window [{info.exe}] {info.title!r} auto={auto}")
        return True

    def _manual_switch(self) -> None:
        """Apply the source currently picked in the dropdown."""
        label = self.source_pick_var.get()
        info = self.combo_map.get(label)
        if info is None:
            self.last_message = tr("請先在「切換來源」清單揀一個來源。")
            self._follows_current = True
            self._update_labels()
            return
        ok = self._apply_target(info, auto=False)
        if ok or self._window_string(info) == self.current_window:
            self._follows_current = True
        self._update_labels()

    # -- periodic work -----------------------------------------------------
    def _tick(self) -> None:
        try:
            if self._setting_up:
                return
            now = time.time()
            try:
                info = win_info.get_foreground_info()
            except Exception as exc:
                info = None
                log(f"get_foreground_info failed: {exc!r}")
            if info is not None:
                self.fg = info
                cand_now = self._candidate(info)
                if cand_now is not None:
                    self._seen_game_exes.add(cand_now.exe_lower)

            self._drain_connect_results()

            if not self.connected and not self._connecting and now >= self.next_connect_at:
                self._start_async_connect()

            self._refresh_sources(now)

            if (
                self.connected
                and self.auto_var.get()
                and not self.lock_var.get()
                and now >= self.next_auto_at
            ):
                try:
                    interval = max(0.5, float(self.cfg.get("poll_seconds", 1.0)))
                except (TypeError, ValueError):
                    interval = 1.0
                self.next_auto_at = now + interval
                cand = self._candidate(self.fg)
                if cand is not None and self._window_string(cand) != self.current_window:
                    self._apply_target(cand, auto=True)

            self._update_labels()
        except Exception as exc:
            log(f"tick error: {exc!r}")
        finally:
            self.root.after(250, self._tick)

    def _update_labels(self) -> None:
        if self.connected:
            status_text = tr("● OBS 已連線")
            self.status_detail_var.set(
                tr("來源：{source}", source=self.source_name)
            )
            pill_fill, pill_fg, pill_outline = UI_SUCCESS_BG, UI_SUCCESS, UI_SUCCESS_BORDER
        else:
            status_text = tr("● OBS 未連線")
            if self.last_error:
                self.status_detail_var.set(truncate(self.last_error, 120))
                pill_fill, pill_fg, pill_outline = "#FEF2F2", "#B91C1C", "#FECACA"
            else:
                self.status_detail_var.set(tr("等待 OBS 啟動…"))
                pill_fill, pill_fg, pill_outline = "#F1F5F9", "#475569", "#E2E8F0"
        if self.lock_var.get():
            status_text += tr("　[已鎖定]")
        self.status_var.set(status_text)
        self.status_pill.set_colors(pill_fill, pill_fg, pill_outline)

        if self.current_window:
            title, _cls, exe = decode_window_string(self.current_window)
            if exe or title:
                label = f"{exe or '?'} — {truncate(title, 60)}"
            else:
                label = self.current_window
            self.current_var.set(label)
            self.current_exe_var.set(exe or "?")
            self.current_title_var.set(f"— {truncate(title, 60)}" if title else "")
        else:
            self.current_var.set(tr("（未設定）"))
            self.current_exe_var.set(tr("（未設定）"))
            self.current_title_var.set("")

        if self.fg is not None:
            tail = tr(" ・ 全螢幕") if self.fg.fullscreen else ""
            self.fg_var.set(
                f"{self.fg.exe or '?'} — {truncate(self.fg.title, 60)}{tail}"
            )
        else:
            self.fg_var.set("—")

        cand = self._candidate(self.fg)
        if cand is not None:
            self.game_var.set(f"{cand.exe} — {truncate(cand.title, 60)}")
        else:
            self.game_var.set(tr("無"))

        self.msg_var.set(self.last_message)

        pick = self._current_pick_label()
        shown = self.source_pick_var.get()
        if self._follows_current:
            if shown != pick:
                self.source_pick_var.set(pick)
        else:
            info = self.combo_map.get(shown)
            if info is None:
                # The pending source disappeared; fall back to showing current.
                self._follows_current = True
                if shown != pick:
                    self.source_pick_var.set(pick)
            elif self._window_string(info) == self.current_window:
                self._follows_current = True

        self._ensure_height()

    # -- run ---------------------------------------------------------------
    def run(self) -> None:
        self.root.mainloop()


# -- self test --------------------------------------------------------------


def run_self_test() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    lines: list[str] = []

    def emit(text: str) -> None:
        lines.append(text)
        try:
            if sys.stdout is not None:
                print(text)
        except Exception:
            pass

    ok = True
    try:
        enc = encode_window_string("Counter-Strike 2", "Valve001", "cs2.exe")
        assert enc == "Counter-Strike 2:Valve001:cs2.exe", enc
        assert decode_window_string(enc) == ("Counter-Strike 2", "Valve001", "cs2.exe")
        assert encode_window_string("a:b#c", "x", "y") == "a#3Ab#22c:x:y"
        assert decode_window_string("a#3Ab#22c:x:y") == ("a:b#c", "x", "y")
        emit("encode/decode window string: OK")
    except Exception as exc:
        ok = False
        emit(f"encode/decode window string: FAIL {exc!r}")

    try:
        info = win_info.get_foreground_info()
        cfg = default_config()
        emit(f"foreground: {info!r}")
        emit(
            "is_game_window(foreground): "
            f"{is_game_window(info, cfg['extra_game_exes'], cfg['extra_excluded_exes'], cfg['game_path_hints'])}"
        )
        emit(f"app dir: {APP_DIR}")
        emit(f"config exists: {CONFIG_PATH.exists()}")
    except Exception as exc:
        ok = False
        emit(f"foreground detection: FAIL {exc!r}")

    try:
        ws_cfg = read_obs_ws_config()
        emit(
            "obs websocket config: "
            f"server_enabled={ws_cfg.get('server_enabled')} port={ws_cfg.get('server_port')} "
            f"has_password={bool(ws_cfg.get('server_password'))}"
        )
    except Exception as exc:
        emit(f"obs websocket config: FAIL {exc!r}")

    try:
        emit(f"OBS process running: {_obs_process_running()}")
        emit(f"relaunch command: {_launch_command()}")
    except Exception as exc:
        ok = False
        emit(f"watcher helpers: FAIL {exc!r}")

    emit("SELF-TEST " + ("PASS" if ok else "FAIL"))
    try:
        (APP_DIR / "selftest.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception:
        pass
    return 0 if ok else 1


def main() -> int:
    if "--self-test" in sys.argv:
        return run_self_test()
    _watcher_trace(
        f"main entered; argv={sys.argv!r}; exe={sys.executable!r}; cwd={os.getcwd()!r}"
    )
    if "--watch-obs" in sys.argv:
        return run_watcher()
    global _MAIN_MUTEX
    _MAIN_MUTEX = _acquire_mutex("Local\\OBSGameAudioAutoSwitcher.Main")
    if _MAIN_MUTEX is None:
        _focus_existing_window()  # second launch: bring the running tool forward
        return 0
    app = App()
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
