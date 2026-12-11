"""Cut sprite poses out of a generated magenta-background strip and place them in atlas cells.

CLI: extract.py STRIP.png --frames N --out ROW.png [--cell 192x208] [--baseline 192] [--margin 18]
Writes one transparent row image (N cells wide) with one shared scale and baseline for all poses.
"""
import argparse
import sys
from array import array
from pathlib import Path

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage, QPainter

KEY = (255, 0, 255)


def _pixels(img: QImage):
    # ARGB32 is 0xAARRGGBB per uint32 on little-endian; bytesPerLine == width * 4.
    return memoryview(img.constBits()).cast("B").cast("I")


def _from_pixels(values, w: int, h: int) -> QImage:
    return QImage(array("I", values).tobytes(), w, h, w * 4, QImage.Format_ARGB32).copy()


def _is_key(v: int, key, tolerance: int) -> bool:
    return (abs(((v >> 16) & 255) - key[0]) <= tolerance and abs(((v >> 8) & 255) - key[1]) <= tolerance
            and abs((v & 255) - key[2]) <= tolerance)


def split_strip(strip: QImage, frames: int, key: tuple[int, int, int] = KEY, tolerance: int = 60) -> list[QImage]:
    """Key the background to alpha, split the strip into `frames` poses at column gaps, trim each."""
    return [img for img, _ in split_strip_lifts(strip, frames, key, tolerance)]


def split_strip_lifts(strip: QImage, frames: int, key: tuple[int, int, int] = KEY, tolerance: int = 60) -> list[tuple[QImage, int]]:
    """Like split_strip, plus each pose's lift: source pixels between its bottom and the lowest pose bottom."""
    img = strip.convertToFormat(QImage.Format_ARGB32)
    w, h = img.width(), img.height()
    px = list(_pixels(img))
    cols = bytearray(w)
    for i, v in enumerate(px):
        if (v >> 24) and not _is_key(v, key, tolerance):
            px[i] = v | 0xFF000000
            cols[i % w] = 1
        else:
            px[i] = 0
    runs, x = [], 0
    while x < w:
        if cols[x]:
            start = x
            while x < w and cols[x]:
                x += 1
            runs.append([start, x])
        else:
            x += 1
    # shortcut: merge the narrowest gaps first (stray specks become their own run only if isolated)
    while len(runs) > frames:
        i = min(range(len(runs) - 1), key=lambda k: runs[k + 1][0] - runs[k][1]) if len(runs) > 1 else 0
        runs[i][1] = runs[i + 1][1]
        del runs[i + 1]
    if len(runs) != frames:
        raise ValueError(f"found {len(runs)} poses, expected {frames}")
    keyed = _from_pixels(px, w, h)
    out, bottoms = [], []
    for x0, x1 in runs:
        part = keyed.copy(QRect(x0, 0, x1 - x0, h))
        pw, pp = part.width(), _pixels(part)
        rows = [y for y in range(h) if any(v >> 24 for v in pp[y * pw:(y + 1) * pw])]
        out.append(part.copy(QRect(0, rows[0], pw, rows[-1] - rows[0] + 1)))
        bottoms.append(rows[-1] + 1)
    return [(img, max(bottoms) - b) for img, b in zip(out, bottoms)]


def place_in_cell(frame: QImage, cell: tuple[int, int], baseline_px: int) -> QImage:
    """Centre `frame` horizontally in a transparent cell with its bottom edge on `baseline_px`."""
    cw, ch = cell
    if frame.width() > cw or frame.height() > baseline_px or baseline_px > ch:
        raise ValueError(f"frame {frame.width()}x{frame.height()} does not fit cell {cw}x{ch} at baseline {baseline_px}")
    out = QImage(cw, ch, QImage.Format_ARGB32)
    out.fill(0)
    p = QPainter(out)
    p.drawImage((cw - frame.width()) // 2, baseline_px - frame.height(), frame)
    p.end()
    return out


def _parse_cell(text: str) -> tuple[int, int]:
    w, h = text.lower().split("x")
    return int(w), int(h)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("strip", type=Path)
    ap.add_argument("--frames", type=int, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--cell", default="192x208")
    ap.add_argument("--baseline", type=int, default=192, help="y of the feet inside the cell")
    ap.add_argument("--scale", type=float, help="fixed scale for this row; pass the same value for every row of the pet")
    ap.add_argument("--margin", type=int, default=18, help="minimum empty pixels left and right")
    a = ap.parse_args(argv)
    cw, ch = _parse_cell(a.cell)
    strip = QImage(str(a.strip))
    if strip.isNull():
        print(f"cannot read {a.strip}", file=sys.stderr)
        return 1
    try:
        poses = split_strip_lifts(strip, a.frames)
    except ValueError as e:
        print(f"{a.strip}: {e}", file=sys.stderr)
        return 1
    # lift keeps airborne poses (jump, celebrate) above the baseline; one scale keeps size equal between frames
    auto = min(1.0, (cw - 2 * a.margin) / max(p.width() for p, _ in poses),
               (a.baseline - 8) / max(p.height() + lift for p, lift in poses))
    scale = a.scale or auto
    row = QImage(cw * len(poses), ch, QImage.Format_ARGB32)
    row.fill(0)
    painter = QPainter(row)
    try:
        for i, (pose, lift) in enumerate(poses):
            if scale != 1.0:
                pose = pose.scaled(max(1, round(pose.width() * scale)), max(1, round(pose.height() * scale)),
                                   Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            painter.drawImage(i * cw, 0, place_in_cell(pose, (cw, ch), a.baseline - round(lift * scale)))
    except ValueError as e:
        print(f"{a.strip}: {e}; lower --scale", file=sys.stderr)
        return 1
    finally:
        painter.end()
    row.save(str(a.out))
    print(f"{a.out}: {len(poses)} frames, scale {scale:.3f} (auto-fit would be {auto:.3f})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
