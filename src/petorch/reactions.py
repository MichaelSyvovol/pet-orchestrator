import re
import threading
import time
from typing import Iterable

from petorch.atlas import AnimationSet, AtlasError
from petorch.sessions import HookEvent

DEFAULT_TEST_PATTERNS: tuple[str, ...] = (
    r"\bpytest\b", r"\bunittest\b", r"\b(npm|pnpm|yarn|bun) (run )?test\b", r"\b(cargo|go|dotnet) test\b")
CELEBRATE_S = 3.0
WAVE_S = 4.0
PAW_S = 2.0

_EXIT = re.compile(r"^Exit code ([1-9]\d*)")
_PAWS = ("raise-left-paw", "raise-right-paw")


def is_test_command(command: str, patterns: Iterable[str]) -> bool:
    return any(re.search(p, command) for p in patterns)


class CelebrateDetector:
    def __init__(self, patterns: Iterable[str]):
        self._patterns = [re.compile(p) for p in patterns]
        self._armed: set[str] = set()
        self._lock = threading.Lock()

    def _is_test(self, payload: dict) -> bool:
        if payload.get("tool_name") != "Bash":
            return False
        command = (payload.get("tool_input") or {}).get("command")
        return isinstance(command, str) and any(p.search(command) for p in self._patterns)

    def observe(self, ev: HookEvent) -> bool:
        with self._lock:
            if ev.event == "SessionEnd":
                self._armed.discard(ev.session_id)
                return False
            payload = ev.payload if isinstance(ev.payload, dict) else {}
            if not self._is_test(payload):
                return False
            if ev.event == "PostToolUseFailure":
                error = payload.get("error")
                first = error.split("\n", 1)[0] if isinstance(error, str) else ""
                if payload.get("is_interrupt") is not True and _EXIT.match(first):
                    self._armed.add(ev.session_id)
                return False
            if ev.event == "PostToolUse" and ev.session_id in self._armed:
                self._armed.discard(ev.session_id)
                return True
            return False


class Transient:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._state: str | None = None
        self._until = 0.0

    def show(self, state: str, seconds: float) -> None:
        self._state, self._until = state, self._clock() + seconds

    def current(self) -> str | None:
        if self._state is not None and self._clock() >= self._until:
            self._state = None
        return self._state


def pick_state(base: str, transient: str | None) -> str:
    if transient is None:
        return base
    if base in ("failed", "waiting") and transient not in _PAWS:
        return base
    return transient


def needs_confetti(animations: AnimationSet | None) -> bool:
    if animations is None:
        return True
    try:
        return animations.resolve("celebrate")[1].state != "celebrate"
    except AtlasError:
        return True
