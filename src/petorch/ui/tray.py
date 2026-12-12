from PySide6.QtCore import Signal
from PySide6.QtGui import QActionGroup, QColor, QIcon, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

TITLE = "Pet Orchestrator"
# Percent of the default size (scale 0.5) -> config scale. 200% draws the 192 px atlas cells 1:1, the sharpest it gets.
SIZES = ((100, 0.5), (125, 0.625), (150, 0.75), (175, 0.875), (200, 1.0))


class Tray(QSystemTrayIcon):
    pet_chosen = Signal(str)
    size_chosen = Signal(float)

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
        self.size_menu = self.menu.addMenu("Size")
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

    def set_pets(self, pets: list[tuple[str, str]], current: str | None, custom: bool = False) -> None:
        """Bundled pets as (id, name) with `current` checked. With `custom`, "Custom (from config)" follows; it is
        checked when `current` is None and emits `pet_chosen("")`."""
        self.pet_menu.clear()
        group = QActionGroup(self.pet_menu)
        for pet_id, name in pets + ([("", "Custom (from config)")] if custom else []):
            a = self.pet_menu.addAction(name)
            a.setCheckable(True)
            a.setChecked(pet_id == (current or ""))
            group.addAction(a)
            a.triggered.connect(lambda _=False, pet_id=pet_id: self.pet_chosen.emit(pet_id))

    def set_size(self, current: float) -> None:
        """The SIZES steps, with the one equal to `current` checked (none when config.json holds another scale)."""
        self.size_menu.clear()
        group = QActionGroup(self.size_menu)
        for percent, scale in SIZES:
            a = self.size_menu.addAction(f"{percent}%")
            a.setCheckable(True)
            a.setChecked(abs(scale - current) < 1e-6)
            group.addAction(a)
            a.triggered.connect(lambda _=False, scale=scale: self.size_chosen.emit(scale))

    def set_telegram(self, running: bool, starting: bool = False) -> None:
        self.tg_action.setText("Telegram chat: running" if running
                               else "Telegram chat: starting…" if starting else "Start Telegram chat")
        self.tg_action.setEnabled(not (running or starting))

    def set_error(self, text: str | None) -> None:
        self.setToolTip(TITLE if text is None else f"{TITLE}\n{text}")
