from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

TITLE = "Pet Orchestrator"


class Tray(QSystemTrayIcon):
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

    def set_telegram(self, running: bool, starting: bool = False) -> None:
        self.tg_action.setText("Telegram chat: running" if running
                               else "Telegram chat: starting…" if starting else "Start Telegram chat")
        self.tg_action.setEnabled(not (running or starting))

    def set_error(self, text: str | None) -> None:
        self.setToolTip(TITLE if text is None else f"{TITLE}\n{text}")
