import json
import os
from pathlib import Path

from petorch.dispatch import BLOCKED, BLOCKED_ROOT, DEVICE, _string_refusal

FINAL_MAX = 2000
TRIM_MARK = " …[trimmed]"


def allowed_transcript(path: str, home: Path | None = None) -> Path | None:
    if not isinstance(path, str) or _string_refusal(path.strip(), BLOCKED_ROOT) in (BLOCKED, DEVICE):
        return None
    try:
        real = Path(os.path.realpath(path, strict=True))
    except (OSError, ValueError):
        return None
    root = Path(os.path.realpath((home or Path.home()) / ".claude" / "projects"))
    if real.suffix.lower() != ".jsonl":
        return None
    rp = [p.casefold() for p in real.parts]
    rt = [p.casefold() for p in root.parts]
    if len(rp) <= len(rt) or rp[: len(rt)] != rt:
        return None
    return real


def _text_of(obj) -> str | None:
    if not isinstance(obj, dict) or obj.get("type") != "assistant" or obj.get("isSidechain"):
        return None
    message = obj.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return None
    texts = [b["text"] for b in content
             if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str) and b["text"]]
    return "\n".join(texts) if texts else None


def last_assistant_text(path: Path, max_chars: int = FINAL_MAX, tail_bytes: int = 1_048_576) -> str | None:
    try:
        with open(path, "rb") as f:
            size = f.seek(0, os.SEEK_END)
            start = max(0, size - tail_bytes)
            f.seek(start)
            data = f.read()
    except OSError:
        return None
    lines = data.split(b"\n")
    if start > 0:
        lines = lines[1:]
    for raw in reversed(lines):
        if not raw.strip():
            continue
        try:
            obj = json.loads(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            continue
        text = _text_of(obj)
        if text is not None:
            return text[:max_chars] + TRIM_MARK if len(text) > max_chars else text
    return None
