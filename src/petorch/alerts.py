import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.parse
import urllib.request
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from petorch.history import History

log = logging.getLogger(__name__)

KINDS = ("approval", "dispatch", "overcap", "failure", "stale", "cost", "digest")
QUIET_KINDS = frozenset({"approval", "overcap"})
MAX_CHARS = 200
MAX_CODE_FAILS = 3

MASKS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)", re.S), "***"),
    (re.compile(r"(?i)\b((?:proxy-)?authorization)\s*[:=]\s*(?:(?:bearer|basic|token)\s+)?\S+"), r"\1: ***"),
    (re.compile(r"(?i)\b([A-Za-z0-9_.-]*(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|credential)[A-Za-z0-9_.-]*)(\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|\S+)"), r"\1\2***"),
    (re.compile(r"(?i)(--?(?:password|passwd|token|secret|api-key|apikey)\s+)(\S+)"), r"\1***"),
    (re.compile(r"(://)[^/\s:@]+:[^/\s@]+@"), r"\1***@"),
    (re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"), "***"),
    (re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})"), "***"),
    (re.compile(r"\b[A-Za-z0-9+/_-]{32,}={0,2}"), "***"),
]


def mask(text: str) -> str:
    for pattern, repl in MASKS:
        text = pattern.sub(repl, text)
    return text


def format_alert(kind: str, text: str, alert_id: str, code: str | None = None) -> str:
    if code and kind in QUIET_KINDS:
        hint = f"Reply ok #{alert_id} {code} or skip #{alert_id} {code}"
    elif code and kind == "dispatch":
        hint = f"Reply cancel #{alert_id} {code}"
    else:
        hint = f"#{alert_id}"
    content = mask(text)
    limit = MAX_CHARS - len(hint) - 1
    if len(content) > limit:
        content = content[:limit - 1] + "…"
    return f"{content}\n{hint}"


@dataclass(frozen=True)
class AlertRecord:
    kind: str
    request_id: str | None
    sent_at: float
    code: str | None = field(default=None, repr=False)


class Alerts:
    def __init__(self, sender: Callable[[str], bool], quiet: Callable[[], bool],
                 history: History, clock: Callable[[], float] = time.time):
        self.sender = sender
        self.quiet = quiet
        self.history = history
        self.clock = clock
        self.log: dict[str, AlertRecord] = {}
        self._fails: dict[str, int] = {}
        self._lock = threading.Lock()

    def send(self, kind: str, text: str, request_id: str | None = None) -> bool:
        if kind not in KINDS:
            raise ValueError(f"unknown alert kind: {kind}")
        if self.quiet() and kind not in QUIET_KINDS:
            return False
        alert_id = request_id or secrets.token_hex(2)
        code = f"{secrets.randbelow(1_000_000):06d}" if request_id else None
        try:
            sent = self.sender(format_alert(kind, text, alert_id, code)) is True
        except Exception:
            sent = False
        with self._lock:
            if sent:
                self.log[alert_id] = AlertRecord(kind, request_id, self.clock(), code)
            self.history.append("alert", alert_id=alert_id, alert_kind=kind,
                                request_id=request_id, sent=sent)
        return sent

    def send_async(self, kind: str, text: str, request_id: str | None = None) -> None:
        threading.Thread(target=self.send, args=(kind, text, request_id), daemon=True).start()

    def confirm(self, alert_id: str, kinds: Collection[str], code, since: float = 0.0) -> bool:
        if not isinstance(code, str) or not code:
            return False
        with self._lock:
            rec = self.log.get(alert_id)
            if rec is None or rec.code is None or self._fails.get(alert_id, 0) >= MAX_CODE_FAILS:
                return False
            if not hmac.compare_digest(code.encode("utf-8"), rec.code.encode("utf-8")):
                self._fails[alert_id] = self._fails.get(alert_id, 0) + 1
                return False
        return rec.kind in kinds and rec.sent_at >= since


def state_dir(env: Mapping[str, str] = os.environ) -> Path:
    if env.get("TELEGRAM_STATE_DIR"):
        return Path(env["TELEGRAM_STATE_DIR"])
    if env.get("CLAUDE_CONFIG_DIR"):
        return Path(env["CLAUDE_CONFIG_DIR"]) / "channels" / "telegram"
    home = Path(env["USERPROFILE"]) if env.get("USERPROFILE") else Path.home()
    return home / ".claude" / "channels" / "telegram"


def _read_token(env: Mapping[str, str], directory: Path) -> str:
    if env.get("TELEGRAM_BOT_TOKEN"):
        return env["TELEGRAM_BOT_TOKEN"]
    for line in (directory / ".env").read_text("utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() == "TELEGRAM_BOT_TOKEN":
            return value.strip().strip("\"'")
    return ""


def telegram_sender(env: Mapping[str, str] = os.environ,
                    urlopen: Callable = urllib.request.urlopen) -> Callable[[str], bool]:
    def send(text: str) -> bool:
        try:
            directory = state_dir(env)
            token = _read_token(env, directory)
            access = json.loads((directory / "access.json").read_text("utf-8"))
            allow = access.get("allowFrom") or []
            if not token or access.get("dmPolicy") == "disabled" or not allow:
                return False
            data = urllib.parse.urlencode({"chat_id": str(allow[0]), "text": text}).encode()
            req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
            with urlopen(req, timeout=10) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            return isinstance(body, dict) and body.get("ok") is True
        except Exception as e:
            log.warning("telegram send failed: %s status=%s", type(e).__name__, getattr(e, "code", None))
            return False

    return send
