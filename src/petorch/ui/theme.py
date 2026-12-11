from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

COLORS = {
    "window": "#1f1f1f", "card": "#2b2b2b", "card_hover": "#333333", "border": "#3d3d3d",
    "text": "#f3f3f3", "secondary": "#c8c8c8", "dim": "#9a9a9a",
    "accent": "#3fb7ae", "on_accent": "#111111",
    "ok": "#6ccb5f", "attention": "#f2c94c", "failure": "#ff6b6b", "info": "#5aa9ff",
}
FAMILIES = ["Segoe UI Variable", "Segoe UI"]
BODY_PX, SECONDARY_PX = 13, 12

_KIND = {"failed": "failure", "approval": "attention", "overcap": "attention", "blocked": "attention",
         "cost": "attention", "stale": "attention", "undelivered": "attention", "dispatched": "info",
         "digest": "info", "finished": "ok", "auto-skipped": "dim"}
KIND_COLOR = {k: COLORS[v] for k, v in _KIND.items()}


def _luminance(color: str) -> float:
    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4
    r, g, b = (int(color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(fg: str, bg: str) -> float:
    hi, lo = sorted((_luminance(fg), _luminance(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def font(px: int = BODY_PX, weight: QFont.Weight = QFont.Normal) -> QFont:
    f = QFont()
    f.setFamilies(FAMILIES)
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def qss() -> str:
    c = COLORS
    return f"""
QToolTip {{ background: {c['card']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 4px 6px; }}
QMenu {{ background: {c['card']}; border: 1px solid {c['border']}; padding: 4px; }}
QMenu::item {{ padding: 6px 24px 6px 12px; border-radius: 4px; }}
QMenu::item:selected {{ background: {c['card_hover']}; }}
QMenu::item:disabled {{ color: {c['dim']}; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 8px; }}
QPushButton {{ background: {c['card_hover']}; border: 1px solid {c['border']}; border-radius: 4px;
    padding: 5px 12px; min-height: 18px; }}
QPushButton:hover {{ background: #3a3a3a; }}
QPushButton:pressed {{ background: {c['card']}; }}
QPushButton:focus {{ border: 1px solid {c['accent']}; }}
QPushButton:disabled {{ color: {c['dim']}; }}
QPushButton[accent="true"] {{ background: {c['accent']}; color: {c['on_accent']}; border: 1px solid {c['accent']}; }}
QPushButton[accent="true"]:hover {{ background: #4cc6bd; }}
QPushButton[accent="true"]:focus {{ border: 1px solid {c['text']}; }}
QPushButton[accent="true"]:disabled {{ background: #2c6f6a; color: #1f1f1f; }}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: {c['card']};
    border: 1px solid {c['border']}; border-radius: 4px; padding: 4px 6px;
    selection-background-color: {c['accent']}; selection-color: {c['on_accent']}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border: 1px solid {c['accent']}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle {{ background: #5a5a5a; border-radius: 3px; margin: 2px; }}
QScrollBar::handle:hover {{ background: #7a7a7a; }}
QScrollBar::handle:vertical {{ min-height: 24px; }}
QScrollBar::handle:horizontal {{ min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""


def palette() -> QPalette:
    c, p = COLORS, QPalette()
    for role, name in ((QPalette.Window, "window"), (QPalette.WindowText, "text"), (QPalette.Base, "card"),
                       (QPalette.AlternateBase, "card_hover"), (QPalette.Text, "text"), (QPalette.Button, "card_hover"),
                       (QPalette.ButtonText, "text"), (QPalette.ToolTipBase, "card"), (QPalette.ToolTipText, "text"),
                       (QPalette.PlaceholderText, "dim"), (QPalette.Highlight, "accent"),
                       (QPalette.HighlightedText, "on_accent"), (QPalette.Link, "accent")):
        p.setColor(role, QColor(c[name]))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, QColor(c["dim"]))
    return p


def apply(app: QApplication) -> None:
    if app.property("petorch_theme"):
        return
    app.setProperty("petorch_theme", True)
    app.setFont(font())
    app.setPalette(palette())
    app.setStyleSheet(qss())
