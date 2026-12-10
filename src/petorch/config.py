import json
import logging
import os
import secrets
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from pathlib import Path

log = logging.getLogger(__name__)
APP_NAME = "pet-orchestrator"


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
    pet_meta: Path = Path(r"D:\work\pet-run-kumamon\pet_request.json")
    pet_sheet: Path = Path(r"D:\work\pet-run-kumamon\final\spritesheet-extended.png")
    extra_meta: Path | None = None
    extra_sheet: Path | None = None
    scale: float = 0.5
    hotkey: str = "Alt+Win+C"
    port: int = 47823
    poll_seconds: float = 2.0
    stale_minutes: int = 15
    approval_timeout_s: int = 600
    history_days: int = 30
    window_pos: tuple[int, int] | None = None


_PATH_FIELDS = {"pet_meta", "pet_sheet", "extra_meta", "extra_sheet"}


def load_settings(path: Path) -> Settings:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise SettingsError("settings root must be an object")
        known = {f.name for f in fields(Settings)}
        kw = {k: v for k, v in raw.items() if k in known}
        for k in _PATH_FIELDS & kw.keys():
            kw[k] = None if kw[k] is None else Path(kw[k])
        if kw.get("window_pos") is not None:
            kw["window_pos"] = tuple(kw["window_pos"])
        return Settings(**kw)
    except FileNotFoundError:
        return Settings()
    except (OSError, ValueError, TypeError, SettingsError) as e:
        log.error("bad settings %s: %s", path, SettingsError(str(e)))
        return Settings()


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
