import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from petorch.atlas import AnimationSet, Atlas, Row

_ROWS = [("idle", 6), ("running-right", 8), ("running-left", 8), ("waving", 4), ("jumping", 5),
         ("failed", 8), ("waiting", 6), ("running", 6), ("review", 6), ("look-row-9", 8),
         ("look-row-10", 8)]


def popup_title(popup) -> str:
    """Full title, before eliding to the label width."""
    return popup.title_label()._full


@pytest.fixture
def fixtures() -> Path:
    return Path(__file__).parent / "fixtures"


@pytest.fixture
def base_atlas(fixtures) -> Atlas:
    rows = {s: Row(s, i, n) for i, (s, n) in enumerate(_ROWS)}
    return Atlas(fixtures / "pet_request.json", 8, 192, 208, rows)


@pytest.fixture
def extra_atlas_with_sleep(fixtures) -> Atlas:
    return Atlas(fixtures / "pet_request.json", 8, 192, 208, {"sleep": Row("sleep", 0, 4)})


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def animations(tmp_path) -> AnimationSet:
    names = ["idle", "running", "running-left", "running-right", "waving", "jumping"]
    img = QImage(8 * 192, len(names) * 208, QImage.Format_ARGB32)
    img.fill(QColor(0, 0, 0, 0))
    for i in range(len(names)):
        for x in range(8 * 192):
            for y in (i * 208 + 10, i * 208 + 11):
                img.setPixelColor(x, y, QColor(200, 50, 50, 255))
    sheet = tmp_path / "sheet.png"
    img.save(str(sheet))
    rows = {n: Row(n, i, 6) for i, n in enumerate(names)}
    return AnimationSet(Atlas(sheet, 8, 192, 208, rows))


# --- broker helpers ---
import json
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from petorch.approvals import ApprovalQueue
from petorch.broker import Broker
from petorch.history import History
from petorch.sessions import SessionTable

TOKEN = "test-token"


@dataclass
class Resp:
    status: int
    body: bytes

    def json(self):
        return json.loads(self.body)

    @property
    def text(self) -> str:
        return self.body.decode("utf-8")


def _send(broker, path, data=None):
    req = urllib.request.Request(f"http://127.0.0.1:{broker.port}{path}", data=data,
                                 method="GET" if data is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return Resp(r.status, r.read())
    except urllib.error.HTTPError as e:
        return Resp(e.code, e.read())


def post_raw(broker, path, data: bytes) -> Resp:
    return _send(broker, path, data)


def post(broker, path, obj) -> Resp:
    return _send(broker, path, json.dumps(obj).encode("utf-8"))


def get(broker, path) -> Resp:
    return _send(broker, path)


def wait_until(pred, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.01)
    return False


def start_permission_request_in_thread(broker, session_id, command):
    out = {}
    t = threading.Thread(target=lambda: out.update(r=post(broker, f"/h/{TOKEN}/PermissionRequest", {
        "session_id": session_id, "cwd": "x", "tool_name": "Bash", "tool_input": {"command": command}})))
    t.start()

    def join() -> Resp:
        t.join(10)
        return out["r"]
    return join


@pytest.fixture
def pet_app(app, tmp_path, monkeypatch):
    from petorch import app as app_mod, costs
    from petorch.costs import CostMeter
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    cfg = tmp_path / "roaming" / "pet-orchestrator"
    cfg.mkdir(parents=True)
    (cfg / "config.json").write_text(json.dumps({"port": 0, "pet_meta": str(tmp_path / "none.json"),
                                                  "pet_sheet": str(tmp_path / "none.png"), "scale": 99,
                                                  "daily_cost_warn_usd": 7.5}), "utf-8")
    hotkeys = []
    monkeypatch.setattr(app_mod, "register_hotkey", lambda spec, cb: hotkeys.append(cb) or True)
    monkeypatch.setattr(app_mod, "read_agents", lambda: [])
    monkeypatch.setattr(costs, "default", CostMeter(which=lambda n: None))
    from fakes import FakeRunner
    sent_texts, launched, stopped, tg_launched, runner = [], [], [], [], FakeRunner([])
    monkeypatch.setattr(app_mod, "telegram_sender", lambda: lambda text: (sent_texts.append(text), True)[1])
    monkeypatch.setattr(app_mod, "run_launch", lambda argv, cwd: (launched.append((argv, cwd)), 0)[1])
    monkeypatch.setattr(app_mod, "run_stop", stopped.append)
    monkeypatch.setattr(app_mod, "git_toplevel", lambda p: None)
    monkeypatch.setattr(app_mod, "chat_runner", runner)
    monkeypatch.setattr(app_mod, "tg_launch", lambda model, **kw: tg_launched.append((model, kw)) or True)
    monkeypatch.setattr(app_mod, "foreground_exe", lambda: "chrome.exe")
    monkeypatch.setattr(app_mod, "idle_seconds", lambda: 0.0)
    a = app_mod.PetApp(app)
    a.dispatcher.root = tmp_path / "work"
    a.launched, a.runner, a.tg_launched, a.sent_texts, a.hotkeys = launched, runner, tg_launched, sent_texts, hotkeys
    yield a
    a.timer.stop()
    a.shutdown()
    for w in (a.pet, a.popup, a.panel):
        w.hide()


@pytest.fixture
def broker(tmp_path):
    b = Broker(TOKEN, SessionTable(), ApprovalQueue(), History(tmp_path), port=0)
    b.start()
    yield b
    b.stop()


@pytest.fixture
def full_broker(tmp_path):
    from petorch.alerts import Alerts
    from petorch.dispatch import Dispatcher
    from petorch.msgqueue import MessageQueue
    table, history = SessionTable(), History(tmp_path)
    sent_texts, launched, stopped = [], [], []

    def sender(text):
        sent_texts.append(text)
        return b.send_ok

    def launch(argv, cwd):
        launched.append((argv, cwd))
        return 0

    alerts = Alerts(sender, lambda: False, history)
    b = Broker(TOKEN, table, ApprovalQueue(), history, port=0, alerts=alerts,
               messages=MessageQueue(send=lambda sock, tok, texts: True))
    b.send_ok, b.sent_texts, b.launched, b.stopped = True, sent_texts, launched, stopped
    b.dispatcher = Dispatcher(table, history, alerts, cap=lambda: 20, paused=lambda: b.paused, launch=launch,
                              stop=stopped.append, toplevel=lambda p: None, root=tmp_path / "work")
    b.start()
    yield b
    b.stop()
