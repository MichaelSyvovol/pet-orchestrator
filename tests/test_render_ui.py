import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_render_ui_writes_pngs(tmp_path):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(ROOT / "src")}
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "render_ui.py"), str(tmp_path)],
                       env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    names = {p.name for p in tmp_path.glob("*.png")}
    assert {"popup-approval.png", "popup-finished.png", "popup-failed.png", "popup-sticky-error.png",
            "popup-long-uk-title.png", "inbox-empty.png", "inbox-mixed.png", "inbox-12-items.png",
            "inbox-sessions.png"} <= names
    assert all(p.stat().st_size > 1000 for p in tmp_path.glob("*.png"))
