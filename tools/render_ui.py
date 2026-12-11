"""Render the popup and the Inbox offscreen to PNGs.

CLI: python tools/render_ui.py OUTDIR      (run with `src` on PYTHONPATH)
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if Path(r"C:\Windows\Fonts").is_dir():  # the offscreen platform has no fonts of its own: text would render as boxes
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from petorch.inbox import InboxItem  # noqa: E402
from petorch.sessions import Session  # noqa: E402
from petorch.ui.inbox_panel import InboxPanel  # noqa: E402
from petorch.ui.popup import SpeechBubble  # noqa: E402

AREA, PET = QRect(0, 0, 1920, 1080), QRect(900, 800, 96, 104)
NOW = 10_000.0
LONG_UK = "Запустити повний набір тестів і зібрати звіт про покриття для всіх підпроєктів робочої області?"


def item(kind, title, detail="", age=60, rid=None, sid="s1", folder="", background=False):
    return InboxItem(kind, sid, title, detail, NOW - age, request_id=rid, folder=folder, background=background)


def save(widget: QWidget, path: Path) -> None:
    """Grab on a neutral backdrop so the translucent popup shadow is visible."""
    QApplication.processEvents()  # let the layout settle before grabbing
    shot = widget.grab().toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied)
    out = QImage(shot.size(), QImage.Format_ARGB32_Premultiplied)
    out.fill(QColor("#4a4f57"))
    p = QPainter(out)
    p.drawImage(0, 0, shot)
    p.end()
    if not out.save(str(path)):
        raise OSError(f"cannot write {path}")


def popups(out: Path) -> None:
    b = SpeechBubble(guard_ms=0)
    b.setWindowOpacity(1.0)
    cases = {
        "approval": lambda: b.show_item(item("approval", "pytest -q tests/", "pet-orchestrator · Bash", rid="r1"),
                                        2, 15, PET, AREA),
        "finished": lambda: b.show_item(item("finished", "pet-orchestrator", "finished"), 0, 5, PET, AREA),
        "failed": lambda: b.show_item(item("failed", "pet-orchestrator", "Build failed: 3 errors"), 0, 5, PET, AREA),
        "sticky-error": lambda: b.show_message(["Cannot reach Claude", "The orchestrator chat did not start."],
                                               True, PET, AREA),
        "long-uk-title": lambda: b.show_item(item("approval", LONG_UK, "робоча область · Bash", rid="r2"),
                                             0, 15, PET, AREA),
    }
    for name, show in cases.items():
        show()
        save(b, out / f"popup-{name}.png")
        b.hide_now()


def inbox(out: Path) -> None:
    p = InboxPanel(clock=lambda: NOW, guard_ms=0)
    p.resize(420, 560)
    p.show()
    p.set_items([])
    save(p, out / "inbox-empty.png")
    mixed = [item("approval", "pytest -q", "pet-orchestrator · Bash", 120, "r1"),
             item("blocked", "docs-site", "Needs input in terminal", 300, sid="s2"),
             item("failed", "api-server", "Build failed", 600, sid="s3"),
             item("finished", "pet-orchestrator", "finished", 30),
             item("cost", "Cost today: $12.40", "", 20, sid="")]
    p.set_items(mixed)
    save(p, out / "inbox-mixed.png")
    p.set_items([item("approval", f"command {i}", "pet-orchestrator · Bash", 100 + i, f"r{i}", sid=f"s{i}")
                 for i in range(12)])
    save(p, out / "inbox-12-items.png")
    p.set_sessions([Session("s1", "main", r"D:\work\apps\pet", "interactive", None, None, "busy", NOW - 5),
                    Session("s2", "worker-1", r"D:\work\apps\docs", "background", None, "b1", "busy", NOW - 90),
                    Session("s3", "worker-2", r"D:\work\apps\api", "background", None, "b2", "idle", NOW - 400)])
    p.show_tab("sessions")
    save(p, out / "inbox-sessions.png")
    p.hide()


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    out = Path(args[0])
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])  # noqa: F841 - must outlive the widgets
    popups(out)
    inbox(out)
    for f in sorted(out.glob("*.png")):
        print(f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
