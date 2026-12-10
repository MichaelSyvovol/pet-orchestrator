import pytest

from petorch.atlas import AnimationSet, AtlasError, Row, frame_rect, load_atlas, look_frame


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
