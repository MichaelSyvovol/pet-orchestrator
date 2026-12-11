import ntpath
import os
import re
import secrets
import subprocess
import threading
import time
from dataclasses import astuple, dataclass, replace
from pathlib import Path, PureWindowsPath
from typing import Literal

from petorch.tracker import ACTIVE

WORK_ROOT = Path(r"D:\work")
BLOCKED_ROOT = PureWindowsPath(r"C:\work")
MODES = ("auto", "acceptEdits", "default", "plan", "dontAsk")
MODELS = ("haiku", "sonnet", "opus", "fable")
CANCEL_WINDOW_S = 10
LAUNCH_GRACE_S = 60
OVERCAP_TTL_S = 3600
MAX_TASK = 8000
STOP_ARGV = ["claude", "stop"]

PAUSED = "refused: dispatch is paused"
BLOCKED = r"refused: C:\work is off limits"
OUTSIDE = r"refused: the folder must be inside D:\work"
DEVICE = "refused: UNC and device paths are not allowed"
MISSING = "refused: the folder does not exist"
BYPASS = "refused: bypass permission modes are never allowed"
BAD_MODE = "refused: unknown permission mode; use auto, acceptEdits, default, plan or dontAsk"
BAD_MODEL = "refused: unknown model; use haiku, sonnet, opus, fable or a full claude- model id"
NO_TASK = "refused: the task is empty"
DASH_TASK = "refused: the task must not start with '-'"
LONG_TASK = "refused: the task is longer than 8000 characters"
BAD_REASON = "refused: give a one-line reason (1-200 characters)"
LAUNCH_FAILED = "dispatch failed: claude exited with {code}"
NOT_TRUSTED = "dispatch failed: workspace not trusted, open the folder in claude once"
DECIDERS = frozenset({"pet", "cli", "telegram"})
STARTED = "started {name} as #{id}"
OVERCAP = "over the worker cap ({running}/{cap}): waiting for the owner's OK as #{id}"

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_MODEL_RE = re.compile(r"claude-[a-z0-9-]{3,60}")


class Refused(Exception):
    pass


def _is_device(s: str) -> bool:
    return s.replace("/", "\\").startswith("\\\\")


def string_refusal(s: str, blocked: PureWindowsPath) -> str | None:
    if _is_device(s):
        return DEVICE
    norm = ntpath.normpath(s)
    if _is_device(norm):
        return DEVICE
    p = PureWindowsPath(norm)
    if p.is_relative_to(blocked):
        return BLOCKED
    if not p.is_absolute() or any(part != part.rstrip(". ") or ":" in part for part in p.parts[1:]):
        return OUTSIDE
    return None


def resolve_cwd(cwd: str, root: Path | None = None, blocked: PureWindowsPath | None = None,
                realpath=os.path.realpath) -> Path:
    root = WORK_ROOT if root is None else root
    blocked = BLOCKED_ROOT if blocked is None else PureWindowsPath(blocked)
    s = cwd.strip()
    if msg := string_refusal(s, blocked):
        raise Refused(msg)
    try:
        r = realpath(s, strict=True)
    except (OSError, ValueError):
        raise Refused(MISSING) from None
    if _is_device(r):
        raise Refused(DEVICE)
    rp = PureWindowsPath(r)
    if rp.is_relative_to(blocked):
        raise Refused(BLOCKED)
    base = PureWindowsPath(realpath(str(root)))
    if not rp.is_relative_to(base) or rp == base:
        raise Refused(OUTSIDE)
    if not os.path.isdir(r):
        raise Refused(MISSING)
    return Path(r)


@dataclass(frozen=True)
class DispatchRequest:
    task: str
    model: str
    cwd: str
    reason: str
    mode: str = "auto"
    name: str = ""


def validate(req: DispatchRequest, root: Path | None = None, blocked: PureWindowsPath | None = None) -> Path:
    if any("dangerously-skip-permissions" in str(v).lower() for v in astuple(req)) \
            or str(req.mode).lower() == "bypasspermissions":
        raise Refused(BYPASS)
    if req.mode not in MODES:
        raise Refused(BAD_MODE)
    if req.model not in MODELS and not _MODEL_RE.fullmatch(req.model):
        raise Refused(BAD_MODEL)
    task = req.task.strip()
    if not task:
        raise Refused(NO_TASK)
    if task.startswith("-"):
        raise Refused(DASH_TASK)
    if len(req.task) > MAX_TASK:
        raise Refused(LONG_TASK)
    if not req.reason.strip() or len(req.reason) > 200 or "\n" in req.reason or "\r" in req.reason:
        raise Refused(BAD_REASON)
    return resolve_cwd(req.cwd, root, blocked)


def worker_name(name: str, id: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "worker"
    return f"{slug}-{id}"


def worker_argv(name, model, mode, task, worktree: bool) -> list[str]:
    return ["claude", "--bg", *(["-w"] if worktree else []), "-n", name, "--model", model, "--permission-mode", mode,
            task]


def git_toplevel(path: str, run=subprocess.run) -> str | None:
    try:
        r = run(["git", "-C", path, "rev-parse", "--show-toplevel"], capture_output=True, encoding="utf-8",
                errors="replace", timeout=5, creationflags=_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = r.stdout.strip()
    if r.returncode != 0 or not out:
        return None
    return os.path.normcase(os.path.normpath(out))


def run_launch(argv: list[str], cwd: str) -> int:
    try:
        r = subprocess.run(argv, cwd=cwd, timeout=60, capture_output=True, encoding="utf-8", errors="replace",
                           creationflags=_NO_WINDOW, env={**os.environ, "PETORCH_TOKEN": ""})
    except (OSError, subprocess.TimeoutExpired):
        return -1
    if "Workspace not trusted" in (r.stdout or "") + (r.stderr or ""):
        raise Refused(NOT_TRUSTED)
    name = re.escape(argv[argv.index("-n") + 1])
    if r.returncode == 0 and not re.search(rf"^backgrounded · \w+ · {name}\s*$", r.stdout or "", re.M):
        return -1
    return r.returncode


def run_stop(bg_id: str) -> None:
    try:
        subprocess.run(STOP_ARGV + [bg_id], timeout=10, capture_output=True, creationflags=_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        pass


@dataclass
class Launch:
    id: str
    name: str
    model: str
    mode: str
    cwd: str
    task: str
    reason: str
    started_at: float
    worktree: bool
    session_id: str | None = None
    bg_id: str | None = None
    cancelled: bool = False
    cancel_pending: bool = False


@dataclass
class OverCap:
    id: str
    request: DispatchRequest
    cwd: str
    created_at: float
    decision: str | None = None


@dataclass(frozen=True)
class DispatchResult:
    status: Literal["started", "overcap", "refused"]
    message: str
    id: str | None = None


class Dispatcher:
    def __init__(self, table, history, alerts=None, cap=lambda: 20, paused=lambda: False, launch=run_launch,
                 stop=run_stop, toplevel=git_toplevel, clock=time.time, root=None, blocked=None):
        self.table, self.history, self.alerts = table, history, alerts
        self.cap, self.paused, self.launch, self.stop, self.toplevel, self.clock = cap, paused, launch, stop, toplevel, clock
        self.root, self.blocked = root, blocked
        self._lock = threading.Lock()
        self._launches: dict[str, Launch] = {}
        self._overcaps: dict[str, OverCap] = {}

    def _alert(self, kind: str, text: str, id: str) -> None:
        if self.alerts is not None:
            self.alerts.send_async(kind, text, id)

    def _alerted(self, id: str, kind: str, since: float, code) -> bool:
        return self.alerts is not None and bool(self.alerts.confirm(id, {kind}, code, since=since))

    def _fresh(self, launch: Launch, now: float) -> bool:
        return launch.session_id is None and not launch.cancelled and now - launch.started_at <= LAUNCH_GRACE_S

    def _running(self) -> int:
        now = self.clock()
        count = 0
        for launch in self._launches.values():
            if launch.session_id is None:
                count += self._fresh(launch, now)
            else:
                s = self.table.get(launch.session_id)
                count += s is not None and s.status in ACTIVE
        return count

    def _new_id(self) -> str:
        while (launch_id := "w" + secrets.token_hex(3)) in self._launches or launch_id in self._overcaps:
            pass
        return launch_id

    def _reserve(self, req: DispatchRequest, cwd: str, id: str) -> tuple[Launch, list[str]]:
        now = self.clock()
        others = [s.cwd for s in self.table.sessions() if s.status != "done"]
        others += [l.cwd for l in self._launches.values() if self._fresh(l, now)]
        launch = self._launches[id] = Launch(id, worker_name(req.name, id), req.model, req.mode, cwd, req.task,
                                             req.reason, now, False)
        return launch, others

    def _worktree(self, cwd: str, others: list[str]) -> bool:
        cache: dict[str, str | None] = {}

        def top(p: str) -> str | None:
            if p not in cache:
                cache[p] = self.toplevel(p)
            return cache[p]

        def resolved(p: str) -> str | None:
            try:
                return str(resolve_cwd(p, self.root, self.blocked))
            except Refused:
                return None

        mine = top(cwd)
        return mine is not None and any((r := resolved(c)) is not None and top(r) == mine for c in others)

    def _fail(self, launch: Launch, message: str) -> DispatchResult:
        with self._lock:
            self._launches.pop(launch.id, None)
        if message != PAUSED:
            self.history.append("dispatch", id=launch.id, status="failed", model=launch.model, cwd=launch.cwd,
                                reason=launch.reason)
        return DispatchResult("refused", message)

    def _launch(self, launch: Launch, others: list[str]) -> DispatchResult:
        worktree = self._worktree(launch.cwd, others)
        with self._lock:
            launch.worktree = worktree
        if self.paused():
            return self._fail(launch, PAUSED)
        try:
            code = self.launch(worker_argv(launch.name, launch.model, launch.mode, launch.task, worktree), launch.cwd)
        except Refused as e:
            return self._fail(launch, str(e))
        if code != 0:
            return self._fail(launch, LAUNCH_FAILED.format(code=code))
        task = launch.task
        with self._lock:
            launch.started_at, launch.task = self.clock(), ""
        self._alert("dispatch", f"Started {launch.name} ({launch.model}) in {Path(launch.cwd).name}: {task}", launch.id)
        self.history.append("dispatch", id=launch.id, status="started", model=launch.model, cwd=launch.cwd,
                            reason=launch.reason, worktree=worktree)
        message = STARTED.format(name=launch.name, id=launch.id) + (" in its own worktree" if worktree else "")
        return DispatchResult("started", message, launch.id)

    def dispatch(self, req: DispatchRequest) -> DispatchResult:
        if self.paused():
            return DispatchResult("refused", PAUSED)
        try:
            cwd = validate(req, self.root, self.blocked)
        except Refused as e:
            return DispatchResult("refused", str(e))
        with self._lock:
            launch_id = self._new_id()
            running, cap = self._running(), self.cap()
            if running < cap:
                launch, others = self._reserve(req, str(cwd), launch_id)
            else:
                self._overcaps[launch_id] = OverCap(launch_id, req, str(cwd), self.clock())
        if running < cap:
            return self._launch(launch, others)
        name = worker_name(req.name, launch_id)
        self._alert("overcap", f"Over the worker cap ({running}/{cap}): {name} ({req.model}) in {cwd.name}: {req.task}", launch_id)
        self.history.append("dispatch", id=launch_id, status="overcap", model=req.model, cwd=str(cwd), reason=req.reason)
        return DispatchResult("overcap", OVERCAP.format(running=running, cap=cap, id=launch_id), launch_id)

    def decide_overcap(self, id: str, decision: str, by: str, code=None) -> bool:
        if decision not in ("accept", "skip") or by not in DECIDERS:
            return False
        with self._lock:
            card = self._overcaps.get(id)
            if card is None or card.decision is not None or self._expired(card):
                return False
            if by == "telegram" and not self._alerted(id, "overcap", card.created_at, code):
                return False
            if decision == "accept" and self.paused():
                return False
            card.decision = decision
        if decision == "accept":
            try:
                cwd = validate(card.request, self.root, self.blocked)
            except Refused as e:
                self.history.append("dispatch", id=id, status="failed", model=card.request.model, cwd=card.cwd,
                                    reason=card.request.reason)
                result = DispatchResult("refused", str(e))
            else:
                with self._lock:
                    launch, others = self._reserve(card.request, str(cwd), id)
                result = self._launch(launch, others)
                if result.message == PAUSED:
                    with self._lock:
                        card.decision = None
                    return False
            if result.status != "started":
                self._alert("failure", f"Over-cap dispatch {id} failed: {result.message}", id)
        self.history.append("dispatch-decision", id=id, decision=decision, decided_by=by)
        return True

    def cancel(self, id: str, by: str, code=None) -> bool:
        with self._lock:
            launch = self._launches.get(id)
            if launch is None or launch.cancelled or self.clock() > launch.started_at + CANCEL_WINDOW_S:
                return False
            if by == "telegram" and not self._alerted(id, "dispatch", launch.started_at, code):
                return False
            launch.cancelled = True
            bg_id = launch.bg_id
            launch.cancel_pending = bg_id is None
        if bg_id is not None:
            self.stop(bg_id)
        self.history.append("dispatch-cancelled", id=id, by=by)
        return True

    def reconcile(self, sessions: list) -> None:
        stops = []
        with self._lock:
            by_name = {s.name: s for s in sessions if s.name}
            for launch in self._launches.values():
                s = by_name.get(launch.name) if launch.session_id is None else None
                if s is None or not s.bg_id:
                    continue
                launch.session_id, launch.bg_id = s.session_id, s.bg_id
                if launch.cancel_pending:
                    launch.cancel_pending = False
                    stops.append(s.bg_id)
        for bg_id in stops:
            self.stop(bg_id)

    def running(self) -> int:
        with self._lock:
            return self._running()

    def notices(self) -> list[Launch]:
        with self._lock:
            now = self.clock()
            return [replace(l) for l in self._launches.values()
                    if not l.cancelled and now <= l.started_at + CANCEL_WINDOW_S]

    def _expired(self, card: OverCap) -> bool:
        return self.clock() - card.created_at > OVERCAP_TTL_S

    def overcaps(self) -> list[OverCap]:
        with self._lock:
            for card_id in [o.id for o in self._overcaps.values() if o.decision is None and self._expired(o)]:
                del self._overcaps[card_id]
            return [replace(o) for o in self._overcaps.values() if o.decision is None]

    def model_of(self, session_id: str) -> str | None:
        with self._lock:
            return next((l.model for l in self._launches.values()
                         if l.session_id is not None and l.session_id == session_id), None)
