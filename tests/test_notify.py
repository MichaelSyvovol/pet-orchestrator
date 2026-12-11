from dataclasses import replace

from petorch.inbox import InboxItem
from petorch.notify import Dismissals, PopupQueue, display_path, item_key, split, timeout_s


def mk(kind, sid="s1", at=100.0, rid=None):
    return InboxItem(kind, sid, "t", "d", at, rid)


def test_item_key_prefers_request_id():
    assert item_key(mk("approval", "s", 5.0, "r1")) == ("approval", "r1", 5.0)
    assert item_key(mk("failed", "s", 5.0)) == ("failed", "s", 5.0)


def test_split_moves_old_blocked_out():
    now = 100000.0
    old, fresh = mk("blocked", "a", now - 3 * 3600), mk("blocked", "b", now - 3600)
    done = mk("finished", "c", now)
    needs, updates = split([old, fresh, done], now, 2.0)
    assert needs == [fresh]
    assert updates == [done]


def test_cost_is_update_not_needs_you():
    needs, updates = split([mk("cost")], 100.0, 2.0)
    assert needs == [] and len(updates) == 1


def test_dismissed_item_hidden_until_it_changes():
    d = Dismissals()
    item = mk("failed")
    assert d.visible([item]) == [item]
    d.dismiss(item)
    assert d.visible([item]) == []
    changed = replace(item, created_at=200.0)
    assert d.visible([changed]) == [changed]
    assert d.visible([item]) == [item]  # pruned once it left the list


def test_display_path_relative_and_root_empty():
    assert display_path(r"D:\work\apps\pet-orchestrator") == r"apps\pet-orchestrator"
    assert display_path(r"d:\WORK") == ""
    assert display_path(r"E:\other") == r"E:\other"
    assert display_path(r"E:\deep\down\proj\api") == r"proj\api"
    assert display_path("") == ""


def test_timeouts():
    assert timeout_s(mk("approval")) == 15.0
    assert timeout_s(mk("overcap")) == 15.0
    assert timeout_s(mk("finished")) == 5.0
    assert timeout_s(mk("failed")) == 5.0


def test_queue_quiet_app_defers_and_pops_later():
    q, item = PopupQueue(), mk("approval", rid="r")
    assert q.next([item], True, False, None) == (None, 0)
    assert q.next([item], False, False, None) == (item, 0)


def test_queue_pops_each_item_once():
    q, item = PopupQueue(), mk("finished")
    assert q.next([item], False, False, None) == (item, 0)
    q.mark_shown(item)
    assert q.next([item], False, False, None) == (None, 0)


def test_queue_waits_for_equal_rank_and_preempts_for_higher():
    q = PopupQueue()
    showing, other = mk("finished", "a"), mk("finished", "b", 50.0)
    assert q.next([showing, other], False, False, showing) == (None, 1)
    appr = mk("approval", "c", rid="r")
    assert q.next([showing, appr], False, False, showing)[0] == appr


def test_queue_more_count_for_burst():
    q = PopupQueue()
    items = [mk("approval", f"s{i}", float(i), f"r{i}") for i in range(5)]
    assert q.next(items, False, False, None) == (items[0], 4)


def test_queue_quiet_mode_only_decisions():
    q = PopupQueue()
    fin, appr = mk("finished"), mk("approval", rid="r")
    assert q.next([fin], False, True, None) == (None, 0)
    assert q.next([fin, appr], False, True, None) == (appr, 0)


def test_is_live_false_after_item_resolved():
    q, item = PopupQueue(), mk("approval", rid="r")
    assert q.is_live(item, [item])
    assert not q.is_live(item, [])
