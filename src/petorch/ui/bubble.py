import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from petorch.inbox import InboxItem, order

DETAIL_MAX = 120
_DOT = {"approval": "#e0a000", "blocked": "#e0a000", "auto-skipped": "#888888", "failed": "#d03030",
        "stale": "#a06020", "finished": "#30a050"}


def cut(text: str) -> str:
    return text if len(text) <= DETAIL_MAX else text[:DETAIL_MAX] + "…"


def age_text(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s}s" if s < 60 else f"{s // 60}m" if s < 3600 else f"{s // 3600}h"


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

    def __init__(self, item: InboxItem, clock=time.time, parent=None):
        super().__init__(parent)
        self._item = item
        lay = QHBoxLayout(self)
        lay.addWidget(dot_label(_DOT.get(item.kind, "#888888")), 0, Qt.AlignTop)
        col = QVBoxLayout()
        self.title = plain_label(cut(item.title))
        self.detail = plain_label(cut(item.detail))
        col.addWidget(self.title)
        col.addWidget(self.detail)
        lay.addLayout(col, 1)
        lay.addWidget(plain_label(age_text(clock() - item.created_at)), 0, Qt.AlignTop)
        self.accept = self.skip = None
        if item.kind == "approval" and item.request_id:
            self.accept, self.skip = QPushButton("Accept"), QPushButton("Skip")
            self.accept.clicked.connect(lambda: self._decide("accept"))
            self.skip.clicked.connect(lambda: self._decide("skip"))
            lay.addWidget(self.accept, 0, Qt.AlignTop)
            lay.addWidget(self.skip, 0, Qt.AlignTop)

    def _decide(self, decision: str) -> None:
        self.accept.setEnabled(False)
        self.skip.setEnabled(False)
        self.decided.emit(self._item.request_id, decision)

    def click_body(self) -> None:
        self.open_session.emit(self._item.session_id)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.click_body()


class Bubble(QWidget):
    decided = Signal(str, str)
    open_session = Signal(str)

    def __init__(self, clock=time.time, parent=None):
        super().__init__(parent)
        self._clock = clock
        self._view: ItemView | None = None
        self._key = None
        self._lay = QVBoxLayout(self)
        self._more = plain_label()
        self._lay.addWidget(self._more)
        self.hide()

    def show_items(self, items: list[InboxItem]) -> None:
        key = (tuple(items), int(self._clock() // 60))  # ages refresh per minute; same items keep the view
        if key == self._key:
            return
        self._key = key
        if self._view:
            self._lay.removeWidget(self._view)
            self._view.deleteLater()
            self._view = None
        if not items:
            self._more.setText("")
            self.hide()
            return
        top = order(items)[0]
        self._view = ItemView(top, self._clock)
        self._view.decided.connect(self.decided)
        self._view.open_session.connect(self.open_session)
        self._lay.insertWidget(0, self._view)
        n = len(items) - 1
        self._more.setText(f"+{n} more" if n else "")
        self._more.setVisible(bool(n))
        self.show()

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

    def click_body(self) -> None:
        self._view.click_body()
