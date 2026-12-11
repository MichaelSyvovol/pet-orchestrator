import re

from PySide6.QtCore import QAbstractAnimation, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer, Signal
from PySide6 import QtGui
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from petorch.inbox import InboxItem
from petorch.ui import theme
from petorch.ui.cards import elide_lines
from petorch.ui.theme import COLORS, KIND_COLOR

GUARD_MS = 400
DECIDABLE = ("approval", "overcap")
BODY_W = 320
SHADOW = 14
BLUR = 12
RADIUS = 12
TAIL_H, TAIL_W = 10, 20
GAP = 2
PAD_L, PAD_T, PAD_R, PAD_B = 24, 10, 8, 12


def breakable(text: str) -> str:
    return re.sub(r"\S{20}(?=\S)", lambda m: m.group(0) + "​", text)


class _Line(QLabel):
    """Plain text elided to its width on `max_lines` lines (full text in the tooltip), or fully wrapped when `wrap`."""

    def __init__(self, px: int, weight: QFont.Weight, color: str):
        super().__init__()
        self._full, self._max_lines = "", 1
        self.cut = False
        self.setTextFormat(Qt.PlainText)
        self.setFont(theme.font(px, weight))
        self.setStyleSheet(f"color: {color}; background: transparent;")
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def set_full(self, text: str, wrap: bool = False, max_lines: int = 1) -> None:
        self._full, self._max_lines = text, max_lines
        self.setWordWrap(wrap)
        self._fit()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        if self.wordWrap():
            self.setText(breakable(self._full))
            self.setToolTip("")
            self.cut = False
            return
        shown = elide_lines(self._full, self.font(), self.width(), self._max_lines)
        self.setText(shown)
        self.cut = "".join(shown.split()) != "".join(self._full.split())
        self.setToolTip(QtGui.Qt.convertFromPlainText(self._full, Qt.WhiteSpaceNormal) if self.cut else "")


class _CloseButton(QAbstractButton):
    def __init__(self):
        super().__init__()
        self.setFixedSize(24, 24)
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAccessibleName("Close")
        self.setToolTip("Close")

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.underMouse() or self.isDown():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#404040"))
            p.drawRoundedRect(QRectF(self.rect()), 4, 4)
        c, d = QRectF(self.rect()).center(), 4.0
        p.setPen(QPen(QColor(COLORS["text"] if self.underMouse() else COLORS["secondary"]), 1.4,
                      Qt.SolidLine, Qt.RoundCap))
        p.drawLine(c + QPointF(-d, -d), c + QPointF(d, d))
        p.drawLine(c + QPointF(-d, d), c + QPointF(d, -d))


class SpeechBubble(QWidget):
    """Transient speech bubble next to the pet: one inbox item or a message, fades in and out."""

    decided = Signal(str, str)
    open_session = Signal(str)
    cancelled = Signal(str)
    check_status = Signal(str)
    more_clicked = Signal()
    closed = Signal()

    def __init__(self, guard_ms: int = GUARD_MS, parent=None):
        super().__init__(parent, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowDoesNotAcceptFocus)
        for attr in (Qt.WA_TranslucentBackground, Qt.WA_ShowWithoutActivating, Qt.WA_AlwaysShowToolTips):
            self.setAttribute(attr)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedWidth(BODY_W + 2 * SHADOW)
        self._guard_ms = guard_ms
        self._item: InboxItem | None = None
        self._message = self._sticky = self._done = self._hover = False
        self._timeout_ms = 0
        self._stripe = COLORS["info"]
        self._tail_up = False
        self._tail_x = self.width() / 2
        self.setStyleSheet(self._qss())

        self._title = _Line(theme.BODY_PX, QFont.DemiBold, COLORS["text"])
        self._title.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._detail = _Line(theme.SECONDARY_PX, QFont.Normal, COLORS["secondary"])
        self._more = QPushButton()
        self._more.setObjectName("chip")
        self._more.clicked.connect(self.more_clicked)
        self._close = _CloseButton()
        self._close.clicked.connect(self._fade_out)
        self._accept, self._skip = QPushButton("Accept"), QPushButton("Skip")
        self._accept.setObjectName("accept")
        self._review = QPushButton("Review")
        self._review.clicked.connect(self.more_clicked)
        self._cancel, self._check = QPushButton("Cancel"), QPushButton("Check status")
        self._accept.clicked.connect(lambda: self._decide("accept"))
        self._skip.clicked.connect(lambda: self._decide("skip"))
        self._cancel.clicked.connect(self._do_cancel)
        self._check.clicked.connect(self._do_check)

        self._lay = QVBoxLayout(self)
        self._lay.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(self._title, 1)
        top.addWidget(self._more, 0, Qt.AlignTop)
        top.addWidget(self._close, 0, Qt.AlignTop)
        self._lay.addLayout(top)
        detail_row = QHBoxLayout()
        detail_row.setContentsMargins(0, 0, PAD_L - PAD_R, 0)
        detail_row.addWidget(self._detail)
        self._lay.addLayout(detail_row)
        self._actions = QWidget()
        row = QHBoxLayout(self._actions)
        row.setContentsMargins(0, 10, PAD_L - PAD_R, 0)
        row.setSpacing(8)
        for b in (self._accept, self._review, self._skip, self._cancel, self._check):
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            row.addWidget(b, 1)
        self._more.setFocusPolicy(Qt.NoFocus)
        self._more.setCursor(Qt.PointingHandCursor)
        self._lay.addWidget(self._actions)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)
        self._guard = QTimer(self)
        self._guard.setSingleShot(True)
        self._guard.timeout.connect(self._release)
        self._fade_in_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_in_anim.setDuration(150)
        self._fade_in_anim.setEndValue(1.0)
        self._fade_out_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_out_anim.setDuration(120)
        self._fade_out_anim.setEndValue(0.0)
        self._fade_out_anim.finished.connect(self._gone)
        self.hide()

    @staticmethod
    def _qss() -> str:
        c = COLORS
        return f"""
QPushButton {{ background: {c['card_hover']}; color: {c['text']}; border: 1px solid {c['border']};
    border-radius: 4px; padding: 5px 12px; font-size: {theme.BODY_PX}px; }}
QPushButton:hover {{ background: #3a3a3a; }}
QPushButton:pressed {{ background: {c['card']}; }}
QPushButton:disabled {{ color: {c['dim']}; }}
QPushButton#accept {{ background: {c['accent']}; color: {c['on_accent']}; border: 1px solid {c['accent']};
    font-weight: 600; }}
QPushButton#accept:hover {{ background: #4cc6bd; }}
QPushButton#accept:disabled {{ background: #2c6f6a; color: #1f1f1f; border-color: #2c6f6a; }}
QPushButton#chip {{ background: {c['border']}; color: {c['text']}; border: none; border-radius: 9px;
    padding: 1px 8px; font-size: {theme.SECONDARY_PX}px; font-weight: 600; min-height: 16px; }}
QPushButton#chip:hover {{ background: #4a4a4a; }}
"""

    # --- public API ---

    def show_item(self, item: InboxItem, more: int, timeout_s: float, anchor: QRect, area: QRect) -> None:
        same = item == self._item and self.isVisible() and not self._fading()
        self._item, self._message, self._sticky = item, False, False
        self._stripe = KIND_COLOR.get(item.kind, COLORS["dim"])
        self._title.set_full(item.title, max_lines=3 if item.kind in DECIDABLE else 1)
        self._detail.set_full(item.detail)
        self._detail.setVisible(bool(item.detail))
        decidable = item.kind in DECIDABLE and bool(item.request_id)
        cancellable = item.kind == "dispatched" and bool(item.request_id)
        checkable = item.kind == "stale" and item.background and bool(item.session_id)
        for b, on, verb in ((self._accept, decidable, "Accept"), (self._skip, decidable, "Skip"),
                            (self._cancel, cancellable, "Cancel"), (self._check, checkable, "Check status")):
            b.setVisible(on)
            b.setAccessibleName(f"{verb}: {item.title}")
        self._review.setAccessibleName(f"Review in Inbox: {item.title}")
        self._actions.setVisible(decidable or cancellable or checkable)
        self._check.setEnabled(True)
        self._more.setText(f"+{more}" if more > 0 else "")
        self._more.setAccessibleName(f"Show {more} more in Inbox")
        self._more.setVisible(more > 0)
        self.setCursor(Qt.PointingHandCursor if self._clickable() else Qt.ArrowCursor)
        if not same:
            self._done = False
            self._set_guarded(True)
            if decidable or cancellable:
                self._set_guarded(False)
                self._guard.start(self._guard_ms)
        self._present(anchor, area, int(timeout_s * 1000))

    def show_message(self, lines: list[str], sticky: bool, anchor: QRect, area: QRect,
                     timeout_s: float = 5.0) -> None:
        title, *rest = lines or [""]
        self._item, self._message, self._sticky, self._done = None, True, sticky, False
        self._stripe = COLORS["failure"] if sticky else COLORS["info"]
        self._title.set_full(title)
        self._detail.set_full("\n".join(rest), wrap=True)
        self._detail.setVisible(bool(rest))
        self._actions.hide()
        self._more.hide()
        self.setCursor(Qt.PointingHandCursor if self._clickable() else Qt.ArrowCursor)
        self._present(anchor, area, 0 if sticky else int(timeout_s * 1000))

    def hide_now(self) -> None:
        self._stop_all()
        self.hide()
        self._item, self._hover = None, False
        self.setWindowOpacity(1.0)

    def reposition(self, anchor: QRect, area: QRect) -> None:
        """Follow the pet without touching the timeout."""
        self._place(anchor, area)

    def current(self) -> InboxItem | None:
        return self._item if self.isVisible() else None

    def remaining_ms(self) -> int:
        return self._timer.remainingTime()

    # --- test accessors ---

    def title_text(self) -> str:
        return self._title.text()

    def detail_text(self) -> str:
        return self._detail.text()

    def more_text(self) -> str:
        return self._more.text()

    def title_label(self) -> QLabel:
        return self._title

    def accept_button(self) -> QPushButton | None:
        return self._accept if self._accept.isVisibleTo(self) else None

    def skip_button(self) -> QPushButton | None:
        return self._skip if self._skip.isVisibleTo(self) else None

    def review_button(self) -> QPushButton | None:
        return self._review if self._review.isVisibleTo(self) else None

    def close_button(self) -> QAbstractButton:
        return self._close

    def more_button(self) -> QPushButton:
        return self._more

    def body_rect(self) -> QRect:
        return self._body().toRect()

    def tail_x(self) -> float:
        return self._tail_x

    def tail_up(self) -> bool:
        return self._tail_up

    # --- internals ---

    def _clickable(self) -> bool:
        if self._message:
            return not self._sticky
        return bool(self._item and self._item.session_id and self._item.kind not in DECIDABLE)

    def _set_guarded(self, enabled: bool) -> None:
        for b in (self._accept, self._skip, self._cancel):
            b.setEnabled(enabled)

    def _release(self) -> None:
        if not self._done:
            self._set_guarded(True)

    def _decide(self, decision: str) -> None:
        if self._done or not self._item:
            return
        self._done = True
        self._set_guarded(False)
        self._fade_out()  # before the emit: a handler may show the next popup, which must survive
        self.decided.emit(self._item.request_id, decision)

    def _do_cancel(self) -> None:
        if self._done or not self._item:
            return
        self._done = True
        self._set_guarded(False)
        self._fade_out()
        self.cancelled.emit(self._item.request_id)

    def _do_check(self) -> None:
        if self._item:
            self._check.setEnabled(False)
            self.check_status.emit(self._item.session_id)

    def _present(self, anchor: QRect, area: QRect, timeout_ms: int) -> None:
        self._fade_out_anim.stop()
        self._timeout_ms = timeout_ms
        self._place(anchor, area)
        if not self.isVisible():
            # placed again once shown (transparent): children of a hidden window keep stale size hints
            self.setWindowOpacity(0.0)
            self.show()
            self._place(anchor, area)
            self._fade_in_anim.setStartValue(0.0)
            self._fade_in_anim.start()
        else:
            self._fade_in_anim.stop()
            self.setWindowOpacity(1.0)
            self.update()
        self._timer.stop()
        if timeout_ms > 0 and not self._hover:
            self._timer.start(timeout_ms)

    def _place(self, anchor: QRect, area: QRect) -> None:
        self._set_margins(False)
        self._lay.activate()  # gives the labels their real width, so the wrapped title is measured right
        for label in (self._title, self._detail):
            label._fit()
        self._sync_accept()
        self._lay.invalidate()
        h = self._lay.totalHeightForWidth(self.width()) if self._lay.hasHeightForWidth() \
            else self._lay.totalSizeHint().height()
        self.setFixedHeight(h)
        w, cx = self.width(), anchor.center().x()
        y = anchor.top() - GAP - h
        self._tail_up = y < area.top()
        if self._tail_up:
            y = min(anchor.bottom() + 1 + GAP, area.bottom() + 1 - h)
        y = max(y, area.top())
        x = max(area.left(), min(cx - w // 2, area.right() + 1 - w))
        lo = SHADOW + RADIUS + TAIL_W / 2
        self._tail_x = max(lo, min(cx - x + 0.5, w - lo))
        self._set_margins(self._tail_up)
        self.move(x, y)

    def _sync_accept(self) -> None:
        """Accept only on text shown whole; a cut command or task offers Review in the Inbox instead."""
        item = None if self._message else self._item
        decidable = bool(item and item.kind in DECIDABLE and item.request_id)
        cut = decidable and (self._title.cut or (item.kind == "overcap" and self._detail.cut))
        self._accept.setVisible(decidable and not cut)
        self._review.setVisible(cut)

    def _set_margins(self, tail_up: bool) -> None:
        self._lay.setContentsMargins(SHADOW + PAD_L, SHADOW + PAD_T + (TAIL_H if tail_up else 0),
                                     SHADOW + PAD_R, SHADOW + PAD_B + (0 if tail_up else TAIL_H))

    def _fading(self) -> bool:
        return self._fade_out_anim.state() == QAbstractAnimation.Running

    def _stop_all(self) -> None:
        for t in (self._timer, self._guard, self._fade_in_anim, self._fade_out_anim):
            t.stop()

    def _fade_out(self) -> None:
        if not self.isVisible() or self._fading():
            return
        self._timer.stop()
        self._fade_in_anim.stop()
        self._fade_out_anim.setStartValue(self.windowOpacity())
        self._fade_out_anim.start()

    def _gone(self) -> None:
        self.hide_now()
        self.closed.emit()

    def enterEvent(self, event) -> None:
        self._hover = True
        self._timer.stop()
        if self._fading() and not self._done:
            self._fade_out_anim.stop()
            self.setWindowOpacity(1.0)
        self.update()

    def leaveEvent(self, event) -> None:
        self._hover = False
        if self.isVisible() and self._timeout_ms > 0 and not self._fading():
            self._timer.start(self._timeout_ms)
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton or not self._body().contains(event.position()) or not self._clickable():
            return
        item = self._item
        self._fade_out()
        if item:
            self.open_session.emit(item.session_id)

    # --- painting ---

    def _body(self) -> QRectF:
        r = QRectF(self.rect()).adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)
        return r.adjusted(0, TAIL_H, 0, 0) if self._tail_up else r.adjusted(0, 0, 0, -TAIL_H)

    def _path(self) -> QPainterPath:
        b = self._body().adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(b, RADIUS, RADIUS)
        x, half = self._tail_x, TAIL_W / 2
        base, tip, inside = (b.top(), b.top() - TAIL_H, b.top() + 2) if self._tail_up \
            else (b.bottom(), b.bottom() + TAIL_H, b.bottom() - 2)
        tail = QPainterPath(QPointF(x - half, inside))
        for px, py in ((x - half, base), (x, tip), (x + half, base), (x + half, inside)):
            tail.lineTo(px, py)
        tail.closeSubpath()
        return path.united(tail).simplified()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = self._path()
        shadow = path.translated(0, 2)
        for i in range(BLUR, 0, -1):
            p.strokePath(shadow, QPen(QColor(0, 0, 0, 6), i * 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        hover = self._hover and self._clickable()
        p.fillPath(path, QColor(COLORS["card_hover" if hover else "card"]))
        p.strokePath(path, QPen(QColor(COLORS["border"]), 1))
        b = self._body()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._stripe))
        p.drawRoundedRect(QRectF(b.left() + 10, b.top() + 12, 4, b.height() - 24), 2, 2)
