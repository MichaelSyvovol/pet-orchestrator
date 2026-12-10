import json
import os
from pathlib import Path

from petorch.transcript import TRIM_MARK, allowed_transcript, last_assistant_text


def rows(*objs):
    return "".join(json.dumps(o, ensure_ascii=False) + "\n" for o in objs)


def a(text=None, tool=False, side=False):
    content = ([{"type": "text", "text": text}] if text else []) + ([{"type": "tool_use", "name": "Bash"}] if tool else [])
    return {"type": "assistant", "isSidechain": side, "message": {"content": content}}


def test_last_assistant_text(tmp_path):
    p = tmp_path / "t.jsonl"
    p.write_text(rows({"type": "user"}, a("first"), a(tool=True), {"type": "user"}, a("Готово: 3 files")) + "{bad\n"
                 + rows(a("sidechain", side=True)), "utf-8")
    assert last_assistant_text(p) == "Готово: 3 files"


def test_trim_and_none(tmp_path):
    p = tmp_path / "t.jsonl"
    p.write_text(rows(a("x" * 5000)), "utf-8")
    out = last_assistant_text(p)
    assert out == "x" * 2000 + TRIM_MARK
    p.write_text(rows({"type": "user"}), "utf-8")
    assert last_assistant_text(p) is None


def test_finds_last_line_after_huge_earlier_lines(tmp_path):
    p = tmp_path / "t.jsonl"
    p.write_text(rows(a("y" * 3_000_000), a("tail")), "utf-8")
    assert last_assistant_text(p, tail_bytes=65536) == "tail"


def test_allowed_transcript(tmp_path):
    proj = tmp_path / ".claude" / "projects" / "D--work"
    proj.mkdir(parents=True)
    good = proj / "s.jsonl"
    good.write_text("", "utf-8")
    (tmp_path / "x.jsonl").write_text("", "utf-8")
    assert allowed_transcript(str(good), home=tmp_path) == Path(os.path.realpath(good))
    assert allowed_transcript(str(proj / ".." / ".." / ".." / "x.jsonl"), home=tmp_path) is None
    assert allowed_transcript(str(proj / "s.txt"), home=tmp_path) is None
    assert allowed_transcript(str(proj / "missing.jsonl"), home=tmp_path) is None


def test_blocked_prefix_refused_before_filesystem(monkeypatch, tmp_path):
    def boom(*a, **k):
        raise AssertionError("filesystem touched")
    monkeypatch.setattr("petorch.transcript.os.path.realpath", boom)
    for p in (r"C:\work\x.jsonl", "c:/WORK/a/b.jsonl", r"C:\work\..\work\x.jsonl", "C:/work",
              "C:\\work.\\x.jsonl", "C:\\work \\x.jsonl", "C:work\\x.jsonl", "\\work\\x.jsonl", "rel\\x.jsonl"):
        assert allowed_transcript(p, home=tmp_path) is None


def test_deeply_nested_line_is_skipped(tmp_path):
    p = tmp_path / "t.jsonl"
    p.write_text(rows(a("ok")) + "[" * 200000 + "\n", "utf-8")
    assert last_assistant_text(p) == "ok"
