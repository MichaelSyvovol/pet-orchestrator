import inspect
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from petorch.orchestrator import ORCH_CWD, ORCH_FLAGS
from petorch.sessions import Session
from petorch.tg_launcher import TG_REPLY_TOOL, claude_argv, is_running, launch


def test_claude_argv(tmp_path):
    f = tmp_path / "o.md"
    a = claude_argv("fable", f)
    assert a[:6] == ["claude", "--channels", "plugin:telegram@claude-plugins-official", "-n", "orchestrator-tg", "--model"]
    assert str(f) in a and all(x in a for x in ORCH_FLAGS) and a.count("--allowedTools") == 1
    assert a[-3:] == ["--allowedTools", "Bash(petctl *)", TG_REPLY_TOOL]


def test_launch_direct_minimized_console_and_survives_oserror(tmp_path):
    seen = {}
    f = tmp_path / "o.md"
    cwd = tmp_path / "new" / "orch"
    assert launch("fable", f, token="tg-secret", popen=lambda argv, **kw: seen.update(argv=argv, **kw), cwd=str(cwd))
    assert seen["argv"] == claude_argv("fable", f) and "tg-secret" not in " ".join(seen["argv"])
    assert seen["env"]["PATH"].startswith(str(Path(sys.executable).parent)) and seen["cwd"] == str(cwd) and cwd.is_dir()
    assert inspect.signature(launch).parameters["cwd"].default == ORCH_CWD
    assert seen["creationflags"] & subprocess.CREATE_NEW_CONSOLE
    si = seen["startupinfo"]
    assert si.dwFlags & subprocess.STARTF_USESHOWWINDOW and si.wShowWindow == 7

    def boom(*a, **k):
        raise OSError

    assert launch("fable", f, popen=boom, cwd=str(tmp_path)) is False
    (tmp_path / "file").write_text("x")
    called = []
    assert launch("fable", f, popen=lambda *a, **k: called.append(1), cwd=str(tmp_path / "file" / "x")) is False
    assert called == []


def test_launch_token_goes_to_child_env_only(tmp_path, monkeypatch):
    monkeypatch.setenv("PETORCH_TOKEN", "inherited")
    seen = {}
    grab = lambda argv, env, **kw: seen.update(env=env)
    assert launch("fable", tmp_path / "o.md", token="tg-secret", popen=grab, cwd=str(tmp_path))
    assert seen["env"]["PETORCH_TOKEN"] == "tg-secret" and os.environ["PETORCH_TOKEN"] == "inherited"
    assert launch("fable", tmp_path / "o.md", popen=grab, cwd=str(tmp_path))
    assert seen["env"]["PETORCH_TOKEN"] == "" and os.environ["PETORCH_TOKEN"] == "inherited"


def test_is_running():
    s = Session("x", "orchestrator-tg", "D:\\work", "interactive", 5, None, "idle", 0.0)
    assert is_running([s]) and not is_running([replace(s, status="done")]) and not is_running([replace(s, name="other")])
