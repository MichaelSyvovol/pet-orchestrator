import json
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPainter

sys.path.insert(0, str(Path(__file__).parent.parent / "skills" / "make-pet" / "scripts"))

import assemble  # noqa: E402
import extract  # noqa: E402
import layout_guides  # noqa: E402
import validate  # noqa: E402

MAGENTA = QColor(255, 0, 255)
GREEN = QColor(10, 200, 10)


def canvas(w, h, color=None) -> QImage:
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(color or QColor(0, 0, 0, 0))
    return img


def rect(img: QImage, x, y, w, h, color=GREEN):
    p = QPainter(img)
    p.fillRect(QRect(x, y, w, h), color)
    p.end()


def alpha(img: QImage, x, y) -> int:
    return img.pixelColor(x, y).alpha()


def test_split_strip_finds_frames_and_keys_out_magenta():
    strip = canvas(300, 100, MAGENTA)
    rect(strip, 20, 10, 40, 80)
    rect(strip, 120, 30, 50, 60)
    rect(strip, 230, 20, 30, 70)
    frames = extract.split_strip(strip, 3)
    assert [(f.width(), f.height()) for f in frames] == [(40, 80), (50, 60), (30, 70)]
    for f in frames:
        assert alpha(f, f.width() // 2, f.height() // 2) == 255
    with pytest.raises(ValueError):
        extract.split_strip(strip, 4)


def test_split_strip_clears_magenta_between_shapes():
    strip = canvas(100, 40, MAGENTA)
    rect(strip, 10, 5, 20, 30)
    rect(strip, 60, 5, 20, 30)
    rect(strip, 15, 10, 4, 4, QColor(250, 5, 250))  # near-magenta hole inside the first pose
    f = extract.split_strip(strip, 2)[0]
    assert alpha(f, 6, 5) == 0  # the near-magenta hole is keyed out too
    assert alpha(f, 1, 1) == 255


def test_place_in_cell_keeps_baseline():
    frame = canvas(20, 30, GREEN)
    out = extract.place_in_cell(frame, (50, 60), 55)
    assert (out.width(), out.height()) == (50, 60)
    assert alpha(out, 25, 54) == 255 and alpha(out, 25, 55) == 0 and alpha(out, 25, 24) == 0
    assert alpha(out, 15, 40) == 255 and alpha(out, 14, 40) == 0 and alpha(out, 34, 40) == 255 and alpha(out, 35, 40) == 0
    with pytest.raises(ValueError):
        extract.place_in_cell(canvas(60, 10, GREEN), (50, 60), 55)


def test_build_atlas_size_and_cell_positions():
    cell = (10, 12)
    red, blue = QColor(200, 0, 0), QColor(0, 0, 200)
    rows = [[canvas(*cell, red), canvas(*cell, red)], [canvas(*cell, blue)]]
    atlas = assemble.build_atlas(rows, 3, cell)
    assert (atlas.width(), atlas.height()) == (30, 24)
    assert atlas.pixelColor(11, 1) == red and atlas.pixelColor(1, 13) == blue
    assert alpha(atlas, 21, 1) == 0 and alpha(atlas, 11, 13) == 0
    with pytest.raises(ValueError):
        assemble.build_atlas([[canvas(*cell, red)] * 4], 3, cell)


def test_contact_sheet_scales_atlas():
    atlas = canvas(30, 24, GREEN)
    request = {"atlas": {"columns": 3, "cell_width": 10, "cell_height": 12}, "rows": [{"state": "a", "row": 0, "frames": 2}]}
    sheet = assemble.contact_sheet(atlas, request, 0.5)
    assert (sheet.width(), sheet.height()) == (15, 12)


def test_make_guide_size():
    g = layout_guides.make_guide(6, 8, (192, 208))
    assert (g.width(), g.height()) == (6 * 192, 208)
    with pytest.raises(ValueError):
        layout_guides.make_guide(9, 8, (192, 208))


def write_atlas(tmp_path, mutate=None, size=(16, 20)):
    request = {"atlas": {"columns": 2, "rows": 2, "cell_width": 8, "cell_height": 10, "width": 16, "height": 20},
               "rows": [{"state": "a", "row": 0, "frames": 2}, {"state": "b", "row": 1, "frames": 1}]}
    req = tmp_path / "pet_request.json"
    req.write_text(json.dumps(request), "utf-8")
    img = canvas(*size)
    for x, y in ((0, 0), (8, 0), (0, 10)):
        rect(img, x + 2, y + 2, 4, 6)
    if mutate:
        mutate(img)
    sheet = tmp_path / "sheet.png"
    img.save(str(sheet))
    return req, sheet


def drop_cell_a1(img):
    img.fill(QColor(0, 0, 0, 0))
    rect(img, 2, 2, 4, 6)
    rect(img, 2, 12, 4, 6)


def test_validate_accepts_good_and_reports_each_problem(tmp_path):
    req, sheet = write_atlas(tmp_path)
    assert validate.check(req, sheet) == []

    req, sheet = write_atlas(tmp_path, size=(16, 10))
    assert any("size" in e for e in validate.check(req, sheet))

    req, sheet = write_atlas(tmp_path, drop_cell_a1)
    errors = validate.check(req, sheet)
    assert any("empty" in e and "'a'" in e for e in errors), errors

    req, sheet = write_atlas(tmp_path, lambda i: rect(i, 3, 3, 1, 1, QColor(255, 10, 250)))
    assert any("magenta" in e for e in validate.check(req, sheet))

    req, sheet = write_atlas(tmp_path, lambda i: rect(i, 10, 12, 2, 2))
    errors = validate.check(req, sheet)
    assert any("unused" in e and "'b'" in e for e in errors), errors

    req, sheet = write_atlas(tmp_path)
    req.write_text("{}", "utf-8")
    assert validate.check(req, sheet)


def write_big_atlas(tmp_path, rects):
    """One used cell of 40x50 at (row 0, col 0); `rects` are drawn into it."""
    request = {"atlas": {"columns": 1, "rows": 1, "cell_width": 40, "cell_height": 50, "width": 40, "height": 50},
               "rows": [{"state": "a", "row": 0, "frames": 1}]}
    req = tmp_path / "pet_request.json"
    req.write_text(json.dumps(request), "utf-8")
    img = canvas(40, 50)
    for r in rects:
        rect(img, *r)
    sheet = tmp_path / "sheet.png"
    img.save(str(sheet))
    return req, sheet


def test_validate_flags_edge_contact(tmp_path):
    req, sheet = write_big_atlas(tmp_path, [(10, 10, 20, 30)])
    assert validate.check(req, sheet) == []
    for name, r in {"top": (10, 1, 20, 30), "bottom": (10, 10, 20, 40), "left": (1, 10, 20, 30), "right": (10, 10, 30, 30)}.items():
        req, sheet = write_big_atlas(tmp_path, [r])
        errors = validate.check(req, sheet)
        assert any("edge" in e and name in e and "row 0" in e and "col 0" in e for e in errors), (name, errors)


def test_validate_flags_detached_piece(tmp_path):
    body = (10, 10, 20, 20)
    req, sheet = write_big_atlas(tmp_path, [body, (14, 36, 4, 4)])  # speck 6 px below the body
    assert any("detached" in e and "row 0" in e for e in validate.check(req, sheet))
    req, sheet = write_big_atlas(tmp_path, [body, (36, 15, 2, 2)])  # speck to the right of the body
    assert any("detached" in e for e in validate.check(req, sheet))
    req, sheet = write_big_atlas(tmp_path, [body, (14, 32, 4, 4)])  # 2 px gap is tolerated (thin outlines)
    assert validate.check(req, sheet) == []


def run_extract(tmp_path, name, rects, *extra):
    strip = canvas(300, 100, MAGENTA)
    for r in rects:
        rect(strip, *r)
    src, out = tmp_path / f"{name}-strip.png", tmp_path / f"{name}.png"
    strip.save(str(src))
    assert extract.main([str(src), "--frames", str(len(rects)), "--out", str(out), "--cell", "100x100", "--baseline", "90",
                         "--margin", "5", *extra]) == 0
    return QImage(str(out))


def opaque_rows(img, x0, x1):
    ys = [y for y in range(img.height()) if any(alpha(img, x, y) for x in range(x0, x1))]
    return ys[0], ys[-1]


def test_extract_keeps_jump_height_above_baseline(tmp_path):
    # pose 2 is airborne: its bottom is 30 px above the grounded poses
    row = run_extract(tmp_path, "jump", [(10, 40, 20, 50), (110, 10, 20, 50), (210, 40, 20, 50)], "--scale", "1")
    assert opaque_rows(row, 0, 100)[1] == 89
    assert opaque_rows(row, 100, 200)[1] == 59


def test_extract_shared_scale_across_rows(tmp_path):
    narrow = run_extract(tmp_path, "narrow", [(10, 20, 20, 60), (110, 20, 20, 60)], "--scale", "0.5")
    wide = run_extract(tmp_path, "wide", [(10, 20, 90, 60), (110, 20, 20, 60)], "--scale", "0.5")
    h = lambda img: opaque_rows(img, 100, 200)
    assert h(narrow) == h(wide)
    # without a fixed scale the wide pose forces a smaller one
    auto = run_extract(tmp_path, "auto", [(10, 20, 90, 60), (110, 20, 20, 60)])
    assert h(auto) != h(wide)
