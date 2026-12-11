"""Assemble per-state row images into an atlas and render a contact sheet.

CLI: assemble.py REQUEST.json ROWS_DIR OUT_SHEET.png [--contact CONTACT.png]
ROWS_DIR holds <state>.png row images (one transparent row, frames x cell wide) made by extract.py.
"""
import argparse
import json
import sys
from pathlib import Path

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPainter


def build_atlas(rows: list[list[QImage]], columns: int, cell: tuple[int, int]) -> QImage:
    cw, ch = cell
    atlas = QImage(columns * cw, len(rows) * ch, QImage.Format_ARGB32)
    atlas.fill(0)
    p = QPainter(atlas)
    for r, frames in enumerate(rows):
        if len(frames) > columns:
            raise ValueError(f"row {r} has {len(frames)} frames but only {columns} columns")
        for c, frame in enumerate(frames):
            if (frame.width(), frame.height()) != (cw, ch):
                raise ValueError(f"row {r} frame {c} is {frame.width()}x{frame.height()}, expected {cw}x{ch}")
            p.drawImage(c * cw, r * ch, frame)
    p.end()
    return atlas


def contact_sheet(atlas: QImage, request: dict, scale: float = 0.5) -> QImage:
    """Atlas on a mid-grey background; used cells outlined, so every row reads as one line."""
    a = request["atlas"]
    cw, ch = a["cell_width"], a["cell_height"]
    out = QImage(round(atlas.width() * scale), round(atlas.height() * scale), QImage.Format_ARGB32)
    out.fill(QColor(90, 90, 90))
    p = QPainter(out)
    p.drawImage(QRect(0, 0, out.width(), out.height()), atlas)
    p.setPen(QColor(255, 255, 255, 90))
    for row in request["rows"]:
        for c in range(row["frames"]):
            p.drawRect(QRect(round(c * cw * scale), round(row["row"] * ch * scale), round(cw * scale) - 1, round(ch * scale) - 1))
    p.end()
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("request", type=Path)
    ap.add_argument("rows_dir", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--contact", type=Path)
    a = ap.parse_args(argv)
    request = json.loads(a.request.read_text(encoding="utf-8"))
    at = request["atlas"]
    cell = (at["cell_width"], at["cell_height"])
    by_row = {r["row"]: r for r in request["rows"]}
    rows = []
    for index in range(max(by_row) + 1):
        spec = by_row.get(index)
        frames = []
        if spec:
            path = a.rows_dir / f"{spec['state']}.png"
            img = QImage(str(path))
            if img.isNull():
                print(f"missing or unreadable row image: {path}", file=sys.stderr)
                return 1
            for c in range(spec["frames"]):
                frames.append(img.copy(QRect(c * cell[0], 0, *cell)))
        rows.append(frames)
    try:
        atlas = build_atlas(rows, at["columns"], cell)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    atlas.save(str(a.out))
    if a.contact:
        contact_sheet(atlas, request).save(str(a.contact))
    print(f"{a.out}: {atlas.width()}x{atlas.height()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
