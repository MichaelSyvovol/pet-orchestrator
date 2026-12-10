import pytest
from PySide6.QtCore import QPoint, Qt

from petorch.config import Settings
from petorch.hotkey import parse_hotkey
from petorch.ui.pet_window import PetWindow
from petorch.ui.sprite import SpriteView
from petorch.ui.tray import Tray


def test_state_maps_to_row(app, animations):
    v = SpriteView(animations, scale=0.5)
    v.set_state("running")
    assert v.current()[0] == "running"
    v.set_state("sleep")
    assert v.current()[0] == "idle"


def test_placeholder_without_atlas(app):
    v = SpriteView(None, scale=0.5)
    v.set_state("running")
    v.repaint()


def test_window_flags(app, animations):
    w = PetWindow(SpriteView(animations, 0.5), Settings())
    f = w.windowFlags()
    assert f & Qt.FramelessWindowHint and f & Qt.WindowStaysOnTopHint and f & Qt.Tool
    assert w.testAttribute(Qt.WA_TranslucentBackground)


def test_size_follows_scale(app, animations):
    w = PetWindow(SpriteView(animations, 0.5), Settings())
    assert (w.sprite.width(), w.sprite.height()) == (96, 104)


def test_look_at_and_mask(app, animations):
    v = SpriteView(animations, 0.5)
    v.look_at(90)  # no look rows in test sheet: falls back, must not raise
    v.look_at(None)
    assert not v.mask().isEmpty()


def test_drag_direction_and_restore(app, animations):
    w = PetWindow(SpriteView(animations, 0.5), Settings())
    w.sprite.set_state("waving")
    w.drag_to(QPoint(10, 0), QPoint(0, 0))
    assert w.sprite.current()[0] == "running-right"
    w.drag_to(QPoint(0, 0), QPoint(10, 0))
    assert w.sprite.current()[0] == "running-left"
    w.end_drag()
    assert w.sprite.current()[0] == "waving"


def test_tray_error_tooltip(app):
    t = Tray()
    t.set_error("hotkey refused")
    assert "hotkey refused" in t.toolTip()
    t.set_error(None)
    assert "hotkey refused" not in t.toolTip()


def test_parse_hotkey():
    assert parse_hotkey("Alt+Win+C") == (0x0001 | 0x0008, ord("C"))
    with pytest.raises(ValueError):
        parse_hotkey("C")
