import base64
import os
import re
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

LINK_NAME = "petorch.lnk"


def startup_dir(env: Mapping[str, str] = os.environ) -> Path:
    if not env.get("APPDATA"):
        raise OSError("APPDATA is not set")
    return Path(env["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def launch_target(exe_dir: Path = Path(sys.executable).parent) -> tuple[Path, str]:
    exe = exe_dir / "pet-orchestrator.exe"
    if exe.exists():
        return exe, ""
    pyw = exe_dir / "pythonw.exe"
    if pyw.exists():
        return pyw, "-m petorch"
    raise FileNotFoundError(str(exe_dir))


def _q(value) -> str:
    return "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", str(value)) + "'"


def shortcut_script(link: Path, target: Path, args: str, workdir: Path) -> str:
    return (
        f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({_q(link)}); "
        f"$s.TargetPath = {_q(target)}; $s.Arguments = {_q(args)}; "
        f"$s.WorkingDirectory = {_q(workdir)}; $s.Save()"
    )


def is_enabled(env: Mapping[str, str] = os.environ) -> bool:
    return (startup_dir(env) / LINK_NAME).exists()


def enable(env: Mapping[str, str] = os.environ, run=subprocess.run,
           exe_dir: Path = Path(sys.executable).parent) -> None:
    target, args = launch_target(exe_dir)
    link = startup_dir(env) / LINK_NAME
    link.parent.mkdir(parents=True, exist_ok=True)
    script = shortcut_script(link, target, args, exe_dir)
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = run(
        ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        creationflags=subprocess.CREATE_NO_WINDOW, timeout=30, capture_output=True, cwd=exe_dir,
    )
    if result.returncode != 0 or not link.exists():
        raise OSError(f"shortcut creation failed (exit {result.returncode})")


def disable(env: Mapping[str, str] = os.environ) -> None:
    (startup_dir(env) / LINK_NAME).unlink(missing_ok=True)
