"""Validate a pet atlas against its request JSON (the schema rules come from the app's own loader).

CLI: validate.py REQUEST.json SHEET.png [--json REPORT.json]   exit 0 = valid
"""
import argparse
import json
import sys
from pathlib import Path

from PySide6.QtGui import QImage

try:
    from petorch.atlas import AtlasError, load_atlas
except ImportError:  # run from a checkout without PYTHONPATH
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))
    from petorch.atlas import AtlasError, load_atlas

KEY = (255, 0, 255)
TOLERANCE = 60


def _near_key(v: int) -> bool:
    return (abs(((v >> 16) & 255) - KEY[0]) <= TOLERANCE and abs(((v >> 8) & 255) - KEY[1]) <= TOLERANCE
            and abs((v & 255) - KEY[2]) <= TOLERANCE)


def check(request_path: Path, sheet_path: Path) -> list[str]:
    try:
        atlas = load_atlas(request_path, sheet_path)
    except AtlasError as e:
        return [str(e)]
    cw, ch = atlas.cell_w, atlas.cell_h
    declared_rows = json.loads(request_path.read_text(encoding="utf-8"))["atlas"].get("rows")
    rows = declared_rows if type(declared_rows) is int and declared_rows >= 1 else max(r.row for r in atlas.rows.values()) + 1
    errors = [f"row {r.state!r} is at row {r.row} but the atlas has {rows} rows" for r in atlas.rows.values() if r.row >= rows]
    img = QImage(str(sheet_path))
    if img.isNull():
        return errors + [f"cannot read image {sheet_path}"]
    if (img.width(), img.height()) != (atlas.columns * cw, rows * ch):
        return errors + [f"size {img.width()}x{img.height()}, expected {atlas.columns * cw}x{rows * ch}"]
    img = img.convertToFormat(QImage.Format_ARGB32)
    px = memoryview(img.constBits()).cast("B").cast("I")
    w = img.width()
    used = {(r.row, c): r.state for r in atlas.rows.values() for c in range(r.frames)}
    names = {r.row: r.state for r in atlas.rows.values()}
    for row in range(rows):
        for col in range(atlas.columns):
            cell = [v for y in range(row * ch, (row + 1) * ch) for v in px[y * w + col * cw:y * w + (col + 1) * cw] if v >> 24]
            state = used.get((row, col))
            if state is None:
                if cell:
                    errors.append(f"unused cell (row {row} {names.get(row, '-')!r}, col {col}) is not fully transparent")
                continue
            if not cell:
                errors.append(f"empty cell: state {state!r} frame {col} has no opaque pixels")
            elif any(_near_key(v) for v in cell):
                errors.append(f"magenta left in state {state!r} frame {col}")
    return errors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("request", type=Path)
    ap.add_argument("sheet", type=Path)
    ap.add_argument("--json", type=Path, help="write the report here")
    a = ap.parse_args(argv)
    errors = check(a.request, a.sheet)
    if a.json:
        a.json.write_text(json.dumps({"valid": not errors, "errors": errors}, indent=2), encoding="utf-8")
    for e in errors:
        print(e, file=sys.stderr)
    print("valid" if not errors else f"{len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
