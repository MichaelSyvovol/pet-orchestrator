import logging
import json
import logging.handlers
import re
import sys
import threading
import time
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QSignalBlocker, QTimer, Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox

from petorch import autostart, costs, focus, pets, tg_launcher, voice
from petorch.alerts import Alerts, telegram_sender
from petorch.approvals import ApprovalQueue
from petorch.atlas import AnimationSet, AtlasError, load_atlas
from petorch.broker import Broker
from petorch.config import PET_PATHS, Settings, app_dirs, hook_token, load_settings, save_setting, save_window_pos
from petorch.costs import NPX_TIMEOUT_S
from petorch.costwarn import CostWatch
from petorch.dispatch import Dispatcher, git_toplevel, run_launch, run_stop
from petorch.digest import POLL_MS, DigestTrigger, build_digest, idle_seconds, last_digest_date
from petorch.eyes import LOOK_FOR_S, LOOK_PERIOD_S, eye_angle, target_session
from petorch.focus import foreground_exe, is_quiet_app
from petorch.history import History
from petorch.hotkey import register_hotkey
from petorch.inbox import InboxItem, build_extra_items
from petorch.msgqueue import MessageQueue
from petorch.notify import Dismissals, PopupQueue, split, timeout_s
from petorch.orchestrator import DIGEST_PLACEHOLDER, ChatSession, TurnResult, inbox_lines, popen_runner
from petorch.reactions import (CELEBRATE_S, PAW_S, WAVE_S, CelebrateDetector, Transient, needs_confetti,
                               pick_state)
from petorch.sessions import AgentsError, HookEvent, SessionTable, read_agents
from petorch.stale import STATUS_QUESTION, StaleAlerts, stale_text
from petorch.state import aggregate
from petorch.tracker import ACTIVE, InboxTracker
from petorch.ui import theme
from petorch.ui.chat_panel import ChatPanel
from petorch.ui.confetti import Confetti
from petorch.ui.cost_window import CostWindow
from petorch.ui.drop import DropFilter, DropRefused, drop_cwd
from petorch.ui.history_window import HistoryWindow
from petorch.ui.inbox_panel import InboxPanel
from petorch.ui.paw_menu import PawMenus, PawWatcher
from petorch.ui.pet_window import PetWindow
from petorch.ui.popup import SpeechBubble
from petorch.ui.sprite import SpriteView
from petorch.ui.tray import Tray
from petorch.voice import HINT

log = logging.getLogger(__name__)
TOKEN_MISMATCH = "hook token mismatch — re-run python -m petorch.hook_settings"
DECIDABLE = ("approval", "overcap")
MINIMIZED_XY = -32000
ORCH_NAMES = ("orchestrator", "orchestrator-tg")
COST_REFRESH_MS = 300_000
NO_BROKER = "Chat is off: the pet's broker did not start"
TG_START_S = 120
DIGEST_FALLBACK_MS = NPX_TIMEOUT_S * 1000
STATUS_QUEUED = "Status question queued; it is sent when the session can take it."
NO_PAUSE = "Broker is not running; Pause is unavailable."
NO_VOICE = "Could not start voice typing."
COST_UNAVAILABLE = "Cost check unavailable"
IDLE_GATE_S = 60
chat_runner = popen_runner
tg_launch = tg_launcher.launch
dictate_send = voice.send_win_h


class OncePerMinute(logging.Filter):
    def __init__(self, prefix: str, clock=time.monotonic) -> None:
        super().__init__()
        self.prefix, self.clock, self.last = prefix, clock, None

    def filter(self, record: logging.LogRecord) -> bool:
        if not record.getMessage().startswith(self.prefix):
            return True
        now = self.clock()
        if self.last is not None and now - self.last < 60:
            return False
        self.last = now
        return True


class _Bridge(QObject):
    changed = Signal()
    polled = Signal(object, object)
    celebrate = Signal()
    costs_done = Signal()
    chat_text = Signal(str)
    chat_done = Signal(object)
    undecided = Signal(str, str)
    cost_warned = Signal(float, float)
    cost_failed = Signal(str)
    autostart_done = Signal(bool, str)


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
        self.table, self.approvals = SessionTable(dirs.data_dir / "blocked.json"), ApprovalQueue()
        self.history = History(dirs.data_dir, s.history_days)
        try:
            self.history.prune()
        except OSError as e:
            self.errors.append(f"history: {e}")
        self._pruned_on = date.today()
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
        self.bridge.costs_done.connect(self._costs_done, Qt.QueuedConnection)
        self.bridge.chat_text.connect(self._chat_text, Qt.QueuedConnection)
        self.bridge.chat_done.connect(self._chat_done, Qt.QueuedConnection)
        self.bridge.undecided.connect(self._undecided, Qt.QueuedConnection)
        self.bridge.cost_warned.connect(self._cost_warned, Qt.QueuedConnection)
        self.bridge.cost_failed.connect(self._cost_failed, Qt.QueuedConnection)
        self.bridge.autostart_done.connect(self._autostart_done, Qt.QueuedConnection)
        self._celebrated: set[str] = set()
        self._celebrate_lock = threading.Lock()
        self._status_asked: set[tuple[str, float]] = set()
        self._orch_ids: set[str] = set()
        self._digest_due = False
        self._items: list[InboxItem] = []
        self.cost_item: InboxItem | None = None
        self._cost_day: date | None = None
        self._cost_checking = False
        self.digest_item: InboxItem | None = None
        self._digest_day: date | None = None
        self._digest_text = DIGEST_PLACEHOLDER
        self._pump_lock = threading.Lock()
        self._chat_shown = (False, 0)
        self._tg_auto = s.telegram_inbound
        self._tg_asking = False
        self._tg_since: float | None = None

        animations, atlas_errors = load_animations(s)
        self.animations = animations
        self.pet = PetWindow(SpriteView(animations, s.scale), s)
        self.pet.moved.connect(self._moved)
        self.pet.relocated.connect(self._relocated)
        self.pet.clicked.connect(self.toggle_inbox)
        self.paw_menu: QMenu | None = None
        self.paw_menus = PawMenus()
        self.paw_menus.chosen.connect(self._paw_choice)
        self.paw_watcher = PawWatcher(self.pet.sprite)
        self.paw_watcher.raised.connect(self._paw)
        self.drop_filter = DropFilter(self.pet)
        self.drop_filter.dropped.connect(self._dropped)
        self.cost_window = CostWindow()
        self.history_window: HistoryWindow | None = None
        self.popup, self.queue, self.dismissals = SpeechBubble(), PopupQueue(), Dismissals()
        self._gate_on = False
        self._visible: list[InboxItem] = []
        self._pending_msgs: list[tuple[list[str], bool]] = []
        self._msg_up: tuple[list[str], bool] | None = None
        self.panel = InboxPanel()
        self.panel.setAttribute(Qt.WA_ShowWithoutActivating)
        self.panel.setWindowTitle("Pet Orchestrator")
        self.confetti = Confetti()
        for w in (self.popup, self.panel):
            w.decided.connect(self._decide)
            w.open_session.connect(self._open_session)
            w.cancelled.connect(self._cancel)
            w.check_status.connect(self._check_status)
        self.popup.more_clicked.connect(self.open_inbox)
        self.popup.closed.connect(self._popup_closed)
        self.panel.dismissed.connect(self._dismiss)
        self.panel.stop_session.connect(self._stop_session)

        self.tray = Tray()
        self.tray.show_action.triggered.connect(self.pet.show)
        self.tray.quit_action.triggered.connect(self.quit)
        self.tray.quiet_action.toggled.connect(self.set_quiet)
        self.tray.cost_action.triggered.connect(self.open_costs)
        self.tray.history_action.triggered.connect(self.open_history)
        try:
            self.tray.autostart_action.setChecked(autostart.is_enabled())
        except OSError as e:
            self.errors.append(f"Start with Windows: {e}")
        self.tray.autostart_action.toggled.connect(self._toggle_autostart)
        self.tray.pause_action.toggled.connect(self._set_paused)
        self.tray.tg_action.triggered.connect(self._ask_telegram)
        self.tray.pet_chosen.connect(self._choose_pet)
        self.tray.set_size(s.scale)
        self.tray.size_chosen.connect(self._choose_size)
        self._refresh_pet_menu()
        self.tray.show()
        self.errors.extend(atlas_errors)

        self.approvals.on_change = self.bridge.changed.emit
        send = telegram_sender()
        self.alerts = Alerts(lambda text: send(text) if self.settings.telegram_alerts else False,
                             lambda: self.quiet, self.history)
        self.dispatcher = Dispatcher(self.table, self.history, self.alerts, cap=lambda: self.settings.worker_cap,
                                     paused=self._paused, launch=run_launch, stop=self._stop_async,
                                     toplevel=git_toplevel)
        self.messages = MessageQueue(history=self.history)
        self.cost_watch = CostWatch(lambda: self.settings.daily_cost_warn_usd, lambda: costs.today_total_usd(),
                                    self.alerts, self.bridge.cost_warned.emit, on_error=self.bridge.cost_failed.emit)
        self.broker: Broker | None = None
        try:
            token = hook_token(dirs.config_dir)
            if not token:
                (dirs.config_dir / "hook-token").unlink()
                token = hook_token(dirs.config_dir)
            self.broker = Broker(token, self.table, self.approvals, self.history, port=s.port,
                                 approval_timeout_s=s.approval_timeout_s, on_change=self.bridge.changed.emit,
                                 dispatcher=self.dispatcher, messages=self.messages, alerts=self.alerts)
            self.broker.on_hook = self._on_hook
            self.broker.start()
        except (OSError, ValueError) as e:
            self.broker = None
            self.errors.append(f"broker not started (port {s.port}): {e}; approvals are off")
        self.chat = ChatSession(dirs.config_dir / "orchestrator.json", self.history,
                                model=lambda: self.settings.orchestrator_model,
                                fallback_model=lambda: self.settings.fallback_model,
                                inbox=lambda: inbox_lines(self.current_items()), on_text=self.bridge.chat_text.emit,
                                on_done=self.bridge.chat_done.emit, runner=chat_runner,
                                token=self.broker.orchestrator_token if self.broker else None)
        self.chat.digest_provider = lambda: self._digest_text
        for sid in self.chat.session_ids():
            self.table.hide(sid)
        self.chat_panel = ChatPanel()
        self.chat_panel.setAttribute(Qt.WA_ShowWithoutActivating)
        self.chat_panel.set_badge(s.orchestrator_model, False)
        self.chat_panel.submitted.connect(self._chat_submit)
        self._sync_chat(force=True)
        if not register_hotkey(s.hotkey, self.open_chat):
            self.errors.append(f"hotkey {s.hotkey} not registered")
        self.tray.set_error("; ".join(self.errors) or None)
        qapp.aboutToQuit.connect(self.shutdown)

        self.timer = QTimer(interval=max(250, int(s.poll_seconds * 1000)))
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.digest = DigestTrigger(idle_seconds, last_date=last_digest_date(self.history, date.today()))
        self.eye_timer = QTimer(interval=1000)
        self.eye_timer.timeout.connect(self._tick)
        self.eye_timer.start()
        self.digest_timer = QTimer(interval=POLL_MS)
        self.digest_timer.timeout.connect(self._digest_tick)
        self.digest_timer.start()
        self._costs_cb = self.bridge.costs_done.emit
        costs.default.on_done = self._costs_cb
        self.cost_timer = QTimer(interval=COST_REFRESH_MS)
        self.cost_timer.timeout.connect(lambda: costs.default.refresh_async(300))
        self.cost_timer.start()
        costs.default.refresh_async(300)
        self.cost_check_timer = QTimer(interval=COST_REFRESH_MS)
        self.cost_check_timer.timeout.connect(self.check_cost)
        self.cost_check_timer.start()
        QTimer.singleShot(10_000, self.check_cost)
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
        if self._down:
            return
        self._polling = False
        if error is None:
            self.table.apply_agents(entries, time.time(), {a.session_id for a in self.approvals.pending()})
            if self._tg_auto:
                self._tg_auto = False
                if self.settings.telegram_inbound and not tg_launcher.is_running(self.table.sessions()):
                    self._launch_telegram()
        else:
            self.table.apply_error(error)
        self.refresh()

    def _relocated(self) -> None:
        if self.popup.isVisible():
            self.popup.reposition(*self._anchor())
        if self.pet._prev_state is not None:
            self._look()

    def _refresh_after(self, seconds: float) -> None:
        QTimer.singleShot(int(seconds * 1000) + 50, self.refresh)

    def _alert(self, kind: str, text: str) -> None:
        self.alerts.send_async(kind, text)

    def _paused(self) -> bool:
        return self.broker.paused if self.broker else True

    def _set_paused(self, on: bool) -> None:
        if self.broker:
            self.broker.set_paused(on, "pet")
        self.refresh()

    @staticmethod
    def _stop_async(bg_id: str) -> None:
        threading.Thread(target=run_stop, args=(bg_id,), daemon=True).start()

    def _pump(self, pending: set[str]) -> None:
        if self.broker is None or not self._pump_lock.acquire(blocking=False):
            return
        broker = self.broker

        def work() -> None:
            try:
                self.messages.pump(self.table, pending, broker.paused, dict(broker.messaging))
            except Exception as e:
                log.warning("message pump failed: %s", type(e).__name__)
            finally:
                self._pump_lock.release()

        threading.Thread(target=work, daemon=True).start()

    def check_cost(self) -> None:
        if self._down or self._cost_checking:
            return
        self._cost_checking = True

        def work() -> None:
            try:
                self.cost_watch.check()
            finally:
                self._cost_checking = False

        threading.Thread(target=work, daemon=True).start()

    def _cost_warned(self, total: float, threshold: float) -> None:
        if self._down:
            return
        title, detail = f"Cost passed ${threshold:.2f}", f"Today's estimate ${total:.2f} (list price)"
        self._cost_day = date.today()
        self.cost_item = InboxItem("cost", "", title, detail, time.time())
        self.refresh()

    def _cost_failed(self, error: str) -> None:
        if self._down or self._cost_day == date.today():
            return
        self._cost_day = date.today()
        self.cost_item = InboxItem("cost", "", COST_UNAVAILABLE, error, time.time())
        self.refresh()

    def current_items(self) -> list[InboxItem]:
        return self._items

    def _sync_chat(self, force: bool = False) -> None:
        state = (self.chat.busy, self.chat.queued)
        if force or state != self._chat_shown:
            self._chat_shown = state
            self.chat_panel.set_state(*state)
        reason = NO_BROKER if self.broker is None else None
        if reason:
            self.chat_panel.set_enabled(False, reason)

    def open_chat(self) -> None:
        self.pet.show()
        self.chat_panel.open()

    def _chat_submit(self, text: str) -> None:
        self.chat.submit(text)
        self._sync_chat(force=True)

    def _chat_text(self, chunk: str) -> None:
        self.chat_panel.append_reply(chunk)

    def _chat_done(self, res: TurnResult) -> None:
        if self._down:
            return
        self.chat_panel.end_reply(res.error)
        self.chat_panel.set_badge(res.model or self.settings.orchestrator_model, self.chat.fallback_active)
        for sid in self.chat.session_ids():
            self.table.hide(sid)
        if not self.chat_panel.isVisible():
            self.chat_panel.show()
        self._sync_chat(force=True)
        self.refresh()

    def _tg_pending(self) -> bool:
        return self._tg_asking or (self._tg_since is not None and time.monotonic() - self._tg_since < TG_START_S)

    def _ask_telegram(self) -> None:
        if self._tg_pending():
            return
        self._tg_asking = True
        self.tray.set_telegram(False, starting=True)
        try:
            if QMessageBox.question(None, "Pet Orchestrator", tg_launcher.TAKEOVER_WARNING) == QMessageBox.Yes:
                self._launch_telegram()
        finally:
            self._tg_asking = False
        self.refresh()

    def _launch_telegram(self) -> None:
        if self.broker is None or not tg_launch(self.settings.orchestrator_model, token=self.broker.telegram_token):
            self._tg_since = None
            self._show_message(["Could not start the Telegram chat"], sticky=True)
        else:
            self._tg_since = time.monotonic()

    def _on_hook(self, ev: HookEvent) -> None:
        first = False
        if ev.event == "Stop" and self.dispatcher.model_of(ev.session_id) is not None:
            with self._celebrate_lock:
                first = ev.session_id not in self._celebrated
                self._celebrated.add(ev.session_id)
        if self.detector.observe(ev) or first:
            self.bridge.celebrate.emit()

    def set_quiet(self, on: bool) -> None:
        self.quiet = on
        with QSignalBlocker(self.tray.quiet_action):
            self.tray.quiet_action.setChecked(on)
        self.refresh()

    def celebrate(self) -> None:
        if self._down:
            return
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
            state, phase = self.pet.sprite.state, time.monotonic() - self._look_since
            looking = target and state == "waiting" and phase % LOOK_PERIOD_S < LOOK_FOR_S
            rect = focus.window_rect(target.pid) if looking else None
            if rect and rect[0] <= MINIMIZED_XY and rect[1] <= MINIMIZED_XY:
                rect = None
            c, cursor = self.pet.frameGeometry().center(), QCursor.pos()
            angle = eye_angle(state, (c.x(), c.y()), rect, (cursor.x(), cursor.y()), phase,
                              self.pet.screen().devicePixelRatio())
        if angle != self._angle:
            self._angle = angle
            self.pet.sprite.look_at(angle)

    def _tick(self) -> None:
        self._look()
        self._focus_tick()

    def _focus_tick(self) -> None:
        """Leaving or entering a quiet app, or going idle and coming back, changes what may pop."""
        if self._gated() != self._gate_on:
            self.refresh()

    def _gated(self) -> bool:
        """Nothing new pops while a quiet app has the foreground or the owner is away from the keyboard."""
        return is_quiet_app(foreground_exe(), self.settings.quiet_apps) or idle_seconds() >= IDLE_GATE_S

    def _digest_tick(self) -> None:
        if self._pruned_on != date.today():
            self._pruned_on = date.today()
            threading.Thread(target=self._prune, daemon=True).start()
        if not self.digest.poll():
            return
        self._digest_due = True
        meter = costs.default
        if meter.summary(date.today()).updated_at is None and (meter.refresh_async(300) or meter.busy):
            QTimer.singleShot(DIGEST_FALLBACK_MS, self._digest_send)
        else:
            self._digest_send()

    def _prune(self) -> None:
        try:
            self.history.prune()
        except OSError as e:
            log.warning("history prune failed: %s", type(e).__name__)

    def _costs_done(self) -> None:
        if self.cost_window.isVisible():
            self.cost_window.set_summary(costs.default.summary(date.today(), self._orch_ids))
        self._digest_send()

    def _digest_send(self) -> None:
        if self._down or not self._digest_due:
            return
        self._digest_due = False
        today = date.today()
        yesterday = today - timedelta(days=1)
        cost = costs.default.summary(yesterday)
        items = self.tracker.items(self.table, self.approvals, time.time())
        lines = ["Good morning", *build_digest(self.history.read(yesterday) + self.history.read(today), items,
                                               cost.usd if cost.updated_at else None)]
        try:
            self.history.append("digest", quiet=self.quiet)
        except OSError as e:
            log.warning("digest history append failed: %s", type(e).__name__)
        self._digest_text = "\n".join(lines)
        self._digest_day = today
        self.digest_item = InboxItem("digest", "", lines[0], "\n".join(lines[1:]), time.time())
        if not self.quiet:
            self.queue.mark_shown(self.digest_item)  # it pops as the morning message below, not again as an item
            self.transient.show("waving", WAVE_S)
            self._show_message(lines)
            self._refresh_after(WAVE_S)
        self.refresh()
        self._alert("digest", "\n".join(lines))

    def _anchor(self):
        return self.pet.frameGeometry(), self.pet.screen().availableGeometry()

    def _show_message(self, lines: list[str], sticky: bool = False) -> None:
        if len(lines) == 1 and len(lines[0]) > 40 and (m := re.search(r"[:;.] ", lines[0])):
            lines = [lines[0][:m.start()], lines[0][m.end():]]
        self._pending_msgs = [x for x in self._pending_msgs if x[0] != lines] + [(lines, sticky)]
        self._cap_msgs()
        self._pop(self._visible)

    def _cap_msgs(self) -> None:
        """At most 3 waiting messages; the oldest transient one goes first, a sticky error only when all are sticky."""
        while len(self._pending_msgs) > 3:
            self._pending_msgs.remove(next((x for x in self._pending_msgs if not x[1]), self._pending_msgs[0]))

    def _requeue_msg(self) -> None:
        """The message on screen goes back to the front of the queue (hidden by the gate or replaced by an approval)."""
        if self._msg_up is not None:
            lines, sticky = self._msg_up
            self._pending_msgs = [(lines, sticky)] + [x for x in self._pending_msgs if x[0] != lines]
            self._cap_msgs()
            self._msg_up = None

    def refresh(self) -> None:
        if self._down:
            return
        now = time.time()
        sessions = self.table.sessions()
        self._orch_ids.update(s.session_id for s in sessions if s.name in ORCH_NAMES)
        self.tracker.observe(sessions)
        self.dispatcher.reconcile(sessions)
        for s in sessions:
            if s.status == "busy":
                self.messages.mark_busy(s.session_id)
        pending = self.approvals.pending()
        self._pump({a.session_id for a in pending})
        if self.cost_item and self._cost_day != date.today():
            self.cost_item = None
        if self.digest_item and self._digest_day != date.today():
            self.digest_item = None
        items = self.tracker.items(self.table, self.approvals, now) + build_extra_items(
            self.dispatcher, self.messages, self.cost_item) + ([self.digest_item] if self.digest_item else [])
        self._items = items
        if any(s.status in ACTIVE for s in sessions):
            self._idle_since = None
        elif self._idle_since is None:
            self._idle_since = datetime.now()
        if self.pet._prev_state is None:
            s = self.settings
            state = aggregate(sessions, len(pending), len(self.tracker.finished), datetime.now(), self._idle_since,
                              s.sleep_start_hour, s.sleep_end_hour, s.sleep_idle_minutes)
            state = pick_state(state, self.transient.current())
            if state != self.pet.sprite.state:
                self.pet.sprite.set_state(state)
                self._look()
        st = self.settings
        needs, updates = split(self.dismissals.visible(items), now, st.blocked_quiet_hours)
        self.pet.set_badge(len(needs))
        self.panel.set_items(needs + updates, now, st.blocked_quiet_hours)
        self.panel.set_sessions(sessions)
        self._pop(needs + updates)
        for item in self.stale_alerts.new(items):
            self._alert("stale", stale_text(item, self.settings.stale_minutes))
        paused = self._paused()
        with QSignalBlocker(self.tray.pause_action):
            self.tray.pause_action.setChecked(paused)
        self.pet.sprite.set_tag(", ".join(t for t, on in (("Paused", paused), ("Opus", self.chat.fallback_active))
                                          if on) or None)
        self.chat_panel.roll_day(date.today())
        tg_running = tg_launcher.is_running(sessions)
        if tg_running:
            self._tg_since = None
        self.tray.set_telegram(tg_running, self._tg_pending())
        self._sync_chat()
        err = [*(["Paused"] if paused else []), *self.errors,
               *([self.table.last_error] if self.table.last_error else [])]
        if self.broker and self.broker.forbidden:
            err.append(TOKEN_MISMATCH)
        self.tray.set_error("; ".join(err) or None)

    def _pop(self, shown: list[InboxItem]) -> None:
        if self._down:
            return
        self._visible = shown
        self._gate_on = self._gated()
        cur = self.popup.current()
        if self.popup.isVisible() and (self._gate_on or (cur is not None and not self.queue.is_live(cur, shown))):
            if self._gate_on:
                if cur is not None and cur.kind in DECIDABLE:
                    self.queue.unmark(cur)  # pops again after the owner leaves the quiet app or comes back
                if self._msg_up is not None and self._msg_up[1]:
                    self._requeue_msg()  # a sticky error comes back; a transient message has had its turn
            self.popup.hide_now()
            self._msg_up, cur = None, None
        if self._gate_on:
            return
        item, more = self.queue.next(shown, False, self.quiet, cur)
        if item is not None and item.kind in DECIDABLE:
            self._requeue_msg()  # a sticky message comes back after the approval closes
            self._show_item(item, more)
        elif self.popup.isVisible() and not (self._pending_msgs and self._replaceable(cur)):
            return
        elif self._pending_msgs:
            self._msg_up = self._pending_msgs.pop(0)
            self.popup.show_message(self._msg_up[0], self._msg_up[1], *self._anchor())
        elif item is not None:
            self._show_item(item, more)

    def _replaceable(self, cur: InboxItem | None) -> bool:
        """A new message may replace a plain item or a transient message, never an approval or a sticky error."""
        if cur is not None:
            return cur.kind not in DECIDABLE
        return self._msg_up is not None and not self._msg_up[1]

    def _show_item(self, item: InboxItem, more: int) -> None:
        self._msg_up = None
        self.popup.show_item(item, more, timeout_s(item), *self._anchor())
        self.queue.mark_shown(item)

    def _popup_closed(self) -> None:
        self._msg_up = None
        self.refresh()

    def _dismiss(self, item: InboxItem) -> None:
        self.dismissals.dismiss(item)
        self.refresh()

    def _stop_session(self, bg_id: str) -> None:
        name = next((x.name for x in self.table.sessions() if x.bg_id == bg_id and x.name), bg_id)
        self._stop_async(bg_id)
        self._show_message([f"Stopping {name}…"])

    def _pet_id(self) -> str | None:
        meta = Path(self.settings.pet_meta)
        return meta.parent.name if meta.parent.parent == pets.PETS_DIR else None

    @staticmethod
    def _pet_name(pet_id: str) -> str:
        try:
            name = json.loads(pets.paths(pet_id)[0].read_text("utf-8")).get("display_name")
        except (OSError, ValueError, AttributeError):
            name = None
        return name if isinstance(name, str) and name else pet_id

    def _custom_pet(self) -> Settings | None:
        """The config's own pet paths, when pet_meta and pet_sheet both point outside pets/."""
        s = load_settings(self.config_path, use_pet=False)
        return s if all(pets.PETS_DIR not in p.parents for p in (s.pet_meta, s.pet_sheet)) else None

    def _refresh_pet_menu(self) -> None:
        self.tray.set_pets([(p, self._pet_name(p)) for p in pets.bundled()], self._pet_id(),
                           self._custom_pet() is not None)

    def _choose_pet(self, pet_id: str) -> None:
        """A bundled pet id, or "" for the custom pet set by path in config.json."""
        if pet_id:
            paths = pets.paths(pet_id)
        elif (custom := self._custom_pet()) is not None:
            paths = [getattr(custom, k) for k in PET_PATHS]
        else:
            return
        new = replace(self.settings, pet=pet_id or None, **dict(zip(PET_PATHS, paths)))
        animations, errors = load_animations(new)
        if animations is None or errors:
            name = self._pet_name(pet_id) if pet_id else "the custom pet"
            self._show_message([f"Could not load {name}", "; ".join(errors)], sticky=True)
            self._refresh_pet_menu()
            return
        if not save_setting(self.config_path, "pet", pet_id or None):
            self._show_message(["Could not save the pet choice"], sticky=True)
            self._refresh_pet_menu()
            return
        self.settings, self.animations = new, animations
        self.pet.sprite.set_animations(animations)
        self.pet.adjustSize()
        self._refresh_pet_menu()
        self.refresh()

    def _choose_size(self, scale: float) -> None:
        if not save_setting(self.config_path, "scale", scale):
            self._show_message(["Could not save the pet size"], sticky=True)
            self.tray.set_size(self.settings.scale)
            return
        self.settings = replace(self.settings, scale=scale)
        old = self.pet.geometry()
        self.pet.sprite.set_scale(scale)
        self.pet.adjustSize()
        # Grow and shrink around the bottom centre, so a pet sitting on the taskbar stays on it.
        self.pet.move(old.center().x() - self.pet.width() // 2, old.y() + old.height() - self.pet.height())
        self._moved(self.pet.pos())
        self.tray.set_size(scale)

    def open_inbox(self) -> None:
        self.pet.show()
        self.refresh()
        self.tracker.mark_seen(self.approvals)
        self.panel.show()
        self.panel.raise_()

    def toggle_inbox(self) -> None:
        self.panel.hide() if self.panel.isVisible() else self.open_inbox()

    def open_costs(self) -> None:
        self.cost_window.show()
        self.cost_window.raise_()
        costs.default.refresh_async(60)
        self._orch_ids.update(self.chat.session_ids())
        self.cost_window.set_summary(costs.default.summary(date.today(), self._orch_ids))

    def open_history(self) -> None:
        if self.history_window is None:
            self.history_window = HistoryWindow(self.history)
        else:
            self.history_window.reload()
        self.history_window.show()
        self.history_window.raise_()

    def _toggle_autostart(self, on: bool) -> None:
        self.tray.autostart_action.setEnabled(False)

        def work() -> None:
            error = ""
            try:
                autostart.enable() if on else autostart.disable()
            except OSError as e:
                error = str(e)
            except Exception as e:
                error = type(e).__name__
            self.bridge.autostart_done.emit(on, error)

        threading.Thread(target=work, daemon=True).start()

    def _autostart_done(self, on: bool, error: str) -> None:
        if self._down:
            return
        self.tray.autostart_action.setEnabled(True)
        if error:
            with QSignalBlocker(self.tray.autostart_action):
                self.tray.autostart_action.setChecked(not on)
            self._show_message([f"Start with Windows failed: {error}"], sticky=True)

    def _paw(self, side: str) -> None:
        self.transient.show(f"raise-{side}-paw", PAW_S)
        self._refresh_after(PAW_S)
        self.refresh()
        if self.paw_menu is not None:
            self.paw_menu.close()
        at = self.pet.mapToGlobal(QPoint(0 if side == "left" else self.pet.width(), 0))
        self.paw_menu = self.paw_menus.popup(side, at, self.quiet,
                                             paused=self.broker.paused if self.broker else False)

    def _paw_choice(self, name: str) -> None:
        if name == "inbox":
            self.open_inbox()
        elif name == "quiet":
            self.set_quiet(not self.quiet)
        elif name == "cost":
            self.open_costs()
        elif name == "chat":
            self.open_chat()
        elif name == "dictate":
            voice.dictate(self.chat_panel, send=dictate_send, on_fail=self._voice_failed)
            self._show_message([HINT])
        elif name == "pause":
            if self.broker is None:
                self._show_message([NO_PAUSE], sticky=True)
            else:
                self._set_paused(not self.broker.paused)

    def _voice_failed(self) -> None:
        if not self._down:
            self._show_message([NO_VOICE], sticky=True)

    def _dropped(self, path: Path) -> None:
        try:
            cwd = drop_cwd(path)
        except DropRefused as e:
            self._show_message([f"Can't use {path.name or path}: {e}"], sticky=True)
            return
        self.chat_panel.open(draft="", cwd=cwd)

    def _check_status(self, sid: str) -> None:
        item = next((i for i in self._items if i.kind == "stale" and i.background and i.session_id == sid), None)
        if self._down or item is None or (sid, item.created_at) in self._status_asked:
            return
        self._status_asked.add((sid, item.created_at))
        self.messages.enqueue(sid, STATUS_QUESTION, by="pet")
        self._show_message([STATUS_QUEUED])
        self.refresh()

    def _decide(self, request_id: str, decision: str) -> None:
        if self.approvals.decide(request_id, decision, by="pet"):
            return

        def work() -> None:
            if self.dispatcher.decide_overcap(request_id, decision, "pet"):
                self.bridge.changed.emit()
            else:
                self.bridge.undecided.emit(request_id, decision)

        threading.Thread(target=work, daemon=True).start()

    def _undecided(self, request_id: str, decision: str) -> None:
        if self._down:
            return
        self._show_message([f"Could not {decision} #{request_id}: paused or already answered"], sticky=True)
        self.panel.rebuild()
        self.refresh()

    def _cancel(self, launch_id: str) -> None:
        self.dispatcher.cancel(launch_id, "pet")
        self.refresh()

    def _open_session(self, sid: str) -> None:
        self.messages.dismiss_session(sid)
        self.refresh()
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
        self.timer.stop()
        self.eye_timer.stop()
        self.digest_timer.stop()
        self.cost_timer.stop()
        self.cost_check_timer.stop()
        self.chat.close()
        if costs.default.on_done is self._costs_cb:
            costs.default.on_done = None
        if self.broker:
            self.broker.stop()
        self.tray.hide()
        for w in (self.confetti, self.cost_window, self.history_window, self.paw_menu, self.chat_panel,
                  self.popup, self.panel, self.pet):
            if w is not None:
                w.hide()


def setup_logging(data_dir: Path) -> logging.handlers.RotatingFileHandler:
    data_dir.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(data_dir / "pet.log", maxBytes=1024 * 1024, backupCount=3,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    focus.log.addFilter(OncePerMinute("window_rect("))
    return handler


def main() -> int:
    setup_logging(app_dirs().data_dir)
    qapp = QApplication(sys.argv)
    qapp.setQuitOnLastWindowClosed(False)
    theme.apply(qapp)
    pet = PetApp(qapp)
    code = qapp.exec()
    pet.shutdown()
    return code


if __name__ == "__main__":
    sys.exit(main())
