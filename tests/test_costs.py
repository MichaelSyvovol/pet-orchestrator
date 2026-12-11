import json
import subprocess
import threading
from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace

import pytest
from conftest import wait_until

from petorch import costs
from petorch.costs import CostMeter, parse_sessions

TODAY = date.today()
npx = lambda n: r"C:\node\npx.cmd"


def _at(day):
    return datetime.combine(day, time(12)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ROW(sid, last, usd, agent="claude", model="claude-opus-5-5", tokens=1000):
    return {"agent": agent, "period": sid, "totalTokens": tokens, "totalCost": usd,
            "modelBreakdowns": [{"modelName": model, "inputTokens": tokens, "outputTokens": 0,
                                 "cacheReadTokens": 0, "cacheCreationTokens": 0, "cost": usd}],
            "metadata": {"lastActivity": last}}


def _text(*rows):
    return json.dumps({"session": list(rows), "totals": {}})


def returns(code, out):
    return lambda args, **kw: SimpleNamespace(returncode=code, stdout=out, stderr="WARN x")


def raises(e):
    def run(args, **kw):
        raise e
    return run


def test_parse_buckets_by_last_activity():
    rows = parse_sessions(_text(ROW("a", "2026-12-10T23:30:00Z", 1.5), ROW("b", "2026-12-09T10:00:00Z", 2.0)),
                          tz=timezone.utc)
    assert [(r.session_id, r.day, r.usd) for r in rows] == [("a", date(2026, 12, 10), 1.5), ("b", date(2026, 12, 9), 2.0)]


def test_other_agents_and_rows_without_activity_skipped():
    no_act = {**ROW("b", "2026-12-10T10:00:00Z", 1.0), "metadata": {}}
    assert parse_sessions(_text(ROW("a", "2026-12-10T10:00:00Z", 1.0, agent="codex"), no_act), tz=timezone.utc) == []


@pytest.mark.parametrize("bad", ["", "not json", "[]", '{"session": 5}'])
def test_parse_rejects_garbage(bad):
    with pytest.raises(ValueError):
        parse_sessions(bad)


def test_summary_splits_orchestrator_and_models():
    m = CostMeter(run=returns(0, _text(ROW("orc", _at(TODAY), 1.0, model="claude-fable-5-2"),
                                       ROW("w1", _at(TODAY), 0.5, model="claude-haiku-5-5"),
                                       ROW("old", _at(TODAY - timedelta(days=1)), 9.0))), which=npx)
    m.refresh()
    s = m.summary(TODAY, orchestrator_ids={"orc"})
    assert (s.tokens, s.usd, s.orchestrator, s.workers) == (2000, 1.5, (1000, 1.0), (1000, 0.5))
    assert s.models == {"claude-fable-5-2": (1000, 1.0), "claude-haiku-5-5": (1000, 0.5)}
    assert s.error is None and s.updated_at is not None
    assert m.summary(TODAY - timedelta(days=1)).usd == 9.0


def test_run_uses_resolved_npx_without_console():
    calls = []
    m = CostMeter(run=lambda args, **kw: calls.append((args, kw)) or SimpleNamespace(returncode=0, stdout=_text(), stderr=""),
                  which=npx)
    m.refresh()
    args, kw = calls[0]
    assert args == [r"C:\node\npx.cmd", "-y", "ccusage", "session", "--json"]
    assert kw["creationflags"] == subprocess.CREATE_NO_WINDOW and kw["timeout"] == 180 and kw["capture_output"] is True


@pytest.mark.parametrize("which,run,err", [
    (lambda n: None, None, "npx not found"),
    (npx, raises(FileNotFoundError()), "ccusage failed: FileNotFoundError"),
    (npx, raises(subprocess.TimeoutExpired("npx", 180)), "ccusage failed: TimeoutExpired"),
    (npx, returns(1, ""), "ccusage exit 1"),
    (npx, returns(0, "garbage"), "ccusage output unreadable")])
def test_failures_keep_last_good_numbers(which, run, err):
    m = CostMeter(run=returns(0, _text(ROW("a", _at(TODAY), 2.0))), which=npx)
    m.refresh()
    m.which, m.run = which, run or m.run
    m.refresh()
    s = m.summary(TODAY)
    assert err in s.error and s.usd == 2.0


def test_refresh_async_single_flight_and_max_age():
    gate, clock, calls = threading.Event(), [1000.0], []

    def run(args, **kw):
        calls.append(1)
        gate.wait(5)
        return SimpleNamespace(returncode=0, stdout=_text(), stderr="")
    m = CostMeter(run=run, which=npx, clock=lambda: clock[0])
    assert m.refresh_async(300) is True and m.refresh_async(0) is False
    gate.set()
    assert wait_until(lambda: not m.busy)
    assert m.refresh_async(300) is False
    clock[0] += 301
    assert m.refresh_async(300) is True and wait_until(lambda: not m.busy) and len(calls) == 2


def test_failed_attempt_also_counts_for_max_age():
    m = CostMeter(which=lambda n: None, clock=lambda: 5.0)
    assert m.refresh_async(300) is True and wait_until(lambda: not m.busy)
    assert m.refresh_async(300) is False


def test_on_done_and_module_total(monkeypatch):
    m = CostMeter(run=returns(0, _text(ROW("a", _at(TODAY), 2.5))), which=npx)
    done = []
    m.on_done = lambda: done.append(1)
    assert m.today_total_usd() == 0.0
    m.refresh()
    assert done == [1] and m.today_total_usd() == 2.5
    monkeypatch.setattr(costs, "default", m)
    assert costs.today_total_usd() == 2.5


def test_attempt_stamped_when_it_starts():
    clock = [1000.0]

    def run(args, **kw):
        clock[0] += 200
        return SimpleNamespace(returncode=0, stdout=_text(), stderr="")
    m = CostMeter(run=run, which=npx, clock=lambda: clock[0])
    m.refresh()
    clock[0] = 1301.0
    assert m.refresh_async(300) is True and wait_until(lambda: not m.busy)


def test_today_total_raises_on_error():
    m = CostMeter(which=lambda n: None)
    m.refresh()
    with pytest.raises(RuntimeError, match="npx not found"):
        m.today_total_usd()


def _sequence(*runs):
    runs = list(runs)
    return lambda args, **kw: runs.pop(0)(args, **kw)


def test_failed_refresh_keeps_todays_good_total_and_warning():
    from petorch.costwarn import CostWatch
    m = CostMeter(run=_sequence(returns(0, _text(ROW("a", _at(TODAY), 12.0))), raises(OSError("x"))), which=npx)
    m.refresh(); m.refresh()
    assert m.summary(TODAY).error and m.today_total_usd() == 12.0
    warned, errs = [], []
    alerts = SimpleNamespace(send_async=lambda *a: None)
    assert CostWatch(lambda: 10.0, m.today_total_usd, alerts, lambda t, th: warned.append(t), on_error=errs.append).check()
    assert warned == [12.0] and errs == []


def test_failed_refresh_after_good_fetch_yesterday_raises():
    clock = [datetime.combine(TODAY - timedelta(days=1), time(23)).timestamp()]
    m = CostMeter(run=_sequence(returns(0, _text(ROW("a", _at(TODAY), 12.0))), raises(OSError("x"))), which=npx,
                  clock=lambda: clock[0])
    m.refresh()
    clock[0] = datetime.combine(TODAY, time(9)).timestamp()
    m.refresh()
    with pytest.raises(RuntimeError, match="ccusage failed: OSError"):
        m.today_total_usd()
