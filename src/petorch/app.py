import logging
import logging.handlers
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QTimer, Qt, Signal
from PySide6.QtWidgets import QApplication

from petorch import focus
from petorch.approvals import ApprovalQueue
from petorch.atlas import AnimationSet, AtlasError, load_atlas
from petorch.broker import Broker
from petorch.config import Settings, app_dirs, hook_token, load_settings, save_window_pos
from petorch.history import History
from petorch.hotkey import register_hotkey
from petorch.sessions import AgentsError, SessionTable, read_agents
from petorch.state import aggregate
from petorch.tracker import ACTIVE, InboxTracker
from petorch.ui.bubble import Bubble
from petorch.ui.inbox_panel import InboxPanel
from petorch.ui.pet_window import PetWindow
from petorch.ui.sprite import SpriteView
from petorch.ui.tray import Tray

log = logging.getLogger(__name__)
TOKEN_MISMATCH = "hook token mismatch — re-run python -m petorch.hook_settings"


class _Bridge(QObject):
    changed = Signal()
    polled = Signal(object, object)


def load_animations(s: Settings) -> tuple[AnimationSet | None, list[str]]:
    try:
        base = load_atlas(s.pet_meta, s.pet_sheet)
    except AtlasError as e:
        return None, [str(e)]
    if not (s.extra_meta and s.extra_sheet):
        return AnimationSet(base), []
    try:
        return AnimationSet(base, load_atlas(s.extra_meta, s.extra_sheet)), []
    except AtlasError as e:
        return AnimationSet(base), [str(e)]


class PetApp:
    def __init__(self, qapp: QApplication) -> None:
        self.qapp = qapp
        dirs = app_dirs()
        self.config_path = dirs.config_dir / "config.json"
        self.errors: list[str] = []
        self.settings = load_settings(self.config_path, self.errors)
        s = self.settings
        self.table, self.approvals = SessionTable(), ApprovalQueue()
        self.history = History(dirs.data_dir, s.history_days)
        try:
            self.history.prune()
        except OSError as e:
            self.errors.append(f"history: {e}")
        self.tracker = InboxTracker(s.stale_minutes)
        self._down = False
        self._idle_since: datetime | None = datetime.now()
        self._polling = False
        self.bridge = _Bridge()
        self.bridge.changed.connect(self.refresh, Qt.QueuedConnection)
        self.bridge.polled.connect(self._apply_poll, Qt.QueuedConnection)

        animations, atlas_errors = load_animations(s)
        self.pet = PetWindow(SpriteView(animations, s.scale), s)
        self.pet.moved.connect(self._moved)
        self.pet.relocated.connect(self._place_bubble)
        self.pet.clicked.connect(self.toggle_inbox)
        self.bubble = Bubble()
        self.bubble.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                                   | Qt.WindowDoesNotAcceptFocus)
        self.panel = InboxPanel()
        for w in (self.bubble, self.panel):
            w.setAttribute(Qt.WA_ShowWithoutActivating)
        self.panel.setWindowTitle("Pet Orchestrator")
        for w in (self.bubble, self.panel):
            w.decided.connect(self._decide)
            w.open_session.connect(self._open_session)

        self.tray = Tray()
        self.tray.show_action.triggered.connect(self.pet.show)
        self.tray.quit_action.triggered.connect(self.quit)
        self.tray.show()
        self.errors.extend(atlas_errors)

        self.approvals.on_change = self.bridge.changed.emit
        self.broker: Broker | None = None
        try:
            token = hook_token(dirs.config_dir)
            if not token:
                (dirs.config_dir / "hook-token").unlink()
                token = hook_token(dirs.config_dir)
            self.broker = Broker(token, self.table, self.approvals, self.history, port=s.port,
                                 approval_timeout_s=s.approval_timeout_s, on_change=self.bridge.changed.emit)
            self.broker.start()
        except (OSError, ValueError) as e:
            self.broker = None
            self.errors.append(f"broker not started (port {s.port}): {e}; approvals are off")
        if not register_hotkey(s.hotkey, self.open_inbox):
            self.errors.append(f"hotkey {s.hotkey} not registered")
        self.tray.set_error("; ".join(self.errors) or None)
        qapp.aboutToQuit.connect(self.shutdown)

        self.timer = QTimer(interval=max(250, int(s.poll_seconds * 1000)))
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.pet.show()
        self.poll()
        self.refresh()

    def poll(self) -> None:
        if self._polling:
            return
        self._polling = True

        def work() -> None:
            try:
                self.bridge.polled.emit(read_agents(), None)
            except AgentsError as e:
                self.bridge.polled.emit(None, str(e))
            except Exception as e:
                self.bridge.polled.emit(None, repr(e))

        threading.Thread(target=work, daemon=True).start()

    def _apply_poll(self, entries, error) -> None:
        self._polling = False
        if error is None:
            self.table.apply_agents(entries, time.time(), {a.session_id for a in self.approvals.pending()})
        else:
            self.table.apply_error(error)
        self.refresh()

    def _place_bubble(self) -> None:
        if self.bubble.isVisible():
            self.bubble.adjustSize()
            self.bubble.move(self.pet.x(), max(0, self.pet.y() - self.bubble.height()))

    def refresh(self) -> None:
        now = time.time()
        sessions = self.table.sessions()
        self.tracker.observe(sessions)
        pending = self.approvals.pending()
        items = self.tracker.items(self.table, self.approvals, now)
        if any(s.status in ACTIVE for s in sessions):
            self._idle_since = None
        elif self._idle_since is None:
            self._idle_since = datetime.now()
        if self.pet._prev_state is None:
            s = self.settings
            state = aggregate(sessions, len(pending), len(self.tracker.finished), datetime.now(), self._idle_since,
                              s.sleep_start_hour, s.sleep_end_hour, s.sleep_idle_minutes)
            self.pet.sprite.set_state(state)
        self.pet.set_badge(len(items))
        self.bubble.show_items(items)
        self._place_bubble()
        self.panel.set_items(items)
        self.panel.set_sessions(sessions)
        err = [*self.errors, *([self.table.last_error] if self.table.last_error else [])]
        if self.broker and self.broker.forbidden:
            err.append(TOKEN_MISMATCH)
        self.tray.set_error("; ".join(err) or None)

    def open_inbox(self) -> None:
        self.pet.show()
        self.refresh()
        self.tracker.mark_seen(self.approvals)
        self.panel.show()
        self.panel.raise_()

    def toggle_inbox(self) -> None:
        self.panel.hide() if self.panel.isVisible() else self.open_inbox()

    def _decide(self, request_id: str, decision: str) -> None:
        self.approvals.decide(request_id, decision, by="pet")

    def _open_session(self, sid: str) -> None:
        s = self.table.get(sid)
        if s is None or focus.go_to(s) == "failed":
            self.tray.showMessage("Pet Orchestrator", "Could not open that session.")

    def _moved(self, pos: QPoint) -> None:
        if not save_window_pos(self.config_path, (pos.x(), pos.y())):
            log.error("could not save window position to %s", self.config_path)
            message = f"could not save window position to {self.config_path}"
            if message not in self.errors:
                self.errors.append(message)
            self.refresh()

    def quit(self) -> None:
        self.qapp.quit()

    def shutdown(self) -> None:
        if self._down:
            return
        self._down = True
        if self.broker:
            self.broker.stop()
        self.tray.hide()


def setup_logging(data_dir: Path) -> logging.handlers.RotatingFileHandler:
    data_dir.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(data_dir / "pet.log", maxBytes=1024 * 1024, backupCount=3,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    return handler


def main() -> int:
    setup_logging(app_dirs().data_dir)
    qapp = QApplication(sys.argv)
    qapp.setQuitOnLastWindowClosed(False)
    pet = PetApp(qapp)
    code = qapp.exec()
    pet.shutdown()
    return code


if __name__ == "__main__":
    sys.exit(main())
