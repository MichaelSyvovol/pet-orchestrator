import json

import pytest

from petorch.app import load_animations
from petorch.atlas import AnimationSet, Atlas, AtlasError, Row, frame_rect, load_atlas, look_frame
from petorch.config import Settings


def test_load_real_layout(fixtures):
    a = load_atlas(fixtures / "pet_request.json", fixtures / "pet_request.json")
    assert (a.columns, a.cell_w, a.cell_h) == (8, 192, 208)
    assert a.rows["running"] == Row("running", 7, 6) and a.rows["idle"].frames == 6


def test_missing_file_raises(tmp_path):
    with pytest.raises(AtlasError):
        load_atlas(tmp_path / "nope.json", tmp_path / "nope.png")


def test_missing_atlas_key_raises(tmp_path):
    p = tmp_path / "m.json"
    p.write_text('{"rows": []}', encoding="utf-8")
    with pytest.raises(AtlasError):
        load_atlas(p, p)


def test_fallbacks(base_atlas):
    s = AnimationSet(base_atlas)
    assert s.resolve("raise-left-paw")[1].state == "waving"
    assert s.resolve("sleep")[1].state == "idle"
    assert s.resolve("celebrate")[1].state == "jumping"
    assert s.resolve("no-such-state")[1].state == "idle"


def test_extra_wins(base_atlas, extra_atlas_with_sleep):
    atlas, row = AnimationSet(base_atlas, extra_atlas_with_sleep).resolve("sleep")
    assert atlas is extra_atlas_with_sleep and row.state == "sleep"


def test_frame_rect_wraps(base_atlas):
    row = base_atlas.rows["running"]
    assert frame_rect(base_atlas, row, 0) == (0, 7 * 208, 192, 208)
    assert frame_rect(base_atlas, row, 7) == frame_rect(base_atlas, row, 1)


@pytest.mark.parametrize("angle,expected", [(0, ("look-row-9", 0)), (90, ("look-row-9", 4)),
    (180, ("look-row-10", 0)), (337.5, ("look-row-10", 7)), (359, ("look-row-9", 0)), (-90, ("look-row-10", 4))])
def test_look_frame(angle, expected):
    assert look_frame(angle) == expected


def _meta(tmp_path, fixtures, name="m.json", atlas=None, row=None):
    data = json.loads((fixtures / "pet_request.json").read_text("utf-8"))
    data["atlas"].update(atlas or {})
    data["rows"][0].update(row or {})
    p = tmp_path / name
    p.write_text(json.dumps(data), "utf-8")
    return p


@pytest.mark.parametrize("atlas,row", [({}, {"frames": 0}), ({}, {"frames": "6"}), ({"cell_width": "192"}, {}),
                                       ({"columns": 0}, {}), ({"cell_height": -1}, {}), ({}, {"row": -1}),
                                       ({}, {"frames": True}), ({}, {"row": 1.5})])
def test_bad_numbers_raise(tmp_path, fixtures, atlas, row):
    p = _meta(tmp_path, fixtures, atlas=atlas, row=row)
    with pytest.raises(AtlasError):
        load_atlas(p, p)


def test_bad_extra_keeps_base(tmp_path, fixtures):
    from dataclasses import replace
    from petorch.app import load_animations
    from petorch.config import Settings
    good = _meta(tmp_path, fixtures, "good.json")
    bad = _meta(tmp_path, fixtures, "bad.json", row={"frames": 0})
    anim, errors = load_animations(replace(Settings(), pet_meta=good, pet_sheet=good, extra_meta=bad, extra_sheet=bad))
    assert anim is not None and anim.base.cell_w == 192 and anim.extra is None and len(errors) == 1
    anim, errors = load_animations(replace(Settings(), pet_meta=bad, pet_sheet=bad, extra_meta=good, extra_sheet=good))
    assert anim is None and len(errors) == 1


def test_extra_contract_fixture(fixtures, tmp_path, base_atlas):
    sheet = tmp_path / "extra.png"; sheet.write_bytes(b"x")
    extra = load_atlas(fixtures / "extra_request.json", sheet)
    s = AnimationSet(base_atlas, extra)
    for state in ("raise-left-paw", "raise-right-paw", "sleep", "celebrate"):
        atlas, row = s.resolve(state)
        assert atlas is extra and row.state == state and 1 <= row.frames <= 8


def test_frames_beyond_columns_rejected(tmp_path):
    meta, sheet = tmp_path / "m.json", tmp_path / "s.png"; sheet.write_bytes(b"x")
    meta.write_text(json.dumps({"atlas": {"columns": 4, "cell_width": 192, "cell_height": 208},
                                "rows": [{"state": "idle", "row": 0, "frames": 5}]}), "utf-8")
    with pytest.raises(AtlasError):
        load_atlas(meta, sheet)


def test_extra_with_other_cell_size_rejected(base_atlas, fixtures):
    odd = Atlas(fixtures / "pet_request.json", 8, 128, 128, {"sleep": Row("sleep", 0, 4)})
    with pytest.raises(AtlasError, match="cell size"):
        AnimationSet(base_atlas, odd)


def test_load_animations_drops_mismatched_extra(tmp_path, fixtures):
    sheet = tmp_path / "s.png"; sheet.write_bytes(b"x")
    meta = tmp_path / "extra.json"
    meta.write_text(json.dumps({"atlas": {"columns": 8, "cell_width": 128, "cell_height": 128},
                                "rows": [{"state": "sleep", "row": 0, "frames": 4}]}), "utf-8")
    anim, errors = load_animations(Settings(pet_meta=fixtures / "pet_request.json", pet_sheet=sheet,
                                            extra_meta=meta, extra_sheet=sheet))
    assert anim.extra is None and "cell size" in errors[0]
