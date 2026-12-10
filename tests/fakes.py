import json
import threading


def init(sid, model):
    return {"type": "system", "subtype": "init", "session_id": sid, "model": model}


def delta(t):
    return {
        "type": "stream_event",
        "event": {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": t}},
    }


def assistant_text(t, model="claude-haiku-5-5"):
    return {"type": "assistant", "message": {"model": model, "role": "assistant", "content": [{"type": "text", "text": t}]}}


def tool_use():
    return {
        "type": "assistant",
        "message": {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {}}]},
    }


class FakeProc:
    def __init__(self, events, code=0, gate=None, on_wait=None):
        self.events, self.code, self.gate = events, code, gate
        self.killed = False
        self.waited = False
        self._on_wait = on_wait
        self.stdout = self._lines()

    def _lines(self):
        if self.gate is not None:
            self.gate.wait(10)
        for e in self.events:
            yield e if isinstance(e, str) else json.dumps(e) + "\n"

    def wait(self, timeout=None):
        self.waited = True
        if self._on_wait:
            self._on_wait()
            self._on_wait = None
        return self.code

    def kill(self):
        self.killed = True
        if self.gate is not None:
            self.gate.set()


class FakeRunner:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []
        self.envs = []
        self.procs = []
        self.max_concurrent = 0
        self._active = 0
        self._lock = threading.Lock()

    def _done(self):
        with self._lock:
            self._active -= 1

    def __call__(self, argv, cwd, stdin, env=None):
        with self._lock:
            self.calls.append((list(argv), cwd, stdin))
            self.envs.append(env)
            self._active += 1
            self.max_concurrent = max(self.max_concurrent, self._active)
            item = self.script.pop(0)
        events, code, gate = item if isinstance(item, tuple) else (item, 0, None)
        proc = FakeProc(events, code, gate, on_wait=self._done)
        self.procs.append(proc)
        return proc


def result(ok, text, sid):
    return {
        "type": "result",
        "subtype": "success",
        "is_error": not ok,
        "result": text,
        "session_id": sid,
    }
