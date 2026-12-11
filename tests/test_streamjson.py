import json

import pytest

from fakes import assistant_text, delta, init, result, tool_use
from petorch.streamjson import StreamParser, TurnState, apply, fallback_worthy


def test_partial_lines_are_buffered():
    p = StreamParser()
    line = json.dumps(delta("Привіт")) + "\n"
    assert p.feed(line[:7]) == [] and p.feed(line[7:20]) == []
    assert p.feed(line[20:] + '{"type":"sys') == [delta("Привіт")]
    assert p.feed('tem","subtype":"init","session_id":"s1"}') == []
    assert p.finish() == [{"type": "system", "subtype": "init", "session_id": "s1"}]


def test_garbage_lines_go_to_noise():
    p = StreamParser()
    assert p.feed("Error: boom\n[1,2]\n\n" + json.dumps(delta("a")) + "\n") == [delta("a")]
    assert p.noise == ["Error: boom", "[1,2]"] and p.finish() == []


def test_torn_final_line_goes_to_noise():
    p = StreamParser()
    p.feed('{"type":"res')
    assert p.finish() == [] and p.noise == ['{"type":"res']


def test_text_from_deltas_not_doubled():
    st = TurnState()
    out = "".join(
        apply(e, st)
        for e in [init("s1", "claude-fable-5-2"), delta("Hel"), delta("lo"), assistant_text("Hello"), result(True, "Hello", "s1")]
    )
    assert out == "Hello" == st.text and st.session_id == "s1" and st.model == "claude-fable-5-2" and st.done


def test_assistant_text_without_partials_and_result_only():
    st = TurnState()
    assert "".join(apply(e, st) for e in [assistant_text("Hi"), result(True, "Hi", "s1")]) == "Hi"
    st2 = TurnState()
    assert apply(result(True, "Only result", "s2"), st2) == "Only result"


def test_two_messages_separated_and_tool_flag():
    st = TurnState()
    for e in [delta("A"), assistant_text("A"), tool_use(), delta("B"), assistant_text("B")]:
        apply(e, st)
    assert st.text == "A\n\nB" and st.tool_used


def test_streamed_tool_use_block_sets_flag():
    st = TurnState()
    apply({"type": "stream_event", "event": {"type": "content_block_start", "content_block": {"type": "tool_use"}}}, st)
    assert st.tool_used


def test_error_result():
    st = TurnState()
    apply(result(False, "Credit balance is too low", "s1"), st)
    assert st.is_error and st.error_text == "Credit balance is too low" and st.text == ""


def test_bad_model_turn_is_fallback_worthy():
    msg = "There's an issue with the selected model (no-such-model). It may not exist."
    st = TurnState()
    for e in [assistant_text(msg, model="<synthetic>"), result(False, msg, "s1")]:
        apply(e, st)
    assert st.text == "" and st.is_error
    assert fallback_worthy(st, 1, ['[claude-code:unrecognized_model] {"model":"no-such-model"}'])
    assert fallback_worthy(st, 1, [])


@pytest.mark.parametrize(
    "err,noise,worthy",
    [
        ("Credit balance is too low", [], True),
        ("API Error: 529 overloaded", [], True),
        ("", ["Error: model no-such-model not found"], True),
        ("Claude usage limit reached", [], True),
        ("Error: ECONNRESET", [], False),
        ("Workspace not trusted. Run `claude` once", [], False),
        ("", ["Error: When using --print, --output-format=stream-json requires --verbose"], False),
    ],
)
def test_fallback_worthy(err, noise, worthy):
    st = TurnState(done=True, is_error=True, error_text=err)
    assert fallback_worthy(st, 1, noise) is worthy


def test_no_fallback_after_text_or_tool():
    assert not fallback_worthy(TurnState(is_error=True, error_text="rate limit", tool_used=True), 1, [])
    assert not fallback_worthy(TurnState(is_error=True, error_text="rate limit", text="partial"), 1, [])
    assert not fallback_worthy(TurnState(done=True), 0, [])
