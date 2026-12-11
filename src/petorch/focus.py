import ctypes
import logging
import re
import subprocess
from collections.abc import Iterable
from ctypes import wintypes
from pathlib import PureWindowsPath
from typing import Callable, Literal

from petorch.sessions import Session

log = logging.getLogger(__name__)
TH32CS_SNAPPROCESS = 0x2
SW_RESTORE = 9


def find_window_owner(pid: int, parents: dict[int, int], window_pids: set[int]) -> int | None:
    seen: set[int] = set()
    cur: int | None = pid
    for _ in range(20):
        if cur is None or cur in seen:
            return None
        if cur in window_pids:
            return cur
        seen.add(cur)
        cur = parents.get(cur)
    return None


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
                ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]


def _parents() -> dict[int, int]:
    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    out: dict[int, int] = {}
    try:
        e = _PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out[e.th32ProcessID] = e.th32ParentProcessID
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return out


def _windows() -> dict[int, int]:
    """pid -> first visible top-level hwnd, skipping ConPTY helper windows."""
    u32 = ctypes.windll.user32
    found: dict[int, int] = {}
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        if u32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            u32.GetClassNameW(hwnd, buf, 256)
            if buf.value != "PseudoConsoleWindow":
                p = wintypes.DWORD()
                u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
                found.setdefault(p.value, hwnd)
        return True

    u32.EnumWindows(proto(cb), 0)
    return found


def focus_pid(pid: int) -> bool:
    try:
        wins = _windows()
        owner = find_window_owner(pid, _parents(), set(wins))
        if owner is None:
            return False
        u32 = ctypes.windll.user32
        hwnd = wins[owner]
        if u32.IsIconic(hwnd):
            u32.ShowWindow(hwnd, SW_RESTORE)
        if u32.SetForegroundWindow(hwnd):
            return True
        k32 = ctypes.windll.kernel32
        fg = u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), None)
        me = k32.GetCurrentThreadId()
        u32.AttachThreadInput(me, fg, True)
        try:
            return bool(u32.SetForegroundWindow(hwnd))
        finally:
            u32.AttachThreadInput(me, fg, False)
    except Exception as e:
        log.warning("focus_pid(%s) failed: %r", pid, e)
        return False


def _rect(hwnd: int) -> tuple[int, int, int, int] | None:
    r = wintypes.RECT()
    if not ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return (r.left, r.top, r.right, r.bottom)


def window_rect(pid: int) -> tuple[int, int, int, int] | None:
    try:
        wins = _windows()
        owner = find_window_owner(pid, _parents(), set(wins))
        return None if owner is None else _rect(wins[owner])
    except Exception as e:
        log.warning("window_rect(%s) failed: %r", pid, e)
        return None


def is_quiet_app(exe: str | None, quiet_apps: Iterable[str]) -> bool:
    return bool(exe) and exe.lower() in {a.lower() for a in quiet_apps}


def foreground_exe() -> str | None:
    """Base name of the foreground window's process, or None on any failure."""
    try:
        u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
        k32.OpenProcess.restype = wintypes.HANDLE
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), ctypes.byref(pid))
        h = k32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            buf = ctypes.create_unicode_buffer(1024)
            n = wintypes.DWORD(1024)
            if not k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                return None
            return PureWindowsPath(buf.value).name or None
        finally:
            k32.CloseHandle(h)
    except Exception:
        return None


_BG_ID = re.compile(r"^[A-Za-z0-9_-]+$")


def open_attach(bg_id: str, run: Callable = subprocess.Popen) -> None:
    if not _BG_ID.fullmatch(bg_id):
        return
    try:
        run(["wt.exe", "-w", "0", "new-tab", "claude", "attach", bg_id])
    except FileNotFoundError:
        run(["cmd", "/c", "start", "", "claude", "attach", bg_id])


def go_to(session: Session) -> Literal["focused", "attached", "failed"]:
    if session.kind == "interactive" and session.pid and focus_pid(session.pid):
        return "focused"
    if session.bg_id and _BG_ID.fullmatch(session.bg_id):
        try:
            open_attach(session.bg_id)
        except OSError:
            return "failed"
        return "attached"
    return "failed"
