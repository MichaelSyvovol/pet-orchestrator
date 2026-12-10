import contextlib
import json
import os
import re
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from petorch.history import History
from petorch.inbox import InboxItem
from petorch.streamjson import StreamParser, TurnState, apply, fallback_worthy

INSTRUCTIONS = Path(__file__).with_name("prompts") / "orchestrator.md"
DIGEST_PLACEHOLDER = "(no digest yet)"
ORCH_CWD = r"D:\work"
ORCH_NAME = "orchestrator"
TURN_TIMEOUT_S = 900
STREAM_FLAGS = ["-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages"]
ORCH_FLAGS = ["--permission-mode", "dontAsk", "--tools", "Bash", "--allowedTools", "Bash(petctl *)"]
NO_RETRY_RE = re.compile(r"Workspace not trusted|requires --verbose")


def scripts_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    return env


def popen_runner(argv: list[str], cwd: str, stdin_text: str):
    proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace",
                            creationflags=subprocess.CREATE_NO_WINDOW, env=scripts_env())
    with contextlib.suppress(OSError):
        proc.stdin.write(stdin_text)
        proc.stdin.close()
    return proc


def turn_argv(model: str, session_id: str | None, instructions: Path) -> list[str]:
    return ["claude", *STREAM_FLAGS, *(["--resume", session_id] if session_id else []), "-n", ORCH_NAME,
            "--model", model, "--append-system-prompt-file", str(instructions), *ORCH_FLAGS]


def inbox_lines(items: list[InboxItem]) -> list[str]:
    return [f"{i.kind}: {i.title} ({i.folder})" + (f" #{i.request_id}" if i.request_id else "") for i in items]


def build_handoff(day: date, previous: str | None, inbox: list[str], digest: str) -> str:
    return (f"Handoff for {day.isoformat()} (new orchestrator session for today).\n"
            f"Previous orchestrator session: {previous or 'none'}.\nOpen inbox:\n"
            + ("\n".join(f"- {l}" for l in inbox) or "- nothing") + f"\nDigest:\n{digest}")


@dataclass(frozen=True)
class TurnResult:
    ok: bool
    text: str
    model: str
    fell_back: bool
    error: str | None
    session_id: str | None


@dataclass(frozen=True)
class _Run:
    ok: bool
    text: str
    error: str | None
    session_id: str | None
    retry: bool


class ChatSession:
    def __init__(self, state_path: Path, history: History, *, model: Callable[[], str],
                 fallback_model: Callable[[], str], inbox: Callable[[], list[str]],
                 on_text: Callable[[str], None], on_done: Callable[[TurnResult], None], runner=popen_runner,
                 instructions: Path = INSTRUCTIONS, cwd: str = ORCH_CWD,
                 clock: Callable[[], datetime] = datetime.now, turn_timeout_s: float = TURN_TIMEOUT_S):
        self.state_path = Path(state_path)
        self.history = history
        self.model = model
        self.fallback_model = fallback_model
        self.inbox = inbox
        self.on_text = on_text
        self.on_done = on_done
        self.runner = runner
        self.instructions = instructions
        self.cwd = cwd
        self.clock = clock
        self.turn_timeout_s = turn_timeout_s
        self.digest_provider: Callable[[], str] = lambda: DIGEST_PLACEHOLDER
        self.fallback_active = False
        self._lock = threading.Lock()
        self._queue: list[str] = []
        self._worker: threading.Thread | None = None

    @property
    def busy(self) -> bool:
        with self._lock:
            return self._worker is not None

    @property
    def queued(self) -> int:
        with self._lock:
            return len(self._queue)

    def session_ids(self) -> set[str]:
        st = self._state()
        return {x for x in (st.get("session_id"), st.get("previous")) if x} if st else set()

    def submit(self, text: str) -> None:
        with self._lock:
            self._queue.append(text)
            if self._worker is None:
                self._worker = threading.Thread(target=self._loop, name="orchestrator-chat", daemon=True)
                self._worker.start()

    def _loop(self) -> None:
        while True:
            with self._lock:
                if not self._queue:
                    self._worker = None
                    return
                texts, self._queue = self._queue, []
            try:
                self._turn("\n\n".join(texts))
            except Exception as e:
                with contextlib.suppress(Exception):
                    self.on_done(TurnResult(False, "", "", False, f"turn failed: {type(e).__name__}", None))

    def _state(self) -> dict | None:
        try:
            st = json.loads(self.state_path.read_text("utf-8"))
        except (OSError, ValueError):
            return None
        if not (isinstance(st, dict) and isinstance(st.get("date"), str) and isinstance(st.get("session_id"), str)
                and st["session_id"] and isinstance(st.get("previous"), (str, type(None)))):
            return None
        return st

    def _turn(self, texts: str) -> None:
        today = self.clock().date()
        st = self._state()
        old_id = st["session_id"] if st else None
        fresh = not st or st["date"] != today.isoformat()
        resume = None if fresh else old_id
        prompt = (build_handoff(today, old_id, self.inbox(), self.digest_provider()) + "\n\n" + texts
                  if fresh else texts)
        model = self.model()
        run = self._run(model, resume, prompt)
        fell_back = False
        if run.ok:
            self.fallback_active = False
        elif run.retry and self.fallback_model() != model:
            model, fell_back = self.fallback_model(), True
            run = self._run(model, resume, prompt)
            if run.ok:
                self.fallback_active = True
        if fresh and run.session_id:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(json.dumps(
                {"date": today.isoformat(), "session_id": run.session_id, "previous": old_id}), "utf-8")
            self.history.append("orchestrator-session", session_id=run.session_id, previous=old_id,
                                date=today.isoformat())
        self.history.append("chat-turn", model=model, ok=run.ok, fell_back=fell_back)
        self.on_done(TurnResult(run.ok, run.text, model, fell_back, run.error, run.session_id))

    def _run(self, model: str, resume: str | None, prompt: str) -> _Run:
        try:
            proc = self.runner(turn_argv(model, resume, self.instructions), self.cwd, prompt)
        except OSError as e:
            return _Run(False, "", f"claude could not start: {type(e).__name__}", None, False)
        st, parser = TurnState(), StreamParser()
        timed_out = threading.Event()

        def kill() -> None:
            timed_out.set()
            proc.kill()

        timer = threading.Timer(self.turn_timeout_s, kill)
        timer.daemon = True
        timer.start()
        code = None
        try:
            for line in proc.stdout:
                self._feed(parser.feed(line), st)
            self._feed(parser.finish(), st)
            code = proc.wait()
        finally:
            timer.cancel()
            with contextlib.suppress(Exception):
                if code is None:
                    proc.kill()
                proc.stdout.close()
        if timed_out.is_set():
            return _Run(False, st.text, f"turn timed out after {self.turn_timeout_s} s", st.session_id, False)
        if st.done and not st.is_error and code == 0:
            return _Run(True, st.text, None, st.session_id, False)
        launch = NO_RETRY_RE.search(st.error_text + "\n" + "\n".join(parser.noise))
        if launch:
            return _Run(False, st.text, f"claude could not run: {launch.group(0)}", st.session_id, False)
        error = st.error_text if st.is_error and st.error_text else f"claude exited with code {code}"
        return _Run(False, st.text, error, st.session_id, fallback_worthy(st, code, parser.noise))

    def _feed(self, events: list[dict], st: TurnState) -> None:
        for ev in events:
            text = apply(ev, st)
            if text:
                self.on_text(text)
