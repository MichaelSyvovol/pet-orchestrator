import logging
import sys
import threading
import time
from dataclasses import replace
from datetime import datetime

from PySide6.QtCore import QObject, QPoint, QTimer, Qt, Signal
from PySide6.QtWidgets import QApplication

from petorch import focus
from petorch.approvals import ApprovalQueue
from petorch.atlas import AnimationSet, AtlasError, load_atlas
from petorch.broker import Broker
from petorch.config import app_dirs, hook_token, load_settings, save_settings
from petorch.history import History
from petorch.hotkey import register_hotkey
from petorch.inbox import build_inbox_items
from petorch.sessions import AgentsError, SessionTable, read_agents
from petorch.state import aggregate
from petorch.ui.bubble import Bubble
from petorch.ui.inbox_panel import InboxPanel
from petorch.ui.pet_window import PetWindow
from petorch.ui.sprite import SpriteView
from petorch.ui.tray import Tray

log = logging.getLogger(__name__)


class _Bridge(QObject):
    changed = Signal()  # emitted from broker handler threads, delivered on the Qt thread
    polled = Signal(object, object)  # (entries | None, error | None)


class PetApp:
    def __init__(self, qapp: QApplication) -> None:
        self.qapp = qapp
        dirs = app_dirs()
        self.config_path = dirs.config_dir / "config.json"
        self.settings = load_settings(self.config_path)
        s = self.settings
        self.table, self.approvals = SessionTable(), ApprovalQueue()
        self.history = History(dirs.data_dir, s.history_days)
        self.history.prune()
        self.finished: set[str] = set()
        self.seen_skipped: set[str] = set()
        self._prev: dict[str, str] = {}
        self._idle_since: datetime | None = datetime.now()
        self._polling = False
        self.bridge = _Bridge()
        self.bridge.changed.connect(self.refresh, Qt.QueuedConnection)
        self.bridge.polled.connect(self._apply_poll, Qt.QueuedConnection)

        animations, atlas_error = None, None
        try:
            base = load_atlas(s.pet_meta, s.pet_sheet)
            extra = load_atlas(s.extra_meta, s.extra_sheet) if s.extra_meta and s.extra_sheet else None
            animations = AnimationSet(base, extra)
        except AtlasError as e:
            atlas_error = str(e)
        self.pet = PetWindow(SpriteView(animations, s.scale), s)
        self.pet.moved.connect(self._moved)
        self.pet.clicked.connect(self.toggle_inbox)
        self.bubble = Bubble()
        self.bubble.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.panel = InboxPanel()
        self.panel.setWindowTitle("Pet Orchestrator")
        for w in (self.bubble, self.panel):
            w.decided.connect(self._decide)
            w.open_session.connect(self._open_session)

        self.tray = Tray()
        self.tray.show_action.triggered.connect(self.pet.show)
        self.tray.quit_action.triggered.connect(self.quit)
        self.tray.show()
        self.errors: list[str] = [atlas_error] if atlas_error else []

        self.approvals.on_change = self.bridge.changed.emit
        self.broker = Broker(hook_token(dirs.config_dir), self.table, self.approvals, self.history,
                             port=s.port, approval_timeout_s=s.approval_timeout_s,
                             on_change=self.bridge.changed.emit)
        try:
            self.broker.start()
        except OSError as e:
            self.errors.append(f"broker not started (port {s.port}): {e}; approvals are off")
        self.tray.set_error("; ".join(self.errors) or None)

        if not register_hotkey(s.hotkey, self.open_inbox):
            log.warning("hotkey %s not registered", s.hotkey)
        self.timer = QTimer(interval=max(250, int(s.poll_seconds * 1000)))
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.pet.show()
        self.poll()
        self.refresh()

    # --- polling ---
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
            self.table.apply_agents(entries, time.time())
        else:
            self.table.apply_error(error)
        self.refresh()

    # --- state to UI ---
    def refresh(self) -> None:
        now = time.time()
        sessions = self.table.sessions()
        live = {s.session_id: s.status for s in sessions}
        for sid, status in live.items():
            if status == "idle" and self._prev.get(sid) == "busy":
                self.finished.add(sid)
            elif status != "idle":
                self.finished.discard(sid)
        self._prev = live
        self.finished &= live.keys()
        pending = self.approvals.pending()
        items = build_inbox_items(self.table, self.approvals, now, self.settings.stale_minutes,
                                  self.finished, self.seen_skipped)
        busy = any(st != "idle" for st in live.values())
        if busy:
            self._idle_since = None
        elif self._idle_since is None:
            self._idle_since = datetime.now()
        state = aggregate(sessions, len(pending), len(self.finished), datetime.now(), self._idle_since)
        self.pet.sprite.set_state(state)
        self.pet.set_badge(len(pending))
        self.bubble.show_items(items)
        if self.bubble.isVisible():
            self.bubble.adjustSize()
            self.bubble.move(self.pet.x(), max(0, self.pet.y() - self.bubble.height()))
        self.panel.set_items(items)
        self.panel.set_sessions(sessions)
        err = [*self.errors, *([self.table.last_error] if self.table.last_error else [])]
        self.tray.set_error("; ".join(err) or None)

    def open_inbox(self) -> None:
        self.pet.show()
        self.finished.clear()
        self.seen_skipped.update(a.request_id for a in self.approvals.auto_skipped())
        self.refresh()
        self.panel.show()
        self.panel.raise_()
        self.panel.activateWindow()

    def toggle_inbox(self) -> None:
        self.panel.hide() if self.panel.isVisible() else self.open_inbox()

    # --- actions ---
    def _decide(self, request_id: str, decision: str) -> None:
        self.approvals.decide(request_id, decision, by="pet")

    def _open_session(self, sid: str) -> None:
        s = self.table.get(sid)
        if s is None or focus.go_to(s) == "failed":
            self.tray.showMessage("Pet Orchestrator", "Could not open that session.")

    def _moved(self, pos: QPoint) -> None:
        self.settings = replace(self.settings, window_pos=(pos.x(), pos.y()))

    def quit(self) -> None:
        self.broker.stop()  # releases held requests as 503 so Claude shows its own prompt
        try:
            save_settings(self.settings, self.config_path)
        except OSError as e:
            log.error("could not save settings: %s", e)
        self.tray.hide()
        self.qapp.quit()


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    qapp = QApplication(sys.argv)
    qapp.setQuitOnLastWindowClosed(False)
    app = PetApp(qapp)  # noqa: F841 keep alive
    return qapp.exec()


if __name__ == "__main__":
    sys.exit(main())
