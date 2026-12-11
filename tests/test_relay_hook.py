import os
import subprocess
import sys
import io
import threading
import time

from conftest import TOKEN, wait_until
from petorch.hooks import relay
from petorch.hooks.relay import main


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
    r = subprocess.run([sys._base_executable, "-I", "-S", relay.__file__], input="{}", text=True,
                       capture_output=True, env=env)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == "" and time.perf_counter() - start < 0.5


def test_relayed_event_with_pet_off_is_fast_and_silent(tmp_path):
    cfg = tmp_path / "pet-orchestrator"
    cfg.mkdir()
    (cfg / "hook-token").write_text("t", "utf-8")
    (cfg / "config.json").write_text('{"port": 1}', "utf-8")
    env = {**os.environ, "APPDATA": str(tmp_path)}
    start = time.perf_counter()
    r = subprocess.run([sys._base_executable, "-I", "-S", relay.__file__, "UserPromptSubmit", "3"],
                       input='{"session_id":"s1"}', text=True, capture_output=True, env=env)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == "" and time.perf_counter() - start < 0.5


def test_relays_event_and_prints_nothing_for_empty_reply(broker, tmp_path):
    (tmp_path / "hook-token").write_text(TOKEN, "utf-8")
    out = io.StringIO()
    main(stdin=io.StringIO('{"session_id":"s5","cwd":"x"}'), env={"CLAUDE_CODE_MESSAGING_TOKEN": "tok"},
         port=broker.port, config_dir=tmp_path, event="UserPromptSubmit", read_s=3, stdout=out)
    assert broker.table.get("s5") is not None and out.getvalue() == "" and "s5" not in broker.messaging


def test_permission_request_prints_the_decision(broker, tmp_path):
    (tmp_path / "hook-token").write_text(TOKEN, "utf-8")
    out = io.StringIO()
    body = '{"session_id":"s1","cwd":"x","tool_name":"Bash","tool_input":{"command":"git push"}}'
    t = threading.Thread(target=lambda: main(stdin=io.StringIO(body), env={}, port=broker.port, config_dir=tmp_path,
                                             event="PermissionRequest", read_s=5, stdout=out))
    t.start()
    wait_until(lambda: broker.approvals.pending())
    [a] = broker.approvals.pending()
    broker.approvals.decide(a.request_id, "accept", "pet")
    t.join(5)
    assert '"behavior": "allow"' in out.getvalue()
