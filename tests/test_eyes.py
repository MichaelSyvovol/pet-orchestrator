import pytest

from petorch.approvals import Approval
from petorch.eyes import angle_to, eye_angle, target_session
from petorch.sessions import Session


@pytest.mark.parametrize("dst,deg", [((0, -10), 0), ((10, 0), 90), ((0, 10), 180), ((-10, 0), 270), ((10, -10), 45)])
def test_angle_to(dst, deg):
    assert angle_to((0, 0), dst) == pytest.approx(deg)


def test_waiting_looks_part_of_each_period():
    rect = (300, 90, 340, 110)
    assert eye_angle("waiting", (100, 100), rect, (0, 0), 1) == pytest.approx(90)
    assert eye_angle("waiting", (100, 100), rect, (0, 0), 5) is None
    assert eye_angle("waiting", (100, 100), rect, (0, 0), 11) == pytest.approx(90)


def test_physical_rect_scaled_by_dpr():
    assert eye_angle("waiting", (100, 100), (450, 135, 480, 165), (0, 0), 0, dpr=1.5) == pytest.approx(90)


def test_cursor_only_when_idle_and_near():
    assert eye_angle("idle", (100, 100), None, (100, 300), 0) == pytest.approx(180)
    assert eye_angle("idle", (100, 100), None, (100, 500), 0) is None
    assert eye_angle("running", (100, 100), None, (100, 150), 0) is None
    assert eye_angle("waiting", (100, 100), None, (100, 150), 0) is None


def test_target_order():
    S = lambda sid, status, kind="interactive", pid=10: Session(sid, sid, "c", kind, pid, None, status, 0.0)
    a = [Approval("r1", "b", "Bash", "ls", 2.0, 600.0), Approval("r2", "a", "Bash", "ls", 1.0, 600.0)]
    ss = [S("a", "waiting-approval"), S("b", "waiting-approval"), S("c", "blocked"), S("d", "failed")]
    assert target_session(ss, a).session_id == "a"
    assert target_session(ss[2:], []).session_id == "c"
    assert target_session([S("d", "failed")], []).session_id == "d"
    assert target_session([S("e", "blocked", kind="background", pid=None)], []) is None
    assert target_session([S("f", "busy")], []) is None
