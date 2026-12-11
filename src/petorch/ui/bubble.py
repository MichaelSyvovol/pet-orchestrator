import re
import time

from PySide6 import QtGui
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from petorch.inbox import InboxItem, order

DETAIL_MAX = 120
GUARD_MS = 400
_DOT = {"approval": "#e0a000", "overcap": "#e0a000", "dispatched": "#3070d0", "blocked": "#e0a000",
        "undelivered": "#a06020", "auto-skipped": "#888888", "failed": "#d03030", "cost": "#d03030",
        "stale": "#a06020", "finished": "#30a050", "digest": "#3070d0"}
DECIDABLE = ("approval", "overcap")


def cut(text: str) -> str:
    return text if len(text) <= DETAIL_MAX else text[:DETAIL_MAX] + "…"


def breakable(text: str) -> str:
    return re.sub(r"\S{20}(?=\S)", lambda m: m.group(0) + "\u200b", text)


def age_text(seconds: float) -> str:
    s = max(0, int(seconds))
    return "<1m" if s < 60 else f"{s // 60}m" if s < 3600 else f"{s // 3600}h"


def plain_label(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    return label


def dot_label(color: str) -> QLabel:
    dot = QLabel("●")
    dot.setTextFormat(Qt.PlainText)
    dot.setStyleSheet(f"color: {color};")
    return dot


class ItemView(QFrame):
    """One inbox item: kind dot, title, detail, age, Accept/Skip for approvals."""

    decided = Signal(str, str)
    open_session = Signal(str)
    cancelled = Signal(str)
    check_status = Signal(str)

    def __init__(self, item: InboxItem, clock=time.time, full: bool = False, parent=None):
        super().__init__(parent)
        self._item = item
        self._done = False
        outer = QVBoxLayout(self)
        lay = QHBoxLayout()
        outer.addLayout(lay)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        outer.addLayout(buttons)
        lay.addWidget(dot_label(_DOT.get(item.kind, "#888888")), 0, Qt.AlignTop)
        col = QVBoxLayout()
        shown = (lambda t: t) if full else cut
        self.title = plain_label(breakable(shown(item.title)))
        self.detail = plain_label(breakable(shown(item.detail)))
        if shown(item.title) != item.title:
            self.title.setToolTip(QtGui.Qt.convertFromPlainText(item.title))
        self.folder = plain_label(breakable(item.folder))
        self.folder.setVisible(bool(item.folder))
        col.addWidget(self.title)
        col.addWidget(self.detail)
        col.addWidget(self.folder)
        lay.addLayout(col, 1)
        lay.addWidget(plain_label(age_text(clock() - item.created_at)), 0, Qt.AlignTop)
        self.accept = self.skip = self.open = self.cancel = self.check = None
        if item.kind in DECIDABLE and item.request_id:
            self.accept, self.skip = QPushButton("Accept"), QPushButton("Skip")
            self.accept.clicked.connect(lambda: self._decide("accept"))
            self.skip.clicked.connect(lambda: self._decide("skip"))
            buttons.addWidget(self.accept)
            buttons.addWidget(self.skip)
        elif item.kind == "dispatched":
            self.cancel = QPushButton("Cancel")
            self.cancel.clicked.connect(self._cancel)
            buttons.addWidget(self.cancel)
        elif item.session_id:
            self.open = QPushButton("Open")
            self.open.clicked.connect(self.click_body)
            buttons.addWidget(self.open)
            if item.kind == "stale" and item.background:
                self.check = QPushButton("Check status")
                self.check.clicked.connect(self._check)
                buttons.addWidget(self.check)
        for b in (self.accept, self.skip, self.open, self.cancel, self.check):
            if b:
                b.setFocusPolicy(Qt.NoFocus)

    def _set_buttons(self, enabled: bool) -> None:
        for b in (self.accept, self.skip, self.cancel):
            if b:
                b.setEnabled(enabled)

    def hold_buttons(self, ms: int) -> None:
        if (self.accept or self.cancel) and ms > 0:
            self._set_buttons(False)
            QTimer.singleShot(ms, self, self._release)

    def _release(self) -> None:
        if not self._done:
            self._set_buttons(True)

    def _decide(self, decision: str) -> None:
        self._done = True
        self._set_buttons(False)
        self.decided.emit(self._item.request_id, decision)

    def _cancel(self) -> None:
        self._done = True
        self._set_buttons(False)
        self.cancelled.emit(self._item.request_id)

    def _check(self) -> None:
        self.check.setEnabled(False)
        self.check_status.emit(self._item.session_id)

    def click_body(self) -> None:
        if self._item.session_id:
            self.open_session.emit(self._item.session_id)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.click_body()


class Bubble(QWidget):
    decided = Signal(str, str)
    open_session = Signal(str)
    cancelled = Signal(str)
    check_status = Signal(str)

    def __init__(self, clock=time.time, guard_ms: int = GUARD_MS, parent=None):
        super().__init__(parent)
        self._clock = clock
        self._guard_ms = guard_ms
        self._view: ItemView | None = None
        self._key = None
        self._lay = QVBoxLayout(self)
        self._more = plain_label()
        self._lay.addWidget(self._more)
        self.hide()

    def _drop_view(self) -> None:
        if self._view:
            self._lay.removeWidget(self._view)
            self._view.deleteLater()
            self._view = None

    def show_items(self, items: list[InboxItem]) -> None:
        if not items:
            self._drop_view()
            self._key = None
            self._more.setText("")
            self.hide()
            return
        shown = self._view._item if self._view else None
        pinned = shown.request_id if shown and shown.kind in DECIDABLE else None
        top = next((i for i in items if pinned and i.kind in DECIDABLE and i.request_id == pinned), None) \
            or order(items)[0]
        key = (top, int(self._clock() // 60))
        if key != self._key:
            self._key = key
            self._drop_view()
            self._view = ItemView(top, self._clock)
            self._view.decided.connect(self.decided)
            self._view.open_session.connect(self.open_session)
            self._view.cancelled.connect(self.cancelled)
            self._view.check_status.connect(self.check_status)
            self._lay.insertWidget(0, self._view)
            if top.request_id != pinned:
                self._view.hold_buttons(self._guard_ms)
        n = len(items) - 1
        self._more.setText(f"+{n} more" if n else "")
        self._more.setVisible(bool(n))
        self.show()

    def rebuild(self) -> None:
        self._key = None

    def title_text(self) -> str:
        return self._view.title.text() if self._view else ""

    def detail_text(self) -> str:
        return self._view.detail.text() if self._view else ""

    def more_text(self) -> str:
        return self._more.text()

    def has_buttons(self) -> bool:
        return bool(self._view and self._view.accept)

    def accept_button(self) -> QPushButton:
        return self._view.accept

    def skip_button(self) -> QPushButton:
        return self._view.skip

    def open_button(self) -> QPushButton | None:
        return self._view.open

    def click_body(self) -> None:
        self._view.click_body()
