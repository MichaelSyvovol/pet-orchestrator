import base64
import importlib.util
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from petorch.autostart import (
    LINK_NAME,
    disable,
    enable,
    is_enabled,
    launch_target,
    shortcut_script,
    startup_dir,
)


def test_startup_dir():
    assert startup_dir({"APPDATA": r"C:\Users\u\AppData\Roaming"}) == \
        Path(r"C:\Users\u\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Startup")


def test_launch_target(tmp_path):
    (tmp_path / "pythonw.exe").write_bytes(b"")
    assert launch_target(tmp_path) == (tmp_path / "pythonw.exe", "-m petorch")
    (tmp_path / "pet-orchestrator.exe").write_bytes(b"")
    assert launch_target(tmp_path) == (tmp_path / "pet-orchestrator.exe", "")
    with pytest.raises(FileNotFoundError):
        launch_target(tmp_path / "empty")


def test_script_quotes_paths():
    s = shortcut_script(Path(r"C:\S\petorch.lnk"), Path(r"D:\o'brien\Каталог\pythonw.exe"), "-m petorch", Path(r"D:\o'brien"))
    assert r"'D:\o''brien\Каталог\pythonw.exe'" in s and "WScript.Shell" in s and s.count("$s.Save()") == 1


def test_enable_disable(tmp_path):
    env, calls, exe = {"APPDATA": str(tmp_path)}, [], tmp_path / "bin"
    exe.mkdir(); (exe / "pythonw.exe").write_bytes(b"")
    def run(args, **kw):
        calls.append((args, kw))
        link = startup_dir(env) / LINK_NAME
        link.parent.mkdir(parents=True, exist_ok=True); link.write_bytes(b"lnk")
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    enable(env, run=run, exe_dir=exe)
    args, kw = calls[0]
    assert args[:4] == ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand"]
    assert "pythonw.exe" in base64.b64decode(args[4]).decode("utf-16-le")
    assert kw["creationflags"] == subprocess.CREATE_NO_WINDOW and is_enabled(env)
    disable(env); disable(env)
    assert not is_enabled(env)


def test_enable_failure_raises(tmp_path):
    exe = tmp_path / "bin"; exe.mkdir(); (exe / "pythonw.exe").write_bytes(b"")
    with pytest.raises(OSError):
        enable({"APPDATA": str(tmp_path)}, run=lambda a, **k: SimpleNamespace(returncode=1, stdout="", stderr="x"), exe_dir=exe)


def test_main_module_exists():
    assert importlib.util.find_spec("petorch.__main__") is not None
