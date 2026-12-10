import json
from dataclasses import dataclass
from pathlib import Path

FALLBACKS = {"raise-left-paw": "waving", "raise-right-paw": "waving", "sleep": "idle", "celebrate": "jumping"}


class AtlasError(Exception):
    pass


@dataclass(frozen=True)
class Row:
    state: str
    row: int
    frames: int


@dataclass(frozen=True)
class Atlas:
    sheet: Path
    columns: int
    cell_w: int
    cell_h: int
    rows: dict[str, Row]


def _count(v, minimum: int) -> int:
    if type(v) is not int or v < minimum:
        raise ValueError(f"expected an integer >= {minimum}, got {v!r}")
    return v


def load_atlas(meta: Path, sheet: Path) -> Atlas:
    if not sheet.is_file():
        raise AtlasError(f"sheet not found: {sheet}")
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
        a = data["atlas"]
        rows = {r["state"]: Row(r["state"], _count(r["row"], 0), _count(r["frames"], 1)) for r in data["rows"]}
        columns = _count(a["columns"], 1)
        for r in rows.values():
            if r.frames > columns:
                raise ValueError(f"row {r.state!r} has {r.frames} frames but only {columns} columns")
        return Atlas(sheet, columns, _count(a["cell_width"], 1), _count(a["cell_height"], 1), rows)
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise AtlasError(f"bad atlas metadata {meta}: {e!r}") from e


class AnimationSet:
    def __init__(self, base: Atlas, extra: Atlas | None = None):
        if extra and (extra.cell_w, extra.cell_h) != (base.cell_w, base.cell_h):
            raise AtlasError(f"extra atlas cell size {extra.cell_w}x{extra.cell_h} differs from base {base.cell_w}x{base.cell_h}")
        self.base, self.extra = base, extra

    def resolve(self, state: str) -> tuple[Atlas, Row]:
        for name in (state, FALLBACKS.get(state), "idle"):
            for atlas in (self.extra, self.base):
                if atlas and name in atlas.rows:
                    return atlas, atlas.rows[name]
        raise AtlasError("atlas has no idle row")


def frame_rect(atlas: Atlas, row: Row, index: int) -> tuple[int, int, int, int]:
    return (index % row.frames) * atlas.cell_w, row.row * atlas.cell_h, atlas.cell_w, atlas.cell_h


def look_frame(angle_deg: float) -> tuple[str, int]:
    step = round((angle_deg % 360) / 22.5) % 16
    return ("look-row-9", step) if step < 8 else ("look-row-10", step - 8)
