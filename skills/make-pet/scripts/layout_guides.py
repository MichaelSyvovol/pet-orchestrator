"""Layout guide images to attach to row prompts (spacing only; never copied into the art).

CLI: layout_guides.py REQUEST.json OUT_DIR   (one <state>.png per row, plus look-cardinals.png)
"""
import argparse
import json
import sys
from pathlib import Path

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPainter

MARGIN_X, MARGIN_Y = 18, 16


def make_guide(frames: int, columns: int, cell: tuple[int, int]) -> QImage:
    """One strip, `frames` slots wide (columns is the atlas limit): slot borders, safe area, centre line, baseline."""
    if not 1 <= frames <= columns:
        raise ValueError(f"frames must be 1..{columns}, got {frames}")
    cw, ch = cell
    img = QImage(frames * cw, ch, QImage.Format_ARGB32)
    img.fill(QColor(235, 235, 235))
    p = QPainter(img)
    for i in range(frames):
        x = i * cw
        p.setPen(QColor(120, 120, 120))
        p.drawRect(QRect(x, 0, cw - 1, ch - 1))
        p.setPen(QColor(70, 130, 220))
        p.drawRect(QRect(x + MARGIN_X, MARGIN_Y, cw - 2 * MARGIN_X, ch - 2 * MARGIN_Y))
        p.drawLine(x + cw // 2, MARGIN_Y, x + cw // 2, ch - MARGIN_Y)
        p.setPen(QColor(220, 90, 60))
        p.drawLine(x + MARGIN_X, ch - MARGIN_Y, x + cw - MARGIN_X, ch - MARGIN_Y)
    p.end()
    return img


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("request", type=Path)
    ap.add_argument("out_dir", type=Path)
    a = ap.parse_args(argv)
    request = json.loads(a.request.read_text(encoding="utf-8"))
    at = request["atlas"]
    cell = (at["cell_width"], at["cell_height"])
    a.out_dir.mkdir(parents=True, exist_ok=True)
    jobs = [(r["state"], r["frames"]) for r in request["rows"]] + [("look-cardinals", 4)]
    for name, frames in jobs:
        make_guide(frames, at["columns"], cell).save(str(a.out_dir / f"{name}.png"))
    print(f"{len(jobs)} guides in {a.out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
