import io
import time

from conftest import TOKEN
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


def test_missing_token_file_makes_no_network_call(tmp_path, monkeypatch):
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("net")))
    assert main(stdin=io.StringIO('{"session_id":"s"}'), env={}, port=1, config_dir=tmp_path) == 0
