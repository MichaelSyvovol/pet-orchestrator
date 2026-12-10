import json
from dataclasses import replace
from pathlib import Path

from petorch.config import Settings, app_dirs, hook_token, load_settings, save_settings


def test_defaults_when_file_missing(tmp_path):
    s = load_settings(tmp_path / "config.json")
    assert s.scale == 0.5 and s.hotkey == "Alt+Win+C" and s.port == 47823
    assert s.approval_timeout_s == 600 and s.poll_seconds == 2.0 and s.stale_minutes == 15


def test_roundtrip_and_unknown_keys(tmp_path):
    p = tmp_path / "config.json"
    save_settings(replace(Settings(), scale=0.75, window_pos=(10, 20)), p)
    raw = json.loads(p.read_text(encoding="utf-8")); raw["future_key"] = 1
    p.write_text(json.dumps(raw), encoding="utf-8")
    s = load_settings(p)
    assert s.scale == 0.75 and s.window_pos == (10, 20)


def test_bad_json_gives_defaults(tmp_path):
    p = tmp_path / "config.json"; p.write_text("{not json", encoding="utf-8")
    assert load_settings(p) == Settings()


def test_hook_token_is_stable(tmp_path):
    t1 = hook_token(tmp_path); t2 = hook_token(tmp_path)
    assert t1 == t2 and len(t1) >= 30


def test_app_dirs_from_env():
    d = app_dirs({"APPDATA": r"C:\A", "LOCALAPPDATA": r"C:\L"})
    assert d.config_dir == Path(r"C:\A\pet-orchestrator") and d.data_dir == Path(r"C:\L\pet-orchestrator")


def test_wrong_type_falls_back_per_field(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"port": "abc", "scale": "x", "hotkey": "Ctrl+K", "window_pos": [1, "y"]}), encoding="utf-8")
    s = load_settings(p)
    assert s.port == Settings().port and s.scale == 0.5 and s.window_pos is None
    assert s.hotkey == "Ctrl+K"


def test_non_object_root_gives_defaults(tmp_path):
    p = tmp_path / "config.json"; p.write_text("[1, 2]", encoding="utf-8")
    assert load_settings(p) == Settings()


def test_path_fields_roundtrip(tmp_path):
    p = tmp_path / "config.json"
    s = replace(Settings(), pet_meta=Path(r"D:\x\a.json"), extra_meta=Path(r"D:\x\b.json"))
    save_settings(s, p)
    assert load_settings(p) == s


def test_approval_timeout_clamped(tmp_path):
    p = tmp_path / "config.json"
    for raw, want in [(5, 30), (99999, 3000), (120, 120)]:
        p.write_text(json.dumps({"approval_timeout_s": raw}), encoding="utf-8")
        assert load_settings(p).approval_timeout_s == want
