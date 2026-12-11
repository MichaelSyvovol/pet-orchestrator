import io
import re
import urllib.error
import urllib.parse
from pathlib import Path

import pytest

from petorch.alerts import Alerts, format_alert, mask, state_dir, telegram_sender
from petorch.history import History


@pytest.mark.parametrize("text,secret", [
    ("curl -H 'Authorization: Bearer abc.def.ghi' x", "abc.def"),
    ("password=hunter2 go", "hunter2"), ('GITHUB_TOKEN="ghp_x"', "ghp_x"),
    ("mysql --password s3cr3t", "s3cr3t"), ("git clone https://bob:pa55@host/r", "pa55"),
    ("key sk-ant-api03-ABCDEFGHIJKLMNOPQRST", "ABCDEFGHIJ"), ("bot 123456789:" + "A" * 35, "A" * 35),
    ("deadbeef" * 5, "deadbeef" * 5)])
def test_mask(text, secret):
    out = mask(text)
    assert secret not in out and "***" in out


def test_cut_to_200_with_id_and_hint():
    msg = format_alert("approval", "x " * 250, "ab12cd", "042917")
    assert len(msg) == 200 and msg.endswith("\nReply ok #ab12cd 042917 or skip #ab12cd 042917") and "…\n" in msg
    assert format_alert("failure", "short", "7f3a") == "short\n#7f3a"
    assert format_alert("failure", "short", "w1", "042917") == "short\n#w1"
    assert format_alert("dispatch", "go", "w1", "042917") == "go\nReply cancel #w1 042917"
    assert format_alert("overcap", "go", "w1") == "go\n#w1"


def test_mask_before_cut():
    msg = format_alert("failure", "y " * 90 + "password=supersecretvalue", "7f3a")
    assert "supersecret" not in msg and "supers" not in msg


def test_quiet_sends_only_approval_and_overcap(tmp_path):
    sent = []
    a = Alerts(lambda t: sent.append(t) or True, lambda: True, History(tmp_path))
    assert a.send("failure", "x") is False and a.send("cost", "x") is False and sent == []
    assert a.send("approval", "x", "ab12cd") and a.send("overcap", "y", "w00001") and len(sent) == 2


def test_alert_log_only_when_sent(tmp_path):
    a = Alerts(lambda t: False, lambda: False, History(tmp_path))
    assert a.send("approval", "x", "ab12cd") is False and a.log == {}
    b = Alerts(lambda t: 1 / 0, lambda: False, History(tmp_path))
    assert b.send("approval", "x", "ab12cd") is False and b.log == {}


def test_confirm_needs_code_kind_and_since(tmp_path):
    sent = []
    a = Alerts(lambda t: sent.append(t) or True, lambda: False, History(tmp_path), clock=lambda: 100.0)
    a.send("approval", "x", "ab12cd")
    code = a.log["ab12cd"].code
    assert re.fullmatch(r"\d{6}", code) and sent == [f"x\nReply ok #ab12cd {code} or skip #ab12cd {code}"]
    assert a.confirm("ab12cd", {"approval"}, code) and a.confirm("ab12cd", {"approval"}, code, since=100.0)
    assert not a.confirm("ab12cd", {"dispatch"}, code) and not a.confirm("ab12cd", {"approval"}, code, since=100.5)
    assert not a.confirm("ffffff", {"approval"}, code)
    for missing in (None, "", 42):
        assert not a.confirm("ab12cd", {"approval"}, missing)
    assert a.confirm("ab12cd", {"approval"}, code)


def test_three_wrong_codes_lock_the_id(tmp_path):
    a = Alerts(lambda t: True, lambda: False, History(tmp_path))
    a.send("approval", "x", "ab12cd"); a.send("approval", "y", "cd34ef")
    code = a.log["ab12cd"].code
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(2):
        assert not a.confirm("ab12cd", {"approval"}, wrong)
    assert a.confirm("ab12cd", {"approval"}, code)
    assert not a.confirm("ab12cd", {"approval"}, code + " ")
    assert not a.confirm("ab12cd", {"approval"}, code)
    assert a.confirm("cd34ef", {"approval"}, a.log["cd34ef"].code)


def test_code_only_with_request_id_and_never_in_history_or_repr(tmp_path):
    a = Alerts(lambda t: True, lambda: False, History(tmp_path))
    a.send("failure", "x")
    assert [r.code for r in a.log.values()] == [None]
    a.send("dispatch", "go", "w00001")
    code = a.log["w00001"].code
    text = "".join(p.read_text("utf-8") for p in tmp_path.glob("history-*.jsonl"))
    assert code not in text and code not in repr(a.log["w00001"]) and code not in repr(a.log)


def test_unknown_kind_raises_and_history_has_no_text(tmp_path):
    a = Alerts(lambda t: True, lambda: False, History(tmp_path))
    with pytest.raises(ValueError):
        a.send("hello", "x")
    a.send("failure", "secret-free but private text")
    text = "".join(p.read_text("utf-8") for p in tmp_path.glob("history-*.jsonl"))
    assert '"alert_kind": "failure"' in text and "private text" not in text


def test_telegram_sender_reads_files_each_time(tmp_path):
    (tmp_path / ".env").write_text("TELEGRAM_BOT_TOKEN=123:TOK\n", "utf-8")
    (tmp_path / "access.json").write_text('{"dmPolicy":"allowlist","allowFrom":["42"]}', "utf-8")
    calls = []

    def fake(req, timeout):
        calls.append((req.full_url, urllib.parse.parse_qs(req.data.decode())))
        return io.BytesIO(b'{"ok":true}')

    send = telegram_sender({"TELEGRAM_STATE_DIR": str(tmp_path)}, urlopen=fake)
    assert send("hi")
    (tmp_path / "access.json").write_text('{"dmPolicy":"allowlist","allowFrom":["43"]}', "utf-8")
    assert send("hi")
    assert calls[0][0] == "https://api.telegram.org/bot123:TOK/sendMessage"
    assert calls[0][1] == {"chat_id": ["42"], "text": ["hi"]} and calls[1][1]["chat_id"] == ["43"]


def test_sender_refuses_disabled_or_empty(tmp_path):
    (tmp_path / ".env").write_text("TELEGRAM_BOT_TOKEN=123:TOK\n", "utf-8")
    for access in ('{"dmPolicy":"disabled","allowFrom":["42"]}', '{"dmPolicy":"allowlist","allowFrom":[]}'):
        (tmp_path / "access.json").write_text(access, "utf-8")
        assert telegram_sender({"TELEGRAM_STATE_DIR": str(tmp_path)}, urlopen=lambda *a, **k: 1 / 0)("x") is False


def test_sender_never_logs_token(tmp_path, caplog):
    (tmp_path / ".env").write_text("TELEGRAM_BOT_TOKEN=123:SECRETTOKEN\n", "utf-8")
    (tmp_path / "access.json").write_text('{"dmPolicy":"allowlist","allowFrom":["42"]}', "utf-8")

    def boom(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, None)

    caplog.set_level("INFO")
    assert telegram_sender({"TELEGRAM_STATE_DIR": str(tmp_path)}, urlopen=boom)("x") is False
    assert "SECRETTOKEN" not in caplog.text and "429" in caplog.text


def test_state_dir_order():
    assert state_dir({"TELEGRAM_STATE_DIR": r"C:\t", "CLAUDE_CONFIG_DIR": r"C:\c"}) == Path(r"C:\t")
    assert state_dir({"CLAUDE_CONFIG_DIR": r"C:\c"}) == Path(r"C:\c\channels\telegram")
    assert state_dir({"USERPROFILE": r"C:\u"}) == Path(r"C:\u\.claude\channels\telegram")


def test_was_alerted_not_blocked_by_slow_sender(tmp_path):
    import threading, time
    gate, entered = threading.Event(), threading.Event()

    def slow(text):
        entered.set()
        gate.wait(5)
        return True
    a = Alerts(slow, lambda: False, History(tmp_path), clock=lambda: 100.0)
    t = threading.Thread(target=a.send, args=("approval", "x", "ab12cd"))
    t.start()
    assert entered.wait(2)
    out = []
    w = threading.Thread(target=lambda: out.append(a.confirm("ab12cd", {"approval"}, "123456")))
    start = time.monotonic()
    w.start(); w.join(0.5)
    took = time.monotonic() - start
    gate.set(); t.join(5)
    assert not w.is_alive() and took < 0.5 and out == [False]
    assert a.confirm("ab12cd", {"approval"}, a.log["ab12cd"].code, since=100.0)
