from datetime import datetime, timedelta

import pytest

from petorch.sessions import Session
from petorch.state import aggregate


def S(status):
    return Session("id-" + status, "n", "c", "background", None, None, status, 0.0)


NOON = datetime(2026, 12, 10, 12, 0)


@pytest.mark.parametrize("sessions,approvals,unseen,want", [
    ([S("failed"), S("busy")], 1, 1, "failed"),
    ([S("busy")], 1, 1, "waiting"),
    ([S("blocked")], 0, 0, "idle"),
    ([S("blocked")], 1, 0, "waiting"),
    ([S("waiting-approval")], 0, 0, "waiting"),
    ([S("busy")], 0, 1, "review"),
    ([S("busy"), S("idle")], 0, 0, "running"),
    ([S("idle")], 0, 0, "idle"),
])
def test_priority(sessions, approvals, unseen, want):
    assert aggregate(sessions, approvals, unseen, NOON, idle_since=NOON) == want


def test_sleep_at_night_and_after_30_min():
    assert aggregate([], 0, 0, datetime(2026, 12, 10, 3, 0), idle_since=None) == "sleep"
    assert aggregate([], 0, 0, datetime(2026, 12, 10, 7, 0), idle_since=None) == "idle"
    assert aggregate([], 0, 0, NOON, idle_since=NOON - timedelta(minutes=30)) == "sleep"
    assert aggregate([], 0, 0, NOON, idle_since=NOON - timedelta(minutes=29)) == "idle"


def test_sleep_window_configurable():
    at = lambda h: datetime(2026, 12, 10, h, 0)
    wrap = dict(sleep_start=22, sleep_end=6)
    assert [aggregate([], 0, 0, at(h), None, **wrap) for h in (21, 22, 3, 6)] == ["idle", "sleep", "sleep", "idle"]
    assert aggregate([], 0, 0, at(3), None, sleep_start=0, sleep_end=0) == "idle"
    assert aggregate([], 0, 0, at(14), None, sleep_start=13, sleep_end=15) == "sleep"
    assert aggregate([], 0, 0, NOON, NOON - timedelta(minutes=10), sleep_idle_minutes=10) == "sleep"
    assert aggregate([], 0, 0, NOON, NOON - timedelta(minutes=9), sleep_idle_minutes=10) == "idle"
