from datetime import date, datetime

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QComboBox, QDateEdit, QHBoxLayout, QListWidget, QVBoxLayout, QWidget

from petorch.history import History

ALL_SESSIONS = "All sessions"
ALL_TYPES = "All types"


def row_type(row: dict) -> str:
    return row.get("event", "") if row.get("kind") == "hook" else row.get("kind", "")


def filter_rows(rows: list[dict], session: str | None, type_: str | None) -> list[dict]:
    return [r for r in rows
            if (session is None or r.get("session_id") == session)
            and (type_ is None or row_type(r) == type_)]


def row_text(row: dict) -> str:
    cwd = str(row.get("cwd") or "").replace("\\", "/").rstrip("/")
    parts = [cwd.rsplit("/", 1)[-1], row.get("tool_name"), row.get("decision"),
             f"by {row['decided_by']}" if row.get("decided_by") else ""]
    head = f"{str(row.get('ts', ''))[11:19]}  {row_type(row)}  {str(row.get('session_id', ''))[:8]}  "
    return head + " ".join(str(p) for p in parts if p)


class HistoryWindow(QWidget):
    def __init__(self, history: History, today: date | None = None, parent=None):
        super().__init__(parent, Qt.Tool)
        self._history = history
        self._rows: list[dict] = []
        self.setWindowTitle("Event history")
        self.day = QDateEdit(QDate(today or datetime.now().date()))
        self.day.setCalendarPopup(True)
        self.session = QComboBox()
        self.type = QComboBox()
        self.list = QListWidget()
        top = QHBoxLayout()
        for w in (self.day, self.session, self.type):
            top.addWidget(w)
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.list)
        self.resize(560, 420)
        self.reload()
        self.day.dateChanged.connect(lambda _: self.reload())
        self.session.currentIndexChanged.connect(lambda _: self._render())
        self.type.currentIndexChanged.connect(lambda _: self._render())

    def _fill(self, combo: QComboBox, first: str, values: list[str]) -> None:
        keep = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(first, None)
        for v in values:
            combo.addItem(v, v)
        i = combo.findData(keep)
        combo.setCurrentIndex(max(i, 0))
        combo.blockSignals(False)

    def reload(self) -> None:
        self._rows = self._history.read(self.day.date().toPython())
        self._fill(self.session, ALL_SESSIONS, sorted({r["session_id"] for r in self._rows if r.get("session_id")}))
        self._fill(self.type, ALL_TYPES, sorted({row_type(r) for r in self._rows if row_type(r)}))
        self._render()

    def set_filters(self, session: str | None, type_: str | None) -> None:
        self.session.blockSignals(True)
        self.type.blockSignals(True)
        self.session.setCurrentIndex(max(self.session.findData(session), 0))
        self.type.setCurrentIndex(max(self.type.findData(type_), 0))
        self.session.blockSignals(False)
        self.type.blockSignals(False)
        self._render()

    def _render(self) -> None:
        rows = filter_rows(self._rows, self.session.currentData(), self.type.currentData())
        self.list.clear()
        self.list.addItems([row_text(r) for r in reversed(rows)])

    def count(self) -> int:
        return self.list.count()

    def texts(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count())]
