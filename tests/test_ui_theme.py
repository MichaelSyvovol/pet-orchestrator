from typing import get_args

from petorch.inbox import Kind
from petorch.ui import theme
from petorch.ui.theme import COLORS, KIND_COLOR, contrast


def test_palette_text_contrast():
    assert contrast(COLORS["text"], COLORS["card"]) >= 4.5
    assert contrast(COLORS["secondary"], COLORS["card"]) >= 4.5
    assert contrast(COLORS["on_accent"], COLORS["accent"]) >= 4.5
    assert contrast(COLORS["dim"], COLORS["window"]) >= 3.0
    assert round(contrast("#000000", "#ffffff"), 1) == 21.0 and contrast("#ffffff", "#000000") == contrast("#000000", "#ffffff")


def test_cost_is_never_red():
    assert KIND_COLOR["cost"] == COLORS["attention"]
    assert set(KIND_COLOR) == set(get_args(Kind))
    assert KIND_COLOR["failed"] == COLORS["failure"]
    assert all(c != COLORS["failure"] for k, c in KIND_COLOR.items() if k != "failed")
    assert set(KIND_COLOR.values()) <= {COLORS[n] for n in ("ok", "attention", "failure", "info", "dim")}


def test_apply_sets_font_and_stylesheet_once(app):
    old_font, old_qss, old_pal = app.font(), app.styleSheet(), app.palette()
    try:
        theme.apply(app)
        assert app.styleSheet() == theme.qss() and app.font().pixelSize() == 13
        assert app.palette().color(app.palette().ColorRole.Window).name() == theme.COLORS["window"]
        assert "Segoe UI" in app.font().families()
        app.setStyleSheet("x {}")
        theme.apply(app)
        assert app.styleSheet() == "x {}"
    finally:
        app.setFont(old_font)
        app.setStyleSheet(old_qss)
        app.setPalette(old_pal)
        app.setProperty("petorch_theme", None)
