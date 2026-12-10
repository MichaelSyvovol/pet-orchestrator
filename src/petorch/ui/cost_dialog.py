from PySide6.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QLabel, QVBoxLayout


class CostThresholdDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Daily cost warning")
        label = QLabel("Warn me when today's estimated Claude cost passes this amount "
                       "(USD, list-price estimate). Nothing is stopped.")
        label.setWordWrap(True)
        self.spin = QDoubleSpinBox()
        self.spin.setRange(0.5, 10000)
        self.spin.setDecimals(2)
        self.spin.setPrefix("$")
        self.spin.setValue(10.0)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(label)
        layout.addWidget(self.spin)
        layout.addWidget(buttons)

    def value(self) -> float:
        return self.spin.value()


def ask_threshold(parent=None) -> float | None:
    d = CostThresholdDialog(parent)
    return d.value() if d.exec() == QDialog.Accepted else None
