import os
import sys
from dataclasses import replace
from pathlib import Path

from petorch.orchestrator import ORCH_FLAGS
from petorch.sessions import Session
from petorch.tg_launcher import TG_REPLY_TOOL, is_running, launch, launch_argv


def test_argv_with_and_without_wt(tmp_path):
    f = tmp_path / "o.md"
    a = launch_argv("fable", f, r"C:\wt.exe")
    assert a[:7] == [r"C:\wt.exe", "-w", "new", "--minimized", "new-tab", "--title", "orchestrator-tg"]
    assert a[7:13] == ["claude", "--channels", "plugin:telegram@claude-plugins-official", "-n", "orchestrator-tg", "--model"]
    assert str(f) in a and a[-2:] == ["--allowedTools", TG_REPLY_TOOL] and all(x in a for x in ORCH_FLAGS)
    b = launch_argv("fable", f, None)
    assert b[:6] == ["cmd", "/c", "start", "orchestrator-tg", "/min", "claude"]


def test_launch_uses_scripts_path_and_survives_oserror(tmp_path):
    seen = {}
    assert launch("fable", tmp_path / "o.md", popen=lambda argv, env, cwd: seen.update(argv=argv, env=env, cwd=cwd))
    assert seen["env"]["PATH"].startswith(str(Path(sys.executable).parent)) and seen["cwd"] == r"D:\work"
    assert seen["argv"][:3] == ["cmd", "/c", "start"]

    def boom(*a, **k):
        raise OSError

    assert launch("fable", tmp_path / "o.md", popen=boom) is False


def test_launch_token_goes_to_child_env_only(tmp_path, monkeypatch):
    monkeypatch.setenv("PETORCH_TOKEN", "inherited")
    seen = {}
    grab = lambda argv, env, cwd: seen.update(env=env)
    assert launch("fable", tmp_path / "o.md", token="tg-secret", popen=grab)
    assert seen["env"]["PETORCH_TOKEN"] == "tg-secret" and os.environ["PETORCH_TOKEN"] == "inherited"
    assert launch("fable", tmp_path / "o.md", popen=grab)
    assert "PETORCH_TOKEN" not in seen["env"] and os.environ["PETORCH_TOKEN"] == "inherited"


def test_is_running():
    s = Session("x", "orchestrator-tg", "D:\\work", "interactive", 5, None, "idle", 0.0)
    assert is_running([s]) and not is_running([replace(s, status="done")]) and not is_running([replace(s, name="other")])
