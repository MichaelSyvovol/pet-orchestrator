import time
from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QScrollArea, QTabWidget, QVBoxLayout, QWidget

from petorch.inbox import InboxItem, order
from petorch.sessions import Session
from petorch.ui.bubble import GUARD_MS, ItemView, age_text, dot_label, plain_label

_STATUS_DOT = {"busy": "#3070d0", "idle": "#888888", "blocked": "#d03030",
               "waiting-approval": "#e0a000", "failed": "#d03030", "done": "#30a050"}


class SessionRow(QFrame):
    open_session = Signal(str)

    def __init__(self, s: Session, clock, parent=None):
        super().__init__(parent)
        self._id = s.session_id
        lay = QHBoxLayout(self)
        lay.addWidget(dot_label(_STATUS_DOT.get(s.status, "#888888")))
        self.name = plain_label(s.name + (" (resumed)" if s.resumed else ""))
        lay.addWidget(self.name)
        self.cwd = plain_label(s.cwd)
        lay.addWidget(self.cwd, 1)
        lay.addWidget(plain_label(age_text(clock() - s.last_event_at)))

    def click_body(self) -> None:
        self.open_session.emit(self._id)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.click_body()


class InboxPanel(QWidget):
    decided = Signal(str, str)
    open_session = Signal(str)
    cancelled = Signal(str)
    check_status = Signal(str)

    def __init__(self, clock=time.time, guard_ms: int = GUARD_MS, parent=None):
        super().__init__(parent, Qt.Tool)
        self._clock = clock
        self._guard_ms = guard_ms
        self._item_rows: list[ItemView] = []
        self._session_rows: list[SessionRow] = []
        self._item_key = self._session_key = None
        self._inbox, self._sessions = QWidget(), QWidget()
        self.empty = plain_label("Nothing needs you right now.")
        tabs = QTabWidget()
        for page, title in ((self._inbox, "Inbox"), (self._sessions, "Sessions")):
            QVBoxLayout(page).addStretch(1)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(page)
            tabs.addTab(scroll, title)
        self._inbox.layout().insertWidget(0, self.empty)
        QVBoxLayout(self).addWidget(tabs)
        self.resize(440, 480)

    @staticmethod
    def _add(container: QWidget, row: QWidget) -> None:
        container.layout().insertWidget(container.layout().count() - 1, row)

    @staticmethod
    def _clear(container: QWidget, rows: list) -> None:
        for r in rows:
            container.layout().removeWidget(r)
            r.hide()
            r.deleteLater()
        rows.clear()

    def set_items(self, items: list[InboxItem]) -> None:
        key = (tuple(items), int(self._clock() // 60))
        if key == self._item_key:
            return
        changed = self._item_key is None or key[0] != self._item_key[0]
        self._item_key = key
        self._clear(self._inbox, self._item_rows)
        self.empty.setVisible(not items)
        for item in order(items):
            row = ItemView(item, self._clock, full=True)
            row.decided.connect(self.decided)
            row.open_session.connect(self.open_session)
            row.cancelled.connect(self.cancelled)
            row.check_status.connect(self.check_status)
            self._add(self._inbox, row)
            self._item_rows.append(row)
            if changed:
                row.hold_buttons(self._guard_ms)

    def rebuild(self) -> None:
        self._item_key = None

    def set_sessions(self, sessions: list[Session]) -> None:
        key = (tuple(replace(s) for s in sessions), int(self._clock() // 60))
        if key == self._session_key:
            return
        self._session_key = key
        self._clear(self._sessions, self._session_rows)
        for s in sessions:
            row = SessionRow(s, self._clock)
            row.open_session.connect(self.open_session)
            self._add(self._sessions, row)
            self._session_rows.append(row)

    def row_text(self, i: int) -> str:
        return self._item_rows[i].title.text()

    def item_count(self) -> int:
        return len(self._item_rows)

    def session_count(self) -> int:
        return len(self._session_rows)

    def session_texts(self, i: int) -> tuple[str, str]:
        r = self._session_rows[i]
        return r.name.text(), r.cwd.text()

    def accept_button(self, i: int) -> QPushButton:
        return self._item_rows[i].accept

    def skip_button(self, i: int) -> QPushButton:
        return self._item_rows[i].skip

    def click_item_row(self, i: int) -> None:
        self._item_rows[i].click_body()

    def click_session_row(self, i: int) -> None:
        self._session_rows[i].click_body()
