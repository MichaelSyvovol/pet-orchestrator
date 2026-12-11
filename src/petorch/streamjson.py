import json
import re
from dataclasses import dataclass, field

FALLBACK_RE = re.compile(
    r"(?i)rate.?limit|usage limit|limit (?:reached|exceeded)|credit|quota|billing|insufficient|overloaded"
    r"|\b(?:429|529)\b"
    r"|model\b.{0,60}\b(?:not found|not available|unavailable|invalid|not supported|not allowed|access)"
    r"|(?:invalid|unknown|unsupported) model"
    r"|unrecognized_model|there's an issue with the selected model"
)


class StreamParser:
    def __init__(self) -> None:
        self._buf = ""
        self.noise: list[str] = []

    def _line(self, line: str, out: list[dict]) -> None:
        line = line.strip()
        if not line:
            return
        try:
            ev = json.loads(line)
        except ValueError:
            ev = None
        if isinstance(ev, dict):
            out.append(ev)
        else:
            self.noise.append(line)

    def feed(self, chunk: str) -> list[dict]:
        self._buf += chunk
        *lines, self._buf = self._buf.split("\n")
        out: list[dict] = []
        for line in lines:
            self._line(line, out)
        return out

    def finish(self) -> list[dict]:
        rest, self._buf = self._buf, ""
        out: list[dict] = []
        self._line(rest, out)
        return out


@dataclass
class TurnState:
    session_id: str | None = None
    model: str | None = None
    text: str = ""
    tool_used: bool = False
    done: bool = False
    is_error: bool = False
    error_text: str = ""
    _streamed: bool = field(default=False, repr=False)
    _new_msg: bool = field(default=True, repr=False)


def _add(st: TurnState, text: str) -> str:
    if not text:
        return ""
    if st._new_msg and st.text:
        text = "\n\n" + text
    st._new_msg = False
    st.text += text
    return text


def apply(ev: dict, st: TurnState) -> str:
    t = ev.get("type")
    if t == "system":
        if ev.get("subtype") == "init":
            st.session_id = ev.get("session_id") or st.session_id
            st.model = ev.get("model") or st.model
        return ""
    if t == "stream_event":
        e = ev.get("event")
        if not isinstance(e, dict):
            return ""
        if e.get("type") == "message_start":
            st._streamed = False
            return ""
        delta = e.get("delta")
        if isinstance(delta, dict) and delta.get("type") == "text_delta":
            st._streamed = True
            return _add(st, str(delta.get("text") or ""))
        block = e.get("content_block")
        if e.get("type") == "content_block_start" and isinstance(block, dict) and block.get("type") == "tool_use":
            st.tool_used = True
        return ""
    if t == "assistant":
        msg = ev.get("message")
        blocks = msg.get("content") if isinstance(msg, dict) else None
        if not isinstance(blocks, list):
            return ""
        synthetic = msg.get("model") == "<synthetic>"
        out = ""
        ended = False
        for b in blocks:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                st.tool_used = True
                ended = True
            elif b.get("type") == "text":
                ended = True
                if not st._streamed and not synthetic:
                    out += _add(st, str(b.get("text") or ""))
        if ended:
            st._streamed = False
            st._new_msg = True
        return out
    if t == "result":
        st.done = True
        st.session_id = ev.get("session_id") or st.session_id
        st.is_error = bool(ev.get("is_error")) or ev.get("subtype") != "success"
        if st.is_error:
            st.error_text = str(ev.get("result") or ev.get("subtype") or "")
            return ""
        if not st.text:
            return _add(st, str(ev.get("result") or ""))
    return ""


def fallback_worthy(st: TurnState, exit_code: int, noise: list[str]) -> bool:
    return bool(
        (st.is_error or exit_code != 0 or not st.done)
        and not st.tool_used
        and not st.text
        and FALLBACK_RE.search(st.error_text + "\n" + "\n".join(noise))
    )
