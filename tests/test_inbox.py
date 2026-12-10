from petorch.inbox import InboxItem, order


def test_inbox_order():
    items = [InboxItem("finished", "a", "", "", 5), InboxItem("approval", "b", "", "", 1, "r1"),
             InboxItem("stale", "c", "", "", 9), InboxItem("failed", "d", "", "", 2),
             InboxItem("auto-skipped", "e", "", "", 3), InboxItem("approval", "f", "", "", 4, "r2")]
    assert [i.session_id for i in order(items)] == ["f", "b", "e", "d", "c", "a"]
