import json
import sys
import threading
from datetime import date, datetime, time

from conftest import wait_until
from fakes import FakeRunner, delta, init, result, tool_use
from petorch.history import History
from petorch.inbox import InboxItem
from petorch.orchestrator import (
    INSTRUCTIONS,
    NO_BROKER,
    ORCH_CWD,
    ORCH_FLAGS,
    STREAM_FLAGS,
    ChatSession,
    build_handoff,
    inbox_lines,
    popen_runner,
    scripts_env,
    turn_argv,
)


DAY = date(2026, 12, 11)


def session(tmp_path, runner, day=DAY, **kw):
    kw = {"fallback_model": lambda: "opus", "token": "orch-tok", "cwd": str(tmp_path / "orch-cwd"), **kw}
    clock = lambda: datetime.combine(day, time(9))
    s = ChatSession(tmp_path / "orch.json", History(tmp_path, clock=clock), model=lambda: "fable",
                    inbox=lambda: ["approval: git push (proj) #ab12cd"], on_text=lambda t: s.chunks.append(t),
                    on_done=lambda r: s.results.append(r), runner=runner, clock=clock, **kw)
    s.chunks, s.results = [], []
    return s


def wait_done(s, n):
    assert wait_until(lambda: len(s.results) == n), s.results


def test_new_day_starts_fresh_session_with_handoff(tmp_path):
    (tmp_path / "orch.json").write_text('{"date":"2026-12-10","session_id":"old-id","previous":null}', "utf-8")
    r = FakeRunner([[init("new-id", "m"), delta("Hi"), result(True, "Hi", "new-id")]]); s = session(tmp_path, r)
    s.submit("hello"); wait_done(s, 1)
    argv, cwd, stdin = r.calls[0]
    assert "--resume" not in argv and cwd == str(tmp_path / "orch-cwd")
    assert stdin.startswith("Handoff for 2026-12-11 (new orchestrator session for today).\nPrevious orchestrator session: old-id.")
    assert "- approval: git push (proj) #ab12cd" in stdin and "Digest:\n(no digest yet)" in stdin and stdin.endswith("\n\nhello")
    assert json.loads((tmp_path / "orch.json").read_text("utf-8")) == {"date": "2026-12-11", "session_id": "new-id", "previous": "old-id"}
    assert s.session_ids() == {"new-id", "old-id"} and s.results[0].text == "Hi"
    rows = History(tmp_path).read(DAY)
    assert any(x["kind"] == "orchestrator-session" and x["session_id"] == "new-id" and x["previous"] == "old-id" for x in rows)
    assert "hello" not in json.dumps(rows)


def test_same_day_resumes_and_digest_provider(tmp_path):
    (tmp_path / "orch.json").write_text('{"date":"2026-12-11","session_id":"s1","previous":null}', "utf-8")
    r = FakeRunner([[result(True, "ok", "s1")]]); s = session(tmp_path, r); s.submit("hi"); wait_done(s, 1)
    argv, _, stdin = r.calls[0]
    assert argv[argv.index("--resume") + 1] == "s1" and stdin == "hi"
    assert argv == turn_argv("fable", "s1", INSTRUCTIONS) and "hi" not in argv


def test_messages_during_turn_are_queued_and_batched(tmp_path):
    gate = threading.Event()
    r = FakeRunner([([result(True, "a", "s1")], 0, gate), [result(True, "b", "s1")]]); s = session(tmp_path, r)
    s.submit("a"); wait_until(lambda: len(r.calls) == 1)
    s.submit("b"); s.submit("c")
    assert s.busy and s.queued == 2 and len(r.calls) == 1
    gate.set(); wait_done(s, 2)
    assert r.calls[1][2].endswith("b\n\nc") and r.max_concurrent == 1 and s.queued == 0


def test_fallback_on_credit_error_then_badge_clears(tmp_path):
    r = FakeRunner([[result(False, "Credit balance is too low", None)], [init("s1", "o"), delta("ok"), result(True, "ok", "s1")],
                    [result(True, "back", "s1")]])
    s = session(tmp_path, r); s.submit("x"); wait_done(s, 1)
    models = [a[a.index("--model") + 1] for a, _, _ in r.calls]
    assert models == ["fable", "opus"] and s.results[0].fell_back and s.results[0].model == "opus" and s.fallback_active
    s.submit("y"); wait_done(s, 2); assert not s.fallback_active and r.calls[2][0][r.calls[2][0].index("--model") + 1] == "fable"


def test_no_fallback_after_tool_use(tmp_path):
    r = FakeRunner([([tool_use(), result(False, "rate limit", "s1")], 1, None)]); s = session(tmp_path, r)
    s.submit("x"); wait_done(s, 1); assert len(r.calls) == 1 and not s.results[0].ok


def test_no_fallback_for_other_errors_and_runner_oserror(tmp_path):
    r = FakeRunner([[result(False, "Error: ECONNRESET", None)]]); s = session(tmp_path, r); s.submit("x"); wait_done(s, 1)
    assert len(r.calls) == 1 and s.results[0].error == "Error: ECONNRESET"
    def boom(*a): raise FileNotFoundError
    s2 = session(tmp_path, boom); s2.submit("x"); wait_done(s2, 1)
    assert s2.results[0].error == "claude could not start: FileNotFoundError"


def test_turn_timeout_kills(tmp_path):
    gate = threading.Event(); r = FakeRunner([([result(True, "late", "s1")], 0, gate)])
    s = session(tmp_path, r, turn_timeout_s=0.2); s.submit("x"); wait_done(s, 1)
    assert r.procs[0].killed and s.results[0].error == "turn timed out after 0.2 s"


def test_instructions_file_says_the_rules():
    t = INSTRUCTIONS.read_text("utf-8")
    for phrase in ("only tool is `petctl`", "Subagent Delegation", "own initiative", "Do not retry",
                   "language of the owner's most recent message", "ok #<id> <code>", "[folder: <path>]",
                   "petctl decide <id> accept --by telegram --code <code>",
                   "petctl decide <id> skip --by telegram --code <code>",
                   "petctl cancel <id> --by telegram --code <code>", "exactly as typed", "never invent",
                   "owner-only"):
        assert phrase in t
    assert "petctl resume" not in t


def test_launch_failures_are_distinct_and_never_fall_back(tmp_path):
    for line, error in (("Workspace not trusted. Run `claude` in D:\\work once credit\n", "claude could not run: Workspace not trusted"),
                        ("Error: When using --print, --output-format=stream-json requires --verbose\n",
                         "claude could not run: requires --verbose")):
        r = FakeRunner([([line], 1, None), [result(True, "never", "s1")]]); s = session(tmp_path, r)
        s.submit("x"); wait_done(s, 1)
        assert len(r.calls) == 1 and not s.results[0].ok and s.results[0].error == error and not s.fallback_active


def test_history_gets_events_only(tmp_path):
    r = FakeRunner([(["secret noise line\n", init("s9", "m"), delta("secret reply"), result(False, "Credit gone", "s9")], 1, None)])
    s = session(tmp_path, r, fallback_model=lambda: "fable"); s.submit("secret prompt"); wait_done(s, 1)
    assert len(r.calls) == 1 and s.chunks == ["secret reply"]
    rows = History(tmp_path).read(DAY)
    assert [x["kind"] for x in rows] == ["orchestrator-session", "chat-turn"] and "secret" not in json.dumps(rows)
    assert {k: rows[1][k] for k in ("model", "ok", "fell_back")} == {"model": "fable", "ok": False, "fell_back": False}


def test_bad_state_file_means_no_session(tmp_path):
    (tmp_path / "orch.json").write_text("{nope", "utf-8")
    r = FakeRunner([[result(True, "ok", None)]]); s = session(tmp_path, r)
    assert s.session_ids() == set()
    s.submit("x"); wait_done(s, 1)
    assert "--resume" not in r.calls[0][0] and "Previous orchestrator session: none." in r.calls[0][2]


def test_callback_error_kills_proc_and_worker_survives(tmp_path):
    r = FakeRunner([[delta("x")], [result(True, "ok", "s1")]]); s = session(tmp_path, r)
    s.on_text = lambda t: 1 / 0
    s.submit("a"); wait_done(s, 1)
    assert r.procs[0].killed and s.results[0].error == "turn failed: ZeroDivisionError"
    assert wait_until(lambda: not s.busy)
    s.on_text = s.chunks.append
    s.submit("b"); wait_done(s, 2); assert s.results[1].ok


FLOOD = ("import sys, json\n"
         "for _ in range(20000): print('n' * 60)\n"
         "d = sys.stdin.read()\n"
         "print(json.dumps({'type': 'result', 'subtype': 'success', 'is_error': False, 'result': str(len(d)),"
         " 'session_id': 's1'}))\n")


def test_big_prompt_to_child_that_floods_stdout_does_not_hang(tmp_path):
    sent = []

    def runner(argv, cwd, stdin, env=None):
        sent.append(stdin)
        return popen_runner([sys.executable, "-c", FLOOD], str(tmp_path), stdin, env)

    s = session(tmp_path, runner, turn_timeout_s=30); s.submit("x" * 200_000)
    assert wait_until(lambda: len(s.results) == 1, timeout=20), s.results
    assert s.results[0].ok and s.results[0].text == str(len(sent[0])) and wait_until(lambda: not s.busy)


def test_close_kills_running_turn_and_refuses_new_ones(tmp_path):
    gate = threading.Event()
    r = FakeRunner([([result(True, "a", "s1")], 0, gate), [result(True, "never", "s1")]]); s = session(tmp_path, r)
    s.submit("a"); wait_until(lambda: len(r.calls) == 1); s.submit("b")
    s.close()
    assert r.procs[0].killed and r.procs[0].waited and s.queued == 0
    wait_done(s, 1); assert not s.results[0].ok and s.results[0].error == "chat closed"
    assert wait_until(lambda: not s.busy)
    s.submit("c"); assert s.queued == 0 and not s.busy and len(r.calls) == 1


def test_timeout_kill_is_waited(tmp_path):
    gate = threading.Event(); r = FakeRunner([([result(True, "late", "s1")], 0, gate)])
    s = session(tmp_path, r, turn_timeout_s=0.1); s.submit("x"); wait_done(s, 1)
    assert r.procs[0].killed and r.procs[0].waited


def test_on_done_error_fires_once(tmp_path):
    r = FakeRunner([[result(True, "ok", "s1")]]); s = session(tmp_path, r)
    s.on_done = lambda res: (s.results.append(res), 1 / 0)
    s.submit("x"); wait_done(s, 1); assert wait_until(lambda: not s.busy)
    assert len(s.results) == 1 and s.results[0].ok


def test_new_day_fallback_records_abandoned_primary_session(tmp_path):
    r = FakeRunner([[init("A", "f"), result(False, "Credit balance is too low", "A")], [init("B", "o"), result(True, "ok", "B")]])
    s = session(tmp_path, r); s.submit("x"); wait_done(s, 1)
    assert s.results[0].ok and s.results[0].fell_back and s.results[0].session_id == "B"
    assert s.session_ids() == {"A", "B"}
    assert json.loads((tmp_path / "orch.json").read_text("utf-8"))["session_id"] == "B"


def test_token_goes_only_to_child_env(tmp_path, monkeypatch):
    monkeypatch.setenv("PETORCH_TOKEN", "stale-owner-value")
    before = dict(__import__("os").environ)
    r = FakeRunner([[result(True, "ok", "s1")], [result(True, "ok", "s1")]])
    s = session(tmp_path, r, token="orch-tok"); s.submit("x"); wait_done(s, 1)
    assert r.envs[0]["PETORCH_TOKEN"] == "orch-tok" and dict(__import__("os").environ) == before
    s2 = session(tmp_path / "b", r, token=None); s2.submit("x"); wait_done(s2, 1)
    assert len(r.calls) == 1 and not s2.results[0].ok and s2.results[0].error == NO_BROKER
    assert s2._env()["PETORCH_TOKEN"] == "" and session(tmp_path / "c", r, token="")._env()["PETORCH_TOKEN"] == ""
    assert "orch-tok" not in "".join(p.read_text("utf-8") for p in tmp_path.rglob("*") if p.is_file())


def test_argv_and_flags():
    a = turn_argv("fable", None, INSTRUCTIONS)
    assert a[0] == "claude" and "-p" in a and all(x in a for x in STREAM_FLAGS + ORCH_FLAGS)
    assert a[a.index("--append-system-prompt-file") + 1] == str(INSTRUCTIONS) and a[a.index("-n") + 1] == "orchestrator"
    assert ORCH_FLAGS[ORCH_FLAGS.index("--allowedTools") + 1] == "Bash(petctl *)" and "-n" not in ORCH_FLAGS
    assert scripts_env()["PATH"].startswith(str(__import__("pathlib").Path(sys.executable).parent))


def test_handoff_and_inbox_lines():
    items = [InboxItem("approval", "s", "git push", "", 0.0, "ab12cd", "proj"), InboxItem("finished", "s", "fix", "", 0.0, None, "p2")]
    assert inbox_lines(items) == ["approval: git push (proj) #ab12cd", "finished: fix (p2)"]
    assert build_handoff(date(2026, 12, 11), None, [], "d") == (
        "Handoff for 2026-12-11 (new orchestrator session for today).\nPrevious orchestrator session: none.\n"
        "Open inbox:\n- nothing\nDigest:\nd")


def test_orchestrator_cwd_is_an_own_folder_created_on_spawn(tmp_path):
    import inspect
    assert ORCH_CWD == r"D:\work\.pet-orchestrator"
    assert inspect.signature(ChatSession).parameters["cwd"].default == ORCH_CWD
    cwd = tmp_path / "new" / "orch"
    p = popen_runner([sys.executable, "-c", "import os; print(os.getcwd())"], str(cwd), "")
    with p.stdout:
        assert "".join(p.stdout).strip() == str(cwd) and p.wait(timeout=10) == 0


def test_popen_runner_round_trips_utf8_via_stdin(tmp_path):
    code = "import sys; sys.stdout.reconfigure(encoding='utf-8'); d = sys.stdin.buffer.read().decode('utf-8'); print(d.upper())"
    p = popen_runner([sys.executable, "-c", code], str(tmp_path), "привіт ok")
    with p.stdout:
        assert "".join(p.stdout).strip() == "ПРИВІТ OK" and p.wait(timeout=10) == 0
