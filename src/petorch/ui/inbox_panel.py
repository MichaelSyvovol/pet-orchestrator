import time
from dataclasses import replace
from typing import Literal

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
                               QStackedWidget, QVBoxLayout, QWidget)

from petorch.inbox import InboxItem
from petorch.notify import split
from petorch.sessions import Session
from petorch.ui import theme
from petorch.ui.cards import ItemCard, SessionCard
from petorch.ui.theme import COLORS

GUARD_MS = 400
ARM_MS = 3000
STOPPING_MS = 10_000
_ROLES = ("accept", "skip", "cancel", "check", "open", "dismiss", "stop")
BLOCKED_QUIET_HOURS = 2.0
_TABS = ("inbox", "sessions")


def _qss() -> str:
    c = COLORS
    return theme.qss() + f"""
#inboxPanel {{ background: {c['window']}; }}
QLabel {{ color: {c['text']}; background: transparent; }}
QScrollArea, QWidget#page {{ background: transparent; border: none; }}
QFrame#segment {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 6px; }}
QPushButton#seg {{ background: transparent; border: 1px solid transparent; border-radius: 4px; padding: 4px 14px;
    color: {c['secondary']}; }}
QPushButton#seg:hover {{ color: {c['text']}; }}
QPushButton#seg:checked {{ background: #3a3a3a; color: {c['text']}; font-weight: 600; }}
QPushButton#seg:focus {{ border: 1px solid {c['accent']}; }}
QLabel#group {{ color: {c['secondary']}; font-weight: 600; padding: 10px 2px 2px 2px; }}
QLabel#empty {{ color: {c['secondary']}; }}
QLabel#secondary {{ color: {c['secondary']}; }}
QLabel#age {{ color: {c['dim']}; }}
QFrame#card {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 6px; }}
QFrame#card:hover {{ background: {c['card_hover']}; }}
QFrame#card QPushButton {{ padding: 3px 10px; }}
"""


class InboxPanel(QWidget):
    """Inbox window: segmented Inbox / Sessions, grouped item cards, session cards with two-press Stop."""

    decided = Signal(str, str)
    open_session = Signal(str)
    cancelled = Signal(str)
    check_status = Signal(str)
    dismissed = Signal(object)
    stop_session = Signal(str)

    def __init__(self, clock=time.time, guard_ms: int = GUARD_MS, arm_ms: int = ARM_MS,
                 stopping_ms: int = STOPPING_MS, parent=None):
        super().__init__(parent, Qt.Tool)
        self.setObjectName("inboxPanel")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet(_qss())
        self._clock, self._guard_ms = clock, guard_ms
        self._item_rows: list[ItemCard] = []
        self._session_rows: list[SessionCard] = []
        self._extra: list[QWidget] = []
        self._groups: list[str] = []
        self._item_key = self._session_key = None
        self._armed: str | None = None
        self._stopping: set[str] = set()
        self._stopping_ms = stopping_ms
        self._arm_timer = QTimer(self)
        self._arm_timer.setSingleShot(True)
        self._arm_timer.setInterval(arm_ms)
        self._arm_timer.timeout.connect(self._disarm)

        segment = QFrame()
        segment.setObjectName("segment")
        seg_lay = QHBoxLayout(segment)
        seg_lay.setContentsMargins(2, 2, 2, 2)
        seg_lay.setSpacing(2)
        self._tab_group = QButtonGroup(self)
        self._tab_buttons: list[QPushButton] = []
        self._stack = QStackedWidget()
        self._inbox, self._sessions = QWidget(), QWidget()
        for i, page in enumerate((self._inbox, self._sessions)):
            b = QPushButton()
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self._tab_group.addButton(b, i)
            self._tab_buttons.append(b)
            seg_lay.addWidget(b, 1)
            page.setObjectName("page")
            lay = QVBoxLayout(page)
            lay.setContentsMargins(0, 0, 4, 0)
            lay.setSpacing(6)
            lay.addStretch()
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setWidget(page)
            scroll.viewport().setAutoFillBackground(False)
            self._stack.addWidget(scroll)
        self._tab_group.idToggled.connect(lambda i, on: on and self._stack.setCurrentIndex(i))
        self.empty = self._centered("Nothing needs you right now")
        self._no_sessions = self._centered("No sessions running")
        # stretch 1 on the empty label (0 on the trailing spacer) centres it when shown
        self._inbox.layout().insertWidget(0, self.empty, 1)
        self._sessions.layout().insertWidget(0, self._no_sessions, 1)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 8, 12)
        root.setSpacing(10)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 4, 0)
        head.addWidget(segment)
        root.addLayout(head)
        root.addWidget(self._stack, 1)
        self._update_tabs()
        self.show_tab("inbox")
        self.resize(380, 520)

    @staticmethod
    def _centered(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("empty")
        label.setAlignment(Qt.AlignCenter)
        label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        label.setFont(theme.font())
        return label

    # --- tabs ---

    def show_tab(self, name: Literal["inbox", "sessions"]) -> None:
        self._tab_buttons[_TABS.index(name)].setChecked(True)

    def current_tab(self) -> str:
        return _TABS[self._stack.currentIndex()]

    def tab_texts(self) -> tuple[str, str]:
        return self._tab_buttons[0].text(), self._tab_buttons[1].text()

    def _update_tabs(self) -> None:
        self._tab_buttons[0].setText(f"Inbox · {len(self._item_rows)}")
        self._tab_buttons[1].setText(f"Sessions · {len(self._session_rows)}")

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)

    # --- inbox ---

    @staticmethod
    def _add(container: QWidget, w: QWidget) -> None:
        container.layout().insertWidget(container.layout().count() - 1, w)

    @staticmethod
    def _clear(container: QWidget, widgets: list) -> None:
        for w in widgets:
            container.layout().removeWidget(w)
            w.hide()
            w.deleteLater()
        widgets.clear()

    def _remember(self, page: QWidget, rows: list) -> tuple:
        """Scroll value and focused button (card key, role) before a rebuild; focus is cleared so that
        hiding the old cards does not walk focus (and the scroll area) through them."""
        bar = page.parentWidget().parentWidget().verticalScrollBar()
        fw = self.focusWidget()
        card = next((c for c in rows if fw is not None and c.isAncestorOf(fw)), None)
        role = next((r for r in _ROLES if card is not None and getattr(card, r, None) is fw), None)
        if card is not None:
            fw.clearFocus()
        return bar, bar.value(), card.key if card is not None else None, role

    @staticmethod
    def _restore(state: tuple, rows: list) -> None:
        bar, value, key, role = state
        card = next((c for c in rows if role and c.key == key), None)
        button = getattr(card, role, None) if card is not None else None
        if button is not None and button.isEnabled():
            button.setFocus(Qt.OtherFocusReason)
        elif button is not None and hasattr(card, "refocus"):
            card.refocus = role
        bar.setValue(value)

    def set_items(self, items: list[InboxItem], now: float | None = None,
                  blocked_quiet_hours: float = BLOCKED_QUIET_HOURS) -> None:
        needs, updates = split(items, self._clock() if now is None else now, blocked_quiet_hours)
        key = (tuple(needs), tuple(updates), int(self._clock() // 60))
        if key == self._item_key:
            return
        changed = self._item_key is None or key[:2] != self._item_key[:2]
        self._item_key = key
        state = self._remember(self._inbox, self._item_rows)
        self._clear(self._inbox, self._item_rows)
        self._clear(self._inbox, self._extra)
        self._groups = [t for t, group in (("Needs you", needs), ("Updates", updates)) if group]
        for title, group in (("Needs you", needs), ("Updates", updates)):
            if not group:
                continue
            header = QLabel(title)
            header.setObjectName("group")
            header.setFont(theme.font(theme.SECONDARY_PX))
            self._add(self._inbox, header)
            self._extra.append(header)
            for item in group:
                card = ItemCard(item, self._clock)
                for name in ("decided", "open_session", "cancelled", "check_status", "dismissed"):
                    getattr(card, name).connect(getattr(self, name))
                self._add(self._inbox, card)
                self._item_rows.append(card)
                if changed:
                    card.hold_buttons(self._guard_ms)
        self.empty.setVisible(not self._item_rows)
        self._update_tabs()
        self._restore(state, self._item_rows)

    def rebuild(self) -> None:
        self._item_key = None

    def group_titles(self) -> list[str]:
        return list(self._groups)

    def item_count(self) -> int:
        return len(self._item_rows)

    def row_text(self, i: int) -> str:
        return self._item_rows[i].title.full()

    def secondary_text(self, i: int) -> str:
        return self._item_rows[i].secondary.full()

    def accept_button(self, i: int) -> QPushButton | None:
        return self._item_rows[i].accept

    def skip_button(self, i: int) -> QPushButton | None:
        return self._item_rows[i].skip

    def dismiss_button(self, i: int):
        return self._item_rows[i].dismiss

    def click_item_row(self, i: int) -> None:
        self._item_rows[i].click_body()

    # --- sessions ---

    def set_sessions(self, sessions: list[Session]) -> None:
        key = (tuple(replace(s) for s in sessions), int(self._clock() // 60))
        if key == self._session_key:
            return
        self._session_key = key
        state = self._remember(self._sessions, self._session_rows)
        self._clear(self._sessions, self._session_rows)
        live = {s.bg_id for s in sessions if s.bg_id}
        self._stopping &= live
        if self._armed not in live:
            self._armed = None
        for s in sessions:
            card = SessionCard(s, self._clock)
            card.open_session.connect(self.open_session)
            card.stop_pressed.connect(self._stop_pressed)
            card.set_stop_state(card.bg_id == self._armed, card.bg_id in self._stopping)
            self._add(self._sessions, card)
            self._session_rows.append(card)
        self._no_sessions.setVisible(not sessions)
        self._update_tabs()
        self._restore(state, self._session_rows)

    def _stop_pressed(self, bg_id: str) -> None:
        if bg_id in self._stopping:
            return
        if self._armed == bg_id:
            self._armed = None
            self._arm_timer.stop()
            self._stopping.add(bg_id)
            QTimer.singleShot(self._stopping_ms, self, lambda: self._unstop(bg_id))
            self.stop_session.emit(bg_id)
        else:
            self._armed = bg_id
            self._arm_timer.start()
        self._sync_stops()

    def _unstop(self, bg_id: str) -> None:
        """Still listed after the stopping window: let the owner try again."""
        self._stopping.discard(bg_id)
        self._sync_stops()

    def _disarm(self) -> None:
        self._armed = None
        self._sync_stops()

    def _sync_stops(self) -> None:
        for card in self._session_rows:
            card.set_stop_state(card.bg_id == self._armed, card.bg_id in self._stopping)

    def session_count(self) -> int:
        return len(self._session_rows)

    def session_texts(self, i: int) -> tuple[str, str]:
        r = self._session_rows[i]
        return r.name.full(), r.path.full()

    def session_status(self, i: int) -> str:
        return self._session_rows[i].status

    def stop_button(self, i: int) -> QPushButton | None:
        return self._session_rows[i].stop

    def click_session_row(self, i: int) -> None:
        self._session_rows[i].click_body()
