from petorch.focus import foreground_exe, is_quiet_app


def test_quiet_app_case_insensitive():
    assert is_quiet_app("code.EXE", ["Code.exe"])
    assert is_quiet_app("WindowsTerminal.exe", ["windowsterminal.exe"])


def test_not_quiet_for_browser_none_and_empty():
    assert not is_quiet_app("chrome.exe", ["Code.exe"])
    assert not is_quiet_app(None, ["Code.exe"])
    assert not is_quiet_app("", ["Code.exe"])


def test_foreground_exe_never_raises(monkeypatch):
    import ctypes
    monkeypatch.setattr(ctypes, "windll", None, raising=False)
    assert foreground_exe() is None
