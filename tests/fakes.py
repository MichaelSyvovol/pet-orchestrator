def init(sid, model):
    return {"type": "system", "subtype": "init", "session_id": sid, "model": model}


def delta(t):
    return {
        "type": "stream_event",
        "event": {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": t}},
    }


def assistant_text(t, model="claude-haiku-5-5"):
    return {"type": "assistant", "message": {"model": model, "role": "assistant", "content": [{"type": "text", "text": t}]}}


def tool_use():
    return {
        "type": "assistant",
        "message": {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {}}]},
    }


def result(ok, text, sid):
    return {
        "type": "result",
        "subtype": "success",
        "is_error": not ok,
        "result": text,
        "session_id": sid,
    }
