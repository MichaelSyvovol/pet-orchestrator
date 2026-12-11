import json
import logging
import os
import re
import secrets
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path

from petorch import pets
from petorch.reactions import DEFAULT_TEST_PATTERNS

log = logging.getLogger(__name__)
APP_NAME = "pet-orchestrator"
_DEFAULT_PET = pets.paths(pets.DEFAULT_PET)
DEFAULT_QUIET_APPS = ("Code.exe", "Code - Insiders.exe", "WindowsTerminal.exe", "OpenConsole.exe", "conhost.exe",
                      "cmd.exe", "powershell.exe", "pwsh.exe", "ConEmu.exe", "ConEmu64.exe", "Cmder.exe",
                      "wezterm-gui.exe", "alacritty.exe")


class SettingsError(Exception):
    pass


@dataclass(frozen=True)
class AppDirs:
    config_dir: Path
    data_dir: Path


def app_dirs(env: Mapping[str, str] = os.environ) -> AppDirs:
    return AppDirs(Path(env["APPDATA"]) / APP_NAME, Path(env["LOCALAPPDATA"]) / APP_NAME)


@dataclass(frozen=True)
class Settings:
    pet_meta: Path = _DEFAULT_PET[0]
    pet_sheet: Path = _DEFAULT_PET[1]
    extra_meta: Path | None = _DEFAULT_PET[2]
    extra_sheet: Path | None = _DEFAULT_PET[3]
    scale: float = 0.5
    hotkey: str = "Alt+Win+C"
    port: int = 47823
    poll_seconds: float = 2.0
    stale_minutes: int = 15
    approval_timeout_s: int = 600
    history_days: int = 30
    sleep_start_hour: int = 0
    sleep_end_hour: int = 7
    sleep_idle_minutes: int = 30
    window_pos: tuple[int, int] | None = None
    orchestrator_model: str = "fable"
    fallback_model: str = "opus"
    worker_cap: int = 20
    daily_cost_warn_usd: float | None = None
    telegram_alerts: bool = True
    telegram_inbound: bool = False
    test_patterns: tuple[str, ...] = DEFAULT_TEST_PATTERNS
    quiet_apps: tuple[str, ...] = DEFAULT_QUIET_APPS
    blocked_quiet_hours: float = 2.0
    pet: str | None = None


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _num_in(lo, hi):
    return lambda v: _num(v) and lo <= v <= hi


def _int_in(lo, hi):
    return lambda v: _int(v) and lo <= v <= hi


def _pos(v):
    return isinstance(v, (list, tuple)) and len(v) == 2 and all(map(_int, v))


def _model(v):
    return isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._\[\]-]{0,63}", v) is not None


def _bool(v):
    return isinstance(v, bool)


def _compiles(p):
    try:
        re.compile(p)
    except re.error:
        return False
    return True


def _patterns(v):
    return isinstance(v, list) and 1 <= len(v) <= 50 and all(isinstance(p, str) and _compiles(p) for p in v)


PET_PATHS = ("pet_meta", "pet_sheet", "extra_meta", "extra_sheet")
_PATH_FIELDS = set(PET_PATHS)
_CHECKS = {
    "pet_meta": lambda v: isinstance(v, str),
    "pet_sheet": lambda v: isinstance(v, str),
    "extra_meta": lambda v: v is None or isinstance(v, str),
    "extra_sheet": lambda v: v is None or isinstance(v, str),
    "scale": _num_in(0.1, 4),
    "hotkey": lambda v: isinstance(v, str),
    "port": _int,
    "poll_seconds": _num_in(0.5, 60),
    "stale_minutes": _int_in(1, 1440),
    "approval_timeout_s": _int,
    "history_days": _int_in(1, 3650),
    "sleep_start_hour": _int_in(0, 23),
    "sleep_end_hour": _int_in(0, 23),
    "sleep_idle_minutes": _int_in(1, 1440),
    "window_pos": lambda v: v is None or _pos(v),
    "orchestrator_model": _model,
    "fallback_model": _model,
    "worker_cap": _int_in(1, 100),
    "daily_cost_warn_usd": lambda v: v is None or _num_in(0.5, 10000)(v),
    "telegram_alerts": _bool,
    "telegram_inbound": _bool,
    "test_patterns": _patterns,
    "quiet_apps": lambda v: isinstance(v, list) and all(isinstance(a, str) for a in v),
    "blocked_quiet_hours": lambda v: _num(v) and v >= 0,
    "pet": lambda v: v is None or isinstance(v, str),
}


def load_settings(path: Path, errors: list[str] | None = None, use_pet: bool = True) -> Settings:
    """`use_pet=False` keeps the config's own pet paths even when `pet` names a bundled pet."""
    def bad(message: str) -> None:
        log.error("bad settings %s: %s", path, SettingsError(message))
        if errors is not None:
            errors.append(f"bad settings {path}: {message}")

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Settings()
    except (OSError, ValueError) as e:
        bad(str(e))
        return Settings()
    if not isinstance(raw, dict):
        bad("root must be an object")
        return Settings()
    kw = {}
    for k, v in raw.items():
        if k not in _CHECKS:
            continue
        if not _CHECKS[k](v):
            bad(f"bad value for {k}: {v!r}")
            continue
        if k in _PATH_FIELDS and v is not None:
            v = Path(v)
        elif k in ("window_pos", "test_patterns", "quiet_apps") and v is not None:
            v = tuple(v)
        elif k == "approval_timeout_s":
            v = min(max(v, 30), 3000)
        kw[k] = v
    if use_pet and kw.get("pet") in pets.bundled():
        kw.update(zip(PET_PATHS, pets.paths(kw["pet"])))
    elif raw.keys() & {"pet_meta", "pet_sheet"} and not raw.keys() & {"extra_meta", "extra_sheet"}:
        kw["extra_meta"] = kw["extra_sheet"] = None  # an old custom pet must not get the robot's extra rows
    return Settings(**kw)


def save_settings(settings: Settings, path: Path) -> None:
    data = {k: str(v) if isinstance(v, Path) else v for k, v in asdict(settings).items()}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def hook_token(config_dir: Path) -> str:
    p = config_dir / "hook-token"
    if p.exists():
        return p.read_text(encoding="utf-8").strip()
    config_dir.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(24)
    p.write_text(token, encoding="utf-8")
    return token


def save_setting(path: Path, key: str, value) -> bool:
    """Set only one key in the raw JSON; never overwrite a file we cannot parse."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raw = {}
    except (OSError, ValueError):
        return False
    if not isinstance(raw, dict):
        return False
    raw[key] = value
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(raw, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        return False
    return True


def save_window_pos(path: Path, pos: tuple[int, int]) -> bool:
    return save_setting(path, "window_pos", list(pos))
