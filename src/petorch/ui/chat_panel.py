from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from petorch.dispatch import Refused, resolve_cwd


class ChatPanel(QWidget):
    submitted = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Tool)
        self.setWindowTitle("Pet Orchestrator chat")
        self.resize(420, 520)
        self.cwd: Path | None = None
        self._in_reply = False
        self._busy = False
        self._day: date | None = None
        self._enabled = True
        self.badge = QLabel()
        self.badge.setTextFormat(Qt.PlainText)
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Ask the orchestrator…")
        self.send = QPushButton("Send")
        row = QHBoxLayout()
        row.addWidget(self.input, 1)
        row.addWidget(self.send)
        lay = QVBoxLayout(self)
        for w in (self.badge, self.log):
            lay.addWidget(w)
        lay.addLayout(row)
        lay.addWidget(self.status)
        self.send.clicked.connect(self._submit)
        self.input.returnPressed.connect(self._submit)

    def open(self, draft: str = "", cwd: Path | None = None) -> None:
        if draft:
            self.input.setText(draft)
        if cwd is not None:
            try:
                self.cwd = resolve_cwd(str(cwd))
                self.status.setText(f"Folder: {self.cwd}")
            except Refused as e:
                self.cwd = None
                self.status.setText(str(e))
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def _submit(self) -> None:
        text = self.input.text().strip()
        if not self._enabled or not text:
            return
        self.submitted.emit(f"[folder: {self.cwd}] {text}" if self.cwd else text)
        self.log.appendPlainText(f"You: {text}")
        self.input.clear()
        self.cwd = None
        self._in_reply = False

    def append_reply(self, chunk: str) -> None:
        if not self._in_reply:
            self._in_reply = True
            self.log.appendPlainText("Pet: ")
        self.log.moveCursor(QTextCursor.End)
        self.log.insertPlainText(chunk)

    def end_reply(self, error: str | None = None) -> None:
        self._in_reply = False
        if error:
            self.log.appendPlainText(f"(error: {error})")

    def set_state(self, busy: bool, queued: int) -> None:
        self._busy = busy
        self.status.setText("" if not busy else f"Thinking… ({queued} queued)" if queued else "Thinking…")

    def set_badge(self, model: str, fallback: bool) -> None:
        self.badge.setText("Opus (fallback)" if fallback else f"Orchestrator · {model}")

    def set_enabled(self, ok: bool, reason: str = "") -> None:
        self._enabled = ok
        self.input.setEnabled(ok)
        self.send.setEnabled(ok)
        self.status.setText(reason)

    def roll_day(self, day: date) -> None:
        if self._busy or self._in_reply:
            return
        if self._day is not None and day != self._day:
            self.log.clear()
        self._day = day
