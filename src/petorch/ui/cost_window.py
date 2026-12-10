import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from petorch.costs import CostSummary

NOTE = "List-price estimate from ccusage, not the bill."


class CostWindow(QWidget):
    def __init__(self) -> None:
        super().__init__(None, Qt.Tool)
        self.setWindowTitle("Cost today")
        self._box = QVBoxLayout(self)
        self._labels: list[QLabel] = []
        self.set_summary(None)

    def set_summary(self, s: CostSummary | None) -> None:
        if s is None:
            texts = ["No cost data yet", NOTE]
        else:
            texts = [f"Today: {s.tokens:,} tokens, ${s.usd:.2f}",
                     f"Orchestrator: ${s.orchestrator[1]:.2f} · Workers: ${s.workers[1]:.2f}"]
            for name, (tokens, usd) in sorted(s.models.items(), key=lambda m: -m[1][1]):
                texts.append(f"{name}: {tokens:,} tokens, ${usd:.2f}")
            if s.error:
                texts.append(f"Error: {s.error}")
            texts.append("Not loaded yet" if s.updated_at is None
                         else "Updated " + time.strftime("%H:%M", time.localtime(s.updated_at)))
            texts.append(NOTE)
        while self._labels:
            label = self._labels.pop()
            self._box.removeWidget(label)
            label.deleteLater()
        for text in texts:
            label = QLabel(text)
            label.setTextFormat(Qt.PlainText)
            self._box.addWidget(label)
            self._labels.append(label)
        self._texts = texts

    def lines(self) -> list[str]:
        return list(self._texts)
