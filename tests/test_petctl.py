import os
import subprocess
import sys
from dataclasses import replace

from conftest import TOKEN, post, start_permission_request_in_thread, wait_until
from petorch import petctl
from petorch.config import Settings, save_settings
from petorch.dispatch import BLOCKED, PAUSED


def _setup(tmp_path, monkeypatch, port):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.delenv("PETORCH_TOKEN", raising=False)
    d = tmp_path / "pet-orchestrator"
    d.mkdir(exist_ok=True)
    (d / "hook-token").write_text(TOKEN, "utf-8")
    save_settings(replace(Settings(), port=port), d / "config.json")


def test_petctl_not_running(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.delenv("PETORCH_TOKEN", raising=False)
    assert petctl.main(["status"]) == 1 and "pet is not running" in capsys.readouterr().out


def test_petctl_unreachable_port(tmp_path, capsys, monkeypatch):
    _setup(tmp_path, monkeypatch, 1)
    assert petctl.main(["pending"]) == 1 and "pet is not running" in capsys.readouterr().out


def test_petctl_decide_roundtrip(broker, monkeypatch, tmp_path):
    _setup(tmp_path, monkeypatch, broker.port)
    held = start_permission_request_in_thread(broker, "s1", "git push")
    wait_until(lambda: broker.approvals.pending())
    rid = broker.approvals.pending()[0].request_id
    assert petctl.main(["decide", rid, "skip"]) == 0
    assert held().json()["hookSpecificOutput"]["decision"]["behavior"] == "deny"
    text = "".join(p.read_text("utf-8") for p in tmp_path.glob("history-*.jsonl"))
    assert '"decided_by": "cli"' in text


def test_petctl_status_and_pending(broker, monkeypatch, tmp_path, capsys):
    _setup(tmp_path, monkeypatch, broker.port)
    start_permission_request_in_thread(broker, "s1", "git push")
    wait_until(lambda: broker.approvals.pending())
    assert petctl.main(["status"]) == 0
    assert "s1" in capsys.readouterr().out
    assert petctl.main(["pending"]) == 0
    assert "git push" in capsys.readouterr().out
    assert petctl.main(["decide", "nope", "accept"]) == 1


def test_petctl_piped_output_is_utf8(broker, monkeypatch, tmp_path):
    _setup(tmp_path, monkeypatch, broker.port)
    post(broker, f"/h/{TOKEN}/UserPromptSubmit", {"session_id": "s1", "cwd": r"D:\робота"})
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    env["APPDATA"] = str(tmp_path)
    r = subprocess.run([sys.executable, "-m", "petorch.petctl", "status"], capture_output=True, env=env, timeout=30)
    assert r.returncode == 0 and r"D:\робота" in r.stdout.decode("utf-8")


def test_petctl_empty_env_token_never_falls_back_to_owner_file(broker, monkeypatch, tmp_path, capsys):
    _setup(tmp_path, monkeypatch, broker.port)
    held = start_permission_request_in_thread(broker, "s1", "git push")
    wait_until(lambda: broker.approvals.pending())
    rid = broker.approvals.pending()[0].request_id
    for empty in ("", "   "):
        monkeypatch.setenv("PETORCH_TOKEN", empty)
        assert petctl.main(["decide", rid, "accept"]) == 1 and capsys.readouterr().out.strip() == "pet is not running"
    assert [a.request_id for a in broker.approvals.pending()] == [rid]
    monkeypatch.delenv("PETORCH_TOKEN")
    assert petctl.main(["decide", rid, "skip"]) == 0
    held()


def test_petctl_new_commands(full_broker, monkeypatch, tmp_path, capsys):
    _setup(tmp_path, monkeypatch, full_broker.port)
    assert petctl.main(["pause"]) == 0 and "paused" in capsys.readouterr().out and full_broker.paused
    assert petctl.main(["status"]) == 0 and capsys.readouterr().out.startswith("paused: yes  workers: 0/20")
    assert petctl.main(["dispatch", "--task", "x", "--model", "haiku", "--cwd", r"C:\work\x", "--reason", "r"]) == 1
    assert capsys.readouterr().out.strip() == PAUSED
    assert petctl.main(["resume"]) == 0 and capsys.readouterr().out.strip() == "resumed"
    assert petctl.main(["dispatch", "--task", "x", "--model", "haiku", "--cwd", r"C:\work\x", "--reason", "r"]) == 1
    assert capsys.readouterr().out.strip() == BLOCKED
    assert petctl.main(["cancel", "#w000000", "--by", "telegram", "--code", "000000"]) == 1
    assert petctl.main(["decide", "x", "maybe"]) == 2 and petctl.main(["bogus"]) == 2


def test_petctl_output_never_shows_messaging_token(full_broker, monkeypatch, tmp_path, capsys):
    _setup(tmp_path, monkeypatch, full_broker.port)
    post(full_broker, f"/h/{TOKEN}/SessionStart", {"session_id": "s1", "cwd": "x",
         "messaging_socket": r"\\.\pipe\claude-x", "messaging_token": "SECRET"})
    petctl.main(["status"]); out = capsys.readouterr().out
    assert "SECRET" not in out and "claude-x" not in out


def test_petctl_dispatch_message_final_and_status_rows(full_broker, monkeypatch, tmp_path, capsys):
    _setup(tmp_path, monkeypatch, full_broker.port)
    (tmp_path / "work" / "proj").mkdir(parents=True)
    assert petctl.main(["dispatch", "--task", "x", "--model", "haiku", "--cwd", str(tmp_path / "work" / "proj"),
                        "--reason", "r", "--name", "Fix It"]) == 0
    out = capsys.readouterr().out.strip(); wid = out.rsplit("#", 1)[1]
    assert out.startswith("started fix-it-")
    assert petctl.main(["cancel", wid]) == 0 and capsys.readouterr().out.strip() == "cancelled"
    post(full_broker, f"/h/{TOKEN}/Stop", {"session_id": "s1", "cwd": r"D:\work\proj"})
    assert petctl.main(["status"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "paused: no  workers: 0/20"
    assert lines[1] == f"s1  {'idle':<16} {'unknown':<11} {'-':<7} {'<1m':>4}  -  D:\\work\\proj"
    assert petctl.main(["message", "s1", "hello"]) == 0 and capsys.readouterr().out.startswith("queued m")
    assert petctl.main(["message", "nope", "hello"]) == 1 and capsys.readouterr().out.strip() == "unknown session"
    assert petctl.main(["final", "s1"]) == 1
    assert capsys.readouterr().out.strip() == "no transcript known for that session"


def test_petctl_uses_role_token_from_env(full_broker, monkeypatch, tmp_path, capsys, caplog):
    caplog.set_level("DEBUG")
    _setup(tmp_path, monkeypatch, full_broker.port)
    (tmp_path / "pet-orchestrator" / "hook-token").unlink()
    orch, tg = full_broker.orchestrator_token, full_broker.telegram_token
    held = start_permission_request_in_thread(full_broker, "s1", "git push")
    wait_until(lambda: full_broker.approvals.pending() and full_broker.alerts.log)
    rid = full_broker.approvals.pending()[0].request_id
    monkeypatch.setenv("PETORCH_TOKEN", orch)
    assert petctl.main(["decide", rid, "accept"]) == 1
    assert capsys.readouterr().out.strip() == "the orchestrator cannot decide"
    assert petctl.main(["pause"]) == 0 and full_broker.paused
    assert petctl.main(["resume"]) == 1 and full_broker.paused
    assert petctl.main(["status"]) == 0 and petctl.main(["pending"]) == 0
    monkeypatch.setenv("PETORCH_TOKEN", tg)
    assert petctl.main(["resume", "--by", "cli"]) == 1 and full_broker.paused
    assert petctl.main(["decide", rid, "skip", "--by", "telegram"]) == 1
    code = full_broker.alerts.log[rid].code
    assert petctl.main(["decide", rid, "skip", "--by", "telegram", "--code", code]) == 0
    assert held().json()["hookSpecificOutput"]["decision"]["behavior"] == "deny"
    assert petctl.main(["decide", rid, "accept", "--by", "mallory"]) == 2
    out = capsys.readouterr().out + caplog.text
    text = "".join(p.read_text("utf-8") for p in tmp_path.glob("history-*.jsonl"))
    for secret in (orch, tg, code):
        assert secret not in out and secret not in text


def test_petctl_ignores_proxy_settings(broker, monkeypatch, tmp_path, capsys):
    _setup(tmp_path, monkeypatch, broker.port)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    for name in ("HTTP_PROXY", "http_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    assert petctl.main(["status"]) == 0 and "no sessions" in capsys.readouterr().out
