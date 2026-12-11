import time

from PySide6 import QtGui
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QTextLayout, QTextOption
from PySide6.QtWidgets import QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout

from petorch.inbox import InboxItem
from petorch.notify import display_path, item_key
from petorch.sessions import Session
from petorch.ui import theme
from petorch.ui.theme import COLORS, KIND_COLOR

DECIDABLE = ("approval", "overcap")
_STATUS = {"busy": ("busy", "info"), "idle": ("idle", "dim"), "blocked": ("blocked", "attention"),
           "waiting-approval": ("waiting", "attention"), "failed": ("failed", "failure"), "done": ("done", "ok")}


def age_text(seconds: float) -> str:
    s = max(0, int(seconds))
    return "<1m" if s < 60 else f"{s // 60}m" if s < 3600 else f"{s // 3600}h"


def elide_lines(text: str, font: QFont, width: int, max_lines: int | None = 1) -> str:
    """Wrap `text` to `width` (anywhere if a word is too long), keep `max_lines` (all when None), elide the last."""
    flat, width = " ".join(text.split()), max(1, width)
    metrics = QFontMetrics(font)
    if max_lines is not None and max_lines <= 1:
        return metrics.elidedText(flat, Qt.ElideRight, width)
    layout = QTextLayout(flat, font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    layout.beginLayout()
    starts = []
    while max_lines is None or len(starts) <= max_lines:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        starts.append(line.textStart())
    layout.endLayout()
    if max_lines is None or len(starts) <= max_lines:
        return "\n".join(flat[a:b].strip() for a, b in zip(starts, starts[1:] + [len(flat)]))
    kept = [flat[a:b].strip() for a, b in zip(starts[:max_lines - 1], starts[1:max_lines])]
    return "\n".join(kept + [metrics.elidedText(flat[starts[max_lines - 1]:], Qt.ElideRight, width)])


class Elided(QLabel):
    """Plain text elided to its width on `max_lines` lines (wrapped first); the full text goes to the tooltip when cut."""

    def __init__(self, text: str = "", name: str = "", px: int = theme.BODY_PX,
                 weight: QFont.Weight = QFont.Normal, max_lines: int | None = 1):
        super().__init__()
        self._full = text
        self._max_lines = max_lines
        self.setObjectName(name)
        self.setTextFormat(Qt.PlainText)
        self.setFont(theme.font(px, weight))
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setMinimumWidth(1)
        self._fit()

    def full(self) -> str:
        return self._full

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        shown = elide_lines(self._full, self.font(), self.width(), self._max_lines)
        self.setText(shown)
        cut = "".join(shown.split()) != "".join(self._full.split())
        self.setToolTip(QtGui.Qt.convertFromPlainText(self._full, Qt.WhiteSpaceNormal) if cut else "")


def _small(text: str, name: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setTextFormat(Qt.PlainText)
    label.setFont(theme.font(theme.SECONDARY_PX))
    return label


def _stripe(color: str) -> QFrame:
    s = QFrame()
    s.setFixedWidth(4)
    s.setStyleSheet(f"background: {color}; border: none; border-radius: 2px;")
    return s


class DismissButton(QAbstractButton):
    """Painted ✕: visible while the card is hovered or the button has keyboard focus."""

    def __init__(self, title: str):
        super().__init__()
        self.setFixedSize(24, 24)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setAccessibleName(f"Dismiss: {title}")
        self.setToolTip("Dismiss")

    def paintEvent(self, event) -> None:
        card = self.parentWidget()
        if not (self.hasFocus() or self.underMouse() or (card and card.underMouse())):
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#454545"))
            p.drawRoundedRect(r, 4, 4)
        if self.hasFocus():
            p.setPen(QPen(QColor(COLORS["accent"]), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r, 4, 4)
        c, d = r.center(), 4.0
        p.setPen(QPen(QColor(COLORS["text"] if self.underMouse() else COLORS["secondary"]), 1.4,
                      Qt.SolidLine, Qt.RoundCap))
        p.drawLine(c + QPointF(-d, -d), c + QPointF(d, d))
        p.drawLine(c + QPointF(-d, d), c + QPointF(d, -d))


def _two_lines(card: QFrame, stripe: QFrame | None, top: list, secondary: "Elided", buttons: list) -> None:
    """Line 1: `top` widgets (the Elided one stretches); line 2: secondary text, then the actions on the right."""
    lay = QHBoxLayout(card)
    lay.setContentsMargins(10 if stripe else 12, 8, 6, 8)
    lay.setSpacing(10)
    if stripe:
        lay.addWidget(stripe)
    col = QVBoxLayout()
    col.setSpacing(4)
    row1, row2 = QHBoxLayout(), QHBoxLayout()
    row1.setSpacing(8)
    row2.setSpacing(6)
    for w in top:
        if isinstance(w, Elided):
            w.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            row1.addWidget(w, 1)
        else:
            row1.addWidget(w, 0, Qt.AlignTop)
    row2.addWidget(secondary, 1)
    for b in buttons:
        row2.addWidget(b)
    col.addLayout(row1)
    col.addLayout(row2)
    secondary.setVisible(bool(secondary.full() or buttons))
    lay.addLayout(col, 1)


class _Card(QFrame):
    open_session = Signal(str)

    def __init__(self, session_id: str):
        super().__init__()
        self._sid = session_id
        self.setObjectName("card")
        self.setAttribute(Qt.WA_Hover)
        if session_id:
            self.setCursor(Qt.PointingHandCursor)

    def _button(self, text: str, title: str, slot, accent: bool = False) -> QPushButton:
        b = QPushButton(text)
        b.setAccessibleName(f"{text}: {title}")
        b.setCursor(Qt.PointingHandCursor)
        if accent:
            b.setProperty("accent", True)
        b.clicked.connect(slot)
        return b

    def click_body(self) -> None:
        if self._sid:
            self.open_session.emit(self._sid)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.click_body()

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self.update()
        for b in self.findChildren(DismissButton):
            b.update()

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self.update()
        for b in self.findChildren(DismissButton):
            b.update()


class ItemCard(_Card):
    """Two-line inbox card: stripe, title + age, path · detail; inline actions and a ✕ dismiss."""

    decided = Signal(str, str)
    cancelled = Signal(str)
    check_status = Signal(str)
    dismissed = Signal(object)

    def __init__(self, item: InboxItem, clock=time.time):
        super().__init__(item.session_id)
        self._item = item
        self._done = False
        self.key = item_key(item)
        self.refocus: str | None = None
        whole = None if item.kind in DECIDABLE else 1  # never ask for a decision on text the owner cannot see
        self.title = Elided(item.title, "title", weight=QFont.DemiBold, max_lines=whole)
        self.age = _small(age_text(clock() - item.created_at), "age")
        self.secondary = Elided(" · ".join(x for x in (display_path(item.folder) if item.folder else "", item.detail)
                                           if x), "secondary", theme.SECONDARY_PX, max_lines=whole)
        self.accept = self.skip = self.open = self.cancel = self.check = None
        t = item.title
        if item.kind in DECIDABLE and item.request_id:
            self.accept = self._button("Accept", t, lambda: self._decide("accept"), accent=True)
            self.skip = self._button("Skip", t, lambda: self._decide("skip"))
        elif item.kind == "dispatched":
            self.cancel = self._button("Cancel", t, self._cancel)
        elif item.session_id:
            self.open = self._button("Open", t, self.click_body)
            if item.kind == "stale" and item.background:
                self.check = self._button("Check status", t, self._check)
        self.dismiss = DismissButton(t)
        self.dismiss.clicked.connect(lambda: self.dismissed.emit(self._item))
        buttons = [b for b in (self.accept, self.skip, self.cancel, self.check, self.open) if b]
        _two_lines(self, _stripe(KIND_COLOR.get(item.kind, COLORS["dim"])), [self.title, self.age, self.dismiss],
                   self.secondary, buttons)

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
            button = getattr(self, self.refocus or "", None)
            if button:
                button.setFocus(Qt.OtherFocusReason)
        self.refocus = None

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


class SessionCard(_Card):
    """Session row: status pill, name + age, relative path; Open and, for background sessions, Stop."""

    stop_pressed = Signal(str)

    def __init__(self, s: Session, clock=time.time):
        super().__init__(s.session_id)
        self.key = s.session_id
        self.bg_id = s.bg_id if s.kind == "background" else None
        self.status, tone = _STATUS.get(s.status, (s.status, "dim"))
        rgb = QColor(COLORS[tone])
        self.pill = QLabel(self.status)
        self.pill.setObjectName("pill")
        self.pill.setFont(theme.font(theme.SECONDARY_PX, QFont.DemiBold))
        self.pill.setStyleSheet(f"color: {COLORS[tone]}; background: rgba({rgb.red()}, {rgb.green()}, {rgb.blue()}, 38);"
                                " border-radius: 8px; padding: 0 7px;")
        name = s.name + (" (resumed)" if s.resumed else "")
        self.name = Elided(name, "title", weight=QFont.DemiBold)
        self.age = _small(age_text(clock() - s.last_event_at), "age")
        self.path = Elided(display_path(s.cwd), "secondary", theme.SECONDARY_PX)
        self.open = self._button("Open", name, self.click_body)
        self.stop = None
        if self.bg_id:
            self.stop = self._button("Stop", name, lambda: self.stop_pressed.emit(self.bg_id))
        _two_lines(self, None, [self.pill, self.name, self.age], self.path, [b for b in (self.open, self.stop) if b])

    def set_stop_state(self, armed: bool, stopping: bool) -> None:
        if not self.stop:
            return
        text = "Stopping…" if stopping else "Press again to stop" if armed else "Stop"
        self.stop.setText(text)
        self.stop.setAccessibleName(f"{text}: {self.name.full()}")
        self.stop.setEnabled(not stopping)
        a = COLORS["attention"]
        self.stop.setStyleSheet(f"QPushButton {{ color: {a}; border: 1px solid {a}; }}"
                                f"QPushButton:focus {{ border: 1px solid {COLORS['text']}; }}" if armed else "")
