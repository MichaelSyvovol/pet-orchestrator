import ctypes
from ctypes import wintypes
from typing import Callable

from PySide6.QtCore import QTimer

VK_LWIN, VK_H = 0x5B, 0x48
KEYEVENTF_KEYUP = 2
INPUT_KEYBOARD = 1
HINT = "Voice typing opened. If it is not listening, click its mic. Ukrainian is not verified."


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _InputUnion(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _InputUnion)]


def win_h_keys() -> list[tuple[int, bool]]:
    return [(VK_LWIN, False), (VK_H, False), (VK_H, True), (VK_LWIN, True)]


def send_win_h() -> bool:
    keys = win_h_keys()
    arr = (INPUT * len(keys))()
    for i, (vk, up) in enumerate(keys):
        arr[i].type = INPUT_KEYBOARD
        arr[i].u.ki = KEYBDINPUT(vk, 0, KEYEVENTF_KEYUP if up else 0, 0, 0)
    return ctypes.windll.user32.SendInput(len(keys), arr, ctypes.sizeof(INPUT)) == len(keys)


def dictate(panel, send: Callable[[], bool] = send_win_h, delay_ms: int = 150,
            on_fail: Callable[[], None] | None = None) -> None:
    if not panel.isVisible():
        panel.open()
    panel.activateWindow()
    panel.input.setFocus()
    QTimer.singleShot(delay_ms, lambda: send() or (on_fail and on_fail()))
