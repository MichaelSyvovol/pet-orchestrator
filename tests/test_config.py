import json
from dataclasses import replace
from pathlib import Path

from petorch import pets
from petorch.config import Settings, app_dirs, hook_token, load_settings, save_setting, save_settings
from petorch.reactions import DEFAULT_TEST_PATTERNS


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


def test_out_of_range_and_non_finite_fall_back(tmp_path):
    p = tmp_path / "config.json"
    d = Settings()
    bad = [("scale", 0.05), ("scale", 5), ("scale", "NaN"), ("scale", "Infinity"), ("poll_seconds", 0.1),
           ("poll_seconds", 61), ("poll_seconds", "-Infinity"), ("stale_minutes", 0), ("stale_minutes", 1441),
           ("history_days", 0), ("history_days", 3651)]
    for key, value in bad:
        literal = value if isinstance(value, str) else json.dumps(value)
        p.write_text(f'{{"{key}": {literal}}}', encoding="utf-8")
        assert getattr(load_settings(p), key) == getattr(d, key), (key, value)
    p.write_text(json.dumps({"scale": 4, "poll_seconds": 0.5, "stale_minutes": 1440, "history_days": 3650}), "utf-8")
    s = load_settings(p)
    assert (s.scale, s.poll_seconds, s.stale_minutes, s.history_days) == (4, 0.5, 1440, 3650)


def test_sleep_settings(tmp_path):
    p = tmp_path / "config.json"
    d = Settings()
    assert (d.sleep_start_hour, d.sleep_end_hour, d.sleep_idle_minutes) == (0, 7, 30)
    p.write_text(json.dumps({"sleep_start_hour": 23, "sleep_end_hour": 6, "sleep_idle_minutes": 45}), "utf-8")
    s = load_settings(p)
    assert (s.sleep_start_hour, s.sleep_end_hour, s.sleep_idle_minutes) == (23, 6, 45)
    p.write_text(json.dumps({"sleep_start_hour": 24, "sleep_end_hour": -1, "sleep_idle_minutes": 0}), "utf-8")
    assert load_settings(p) == d


def test_load_errors_are_collected(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"scale": 99, "hotkey": "Ctrl+K"}), encoding="utf-8")
    errors = []
    assert load_settings(p, errors).hotkey == "Ctrl+K"
    assert len(errors) == 1 and "scale" in errors[0]
    p.write_text("{oops", encoding="utf-8"); errors.clear()
    assert load_settings(p, errors) == Settings() and len(errors) == 1


def test_plan2_defaults(tmp_path):
    s = load_settings(tmp_path / "none.json")
    assert (s.orchestrator_model, s.fallback_model, s.worker_cap) == ("fable", "opus", 20)
    assert s.daily_cost_warn_usd is None and s.telegram_alerts is True and s.telegram_inbound is False


def test_plan2_bad_values_fall_back(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"orchestrator_model": "fable; rm", "worker_cap": 0, "daily_cost_warn_usd": 0.1,
                             "telegram_inbound": 1, "fallback_model": "claude-opus-5-5[1m]"}), "utf-8")
    s = load_settings(p)
    assert s.orchestrator_model == "fable" and s.worker_cap == 20 and s.daily_cost_warn_usd is None
    assert s.telegram_inbound is False and s.fallback_model == "claude-opus-5-5[1m]"


def test_save_setting_keeps_other_keys(tmp_path):
    p = tmp_path / "c.json"; p.write_text('{"future": 1, "scale": 0.75}', "utf-8")
    assert save_setting(p, "daily_cost_warn_usd", 7.5)
    raw = json.loads(p.read_text("utf-8")); assert raw == {"future": 1, "scale": 0.75, "daily_cost_warn_usd": 7.5}
    assert load_settings(p).daily_cost_warn_usd == 7.5
    p.write_text("{bad", "utf-8"); assert not save_setting(p, "worker_cap", 5) and p.read_text("utf-8") == "{bad"


def test_quiet_apps_default_and_override(tmp_path):
    p = tmp_path / "c.json"
    d = load_settings(p)
    assert "Code.exe" in d.quiet_apps and "alacritty.exe" in d.quiet_apps and len(d.quiet_apps) == 13
    p.write_text(json.dumps({"quiet_apps": ["a.exe"]}), "utf-8")
    assert load_settings(p).quiet_apps == ("a.exe",)
    p.write_text(json.dumps({"quiet_apps": "a.exe"}), "utf-8"); errors = []
    assert load_settings(p, errors).quiet_apps == d.quiet_apps and errors


def test_blocked_quiet_hours_validated(tmp_path):
    p = tmp_path / "c.json"
    assert Settings().blocked_quiet_hours == 2.0
    p.write_text(json.dumps({"blocked_quiet_hours": 0.5}), "utf-8")
    assert load_settings(p).blocked_quiet_hours == 0.5
    for bad in (-1, "2"):
        p.write_text(json.dumps({"blocked_quiet_hours": bad}), "utf-8"); errors = []
        assert load_settings(p, errors).blocked_quiet_hours == 2.0 and errors


def test_default_pet_paths_point_into_repo_pets():
    s = Settings()
    assert s.pet_meta == pets.PETS_DIR / "robot" / "pet_request.json"
    assert s.pet_sheet == pets.PETS_DIR / "robot" / "spritesheet-extended.png"


def test_old_custom_pet_config_does_not_inherit_robot_extras(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"pet_meta": r"D:\mine\pet.json", "pet_sheet": r"D:\mine\sheet.png"}), "utf-8")
    s = load_settings(p)
    assert s.pet_meta == Path(r"D:\mine\pet.json") and s.extra_meta is None and s.extra_sheet is None
    assert s.pet is None
    p.write_text(json.dumps({"pet_meta": r"D:\mine\pet.json", "pet_sheet": r"D:\mine\sheet.png",
                             "extra_meta": r"D:\mine\x.json"}), "utf-8")
    assert load_settings(p).extra_meta == Path(r"D:\mine\x.json")
    assert load_settings(tmp_path / "none.json").extra_meta == pets.paths("robot")[2]


def test_bundled_pet_key_overrides_path_keys(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"pet": "pineapple", "pet_meta": r"D:\mine\pet.json", "pet_sheet": r"D:\mine\s.png",
                             "extra_meta": None}), "utf-8")
    s = load_settings(p)
    assert s.pet == "pineapple" and (s.pet_meta, s.pet_sheet, s.extra_meta, s.extra_sheet) == pets.paths("pineapple")
    assert load_settings(p, use_pet=False).pet_meta == Path(r"D:\mine\pet.json")
    for bad in (1, ["robot"]):
        p.write_text(json.dumps({"pet": bad}), "utf-8"); errors = []
        assert load_settings(p, errors).pet is None and errors
    p.write_text(json.dumps({"pet": "gone"}), "utf-8")
    assert load_settings(p).pet_meta == Settings().pet_meta


def test_test_patterns_setting(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"test_patterns": [r"\bmake check\b"]}), "utf-8")
    assert load_settings(p).test_patterns == (r"\bmake check\b",)
    for bad in ([], ["("], "pytest", [1]):
        p.write_text(json.dumps({"test_patterns": bad}), "utf-8"); errors = []
        assert load_settings(p, errors).test_patterns == DEFAULT_TEST_PATTERNS and errors
