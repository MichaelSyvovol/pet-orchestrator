import logging
import logging.handlers
import sys
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QTimer, Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication

from petorch import costs, focus
from petorch.approvals import ApprovalQueue
from petorch.atlas import AnimationSet, AtlasError, load_atlas
from petorch.broker import Broker
from petorch.config import Settings, app_dirs, hook_token, load_settings, save_window_pos
from petorch.digest import POLL_MS, DigestTrigger, build_digest, idle_seconds, last_digest_date
from petorch.eyes import eye_angle, target_session
from petorch.history import History
from petorch.hotkey import register_hotkey
from petorch.reactions import CELEBRATE_S, WAVE_S, CelebrateDetector, Transient, needs_confetti, pick_state
from petorch.sessions import AgentsError, HookEvent, SessionTable, read_agents
from petorch.stale import StaleAlerts, stale_text
from petorch.state import aggregate
from petorch.tracker import ACTIVE, InboxTracker
from petorch.ui.bubble import Bubble
from petorch.ui.confetti import Confetti
from petorch.ui.inbox_panel import InboxPanel
from petorch.ui.notice import Notice
from petorch.ui.pet_window import PetWindow
from petorch.ui.sprite import SpriteView
from petorch.ui.tray import Tray

log = logging.getLogger(__name__)
TOKEN_MISMATCH = "hook token mismatch — re-run python -m petorch.hook_settings"
QUIET_KINDS = ("approval", "overcap")
MINIMIZED_XY = -32000


class _Bridge(QObject):
    changed = Signal()
    polled = Signal(object, object)
    celebrate = Signal()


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
        self.quiet = False
        self.transient = Transient()
        self.stale_alerts = StaleAlerts()
        self.detector = CelebrateDetector(s.test_patterns)
        self._angle: float | None = None
        self._look_target: str | None = None
        self._look_since = time.monotonic()
        self.bridge = _Bridge()
        self.bridge.changed.connect(self.refresh, Qt.QueuedConnection)
        self.bridge.polled.connect(self._apply_poll, Qt.QueuedConnection)
        self.bridge.celebrate.connect(self.celebrate, Qt.QueuedConnection)

        animations, atlas_errors = load_animations(s)
        self.animations = animations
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
        self.notice, self.confetti = Notice(), Confetti()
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
            self.broker.on_hook = self._on_hook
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
        self.digest = DigestTrigger(idle_seconds, last_date=last_digest_date(self.history, date.today()))
        self.eye_timer = QTimer(interval=1000)
        self.eye_timer.timeout.connect(self._look)
        self.eye_timer.start()
        self.digest_timer = QTimer(interval=POLL_MS)
        self.digest_timer.timeout.connect(self._digest_tick)
        self.digest_timer.start()
        self.pet.show()
        self.poll()
        self.transient.show("waving", WAVE_S)
        self._refresh_after(WAVE_S)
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

    def _refresh_after(self, seconds: float) -> None:
        QTimer.singleShot(int(seconds * 1000) + 50, self.refresh)

    def _alert(self, kind: str, text: str) -> None:
        pass

    def _on_hook(self, ev: HookEvent) -> None:
        if self.detector.observe(ev):
            self.bridge.celebrate.emit()

    def set_quiet(self, on: bool) -> None:
        self.quiet = on
        self.refresh()

    def celebrate(self) -> None:
        self.transient.show("celebrate", CELEBRATE_S)
        if needs_confetti(self.animations):
            self.confetti.burst(self.pet.frameGeometry())
        self._refresh_after(CELEBRATE_S)
        self.refresh()

    def _look(self) -> None:
        angle = None
        if self.pet._prev_state is None and self.transient.current() is None:
            target = target_session(self.table.sessions(), self.approvals.pending())
            tid = target.session_id if target else None
            if tid != self._look_target:
                self._look_target, self._look_since = tid, time.monotonic()
            state = self.pet.sprite.state
            rect = focus.window_rect(target.pid) if target and state == "waiting" else None
            if rect and rect[0] <= MINIMIZED_XY and rect[1] <= MINIMIZED_XY:
                rect = None
            c, cursor = self.pet.frameGeometry().center(), QCursor.pos()
            angle = eye_angle(state, (c.x(), c.y()), rect, (cursor.x(), cursor.y()),
                              time.monotonic() - self._look_since, self.pet.screen().devicePixelRatio())
        if angle != self._angle:
            self._angle = angle
            self.pet.sprite.look_at(angle)

    def _digest_tick(self) -> None:
        if not self.digest.poll():
            return
        today = date.today()
        yesterday = today - timedelta(days=1)
        cost = costs.default.summary(yesterday)
        items = self.tracker.items(self.table, self.approvals, time.time())
        lines = ["Good morning", *build_digest(self.history.read(yesterday) + self.history.read(today), items,
                                               cost.usd if cost.updated_at else None)]
        self.history.append("digest", quiet=self.quiet)
        if not self.quiet:
            self.transient.show("waving", WAVE_S)
            self._show_notice(lines)
            self._refresh_after(WAVE_S)
            self.refresh()
        self._alert("digest", "\n".join(lines))

    def _show_notice(self, lines: list[str]) -> None:
        anchor = self.pet.frameGeometry()
        self.notice.show_lines(lines, anchor)
        area = self.pet.screen().availableGeometry()
        g = self.notice.frameGeometry()
        y = g.y() if g.bottom() <= area.bottom() else anchor.top() - g.height()
        self.notice.move(min(max(g.x(), area.left()), area.right() + 1 - g.width()),
                         min(max(y, area.top()), area.bottom() + 1 - g.height()))

    def refresh(self) -> None:
        if self._down:
            return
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
            self.pet.sprite.set_state(pick_state(state, self.transient.current()))
        self.pet.set_badge(len(items))
        self.bubble.show_items([i for i in items if i.kind in QUIET_KINDS] if self.quiet else items)
        self._place_bubble()
        self.panel.set_items(items)
        self.panel.set_sessions(sessions)
        for item in self.stale_alerts.new(items):
            self._alert("stale", stale_text(item, self.settings.stale_minutes))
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
        self.eye_timer.stop()
        self.digest_timer.stop()
        if self.broker:
            self.broker.stop()
        self.tray.hide()
        self.notice.hide()
        self.confetti.hide()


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
