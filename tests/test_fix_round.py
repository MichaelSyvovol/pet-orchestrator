import json
from dataclasses import replace

from conftest import Resp  # noqa: F401
from petorch.approvals import ApprovalQueue
from petorch.config import save_window_pos
from petorch.inbox import InboxItem
from petorch.sessions import HookEvent, SessionTable
from petorch.tracker import InboxTracker
from petorch.ui.bubble import Bubble
from petorch.ui.inbox_panel import InboxPanel


def test_finished_shown_on_open_then_gone():
    t, q, tr = SessionTable(), ApprovalQueue(), InboxTracker()
    t.apply_hook(HookEvent("UserPromptSubmit", "s1", "x", {}, 0.0)); tr.observe(t.sessions())
    t.apply_hook(HookEvent("Stop", "s1", "x", {}, 1.0)); tr.observe(t.sessions())
    shown = tr.items(t, q, now=2.0)          # what open_inbox puts on the panel
    tr.mark_seen(q)                          # only afterwards
    assert [i.kind for i in shown] == ["finished"]
    tr.observe(t.sessions())
    assert tr.items(t, q, now=3.0) == []


def test_resolved_pruned_after_an_hour():
    now = [0.0]
    q = ApprovalQueue(clock=lambda: now[0]); tr = InboxTracker()
    a = q.create("s", "Bash", {"command": "x"}, timeout_s=0)
    assert q.pending() == []
    tr.mark_seen(q); assert a.request_id in tr.seen_skipped
    now[0] = 3601.0
    tr.items(SessionTable(), q, now[0])
    assert q.auto_skipped() == [] and tr.seen_skipped == set()


def test_window_pos_edits_only_that_key(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"scale": 0.9, "future": 1, "window_pos": [1, 2]}), "utf-8")
    assert save_window_pos(p, (5, 6))
    assert json.loads(p.read_text("utf-8")) == {"scale": 0.9, "future": 1, "window_pos": [5, 6]}
    assert [f.name for f in tmp_path.iterdir()] == ["config.json"]


def test_window_pos_leaves_bad_file_alone(tmp_path):
    p = tmp_path / "config.json"
    p.write_text("{oops", "utf-8")
    assert not save_window_pos(p, (5, 6)) and p.read_text("utf-8") == "{oops"
    p.write_text("[1]", "utf-8")
    assert not save_window_pos(p, (5, 6)) and p.read_text("utf-8") == "[1]"


def test_window_pos_creates_missing_file(tmp_path):
    p = tmp_path / "sub" / "config.json"
    assert save_window_pos(p, (5, 6)) and json.loads(p.read_text("utf-8")) == {"window_pos": [5, 6]}


def test_same_items_keep_the_view(app):
    item = InboxItem("approval", "s", "git push", "d", 100.0, "r1")
    b = Bubble(clock=lambda: 110.0)
    b.show_items([item]); v = b._view
    b.show_items([item]); assert b._view is v
    b.show_items([replace(item, title="other")]); assert b._view is not v
    p = InboxPanel(clock=lambda: 110.0)
    p.set_items([item]); rows = list(p._item_rows)
    p.set_items([item]); assert p._item_rows == rows
