import json
import subprocess
import sys
from pathlib import Path

import pytest

from petorch import pets
from petorch.atlas import FALLBACKS, AnimationSet, load_atlas

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "skills" / "make-pet" / "scripts"))

import validate  # noqa: E402

FILES = ["pet_request.json", "extra_request.json", "spritesheet-extended.png", "spritesheet-extra.png", "preview.png"]


def test_all_bundled_pets_are_listed():
    assert pets.bundled() == ["cat", "drone", "knight", "pineapple", "robot", "runa", "skadi"]


@pytest.mark.parametrize("pet_id", ["cat", "drone", "knight", "pineapple", "robot", "runa", "skadi"])
def test_bundled_pet_is_complete_and_valid(pet_id):
    assert all((pets.PETS_DIR / pet_id / f).is_file() for f in FILES)
    meta, sheet, extra_meta, extra_sheet = pets.paths(pet_id)
    assert extra_meta and extra_sheet
    load_atlas(meta, sheet)
    assert validate.check(meta, sheet) == []
    assert validate.check(extra_meta, extra_sheet) == []


@pytest.mark.parametrize("pet_id, frames", [("runa", (6, 6, 6, 8)), ("skadi", (6, 6, 6, 5))])
def test_extra_states_never_fall_back(pet_id, frames):
    meta, sheet, extra_meta, extra_sheet = pets.paths(pet_id)
    anim = AnimationSet(load_atlas(meta, sheet), load_atlas(extra_meta, extra_sheet))
    for state, count in zip(FALLBACKS, frames, strict=True):
        atlas, row = anim.resolve(state)
        assert atlas is anim.extra and (row.state, row.frames) == (state, count)


@pytest.mark.parametrize("pet_id", ["cat", "drone", "knight", "pineapple", "robot", "runa", "skadi"])
def test_request_has_no_private_paths(pet_id):
    for name in ("pet_request.json", "extra_request.json"):
        text = (pets.PETS_DIR / pet_id / name).read_text("utf-8")
        assert not any(bad in text for bad in ("D:\\", "C:\\", "assets", "layout-guides", ".jpg"))
        assert json.loads(text)["atlas"]["cell_width"] == 192


def test_no_private_reference_in_tracked_files():
    needle = "kuma" + "mon"  # split so this file does not name it either
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    files = {ROOT / n for n in tracked.decode("utf-8").split("\0") if n}
    files |= {p for folder in (ROOT / "pets", ROOT / "skills") for p in folder.rglob("*")
              if p.is_file() and "__pycache__" not in p.parts}
    assert len(files) > 50
    hits = []
    for p in files:
        data = p.read_bytes() if p.is_file() else b""
        if needle in str(p.relative_to(ROOT)).lower() or (b"\0" not in data and needle.encode() in data.lower()):
            hits.append(p)
    assert hits == []


def test_sleep_purpose_asks_for_no_drawn_letters():
    purposes = [r["purpose"] for pid in ("cat", "drone", "knight", "pineapple", "robot", "runa", "skadi")
                for r in json.loads((pets.PETS_DIR / pid / "extra_request.json").read_text("utf-8"))["rows"]
                if r["state"] == "sleep"]
    purposes += [line for line in (ROOT / "skills" / "make-pet" / "SKILL.md").read_text("utf-8").splitlines()
                 if '"state": "sleep"' in line]
    assert len(purposes) == 8
    assert all("eyes closed, slow breathing" in p and "zz" not in p.lower() for p in purposes)


def test_readme_names_the_bundled_pets_and_custom():
    readme = (ROOT / "README.md").read_text("utf-8")
    names = [json.loads((pets.PETS_DIR / pid / "pet_request.json").read_text("utf-8"))["display_name"]
             for pid in pets.bundled()]
    assert all(f"**{name}**" in readme for name in names) and "**Custom (from config)**" in readme
    assert "Private." not in readme and "`pet`" in readme
