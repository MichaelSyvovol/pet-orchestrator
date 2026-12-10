from dataclasses import replace

from conftest import TOKEN, start_permission_request_in_thread, wait_until
from petorch import petctl
from petorch.config import Settings, save_settings


def _setup(tmp_path, monkeypatch, port):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    d = tmp_path / "pet-orchestrator"
    d.mkdir(exist_ok=True)
    (d / "hook-token").write_text(TOKEN, "utf-8")
    save_settings(replace(Settings(), port=port), d / "config.json")


def test_petctl_not_running(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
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


def test_petctl_status_and_pending(broker, monkeypatch, tmp_path, capsys):
    _setup(tmp_path, monkeypatch, broker.port)
    start_permission_request_in_thread(broker, "s1", "git push")
    wait_until(lambda: broker.approvals.pending())
    assert petctl.main(["status"]) == 0
    assert "s1" in capsys.readouterr().out
    assert petctl.main(["pending"]) == 0
    assert "git push" in capsys.readouterr().out
    assert petctl.main(["decide", "nope", "accept"]) == 1
