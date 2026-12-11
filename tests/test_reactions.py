import pytest

from petorch.atlas import AnimationSet, Atlas, Row
from petorch.reactions import (DEFAULT_TEST_PATTERNS, CelebrateDetector, Transient, is_test_command,
                               needs_confetti, pick_state)
from petorch.sessions import HookEvent

FAIL = {"error": "Exit code 1\nE   assert 1 == 2"}


def ev(event, sid="s1", cmd="pytest -q", tool="Bash", **extra):
    return HookEvent(event, sid, "x", {"tool_name": tool, "tool_input": {"command": cmd}, **extra}, 0.0)


def test_fail_then_pass_celebrates_once():
    d = CelebrateDetector(DEFAULT_TEST_PATTERNS)
    assert d.observe(ev("PostToolUseFailure", **FAIL)) is False
    assert d.observe(ev("PostToolUse")) is True
    assert d.observe(ev("PostToolUse")) is False


@pytest.mark.parametrize("events", [
    [ev("PostToolUse")],
    [ev("PostToolUseFailure", sid="A", **FAIL), ev("PostToolUse", sid="B")],
    [ev("PostToolUseFailure", is_interrupt=True, **FAIL), ev("PostToolUse")],
    [ev("PostToolUseFailure", cmd="ls nothing", **FAIL), ev("PostToolUse", cmd="ls")],
    [ev("PostToolUseFailure", error="Exit code 0"), ev("PostToolUse")],
    [ev("PostToolUseFailure", error="Command timed out"), ev("PostToolUse")],
    [ev("PostToolUseFailure", tool="Read", **FAIL), ev("PostToolUse", tool="Read")],
    [ev("PostToolUseFailure", **FAIL), ev("SessionEnd"), ev("PostToolUse")],
])
def test_no_false_celebrations(events):
    d = CelebrateDetector(DEFAULT_TEST_PATTERNS)
    assert not any([d.observe(e) for e in events])


@pytest.mark.parametrize("cmd,hit", [("pytest -q", True), (r".venv\Scripts\python -m pytest tests", True),
    ("npm test", True), ("npm run test", True), ("pnpm test", True), ("cargo test", True), ("go test ./...", True),
    ("dotnet test", True), ("python -m unittest", True), ("git status", False), ("npm install", False)])
def test_is_test_command(cmd, hit):
    assert is_test_command(cmd, DEFAULT_TEST_PATTERNS) is hit


@pytest.mark.parametrize("base,transient,want", [
    ("idle", "celebrate", "celebrate"), ("running", "waving", "waving"), ("sleep", "waving", "waving"),
    ("waiting", "celebrate", "waiting"), ("failed", "waving", "failed"),
    ("waiting", "raise-left-paw", "raise-left-paw"), ("idle", None, "idle")])
def test_pick_state(base, transient, want):
    assert pick_state(base, transient) == want


def test_transient_expires():
    t = [0.0]
    tr = Transient(clock=lambda: t[0])
    tr.show("celebrate", 3.0)
    assert tr.current() == "celebrate"
    t[0] = 2.9
    assert tr.current() == "celebrate"
    t[0] = 3.0
    assert tr.current() is None


def test_needs_confetti(base_atlas, fixtures):
    with_row = Atlas(fixtures / "pet_request.json", 8, 192, 208, {"celebrate": Row("celebrate", 0, 8)})
    assert needs_confetti(None) and needs_confetti(AnimationSet(base_atlas))
    assert not needs_confetti(AnimationSet(base_atlas, with_row))
