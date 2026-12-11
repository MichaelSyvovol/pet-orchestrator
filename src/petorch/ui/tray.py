from PySide6.QtCore import Signal
from PySide6.QtGui import QActionGroup, QColor, QIcon, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

TITLE = "Pet Orchestrator"


class Tray(QSystemTrayIcon):
    pet_chosen = Signal(str)

    def __init__(self, icon: QIcon | None = None, parent=None):
        if icon is None:
            pm = QPixmap(16, 16)
            pm.fill(QColor(200, 50, 50))
            icon = QIcon(pm)
        super().__init__(icon, parent)
        self.menu = QMenu()
        self.show_action = self.menu.addAction("Show")
        self.quiet_action = self.menu.addAction("Quiet mode")
        self.quiet_action.setCheckable(True)
        self.pet_menu = self.menu.addMenu("Pet")
        self.cost_action = self.menu.addAction("Cost today")
        self.history_action = self.menu.addAction("History…")
        self.autostart_action = self.menu.addAction("Start with Windows")
        self.autostart_action.setCheckable(True)
        self.pause_action = self.menu.addAction("Pause")
        self.pause_action.setCheckable(True)
        self.tg_action = self.menu.addAction("Start Telegram chat")
        self.quit_action = self.menu.addAction("Quit")
        self.setContextMenu(self.menu)
        self.setToolTip(TITLE)

    def set_pets(self, pets: list[tuple[str, str]], current: str | None) -> None:
        """Bundled pets as (id, name) with `current` checked; "Custom (config)" is checked when `current` is None."""
        self.pet_menu.clear()
        group = QActionGroup(self.pet_menu)
        for pet_id, name in pets:
            a = self.pet_menu.addAction(name)
            a.setCheckable(True)
            a.setChecked(pet_id == current)
            group.addAction(a)
            a.triggered.connect(lambda _=False, pet_id=pet_id: self.pet_chosen.emit(pet_id))
        custom = self.pet_menu.addAction("Custom (config)")
        custom.setCheckable(True)
        custom.setChecked(current is None)
        custom.setEnabled(False)

    def set_telegram(self, running: bool, starting: bool = False) -> None:
        self.tg_action.setText("Telegram chat: running" if running
                               else "Telegram chat: starting…" if starting else "Start Telegram chat")
        self.tg_action.setEnabled(not (running or starting))

    def set_error(self, text: str | None) -> None:
        self.setToolTip(TITLE if text is None else f"{TITLE}\n{text}")
