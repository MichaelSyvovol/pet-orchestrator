import os
import subprocess
import sys
import io
import time

from conftest import TOKEN
from petorch.hooks import session_start
from petorch.hooks.session_start import main


def test_exits_fast_when_broker_down(tmp_path):
    (tmp_path / "hook-token").write_text("t", "utf-8")
    start = time.perf_counter()
    rc = main(stdin=io.StringIO('{"session_id":"s1","cwd":"x"}'), env={}, port=1, config_dir=tmp_path)
    assert rc == 0 and time.perf_counter() - start < 0.15


def test_forwards_messaging_env(broker, tmp_path):
    (tmp_path / "hook-token").write_text(TOKEN, "utf-8")
    main(stdin=io.StringIO('{"session_id":"s9","cwd":"x"}'),
         env={"CLAUDE_CODE_MESSAGING_SOCKET": r"\\.\pipe\p", "CLAUDE_CODE_MESSAGING_TOKEN": "tok"},
         port=broker.port, config_dir=tmp_path)
    assert broker.messaging["s9"] == (r"\\.\pipe\p", "tok")


def test_garbage_stdin_still_exits_0(tmp_path):
    assert main(stdin=io.StringIO("not json"), env={}, port=1, config_dir=tmp_path) == 0


def _record_connections(monkeypatch):
    import http.client
    calls = []

    class Fake:
        def __init__(self, *a, **k):
            calls.append("connect")

        def request(self, *a, **k):
            calls.append("request")

        def getresponse(self):
            raise OSError

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPConnection", Fake)
    return calls


def test_missing_token_file_makes_no_network_call(tmp_path, monkeypatch):
    calls = _record_connections(monkeypatch)
    assert main(stdin=io.StringIO('{"session_id":"s"}'), env={}, port=1, config_dir=tmp_path) == 0
    assert calls == []


def test_empty_token_file_makes_no_network_call(tmp_path, monkeypatch):
    calls = _record_connections(monkeypatch)
    (tmp_path / "hook-token").write_text(" \n", "utf-8")
    assert main(stdin=io.StringIO('{"session_id":"s"}'), env={}, port=1, config_dir=tmp_path) == 0
    assert calls == []


def test_json_list_stdin_exits_0_without_request(tmp_path, monkeypatch):
    calls = _record_connections(monkeypatch)
    (tmp_path / "hook-token").write_text("t", "utf-8")
    assert main(stdin=io.StringIO("[1]"), env={}, port=1, config_dir=tmp_path) == 0
    assert calls == []


def test_config_dir_matches_app_dirs(monkeypatch, tmp_path):
    from petorch.config import app_dirs
    env = {"APPDATA": str(tmp_path / "a"), "LOCALAPPDATA": str(tmp_path / "l")}
    assert os.path.join(env["APPDATA"], "pet-orchestrator") == str(app_dirs(env).config_dir)


def test_hook_startup_subprocess_fast_and_silent(tmp_path):
    cfg = tmp_path / "pet-orchestrator"
    cfg.mkdir()
    (cfg / "hook-token").write_text("t", "utf-8")
    (cfg / "config.json").write_text('{"port": 1}', "utf-8")
    env = {**os.environ, "APPDATA": str(tmp_path)}
    start = time.perf_counter()
    r = subprocess.run([sys._base_executable, "-I", "-S", session_start.__file__], input="{}", text=True,
                       capture_output=True, env=env)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == "" and time.perf_counter() - start < 0.5
