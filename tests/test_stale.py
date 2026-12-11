from petorch.inbox import InboxItem
from petorch.stale import StaleAlerts, stale_text

I = lambda sid, at: InboxItem("stale", sid, "alpha", "busy for over 15 min", at, folder="alpha")


def test_stale_alert_once_per_episode():
    s = StaleAlerts()
    fail = InboxItem("failed", "x", "t", "d", 0.0)
    assert s.new([I("s1", 1.0), fail]) == [I("s1", 1.0)]
    assert s.new([I("s1", 1.0)]) == []
    assert s.new([]) == []
    assert s.new([I("s1", 1.0)]) == [I("s1", 1.0)]
    assert s.new([I("s1", 50.0)]) == [I("s1", 50.0)]


def test_stale_text():
    assert stale_text(I("s1", 1.0), 15) == "Stale: alpha (alpha) has been busy for over 15 min with no events."


def test_stale_text_shows_path_under_work_root():
    item = InboxItem("stale", "s1", "alpha", "d", 1.0, folder=r"D:\work\apps\alpha")
    assert "(apps\\alpha)" in stale_text(item, 15)
