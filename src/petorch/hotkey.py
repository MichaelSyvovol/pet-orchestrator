import ctypes
import ctypes.wintypes
from collections.abc import Callable

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN = 0x0001, 0x0002, 0x0004, 0x0008
WM_HOTKEY = 0x0312
_MODS = {"alt": MOD_ALT, "ctrl": MOD_CONTROL, "control": MOD_CONTROL, "shift": MOD_SHIFT, "win": MOD_WIN}
_HOTKEY_ID = 0x7E1


def parse_hotkey(spec: str) -> tuple[int, int]:
    *mods, key = (p.strip() for p in spec.split("+"))
    if not mods or len(key) != 1 or not key.isalnum():
        raise ValueError(f"bad hotkey: {spec!r}")
    flags = 0
    for m in mods:
        if m.lower() not in _MODS:
            raise ValueError(f"unknown modifier {m!r} in {spec!r}")
        flags |= _MODS[m.lower()]
    return flags, ord(key.upper())


class _Filter(QAbstractNativeEventFilter):
    def __init__(self, callback: Callable[[], None]):
        super().__init__()
        self._callback = callback

    def nativeEventFilter(self, event_type, message):
        if event_type == b"windows_generic_MSG":
            msg = ctypes.wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == _HOTKEY_ID:
                self._callback()
        return False, 0


_filter: _Filter | None = None  # kept alive for the process lifetime


def register_hotkey(spec: str, callback: Callable[[], None]) -> bool:
    global _filter
    try:
        mods, vk = parse_hotkey(spec)
    except ValueError:
        return False
    if not ctypes.windll.user32.RegisterHotKey(None, _HOTKEY_ID, mods, vk):
        return False
    _filter = _Filter(callback)
    QCoreApplication.instance().installNativeEventFilter(_filter)
    return True
