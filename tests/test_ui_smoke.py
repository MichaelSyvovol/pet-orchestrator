import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from petorch.config import Settings
from petorch.atlas import AnimationSet, Atlas, Row
from petorch.hotkey import parse_hotkey, register_hotkey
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


def test_tray_extra_actions(app):
    t = Tray()
    acts = {a.text(): a for a in t.menu.actions() if not a.isSeparator()}
    assert {"Quiet mode", "Cost today", "History…", "Start with Windows"} <= set(acts)
    assert acts["Quiet mode"].isCheckable() and acts["Start with Windows"].isCheckable()
    assert list(acts)[-1] == "Quit"


def test_parse_hotkey():
    assert parse_hotkey("Alt+Win+C") == (0x0001 | 0x0008, ord("C"))
    with pytest.raises(ValueError):
        parse_hotkey("C")


@pytest.mark.parametrize("garbage", [False, True])
def test_bad_sheet_shows_placeholder(app, tmp_path, garbage):
    sheet = tmp_path / "s.png"
    if garbage:
        sheet.write_bytes(b"not a png")
    atlas = Atlas(sheet, 8, 192, 208, {"idle": Row("idle", 0, 6)})
    v = SpriteView(AnimationSet(atlas), 0.5)
    v.set_state("running")
    img = v.grab().toImage()
    c = img.pixelColor(img.width() // 2, img.height() // 2)
    assert (c.red(), c.green(), c.blue()) == (128, 128, 128)
    k = img.pixelColor(1, 1)
    assert (k.red(), k.green(), k.blue()) != (128, 128, 128)


def test_missing_row_falls_back(app, animations):
    v = SpriteView(animations, 0.5)
    v.set_state("failed")
    assert v.current()[0] == "idle"


def test_badge_painted_and_in_mask(app, animations):
    v = SpriteView(animations, 0.5)
    w = PetWindow(v, Settings())
    w.set_badge(3)
    r = v._badge_rect()
    c = QPoint(r.right() - 3, r.center().y())
    assert v.mask().contains(c)
    px = v.grab().toImage().pixelColor(c.x(), c.y())
    assert (px.red(), px.green(), px.blue()) == (220, 40, 40)


def test_click_vs_drag(app, animations):
    w = PetWindow(SpriteView(animations, 0.5), Settings())
    w.show()
    clicks, moves = [], []
    w.clicked.connect(lambda: clicks.append(1))
    w.moved.connect(moves.append)
    QTest.mouseClick(w, Qt.LeftButton, pos=QPoint(40, 40))
    assert clicks and not moves
    QTest.mousePress(w, Qt.LeftButton, pos=QPoint(40, 40))
    QTest.mouseMove(w, QPoint(80, 40))
    QTest.mouseRelease(w, Qt.LeftButton, pos=QPoint(80, 40))
    assert len(clicks) == 1 and moves


def test_register_hotkey_bad_spec():
    assert register_hotkey("C", lambda: None) is False


def test_sprite_tag(app, animations):
    v = SpriteView(animations, 0.5); v.set_tag("Opus"); assert v._tag == "Opus"; v.set_tag(None); assert v._tag is None


def test_sprite_tag_in_mask(app, animations):
    v = SpriteView(animations, 0.5); v.set_tag("Paused")
    assert v.mask().contains(QPoint(2, 2))
    v.set_tag(None); assert not v.mask().contains(QPoint(2, 2))


def test_tray_pause_and_telegram_before_quit(app):
    t = Tray(); acts = t.menu.actions()
    assert acts[-1] is t.quit_action and acts.index(t.pause_action) < acts.index(t.tg_action) < len(acts) - 1
    assert t.pause_action.isCheckable() and t.tg_action.text() == "Start Telegram chat"
    t.set_telegram(True); assert t.tg_action.text() == "Telegram chat: running" and not t.tg_action.isEnabled()
    t.set_telegram(False); assert t.tg_action.text() == "Start Telegram chat" and t.tg_action.isEnabled()
