import ctypes

from PySide6.QtTest import QTest

from petorch import voice
from petorch.voice import dictate, win_h_keys


class FakeInput:
    focused = False

    def setFocus(self):
        self.focused = True


class FakePanel:
    def __init__(self, visible=False):
        self.visible, self.opened, self.input, self.activated = visible, [], FakeInput(), False

    def isVisible(self):
        return self.visible

    def open(self, draft="", cwd=None):
        self.opened.append((draft, cwd))

    def activateWindow(self):
        self.activated = True


def test_win_h_sequence():
    assert win_h_keys() == [(0x5B, False), (0x48, False), (0x48, True), (0x5B, True)]


def test_input_struct_size():
    assert ctypes.sizeof(voice.INPUT) == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)


def test_dictate_opens_focuses_then_sends_once(app):
    p, sent = FakePanel(), []
    dictate(p, send=lambda: sent.append(1) or True, delay_ms=10)
    assert p.opened == [("", None)] and p.activated and p.input.focused and sent == []
    QTest.qWait(150)
    assert sent == [1]


def test_dictate_keeps_open_panel_draft(app):
    p = FakePanel(visible=True)
    dictate(p, send=lambda: True, delay_ms=10)
    assert p.opened == [] and p.input.focused


def test_dictate_calls_on_fail_only_when_send_fails(app):
    for ok, expected in ((False, [1]), (True, [])):
        failed = []
        dictate(FakePanel(visible=True), send=lambda: ok, delay_ms=10, on_fail=lambda: failed.append(1))
        assert failed == []
        QTest.qWait(150)
        assert failed == expected
